"""Simple PDF Reader - a minimal, open-source PDF viewer.

Open a file, scroll through pages, jump between pages, and zoom.
Built on Tkinter (GUI) and pypdfium2 (PDF rendering via PDFium). PDFs are parsed only inside a
sandboxed renderer process (see sandbox.py); this window never touches PDF data itself.
"""

import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox

from PIL import ImageTk

import a11y
import sandbox

# The Microsoft Store edition is named "Just PDF"; the GitHub (installer) edition is "PDF Reader".
APP_NAME = "Just PDF" if sandbox._is_packaged() else "PDF Reader"

GAP = 12                 # pixels between pages
ZOOM_STEPS = [0.25, 0.33, 0.5, 0.67, 0.75, 0.9, 1.0, 1.1, 1.25, 1.5,
              1.75, 2.0, 2.5, 3.0, 4.0, 5.0]
MAX_PAGE_PIXELS = 30_000_000  # cap per rendered page (~120 MB) so hostile page sizes can't exhaust memory
MAX_PAGE_POINTS = 14400       # largest page size the PDF spec allows (200 inches)
DPI_SCALE = 96 / 72     # PDF points -> screen pixels at 100% zoom (updated at startup)

def high_contrast_on():
    """True when Windows High Contrast (Contrast themes) is turned on."""
    import ctypes

    class HIGHCONTRASTW(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwFlags", ctypes.c_uint), ("lpszDefaultScheme", ctypes.c_wchar_p)]

    hc = HIGHCONTRASTW(ctypes.sizeof(HIGHCONTRASTW), 0, None)
    ok = ctypes.windll.user32.SystemParametersInfoW(0x42, ctypes.sizeof(hc), ctypes.byref(hc), 0)  # SPI_GETHIGHCONTRAST
    return bool(ok and hc.dwFlags & 1)  # HCF_HIGHCONTRASTON


def text_scale_factor():
    """Windows Settings > Accessibility > Text size, as a factor (1.0 to 2.25)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Accessibility") as k:
            return min(max(winreg.QueryValueEx(k, "TextScaleFactor")[0] / 100, 1.0), 2.25)
    except (OSError, ImportError, TypeError):
        return 1.0


if sys.platform == "win32":
    try:  # render crisply on high-DPI screens instead of letting Windows blur-scale the window
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


class PdfReader(tk.Tk):
    def __init__(self, path=None):
        super().__init__()
        global DPI_SCALE
        DPI_SCALE = self.winfo_fpixels("1i") / 72
        self.title(APP_NAME)
        icon = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "assets", "app.ico")
        if os.path.exists(icon) and sys.platform == "win32":
            self.iconbitmap(default=icon)
        ui = DPI_SCALE * 72 / 96  # e.g. 2.0 on a 200% scaled display
        self.geometry(f"{int(900 * ui)}x{int(1000 * ui)}")
        self.minsize(400, 300)

        self.pdf = None       # the sandboxed renderer, once a document is open
        self.renderer = sandbox.Renderer()
        self.protocol("WM_DELETE_WINDOW", self._quit)
        self.sizes = []       # page sizes in PDF points
        self.tops = []        # y position of each page at current zoom
        self.zoom = 1.0
        self.images = {}      # page index -> (zoom, PhotoImage, canvas item)
        self.needs_fit = False
        self.doc_name = ""
        self.colors = self._system_colors()

        self._apply_text_size()
        self._build_ui()
        self._bind_keys()
        self._update_title()
        self.after(2000, self._watch_high_contrast)
        if path:
            self.open_file(path)

    # ---------- UI ----------
    def _build_ui(self):
        # Native Windows menu bar: every command is reachable with Alt + letter and is read by screen readers
        menubar = tk.Menu(self)
        m = tk.Menu(menubar, tearoff=False)
        m.add_command(label="Open…", underline=0, accelerator="Ctrl+O", command=self.ask_open)
        if sys.platform == "win32":
            m.add_command(label="Print…", underline=0, accelerator="Ctrl+P", command=self.print_document)
        m.add_separator()
        m.add_command(label="Exit", underline=1, command=self._quit)
        menubar.add_cascade(label="File", underline=0, menu=m)
        m = tk.Menu(menubar, tearoff=False)
        m.add_command(label="Copy page text", underline=0, accelerator="Ctrl+C", command=self.copy_page_text)
        menubar.add_cascade(label="Edit", underline=0, menu=m)
        m = tk.Menu(menubar, tearoff=False)
        m.add_command(label="Zoom in", underline=5, accelerator="Ctrl++", command=self.zoom_in)
        m.add_command(label="Zoom out", underline=5, accelerator="Ctrl+-", command=self.zoom_out)
        m.add_command(label="Actual size", underline=0, accelerator="Ctrl+0", command=lambda: self.set_zoom(1.0))
        m.add_command(label="Fit width", underline=0, accelerator="Ctrl+1", command=self.fit_width)
        menubar.add_cascade(label="View", underline=0, menu=m)
        m = tk.Menu(menubar, tearoff=False)
        m.add_command(label="Previous page", underline=0, accelerator="PgUp", command=self.prev_page)
        m.add_command(label="Next page", underline=0, accelerator="PgDn", command=self.next_page)
        m.add_command(label="First page", underline=0, accelerator="Home", command=lambda: self.go_page(0))
        m.add_command(label="Last page", underline=0, accelerator="End", command=lambda: self.go_page(len(self.sizes) - 1))
        m.add_separator()
        m.add_command(label="Go to page…", underline=0, accelerator="Ctrl+G", command=self.focus_page_box)
        menubar.add_cascade(label="Go", underline=0, menu=m)
        m = tk.Menu(menubar, tearoff=False)
        m.add_command(label="Keyboard shortcuts", underline=0, accelerator="F1", command=self.show_shortcuts)
        m.add_command(label=f"About {APP_NAME}", underline=0, command=self.show_about)
        menubar.add_cascade(label="Help", underline=0, menu=m)
        self.config(menu=menubar)

        # Toolbar: real words rather than symbols, so screen readers announce what each button does
        bar = tk.Frame(self, padx=4, pady=4)
        bar.pack(side=tk.TOP, fill=tk.X)
        focus = dict(highlightthickness=2, highlightcolor=self.colors["focus"])

        def button(text, command, **pack):
            b = tk.Button(bar, text=text, command=command, **focus)
            b.pack(side=tk.LEFT, **pack)
            a11y.label(b, text.rstrip("…"), a11y.ROLE_PUSHBUTTON)
            return b

        button("Open…", self.ask_open)
        if sys.platform == "win32":
            button("Print…", self.print_document, padx=(4, 0))
        button("Previous", self.prev_page, padx=(12, 0))
        page_label = tk.Label(bar, text="Page")
        page_label.pack(side=tk.LEFT, padx=(6, 2))
        a11y.label(page_label, "Page", a11y.ROLE_STATICTEXT)
        self.page_var = tk.StringVar(value="")
        self.page_box = tk.Entry(bar, textvariable=self.page_var, width=5, justify="center", **focus)
        self.page_box.pack(side=tk.LEFT)
        a11y.label(self.page_box, "Page number", a11y.ROLE_TEXT)
        self.page_box.bind("<Return>", self._on_page_entry)
        self.page_box.bind("<Escape>", lambda e: (self._update_page_label(force=True), self.canvas.focus_set()))
        self.page_total = tk.Label(bar, text="of 0")
        self.page_total.pack(side=tk.LEFT, padx=(2, 6))
        button("Next", self.next_page)
        button("Zoom out", self.zoom_out, padx=(12, 0))
        self.zoom_label = tk.Label(bar, text="100%", width=6)
        self.zoom_label.pack(side=tk.LEFT)
        button("Zoom in", self.zoom_in)
        button("Fit width", self.fit_width, padx=6)

        body = tk.Frame(self)
        body.pack(fill=tk.BOTH, expand=True)
        # The page area takes keyboard focus (shown by a highlight border) so arrow keys scroll it
        self.canvas = tk.Canvas(body, bg=self.colors["canvas"], takefocus=1, highlightthickness=2,
                                highlightcolor=self.colors["focus"], highlightbackground=self.colors["canvas"])
        vbar = tk.Scrollbar(body, orient=tk.VERTICAL, command=self._yview)
        hbar = tk.Scrollbar(body, orient=tk.HORIZONTAL, command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
        vbar.pack(side=tk.RIGHT, fill=tk.Y)
        hbar.pack(side=tk.BOTTOM, fill=tk.X)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.canvas.bind("<Configure>", lambda e: self._layout())
        a11y.label(self.canvas, "Page view. Use Edit, Copy page text to read the text.", a11y.ROLE_DOCUMENT)
        self.canvas.bind("<Button-1>", lambda e: self.canvas.focus_set())

        self.hint = self.canvas.create_text(20, 20, anchor="nw", fill=self.colors["text"],
                                            font="TkDefaultFont",
                                            text="Open a PDF with Ctrl+O or File > Open.\nPress F1 for keyboard shortcuts.")
        self.canvas.focus_set()

    def _bind_keys(self):
        # Window-wide shortcuts (all use Ctrl or F-keys, so they never clash with typing a page number)
        for seq, fn in [("<Control-o>", self.ask_open), ("<Control-p>", self.print_document),
                        ("<Control-c>", self.copy_page_text), ("<Control-g>", self.focus_page_box),
                        ("<Control-plus>", self.zoom_in), ("<Control-equal>", self.zoom_in),
                        ("<Control-minus>", self.zoom_out), ("<Control-0>", lambda: self.set_zoom(1.0)),
                        ("<Control-Key-1>", self.fit_width), ("<F1>", self.show_shortcuts)]:
            self.bind(seq, lambda e, fn=fn: (fn(), "break")[1])
        # Page navigation keys work when the page area has focus
        c = self.canvas
        for seq, fn in [("<Next>", self.next_page), ("<Prior>", self.prev_page),
                        ("<Home>", lambda: self.go_page(0)), ("<End>", lambda: self.go_page(len(self.sizes) - 1)),
                        ("<Down>", lambda: self._scroll_units(3)), ("<Up>", lambda: self._scroll_units(-3)),
                        ("<space>", lambda: self._scroll_pages(1)), ("<Shift-space>", lambda: self._scroll_pages(-1)),
                        ("<Left>", lambda: c.xview_scroll(-3, "units")), ("<Right>", lambda: c.xview_scroll(3, "units"))]:
            c.bind(seq, lambda e, fn=fn: (fn(), "break")[1])
        self.bind_all("<MouseWheel>", self._on_wheel)
        # Linux mouse wheel
        self.bind_all("<Button-4>", lambda e: self._scroll_units(-3))
        self.bind_all("<Button-5>", lambda e: self._scroll_units(3))

    # ---------- Accessibility helpers ----------
    @staticmethod
    def _system_colors():
        """Use Windows' own colors when High Contrast is on; otherwise the usual dark-gray reading background."""
        if sys.platform == "win32" and high_contrast_on():
            return {"canvas": "SystemWindow", "text": "SystemWindowText", "focus": "SystemHighlight",
                    "page": "SystemWindow"}
        return {"canvas": "#525659", "text": "white", "focus": "#0067C0", "page": "white"}

    def _watch_high_contrast(self):
        """Switch colors if the user turns High Contrast on or off while the app is open."""
        colors = self._system_colors()
        if colors != self.colors:
            self.colors = colors
            self.canvas.configure(bg=colors["canvas"], highlightbackground=colors["canvas"],
                                  highlightcolor=colors["focus"])
            for child in self.winfo_children():
                for w in [child, *child.winfo_children()]:
                    if isinstance(w, (tk.Button, tk.Entry)):
                        w.configure(highlightcolor=colors["focus"])
            self.canvas.itemconfigure(self.hint, fill=colors["text"])
            self._layout()
        self.after(2000, self._watch_high_contrast)

    def _apply_text_size(self):
        """Honor Settings > Accessibility > Text size (the menu bar follows it automatically)."""
        factor = text_scale_factor()
        if factor > 1.0:
            from tkinter import font as tkfont
            for name in ("TkDefaultFont", "TkTextFont", "TkFixedFont", "TkHeadingFont",
                         "TkCaptionFont", "TkSmallCaptionFont", "TkIconFont", "TkTooltipFont"):
                try:
                    f = tkfont.nametofont(name)
                    size = f.cget("size")
                    f.configure(size=round(size * factor))  # negative sizes are pixels; scaling keeps the sign
                except tk.TclError:
                    pass

    def _update_title(self):
        a11y.label(self.page_total, self.page_total.cget("text"), a11y.ROLE_STATICTEXT)
        a11y.label(self.zoom_label, f"Zoom {self.zoom_label.cget('text')}", a11y.ROLE_STATICTEXT)
        if not self.pdf:
            self.title(APP_NAME)
            return
        # Screen readers read the window title, so it carries the current page and zoom
        self.title(f"{self.doc_name} - Page {self.current_page() + 1} of {len(self.sizes)}"
                   f" - {round(self.zoom * 100)}% - {APP_NAME}")

    def focus_page_box(self):
        if self.pdf:
            self.page_box.focus_set()
            self.page_box.select_range(0, tk.END)

    def prev_page(self):
        self.go_page(self.current_page() - 1)

    def next_page(self):
        self.go_page(self.current_page() + 1)

    def _scroll_pages(self, n):
        self.canvas.yview_scroll(n, "pages")
        self._render_visible()

    def copy_page_text(self):
        """Copy the current page's text, e.g. to read it with a screen reader in Notepad."""
        if not self.pdf:
            return
        page = self.current_page()
        try:
            text = self.renderer.page_text(page)
        except Exception as exc:
            messagebox.showerror("Copy page text", f"The text could not be read.\n\n{exc}")
            return
        if not text.strip():
            messagebox.showinfo("Copy page text", f"Page {page + 1} has no text. It may be a scanned image.")
            return
        self.clipboard_clear()
        self.clipboard_append(text)
        messagebox.showinfo("Copy page text", f"The text of page {page + 1} was copied to the clipboard.")

    def show_shortcuts(self):
        messagebox.showinfo("Keyboard shortcuts", "\n".join([
            "Ctrl+O\tOpen a PDF", "Ctrl+P\tPrint", "Ctrl+C\tCopy the current page's text",
            "Ctrl+G\tGo to a page number", "PgDn / PgUp\tNext / previous page", "Home / End\tFirst / last page",
            "Arrow keys\tScroll", "Space / Shift+Space\tScroll one screen", "Ctrl++ / Ctrl+-\tZoom in / out",
            "Ctrl+0\tActual size", "Ctrl+1\tFit width", "Alt\tOpen the menus", "Tab\tMove between buttons",
            "F1\tThis list"]))

    def show_about(self):
        messagebox.showinfo(f"About {APP_NAME}",
                            f"{APP_NAME}: a simple, open-source PDF viewer.\n"
                            "PDFs are rendered in a sandbox. MIT License.\n\n"
                            "https://github.com/silverbreez1701/PDFReader")

    # ---------- File ----------
    def ask_open(self):
        path = filedialog.askopenfilename(filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")])
        if path:
            self.open_file(path)

    def _is_trusted(self, path):
        """Refuse non-PDF files, and ask before opening files downloaded from the internet."""
        try:
            with open(path, "rb") as f:
                head = f.read(1024)
        except OSError as exc:
            messagebox.showerror("Could not open file", f"{path}\n\n{exc}")
            return False
        if b"%PDF-" not in head:
            messagebox.showerror("Not a PDF", f"{path}\n\nThis file is not a PDF, so it was not opened.")
            return False
        # Windows tags downloaded files with a Mark-of-the-Web (Zone.Identifier stream).
        # ZoneId 3 = Internet, 4 = Restricted sites.
        zone = 0
        try:
            with open(path + ":Zone.Identifier", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if line.strip().lower().startswith("zoneid="):
                        zone = int(line.split("=", 1)[1].strip())
        except (OSError, ValueError):
            pass  # no mark (local file) or not on Windows
        if zone >= 3:
            return messagebox.askyesno(
                "File from the internet",
                f"{os.path.basename(path)} was downloaded from the internet.\n\n"
                "PDFs from unknown sources can be used in attacks. Only open it if you "
                "trust where it came from.\n\nOpen it anyway?",
                icon="warning", default="no")
        return True

    def open_file(self, path):
        if not self._is_trusted(path):
            return
        try:
            if os.path.getsize(path) > sandbox.MAX_PDF_BYTES:
                raise ValueError("The file is larger than 1 GB.")
            with open(path, "rb") as f:
                data = f.read()
            # Clamp page sizes so a malformed file can't ask for absurd dimensions
            sizes = [tuple(min(max(v, 1.0), MAX_PAGE_POINTS) for v in size)
                     for size in self.renderer.open(data)]
        except Exception as exc:
            self.pdf = None
            messagebox.showerror("Could not open file", f"{path}\n\n{exc}")
            return
        self.pdf = self.renderer
        self.sizes = sizes
        self.doc_name = os.path.basename(path)
        self.page_total.config(text=f"of {len(self.sizes)}")
        self.canvas.delete("all")
        self.images.clear()
        self.tops = []
        self.needs_fit = True
        self.update_idletasks()
        self._layout()  # fits width now, or on first resize if the window isn't shown yet
        self._update_title()
        self.canvas.focus_set()

    # ---------- Layout and rendering ----------
    def _page_px(self, i):
        w, h = self.sizes[i]
        s = self.zoom * DPI_SCALE
        return int(w * s), int(h * s)

    def _layout(self):
        """Recompute page positions and draw page placeholders."""
        if not self.pdf:
            return
        if self.needs_fit:
            if self.canvas.winfo_width() <= 50:
                return  # window not shown yet
            self.needs_fit = False
            self.fit_width()  # calls back into _layout at the new zoom
            self.canvas.yview_moveto(0)
            return self._render_visible()
        self.canvas.delete("all")
        self.images.clear()
        cw = self.canvas.winfo_width()
        widest = max(self._page_px(i)[0] for i in range(len(self.sizes)))
        total_w = max(cw, widest + 2 * GAP)
        self.tops = []
        y = GAP
        for i in range(len(self.sizes)):
            w, h = self._page_px(i)
            x = (total_w - w) // 2
            self.tops.append(y)
            self.canvas.create_rectangle(x, y, x + w, y + h, fill=self.colors["page"], outline="", tags=f"bg{i}")
            y += h + GAP
        self.canvas.configure(scrollregion=(0, 0, total_w, y))
        self._render_visible()

    def _render_visible(self):
        if not self.pdf or not self.tops:
            return
        top = self.canvas.canvasy(0)
        bottom = top + self.canvas.winfo_height()
        visible = set()
        for i, y in enumerate(self.tops):
            h = self._page_px(i)[1]
            if y + h >= top - 200 and y <= bottom + 200:   # small margin = smoother scrolling
                visible.add(i)
        # Free pages that scrolled far away
        for i in list(self.images):
            if i not in visible:
                self.canvas.delete(self.images.pop(i)[2])
        for i in visible:
            if i in self.images:
                continue
            x0, y0, _, _ = self.canvas.coords(f"bg{i}")
            try:
                pil = self.renderer.render(i, self.zoom * DPI_SCALE)
            except Exception:  # one broken page shouldn't break the whole document
                item = self.canvas.create_text(x0 + 20, y0 + 20, anchor="nw", font="TkDefaultFont",
                                               fill="#C00000" if self.colors["page"] == "white" else "SystemWindowText",
                                               text=f"Page {i + 1} could not be displayed.")
                self.images[i] = (self.zoom, None, item)
                continue
            photo = ImageTk.PhotoImage(pil)
            item = self.canvas.create_image(x0, y0, anchor="nw", image=photo)
            self.images[i] = (self.zoom, photo, item)
        self._update_page_label()

    # ---------- Navigation ----------
    def current_page(self):
        if not self.tops:
            return 0
        mid = self.canvas.canvasy(0) + self.canvas.winfo_height() / 3
        page = 0
        for i, y in enumerate(self.tops):
            if y <= mid:
                page = i
        return page

    def go_page(self, i):
        if not self.tops:
            return
        i = max(0, min(i, len(self.tops) - 1))
        total = float(self.canvas.cget("scrollregion").split()[3])
        self.canvas.yview_moveto((self.tops[i] - GAP) / total)
        self._render_visible()

    def _on_page_entry(self, _event):
        try:
            self.go_page(int(self.page_var.get()) - 1)
        except ValueError:
            self._update_page_label(force=True)
        self.canvas.focus_set()

    def _update_page_label(self, force=False):
        self._update_title()
        if not force and self.focus_get() is self.page_box:
            return  # don't overwrite while the user is typing a page number
        self.page_var.set(str(self.current_page() + 1) if self.tops else "")

    def _yview(self, *args):
        self.canvas.yview(*args)
        self._render_visible()

    def _scroll_units(self, n):
        self.canvas.yview_scroll(n, "units")
        self._render_visible()

    def _on_wheel(self, event):
        if event.state & 0x0004:  # Ctrl held -> zoom
            self.zoom_in() if event.delta > 0 else self.zoom_out()
        else:
            self._scroll_units(-3 if event.delta > 0 else 3)

    # ---------- Zoom ----------
    def set_zoom(self, z):
        if not self.pdf:
            return
        # Highest zoom at which the biggest page stays under MAX_PAGE_PIXELS
        biggest = max(w * h for w, h in self.sizes) * DPI_SCALE ** 2
        limit = (MAX_PAGE_PIXELS / biggest) ** 0.5
        z = max(min(ZOOM_STEPS[0], limit), min(z, ZOOM_STEPS[-1], limit))
        page = self.current_page()
        offset = 0.0
        if self.tops:  # keep the same spot on the current page in view
            offset = (self.canvas.canvasy(0) - self.tops[page]) / self._page_px(page)[1]
        self.zoom = z
        self.zoom_label.config(text=f"{round(z * 100)}%")
        self._update_title()
        self._layout()
        total = float(self.canvas.cget("scrollregion").split()[3])
        y = self.tops[page] + offset * self._page_px(page)[1]
        self.canvas.yview_moveto(max(0.0, y) / total)
        self._render_visible()

    def zoom_in(self):
        self.set_zoom(next((s for s in ZOOM_STEPS if s > self.zoom + 0.001), ZOOM_STEPS[-1]))

    def zoom_out(self):
        self.set_zoom(next((s for s in reversed(ZOOM_STEPS) if s < self.zoom - 0.001), ZOOM_STEPS[0]))

    def fit_width(self):
        if not self.pdf:
            return
        widest = max(w for w, _ in self.sizes)
        avail = self.canvas.winfo_width() - 2 * GAP
        self.set_zoom(avail / (widest * DPI_SCALE))


    # ---------- Printing ----------
    def print_document(self):
        if not self.pdf or sys.platform != "win32":
            return
        import printing  # Windows only
        choice = printing.ask_printer(int(self.wm_frame(), 16), len(self.sizes), self.current_page())
        if not choice:
            return
        hdc, pages = choice

        def progress(n, total):
            self.title(f"Printing page {n} of {total}… - {APP_NAME}")
            self.update_idletasks()

        try:
            printing.print_pages(hdc, self.renderer, self.sizes, pages, self.doc_name,
                                 MAX_PAGE_PIXELS, progress=progress)
        except Exception as exc:
            messagebox.showerror("Print", f"Printing failed.\n\n{exc}")
        finally:
            self._update_title()

    def _quit(self):
        self.renderer.stop()
        self.destroy()


if __name__ == "__main__":
    if "--render-worker" in sys.argv:  # this same exe, started again as the sandboxed renderer
        sandbox.worker_main()
        sys.exit()
    PdfReader(sys.argv[1] if len(sys.argv) > 1 else None).mainloop()
