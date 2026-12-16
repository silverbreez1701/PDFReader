"""Sandboxed PDF rendering.

The viewer never parses PDFs itself. It reads the file's bytes and sends them over a pipe to a
separate "renderer" process, which runs PDFium and sends back plain RGB pixels.

On Windows the renderer runs in an AppContainer with no capabilities (the same kind of sandbox
Microsoft Edge and Store apps use). It cannot read or write your files, use the network, change
the registry, or see other windows. It also runs in a Job object that limits its memory, forbids
it from starting other programs, and kills it when the viewer closes. If it hangs or crashes, the
viewer kills it and starts a fresh one.

Messages in both directions are simple length-prefixed binary records (never pickle), and the
viewer checks every reply's size before using it, so a compromised renderer can't attack the viewer.
"""

import os
import struct
import subprocess
import sys
import threading

MAX_PDF_BYTES = 1 << 30           # refuse PDFs over 1 GB
MAX_PAGES = 100_000
MAX_PIXELS = 30_000_000           # must match the viewer's MAX_PAGE_PIXELS
MAX_REPLY = 16 + MAX_PIXELS * 3
OPEN_TIMEOUT = 60                 # seconds
RENDER_TIMEOUT = 30
WORKER_MEMORY_LIMIT = 2 << 30     # 2 GB
CONTAINER_NAME = "PDFReader.Renderer"

OP_OPEN, OP_RENDER, OP_TEXT = 1, 2, 3
MAX_TEXT_BYTES = 4 << 20          # 4 MB of text per page is far more than any real page
OK, ERR = 0, 1


class SandboxError(Exception):
    pass


# --------------------------------------------------------------------------- pipe framing
def _read_exact(f, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = f.read(n - len(buf))
        if not chunk:
            raise EOFError
        buf += chunk
    return bytes(buf)


def _send(f, kind, payload):
    f.write(struct.pack("<BI", kind, len(payload)))
    f.write(payload)
    f.flush()


def _recv(f, max_len):
    kind, n = struct.unpack("<BI", _read_exact(f, 5))
    if n > max_len:
        raise SandboxError("Renderer sent an oversized reply.")
    return kind, _read_exact(f, n)


# --------------------------------------------------------------------------- renderer (worker)
def worker_main():
    """Entry point of the sandboxed renderer. Talks only over stdin/stdout."""
    import msvcrt  # noqa: F401  (Windows only; imported here so the viewer stays portable)
    import ctypes
    k32 = ctypes.windll.kernel32
    k32.GetStdHandle.restype = ctypes.c_void_p
    fin = os.fdopen(msvcrt.open_osfhandle(k32.GetStdHandle(-10), os.O_RDONLY | os.O_BINARY), "rb", 0)
    fout = os.fdopen(msvcrt.open_osfhandle(k32.GetStdHandle(-11), os.O_BINARY), "wb")

    import pypdfium2 as pdfium
    pdf = None
    while True:
        try:
            op, data = _recv(fin, MAX_PDF_BYTES)
        except EOFError:
            return
        try:
            if op == OP_OPEN:
                pdf = pdfium.PdfDocument(data)
                n = len(pdf)
                if not 0 < n <= MAX_PAGES:
                    raise ValueError("The document has no pages." if n == 0 else "Too many pages.")
                sizes = b"".join(struct.pack("<dd", *pdf.get_page_size(i)) for i in range(n))
                _send(fout, OK, struct.pack("<I", n) + sizes)
            elif op == OP_RENDER and pdf is not None:
                index, scale = struct.unpack("<Id", data)
                page = pdf[index]
                w, h = page.get_size()
                if w * h * scale * scale > MAX_PIXELS:
                    raise ValueError("Page too large to render.")
                img = page.render(scale=scale).to_pil().convert("RGB")
                page.close()
                _send(fout, OK, struct.pack("<II", img.width, img.height) + img.tobytes())
            elif op == OP_TEXT and pdf is not None:
                (index,) = struct.unpack("<I", data)
                page = pdf[index]
                textpage = page.get_textpage()
                text = textpage.get_text_bounded()
                textpage.close()
                page.close()
                _send(fout, OK, text.encode("utf-8", "replace")[:MAX_TEXT_BYTES])
            else:
                raise ValueError("Bad request.")
        except Exception as exc:
            _send(fout, ERR, str(exc)[:500].encode("utf-8", "replace"))


# --------------------------------------------------------------------------- Windows sandbox launch
def _launch_appcontainer(cmdline):
    """Start cmdline in a no-capability AppContainer inside a locked-down Job. Returns (proc, job, stdin, stdout)."""
    import ctypes
    import msvcrt
    from ctypes import wintypes as wt

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    userenv = ctypes.WinDLL("userenv")
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    HANDLE, PVOID = ctypes.c_void_p, ctypes.c_void_p

    def check(ok, what):
        if not ok:
            raise SandboxError(f"{what} failed ({ctypes.get_last_error()}).")

    # 1. AppContainer identity (created once per user, removed by the uninstaller)
    sid = PVOID()
    userenv.CreateAppContainerProfile.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, PVOID, wt.DWORD, ctypes.POINTER(PVOID)]
    userenv.DeriveAppContainerSidFromAppContainerName.argtypes = [wt.LPCWSTR, ctypes.POINTER(PVOID)]
    hr = userenv.CreateAppContainerProfile(CONTAINER_NAME, "PDF Reader renderer",
                                           "Sandbox for rendering PDF pages", None, 0, ctypes.byref(sid))
    if hr & 0xFFFFFFFF == 0x800700B7:  # already exists
        hr = userenv.DeriveAppContainerSidFromAppContainerName(CONTAINER_NAME, ctypes.byref(sid))
    if hr != 0:
        raise SandboxError(f"Could not create the sandbox (0x{hr & 0xFFFFFFFF:08X}).")

    # 2. Let the container read (only) the app's own folder, so it can load Python and PDFium
    sid_str = wt.LPWSTR()
    advapi.ConvertSidToStringSidW.argtypes = [PVOID, ctypes.POINTER(wt.LPWSTR)]
    check(advapi.ConvertSidToStringSidW(sid, ctypes.byref(sid_str)), "ConvertSidToStringSid")
    _grant_read(os.path.dirname(sys.executable), sid_str.value)

    # 3. Pipes for stdin/stdout
    class SA(ctypes.Structure):
        _fields_ = [("nLength", wt.DWORD), ("lpSecurityDescriptor", PVOID), ("bInheritHandle", wt.BOOL)]
    sa = SA(ctypes.sizeof(SA), None, True)
    k32.CreatePipe.argtypes = [ctypes.POINTER(HANDLE), ctypes.POINTER(HANDLE), ctypes.POINTER(SA), wt.DWORD]
    k32.SetHandleInformation.argtypes = [HANDLE, wt.DWORD, wt.DWORD]
    in_r, in_w, out_r, out_w = HANDLE(), HANDLE(), HANDLE(), HANDLE()
    check(k32.CreatePipe(ctypes.byref(in_r), ctypes.byref(in_w), ctypes.byref(sa), 1 << 20), "CreatePipe")
    check(k32.CreatePipe(ctypes.byref(out_r), ctypes.byref(out_w), ctypes.byref(sa), 1 << 20), "CreatePipe")
    k32.SetHandleInformation(in_w, 1, 0)   # our ends are not inherited
    k32.SetHandleInformation(out_r, 1, 0)

    # 4. Process attributes: AppContainer, no child processes, inherit only the two pipe ends
    class SID_AND_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("Sid", PVOID), ("Attributes", wt.DWORD)]

    class SECURITY_CAPABILITIES(ctypes.Structure):
        _fields_ = [("AppContainerSid", PVOID), ("Capabilities", ctypes.POINTER(SID_AND_ATTRIBUTES)),
                    ("CapabilityCount", wt.DWORD), ("Reserved", wt.DWORD)]

    caps = SECURITY_CAPABILITIES(sid, None, 0, 0)
    handles = (HANDLE * 2)(in_r, out_w)
    child_policy = wt.DWORD(1)  # PROCESS_CREATION_CHILD_PROCESS_RESTRICTED
    mitigations = ctypes.c_uint64((1 << 32) | (1 << 52) | (1 << 56))  # no extension points, no remote or low-label DLLs
    attrs = [(0x00020009, caps), (0x00020002, handles), (0x0002000E, child_policy), (0x00020007, mitigations)]

    size = ctypes.c_size_t()
    k32.InitializeProcThreadAttributeList.argtypes = [PVOID, wt.DWORD, wt.DWORD, ctypes.POINTER(ctypes.c_size_t)]
    k32.UpdateProcThreadAttribute.argtypes = [PVOID, wt.DWORD, ctypes.c_size_t, PVOID, ctypes.c_size_t, PVOID, PVOID]
    k32.InitializeProcThreadAttributeList(None, len(attrs), 0, ctypes.byref(size))
    attr_list = ctypes.create_string_buffer(size.value)
    check(k32.InitializeProcThreadAttributeList(attr_list, len(attrs), 0, ctypes.byref(size)), "InitializeProcThreadAttributeList")
    for key, value in attrs:
        check(k32.UpdateProcThreadAttribute(attr_list, 0, key, ctypes.byref(value), ctypes.sizeof(value), None, None),
              "UpdateProcThreadAttribute")

    class STARTUPINFOEX(ctypes.Structure):
        _fields_ = [("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR), ("lpTitle", wt.LPWSTR),
                    ("dwX", wt.DWORD), ("dwY", wt.DWORD), ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD),
                    ("dwXCountChars", wt.DWORD), ("dwYCountChars", wt.DWORD), ("dwFillAttribute", wt.DWORD),
                    ("dwFlags", wt.DWORD), ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD),
                    ("lpReserved2", PVOID), ("hStdInput", HANDLE), ("hStdOutput", HANDLE), ("hStdError", HANDLE),
                    ("lpAttributeList", PVOID)]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [("hProcess", HANDLE), ("hThread", HANDLE), ("dwProcessId", wt.DWORD), ("dwThreadId", wt.DWORD)]

    si = STARTUPINFOEX()
    si.cb = ctypes.sizeof(si)
    si.dwFlags = 0x100  # STARTF_USESTDHANDLES
    si.hStdInput, si.hStdOutput, si.hStdError = in_r, out_w, None
    si.lpAttributeList = ctypes.cast(attr_list, PVOID)
    pi = PROCESS_INFORMATION()
    k32.CreateProcessW.argtypes = [wt.LPCWSTR, wt.LPWSTR, PVOID, PVOID, wt.BOOL, wt.DWORD, PVOID, wt.LPCWSTR, PVOID, PVOID]
    flags = 0x00080000 | 0x00000004 | 0x08000000  # EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED | CREATE_NO_WINDOW
    check(k32.CreateProcessW(sys.executable, ctypes.create_unicode_buffer(cmdline), None, None, True, flags,
                             None, os.path.dirname(sys.executable), ctypes.byref(si), ctypes.byref(pi)), "CreateProcess")
    k32.DeleteProcThreadAttributeList(attr_list)
    k32.CloseHandle.argtypes = [HANDLE]
    k32.CloseHandle(in_r)
    k32.CloseHandle(out_w)

    # 5. Job: kill with the viewer, one process only, memory cap, no access to the desktop/clipboard
    job = _make_job(k32)
    k32.AssignProcessToJobObject.argtypes = [HANDLE, HANDLE]
    if not k32.AssignProcessToJobObject(job, pi.hProcess):
        k32.TerminateProcess(pi.hProcess, 1)
        raise SandboxError(f"Could not confine the renderer ({ctypes.get_last_error()}).")
    k32.ResumeThread.argtypes = [HANDLE]
    k32.ResumeThread(pi.hThread)
    k32.CloseHandle(pi.hThread)

    stdin = os.fdopen(msvcrt.open_osfhandle(in_w.value, 0), "wb")
    stdout = os.fdopen(msvcrt.open_osfhandle(out_r.value, os.O_RDONLY), "rb", 0)
    return pi.hProcess, job, stdin, stdout


def _make_job(k32):
    import ctypes
    from ctypes import wintypes as wt

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ("r", "w", "o", "rb", "wb", "ob")]

    class BASIC(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wt.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wt.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wt.DWORD), ("SchedulingClass", wt.DWORD)]

    class EXTENDED(ctypes.Structure):
        _fields_ = [("Basic", BASIC), ("Io", IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k32.CreateJobObjectW.restype = ctypes.c_void_p
    k32.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
    job = k32.CreateJobObjectW(None, None)
    if not job:
        raise SandboxError("CreateJobObject failed.")
    info = EXTENDED()
    # KILL_ON_JOB_CLOSE | DIE_ON_UNHANDLED_EXCEPTION | ACTIVE_PROCESS | PROCESS_MEMORY
    info.Basic.LimitFlags = 0x2000 | 0x400 | 0x8 | 0x100
    info.Basic.ActiveProcessLimit = 1
    info.ProcessMemoryLimit = WORKER_MEMORY_LIMIT
    ui = wt.DWORD(0xFF)  # all JOB_OBJECT_UILIMIT_* restrictions
    if not (k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            and k32.SetInformationJobObject(job, 4, ctypes.byref(ui), ctypes.sizeof(ui))):
        raise SandboxError("Could not set sandbox limits.")
    return job


def _is_packaged():
    """True when running as a Microsoft Store (MSIX) app."""
    import ctypes
    length = ctypes.c_uint32(0)
    return ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None) != 15700  # APPMODEL_ERROR_NO_PACKAGE


def _grant_read(folder, sid_str):
    """Give the AppContainer read/execute access to the app folder (once)."""
    if _is_packaged():
        return  # Store installs are read-only and already readable by AppContainers
    icacls = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "icacls.exe")
    flags = subprocess.CREATE_NO_WINDOW
    current = subprocess.run([icacls, folder], capture_output=True, text=True, creationflags=flags).stdout
    if sid_str not in current:
        subprocess.run([icacls, folder, "/grant", f"*{sid_str}:(OI)(CI)(RX)", "/Q"],
                       capture_output=True, creationflags=flags, check=True)


# --------------------------------------------------------------------------- viewer side
class Renderer:
    """Viewer-side handle to the sandboxed renderer process."""

    def __init__(self):
        self.proc = self.job = self.fin = self.fout = None
        self.sandboxed = False

    def _start(self):
        if self.fin:
            return
        frozen = getattr(sys, "frozen", False)
        if sys.platform == "win32" and frozen:
            self.proc, self.job, self.fout, self.fin = _launch_appcontainer(f'"{sys.executable}" --render-worker')
            self.sandboxed = True
        else:
            # Developer runs (python pdf_reader.py): Python's own install usually isn't readable from an
            # AppContainer, so the renderer is still a separate process but not sandboxed.
            p = subprocess.Popen([sys.executable, os.path.abspath(__file__)], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.proc, self.fout, self.fin = p, p.stdin, p.stdout

    def stop(self):
        for f in (self.fout, self.fin):
            try:
                f and f.close()
            except OSError:
                pass
        if self.job:
            import ctypes
            ctypes.windll.kernel32.TerminateJobObject(ctypes.c_void_p(self.job), 1)
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self.job))
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self.proc))
        elif isinstance(self.proc, subprocess.Popen):
            self.proc.kill()
        self.proc = self.job = self.fin = self.fout = None

    def _call(self, op, payload, max_len, timeout):
        self._start()
        result = {}

        def run():
            try:
                _send(self.fout, op, payload)
                result["reply"] = _recv(self.fin, max_len)
            except Exception as exc:
                result["error"] = exc

        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(timeout)
        if t.is_alive() or "error" in result:
            self.stop()  # hung or crashed: kill it; a fresh one starts on the next request
            raise SandboxError("The renderer stopped responding." if t.is_alive() else "The renderer crashed.")
        kind, data = result["reply"]
        if kind != OK:
            raise SandboxError(data.decode("utf-8", "replace"))
        return data

    def open(self, data):
        if len(data) > MAX_PDF_BYTES:
            raise SandboxError("The file is larger than 1 GB.")
        self.stop()  # a fresh renderer per document
        reply = self._call(OP_OPEN, data, 4 + 16 * MAX_PAGES, OPEN_TIMEOUT)
        (n,) = struct.unpack_from("<I", reply)
        if not 0 < n <= MAX_PAGES or len(reply) != 4 + 16 * n:
            raise SandboxError("Renderer sent a malformed reply.")
        return [struct.unpack_from("<dd", reply, 4 + 16 * i) for i in range(n)]

    def page_text(self, index):
        reply = self._call(OP_TEXT, struct.pack("<I", index), MAX_TEXT_BYTES, RENDER_TIMEOUT)
        return reply.decode("utf-8", "replace")

    def render(self, index, scale):
        from PIL import Image
        reply = self._call(OP_RENDER, struct.pack("<Id", index, scale), MAX_REPLY, RENDER_TIMEOUT)
        w, h = struct.unpack_from("<II", reply)
        if w * h > MAX_PIXELS or len(reply) != 8 + w * h * 3:
            raise SandboxError("Renderer sent a malformed image.")
        return Image.frombytes("RGB", (w, h), reply[8:])


if __name__ == "__main__":  # developer-mode renderer
    worker_main()
