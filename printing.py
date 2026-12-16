"""Printing for PDF Reader (Windows).

Pages are rendered to plain images by the sandboxed renderer, then drawn onto the printer with
Windows GDI. The printer never sees the PDF itself, so printing is as safe as viewing.
"""

import ctypes
from ctypes import wintypes as wt

from PIL import ImageWin

PRINT_DPI = 300                   # good quality without huge print jobs
PD_RETURNDC, PD_PAGENUMS, PD_NOSELECTION, PD_USEDEVMODECOPIESANDCOLLATE = 0x100, 0x2, 0x4, 0x40000
HORZRES, VERTRES, LOGPIXELSX, LOGPIXELSY = 8, 10, 88, 90


class PRINTDLGW(ctypes.Structure):
    _fields_ = [("lStructSize", wt.DWORD), ("hwndOwner", wt.HWND), ("hDevMode", wt.HGLOBAL),
                ("hDevNames", wt.HGLOBAL), ("hDC", wt.HDC), ("Flags", wt.DWORD),
                ("nFromPage", wt.WORD), ("nToPage", wt.WORD), ("nMinPage", wt.WORD), ("nMaxPage", wt.WORD),
                ("nCopies", wt.WORD), ("hInstance", wt.HINSTANCE), ("lCustData", wt.LPARAM),
                ("lpfnPrintHook", ctypes.c_void_p), ("lpfnSetupHook", ctypes.c_void_p),
                ("lpPrintTemplateName", wt.LPCWSTR), ("lpSetupTemplateName", wt.LPCWSTR),
                ("hPrintTemplate", wt.HGLOBAL), ("hSetupTemplate", wt.HGLOBAL)]


class DOCINFOW(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_int), ("lpszDocName", wt.LPCWSTR), ("lpszOutput", wt.LPCWSTR),
                ("lpszDatatype", wt.LPCWSTR), ("fwType", wt.DWORD)]


gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
comdlg32 = ctypes.WinDLL("comdlg32")
kernel32 = ctypes.WinDLL("kernel32")
gdi32.CreateDCW.restype = wt.HDC
gdi32.CreateDCW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, ctypes.c_void_p]
gdi32.GetDeviceCaps.argtypes = [wt.HDC, ctypes.c_int]
gdi32.StartDocW.argtypes = [wt.HDC, ctypes.POINTER(DOCINFOW)]
for name in ("StartPage", "EndPage", "EndDoc", "AbortDoc", "DeleteDC"):
    getattr(gdi32, name).argtypes = [wt.HDC]
kernel32.GlobalFree.argtypes = [wt.HGLOBAL]


def ask_printer(hwnd, page_count, current_page):
    """Show the Windows print dialog. Returns (hdc, [page indexes]) or None if cancelled."""
    pd = PRINTDLGW()
    pd.lStructSize = ctypes.sizeof(pd)
    pd.hwndOwner = hwnd
    pd.Flags = PD_RETURNDC | PD_NOSELECTION | PD_USEDEVMODECOPIESANDCOLLATE
    pd.nMinPage, pd.nMaxPage = 1, page_count
    pd.nFromPage = pd.nToPage = current_page + 1
    pd.nCopies = 1
    if not comdlg32.PrintDlgW(ctypes.byref(pd)):
        return None  # cancelled (or no printer installed)
    for h in (pd.hDevMode, pd.hDevNames):
        if h:
            kernel32.GlobalFree(h)
    if pd.Flags & PD_PAGENUMS:
        first, last = max(1, pd.nFromPage), min(page_count, max(pd.nFromPage, pd.nToPage))
        pages = list(range(first - 1, last))
    else:
        pages = list(range(page_count))
    return pd.hDC, pages


def print_pages(hdc, renderer, sizes, pages, title, max_pixels, output=None, progress=None):
    """Render each page in the sandbox and print it, scaled to fit the printable area.

    `output` sends the job to a file (used by tests with "Microsoft Print to PDF").
    """
    page_w, page_h = gdi32.GetDeviceCaps(hdc, HORZRES), gdi32.GetDeviceCaps(hdc, VERTRES)
    dpi = min(gdi32.GetDeviceCaps(hdc, LOGPIXELSX), gdi32.GetDeviceCaps(hdc, LOGPIXELSY))
    doc = DOCINFOW(ctypes.sizeof(DOCINFOW), title[:200], output, None, 0)
    if gdi32.StartDocW(hdc, ctypes.byref(doc)) <= 0:
        raise OSError("The printer did not accept the job.")
    try:
        for n, i in enumerate(pages):
            if progress:
                progress(n + 1, len(pages))
            w_pt, h_pt = sizes[i]
            rotate = (w_pt > h_pt) != (page_w > page_h)  # turn landscape pages to fit portrait paper (and back)
            if rotate:
                w_pt, h_pt = h_pt, w_pt
            fit = min(page_w / w_pt, page_h / h_pt)        # printer pixels per PDF point
            dest_w, dest_h = int(w_pt * fit), int(h_pt * fit)
            scale = min(fit, PRINT_DPI / 72, dpi / 72, (max_pixels / (w_pt * h_pt)) ** 0.5 * 0.99)
            image = renderer.render(i, scale)
            if rotate:
                image = image.rotate(90, expand=True)
            if gdi32.StartPage(hdc) <= 0:
                raise OSError("The printer stopped responding.")
            x, y = (page_w - dest_w) // 2, (page_h - dest_h) // 2
            ImageWin.Dib(image).draw(hdc, (x, y, x + dest_w, y + dest_h))
            gdi32.EndPage(hdc)
        gdi32.EndDoc(hdc)
    except Exception:
        gdi32.AbortDoc(hdc)
        raise
    finally:
        gdi32.DeleteDC(hdc)


def printer_dc(name):
    """A device context for a named printer, without showing a dialog (for tests)."""
    return gdi32.CreateDCW("WINSPOOL", name, None, None)
