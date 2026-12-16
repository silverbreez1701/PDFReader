"""PDF Reader Setup - a tiny per-user installer for Windows.

Built into PDFReader-Setup.exe by ..\\build.ps1, with the app bundled as payload.zip.

    PDFReader-Setup.exe              install (asks first)
    PDFReader-Setup.exe /S           install silently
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
VERSION = "1.3.0"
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


def main():
    args = [a.lower() for a in sys.argv[1:]]
    quiet = "/s" in args
    root = Tk()
    root.withdraw()
    try:
        if "--uninstall" in args:
            if quiet or messagebox.askyesno(f"Uninstall {APP}", f"Remove {APP} from this computer?"):
                uninstall()
                if not quiet:
                    messagebox.showinfo(f"Uninstall {APP}", f"{APP} was removed.")
            return
        if not quiet and not messagebox.askyesno(
                f"{APP} {VERSION} Setup",
                f"Install {APP} {VERSION} for your user account?\n\n"
                "Setup will make these changes:\n"
                f"  •  Copy the app to {DEST}\n"
                "  •  Add a Start menu shortcut\n"
                "  •  Register PDF Reader as an app that can open .pdf files\n"
                "     (it does not make itself your default)\n"
                "  •  Add it to Settings > Apps > Installed apps, where you can uninstall it\n\n"
                "No administrator rights are needed."):
            return
        install()
        if not quiet and messagebox.askyesno(
                f"{APP} Setup",
                f"{APP} is installed and in your Start menu.\n\n"
                "Make it your default PDF app now? (Windows will open Settings, "
                f"where you choose {APP} for .pdf.)"):
            os.startfile("ms-settings:defaultapps?registeredAppUser=PDF%20Reader")
    except Exception as exc:
        if quiet:
            raise
        messagebox.showerror(f"{APP} Setup", f"Something went wrong:\n\n{exc}")
        sys.exit(1)
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
