"""PDF Reader Setup - a tiny per-user installer for Windows.

Built into PDFReader-Setup.exe by ..\\build.ps1, with the app bundled as payload.zip.

    PDFReader-Setup.exe              install (asks first)
    PDFReader-Setup.exe /S           install silently (add /F to reinstall the same version)
    uninstall.exe --uninstall [/S]   remove (this is what Add/Remove Programs runs)
"""

import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import winreg
import zipfile
from tkinter import Tk, messagebox

APP = "PDF Reader"
VERSION = "1.3.1"
EXE = "PDFReader.exe"
PROGID = "PDFReader.pdf"
DEST = os.path.join(os.environ["LOCALAPPDATA"], "Programs", "PDFReader")
SHORTCUT = os.path.join(os.environ["APPDATA"], r"Microsoft\Windows\Start Menu\Programs", f"{APP}.lnk")
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\PDFReader"
HKCU = winreg.HKEY_CURRENT_USER
NO_WINDOW = subprocess.CREATE_NO_WINDOW

# Call system tools by full path: Windows would otherwise look in the installer's own folder
# (often Downloads) first, where a planted taskkill.exe/cmd.exe/powershell.exe could run instead.
_buf = ctypes.create_unicode_buffer(260)
ctypes.windll.kernel32.GetSystemDirectoryW(_buf, 260)
SYSTEM32 = _buf.value
TASKKILL = os.path.join(SYSTEM32, "taskkill.exe")
CMD = os.path.join(SYSTEM32, "cmd.exe")
POWERSHELL = os.path.join(SYSTEM32, r"WindowsPowerShell\v1.0\powershell.exe")
PING = os.path.join(SYSTEM32, "PING.EXE")


def resource(name):
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), name)


def set_value(key, name, value, kind=winreg.REG_SZ):
    with winreg.CreateKeyEx(HKCU, key, 0, winreg.KEY_WRITE) as k:
        winreg.SetValueEx(k, name, 0, kind, value)


def delete_tree(key):
    try:
        with winreg.OpenKey(HKCU, key, 0, winreg.KEY_ALL_ACCESS) as k:
            while True:
                try:
                    delete_tree(key + "\\" + winreg.EnumKey(k, 0))
                except OSError:
                    break
        winreg.DeleteKey(HKCU, key)
    except FileNotFoundError:
        pass


def delete_value(key, name):
    try:
        with winreg.OpenKey(HKCU, key, 0, winreg.KEY_WRITE) as k:
            winreg.DeleteValue(k, name)
    except FileNotFoundError:
        pass


def notify_shell():
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # file associations changed


def stop_running_app():
    subprocess.run([TASKKILL, "/f", "/im", EXE], capture_output=True, creationflags=NO_WINDOW)


def install():
    stop_running_app()
    shutil.rmtree(DEST, ignore_errors=True)
    os.makedirs(DEST)
    with zipfile.ZipFile(resource("payload.zip")) as z:
        z.extractall(DEST)
    uninstaller = os.path.join(DEST, "uninstall.exe")
    shutil.copy2(sys.executable, uninstaller)
    exe = os.path.join(DEST, EXE)
    open_cmd = f'"{exe}" "%1"'
    icon = f'"{exe}",0'

    c = r"Software\Classes"
    set_value(rf"{c}\{PROGID}", "", "PDF Document")
    set_value(rf"{c}\{PROGID}\DefaultIcon", "", icon)
    set_value(rf"{c}\{PROGID}\shell\open\command", "", open_cmd)
    set_value(rf"{c}\.pdf\OpenWithProgids", PROGID, "")
    set_value(rf"{c}\Applications\{EXE}", "FriendlyAppName", APP)
    set_value(rf"{c}\Applications\{EXE}\SupportedTypes", ".pdf", "")
    set_value(rf"{c}\Applications\{EXE}\shell\open\command", "", open_cmd)

    # Shows up in Settings > Apps > Default apps
    cap = r"Software\PDFReader\Capabilities"
    set_value(cap, "ApplicationName", APP)
    set_value(cap, "ApplicationDescription", "A simple, open-source PDF viewer")
    set_value(cap, "ApplicationIcon", icon)
    set_value(cap + r"\FileAssociations", ".pdf", PROGID)
    set_value(r"Software\RegisteredApplications", APP, cap)

    # Shows up in Settings > Apps > Installed apps
    size_kb = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(DEST) for f in fs) // 1024
    for name, value in {
        "DisplayName": APP, "DisplayVersion": VERSION, "Publisher": "PDF Reader contributors",
        "DisplayIcon": icon, "InstallLocation": DEST,
        "UninstallString": f'"{uninstaller}" --uninstall',
        "QuietUninstallString": f'"{uninstaller}" --uninstall /S',
    }.items():
        set_value(UNINSTALL_KEY, name, value)
    for name, value in {"NoModify": 1, "NoRepair": 1, "EstimatedSize": size_kb}.items():
        set_value(UNINSTALL_KEY, name, value, winreg.REG_DWORD)

    # Start menu shortcut
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);"
          "$s.TargetPath=$env:TARGET;$s.WorkingDirectory=$env:WD;$s.Save()")
    subprocess.run([POWERSHELL, "-NoProfile", "-Command", ps], creationflags=NO_WINDOW, check=True,
                   env={**os.environ, "LNK": SHORTCUT, "TARGET": exe, "WD": DEST})
    notify_shell()


def uninstall():
    stop_running_app()
    c = r"Software\Classes"
    delete_tree(rf"{c}\{PROGID}")
    delete_tree(rf"{c}\Applications\{EXE}")
    delete_value(rf"{c}\.pdf\OpenWithProgids", PROGID)
    delete_tree(r"Software\PDFReader")
    delete_value(r"Software\RegisteredApplications", APP)
    delete_tree(UNINSTALL_KEY)
    ctypes.windll.userenv.DeleteAppContainerProfile("PDFReader.Renderer")  # the renderer's sandbox identity
    if os.path.exists(SHORTCUT):
        os.remove(SHORTCUT)
    notify_shell()
    # This uninstall.exe is running from inside DEST, so remove the folder after it exits.
    subprocess.Popen(f'"{CMD}" /d /s /c ""{PING}" -n 3 127.0.0.1 >nul & rmdir /s /q "{DEST}""',
                     creationflags=NO_WINDOW | subprocess.DETACHED_PROCESS, cwd=tempfile.gettempdir())


# Exit codes (standard Windows Installer values, so stores and deployment tools understand them)
EXIT_SUCCESS = 0
EXIT_DISK_FULL = 112             # ERROR_DISK_FULL
EXIT_CANCELLED = 1602            # ERROR_INSTALL_USEREXIT
EXIT_FAILURE = 1603              # ERROR_INSTALL_FAILURE (anything unexpected)
EXIT_SOURCE_UNAVAILABLE = 1612   # ERROR_INSTALL_SOURCE_ABSENT (never returned: the installer needs no network)
EXIT_IN_PROGRESS = 1618          # ERROR_INSTALL_ALREADY_RUNNING
EXIT_POLICY_BLOCKED = 1625       # ERROR_INSTALL_PACKAGE_REJECTED (blocked by system policy / access denied)
EXIT_ALREADY_INSTALLED = 1638    # ERROR_PRODUCT_VERSION (this or a newer version is already installed)
EXIT_REBOOT_REQUIRED = 3010      # ERROR_SUCCESS_REBOOT_REQUIRED (never returned: no reboot is ever needed)


def _version_tuple(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return (0,)


def installed_version():
    try:
        with winreg.OpenKey(HKCU, UNINSTALL_KEY) as k:
            return winreg.QueryValueEx(k, "DisplayVersion")[0]
    except OSError:
        return None


def _single_instance():
    """Return a mutex handle, or None if another PDF Reader setup is already running."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, "Local\\PDFReaderSetup")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        return None
    return handle


def _enough_disk_space():
    with zipfile.ZipFile(resource("payload.zip")) as z:
        needed = sum(i.file_size for i in z.infolist()) + 50 * 1024 * 1024  # files + uninstaller + headroom
    return shutil.disk_usage(os.environ["LOCALAPPDATA"]).free >= needed


def _error_code(exc):
    if isinstance(exc, OSError) and (getattr(exc, "winerror", None) in (112, 39) or exc.errno == 28):
        return EXIT_DISK_FULL
    if isinstance(exc, PermissionError):
        return EXIT_POLICY_BLOCKED
    return EXIT_FAILURE


def main():
    """Returns an exit code (see the EXIT_ constants above)."""
    args = [a.lower() for a in sys.argv[1:]]
    quiet = "/s" in args
    force = "/f" in args          # reinstall even if this version is already installed
    if _single_instance() is None:
        return EXIT_IN_PROGRESS
    root = Tk()
    root.withdraw()
    try:
        if "--uninstall" in args:
            if not quiet and not messagebox.askyesno(f"Uninstall {APP}", f"Remove {APP} from this computer?"):
                return EXIT_CANCELLED
            uninstall()
            if not quiet:
                messagebox.showinfo(f"Uninstall {APP}", f"{APP} was removed.")
            return EXIT_SUCCESS

        current = installed_version()
        if current and _version_tuple(current) >= _version_tuple(VERSION) and not force:
            if quiet:
                return EXIT_ALREADY_INSTALLED
            if not messagebox.askyesno(f"{APP} Setup",
                                       f"{APP} {current} is already installed.\n\nReinstall it?"):
                return EXIT_CANCELLED
        elif not quiet and not messagebox.askyesno(
                f"{APP} {VERSION} Setup",
                f"Install {APP} {VERSION} for your user account?\n\n"
                "Setup will make these changes:\n"
                f"  •  Copy the app to {DEST}\n"
                "  •  Add a Start menu shortcut\n"
                "  •  Register PDF Reader as an app that can open .pdf files\n"
                "     (it does not make itself your default)\n"
                "  •  Add it to Settings > Apps > Installed apps, where you can uninstall it\n\n"
                "No administrator rights are needed."):
            return EXIT_CANCELLED

        if not _enough_disk_space():
            if not quiet:
                messagebox.showerror(f"{APP} Setup", "There isn't enough free disk space to install PDF Reader.")
            return EXIT_DISK_FULL
        install()
        if not quiet and messagebox.askyesno(
                f"{APP} Setup",
                f"{APP} is installed and in your Start menu.\n\n"
                "Make it your default PDF app now? (Windows will open Settings, "
                f"where you choose {APP} for .pdf.)"):
            os.startfile("ms-settings:defaultapps?registeredAppUser=PDF%20Reader")
        return EXIT_SUCCESS
    except Exception as exc:
        code = _error_code(exc)
        if not quiet:
            messagebox.showerror(f"{APP} Setup", f"Something went wrong (code {code}):\n\n{exc}")
        return code
    finally:
        root.destroy()


if __name__ == "__main__":
    sys.exit(main())
