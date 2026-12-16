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

import sandbox

GAP = 12                 # pixels between pages
ZOOM_STEPS = [0.25, 0.33, 0.5, 0.67, 0.75, 0.9, 1.0, 1.1, 1.25, 1.5,
              1.75, 2.0, 2.5, 3.0, 4.0, 5.0]
MAX_PAGE_PIXELS = 30_000_000  # cap per rendered page (~120 MB) so hostile page sizes can't exhaust memory
MAX_PAGE_POINTS = 14400       # largest page size the PDF spec allows (200 inches)
DPI_SCALE = 96 / 72     # PDF points -> screen pixels at 100% zoom (updated at startup)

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
        self.title("PDF Reader")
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

        self._build_ui()
        self._bind_keys()
        if path:
            self.open_file(path)

    # ---------- UI ----------
    def _build_ui(self):
        bar = tk.Frame(self, padx=4, pady=4)
        bar.pack(side=tk.TOP, fill=tk.X)

        tk.Button(bar, text="Open…", command=self.ask_open).pack(side=tk.LEFT)
        if sys.platform == "win32":
            tk.Button(bar, text="Print…", command=self.print_document).pack(side=tk.LEFT, padx=(4, 0))
        tk.Button(bar, text="◀", width=3, command=lambda: self.go_page(self.current_page() - 1)).pack(side=tk.LEFT, padx=(12, 0))
        self.page_var = tk.StringVar(value="")
        entry = tk.Entry(bar, textvariable=self.page_var, width=5, justify="center")
        entry.pack(side=tk.LEFT, padx=2)
        entry.bind("<Return>", self._on_page_entry)
        self.page_total = tk.Label(bar, text="/ 0")
        self.page_total.pack(side=tk.LEFT)
        tk.Button(bar, text="▶", width=3, command=lambda: self.go_page(self.current_page() + 1)).pack(side=tk.LEFT, padx=2)

        tk.Button(bar, text="−", width=3, command=self.zoom_out).pack(side=tk.LEFT, padx=(12, 0))
        self.zoom_label = tk.Label(bar, text="100%", width=6)
        self.zoom_label.pack(side=tk.LEFT)
        tk.Button(bar, text="+", width=3, command=self.zoom_in).pack(side=tk.LEFT)
        tk.Button(bar, text="Fit width", command=self.fit_width).pack(side=tk.LEFT, padx=6)

        body = tk.Frame(self)
        body.pack(fill=tk.BOTH, expand=True)
        self.canvas = tk.Canvas(body, bg="#525659", highlightthickness=0)
        vbar = tk.Scrollbar(body, orient=tk.VERTICAL, command=self._yview)
        hbar = tk.Scrollbar(body, orient=tk.HORIZONTAL, command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
        vbar.pack(side=tk.RIGHT, fill=tk.Y)
        hbar.pack(side=tk.BOTTOM, fill=tk.X)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.canvas.bind("<Configure>", lambda e: self._layout())

        self.hint = self.canvas.create_text(20, 20, anchor="nw", fill="white",
                                            text="Open a PDF with Ctrl+O or the Open… button.")

    def _bind_keys(self):
        self.bind("<Control-o>", lambda e: self.ask_open())
        self.bind("<Control-p>", lambda e: self.print_document())
        self.bind("<Control-plus>", lambda e: self.zoom_in())
        self.bind("<Control-equal>", lambda e: self.zoom_in())
        self.bind("<Control-minus>", lambda e: self.zoom_out())
        self.bind("<Control-0>", lambda e: self.set_zoom(1.0))
        self.bind("<Next>", lambda e: self.go_page(self.current_page() + 1))
        self.bind("<Prior>", lambda e: self.go_page(self.current_page() - 1))
        self.bind("<Home>", lambda e: self.go_page(0))
        self.bind("<End>", lambda e: self.go_page(len(self.sizes) - 1))
        self.bind("<Down>", lambda e: self._scroll_units(3))
        self.bind("<Up>", lambda e: self._scroll_units(-3))
        self.bind("<Left>", lambda e: self.canvas.xview_scroll(-3, "units"))
        self.bind("<Right>", lambda e: self.canvas.xview_scroll(3, "units"))
        self.bind_all("<MouseWheel>", self._on_wheel)
        # Linux mouse wheel
        self.bind_all("<Button-4>", lambda e: self._scroll_units(-3))
        self.bind_all("<Button-5>", lambda e: self._scroll_units(3))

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
        self.title(f"{path.replace(chr(92), '/').split('/')[-1]} - PDF Reader")
        self.page_total.config(text=f"/ {len(self.sizes)}")
        self.canvas.delete("all")
        self.images.clear()
        self.tops = []
        self.needs_fit = True
        self.update_idletasks()
        self._layout()  # fits width now, or on first resize if the window isn't shown yet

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
            self.canvas.create_rectangle(x, y, x + w, y + h, fill="white", outline="", tags=f"bg{i}")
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
                item = self.canvas.create_text(x0 + 20, y0 + 20, anchor="nw", fill="red",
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
            self._update_page_label()
        self.canvas.focus_set()

    def _update_page_label(self):
        if self.focus_get() is not None and isinstance(self.focus_get(), tk.Entry):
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
        title = self.title()

        def progress(n, total):
            self.title(f"Printing page {n} of {total}… - PDF Reader")
            self.update_idletasks()

        try:
            printing.print_pages(hdc, self.renderer, self.sizes, pages, title.removesuffix(" - PDF Reader"),
                                 MAX_PAGE_PIXELS, progress=progress)
        except Exception as exc:
            messagebox.showerror("Print", f"Printing failed.\n\n{exc}")
        finally:
            self.title(title)

    def _quit(self):
        self.renderer.stop()
        self.destroy()


if __name__ == "__main__":
    if "--render-worker" in sys.argv:  # this same exe, started again as the sandboxed renderer
        sandbox.worker_main()
        sys.exit()
    PdfReader(sys.argv[1] if len(sys.argv) > 1 else None).mainloop()
