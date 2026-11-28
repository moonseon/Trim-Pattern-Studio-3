"""R3.0 results tab: browse one output folder inside the program.

Left: file list (summary / figures / PDFs / data files).
Right: viewer for the selected file
  * summary   : pieces table + seam length check (1 % or more highlighted) + summary.txt text
  * PNG       : zoom (wheel, buttons), pan (drag)
  * PDF       : page navigation, zoom, pan (rendered with pypdfium2)
  * DXF/SVG/JSON/TXT : text preview (JSON/TXT) or note + open with the default program
Download: save the selected file elsewhere, or the whole folder as one ZIP.
"""
import json, os, shutil, sys, subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

try:
    from PIL import Image, ImageTk
    PIL_OK = True
except Exception:
    PIL_OK = False
try:
    import pypdfium2 as pdfium
    PDF_OK = True
except Exception:
    PDF_OK = False

GROUPS = [("summary", "요약"), ("figure", "그림"), ("pdf", "PDF"), ("data", "데이터 파일")]
LABELS = {
    "01_bodies.png": "바디 구성·트림 판정", "02_faces_flattened.png": "CAD 면별 펼침", "03_panel_map.png": "패널 3D 배치",
    "04_panel_flat.png": "패널 펼침·변형률", "05_layout_preview.png": "패턴 배치 미리보기",
    "patterns_A0_1to1.pdf": "A0 실제 크기 (플로터)", "patterns_overview.pdf": "확인용 (패턴별 1쪽)",
    "patterns_tiled_A4.pdf": "A4 분할 (이어 붙이기)", "patterns.dxf": "DXF (재단기·CAD)", "patterns.svg": "SVG",
    "panels.json": "패널 데이터", "pattern_report.json": "패턴·봉제선 데이터", "project.json": "작업 이력·설정",
    "log.txt": "처리 로그", "summary.txt": "요약 원문",
}
MAX_PIX = 6000            # largest rendered side, protects memory on A0 pages


def open_external(path):
    try:
        if sys.platform.startswith("win"): os.startfile(path)        # noqa
        elif sys.platform == "darwin": subprocess.Popen(["open", path])
        else: subprocess.Popen(["xdg-open", path])
    except Exception as e:
        messagebox.showinfo("열기", f"{path}\n\n({e})")


class _ZoomCanvas(ttk.Frame):
    """Canvas showing one PIL image with zoom / pan."""

    def __init__(self, master, on_zoom=None):
        super().__init__(master)
        self.c = tk.Canvas(self, bg="#7d7d7d", highlightthickness=0)
        xs = ttk.Scrollbar(self, orient="horizontal", command=self.c.xview)
        ys = ttk.Scrollbar(self, orient="vertical", command=self.c.yview)
        self.c.configure(xscrollcommand=xs.set, yscrollcommand=ys.set)
        self.c.grid(row=0, column=0, sticky="nsew"); ys.grid(row=0, column=1, sticky="ns"); xs.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1); self.columnconfigure(0, weight=1)
        self.src = None; self.zoom = 1.0; self._tk = None; self.on_zoom = on_zoom
        self.render_cb = None          # for PDFs: callable(scale) -> PIL image at that scale
        self.c.bind("<ButtonPress-1>", lambda e: self.c.scan_mark(e.x, e.y))
        self.c.bind("<B1-Motion>", lambda e: self.c.scan_dragto(e.x, e.y, gain=1))
        self.c.bind("<MouseWheel>", lambda e: self.step(1 if e.delta > 0 else -1))
        self.c.bind("<Button-4>", lambda e: self.step(1))
        self.c.bind("<Button-5>", lambda e: self.step(-1))
        self.c.bind("<Configure>", lambda e: self._fit_if_needed())
        self._fit_pending = False

    def show(self, img=None, render_cb=None, natural=(1, 1)):
        """img: PIL image (figures) or render_cb(scale) for PDF pages with natural size in px at scale 1."""
        self.src, self.render_cb, self.natural = img, render_cb, natural if img is None else img.size
        self._fit_pending = True; self._fit_if_needed()

    def _fit_if_needed(self):
        if self._fit_pending and self.c.winfo_width() > 10:
            self._fit_pending = False; self.fit()

    def fit(self):
        if self.src is None and self.render_cb is None: return
        w, h = self.natural
        cw, ch = max(self.c.winfo_width() - 8, 50), max(self.c.winfo_height() - 8, 50)
        self.zoom = min(cw / w, ch / h); self._draw()

    def actual(self):
        self.zoom = 1.0; self._draw()

    def step(self, d):
        self.zoom *= 1.25 if d > 0 else 0.8; self._draw()

    def _draw(self):
        if self.src is None and self.render_cb is None: return
        w, h = self.natural
        z = min(self.zoom, MAX_PIX / max(w, h)); self.zoom = max(z, 0.02)
        tw, th = max(int(w * self.zoom), 1), max(int(h * self.zoom), 1)
        if self.render_cb:
            im = self.render_cb(self.zoom)
        else:
            im = self.src.resize((tw, th), Image.LANCZOS if self.zoom < 1 else Image.NEAREST)
        self._tk = ImageTk.PhotoImage(im)
        self.c.delete("all")
        cw, ch = self.c.winfo_width(), self.c.winfo_height()
        x0, y0 = max((cw - tw) // 2, 0), max((ch - th) // 2, 0)
        self.c.create_image(x0, y0, image=self._tk, anchor="nw")
        self.c.configure(scrollregion=(0, 0, max(tw, cw), max(th, ch)))
        if self.on_zoom: self.on_zoom(self.zoom)

    def clear(self):
        self.c.delete("all"); self.src = None; self.render_cb = None


class ResultsPanel(ttk.Frame):
    def __init__(self, master, initial_dir=None):
        super().__init__(master, padding=4)
        self.folder = None; self.current = None; self.pdf = None; self.page = 0
        self.initial_dir = initial_dir
        self._build()

    # ------------------------------------------------------------------ layout
    def _build(self):
        bar = ttk.Frame(self); bar.pack(fill="x", pady=(0, 4))
        ttk.Button(bar, text="이전 결과 열기…", command=self._pick_folder).pack(side="left")
        ttk.Button(bar, text="결과 폴더 열기", command=lambda: self.folder and open_external(self.folder)).pack(side="left", padx=4)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=6)
        ttk.Button(bar, text="⬇ 선택 파일 다운로드…", command=self._download_file).pack(side="left")
        ttk.Button(bar, text="⬇ 전체 ZIP 다운로드…", command=self._download_zip).pack(side="left", padx=4)
        ttk.Button(bar, text="외부 프로그램으로 열기", command=lambda: self.current and open_external(self.current)).pack(side="left", padx=(4, 0))
        self.folder_lbl = ttk.Label(bar, text="결과 없음 — 데이터 생성 후 자동으로 표시됩니다", foreground="#555")
        self.folder_lbl.pack(side="left", padx=12)

        body = ttk.PanedWindow(self, orient="horizontal"); body.pack(fill="both", expand=True)
        lf = ttk.Frame(body)
        self.files = ttk.Treeview(lf, show="tree", selectmode="browse")
        self.files.column("#0", width=230)
        self.files.pack(fill="both", expand=True)
        self.files.bind("<<TreeviewSelect>>", self._on_select)
        self.files.bind("<Double-1>", lambda e: self.current and open_external(self.current))
        body.add(lf, weight=1)

        right = ttk.Frame(body); body.add(right, weight=5)
        vb = ttk.Frame(right); vb.pack(fill="x", pady=(0, 3))
        self.btn_prev = ttk.Button(vb, text="◀ 이전 쪽", command=lambda: self._goto(self.page - 1))
        self.btn_next = ttk.Button(vb, text="다음 쪽 ▶", command=lambda: self._goto(self.page + 1))
        self.page_lbl = ttk.Label(vb, text="", width=12, anchor="center")
        self.btn_prev.pack(side="left"); self.page_lbl.pack(side="left"); self.btn_next.pack(side="left", padx=(0, 10))
        ttk.Button(vb, text="－", width=3, command=lambda: self.zc.step(-1)).pack(side="left")
        ttk.Button(vb, text="＋", width=3, command=lambda: self.zc.step(1)).pack(side="left")
        ttk.Button(vb, text="맞춤", width=6, command=lambda: self.zc.fit()).pack(side="left", padx=2)
        ttk.Button(vb, text="100%", width=6, command=lambda: self.zc.actual()).pack(side="left")
        self.zoom_lbl = ttk.Label(vb, text="", width=8); self.zoom_lbl.pack(side="left", padx=6)
        self.title_lbl = ttk.Label(right, text="", foreground="#1f4e79", font=("Malgun Gothic", 10, "bold"))
        self.title_lbl.pack(fill="x", pady=(0, 3))
        self.hint = ttk.Label(right, text="휠: 확대/축소 · 드래그: 이동 · 목록 더블클릭: 외부 프로그램으로 열기", foreground="#666")
        self.hint.pack(side="bottom", anchor="w")

        self.stack = ttk.Frame(right); self.stack.pack(fill="both", expand=True)
        self.zc = _ZoomCanvas(self.stack, on_zoom=lambda z: self.zoom_lbl.config(text=f"{z * 100:.0f}%"))
        # summary view
        self.sv = ttk.Frame(self.stack)
        nb = ttk.Notebook(self.sv); nb.pack(fill="both", expand=True)
        f1 = ttk.Frame(nb, padding=4); nb.add(f1, text="패턴 목록")
        self.pt = self._table(f1, ("code", "area", "sew", "cut", "notch", "strain", "status"),
                              ("패턴", "면적 cm²", "봉제선 mm", "재단선 mm", "노치", "평균 변형 %", "판정"),
                              (80, 80, 90, 90, 50, 90, 420))
        f2 = ttk.Frame(nb, padding=4); nb.add(f2, text="봉제선 길이 검증")
        self.st = self._table(f2, ("ab", "l3", "la", "lb", "d", "dp", "flag"),
                              ("봉제선 (A / B)", "3D mm", "A mm", "B mm", "차이 mm", "차이 %", "확인"),
                              (170, 80, 80, 80, 80, 70, 120))
        f3 = ttk.Frame(nb, padding=4); nb.add(f3, text="요약 원문")
        self.sum_txt = tk.Text(f3, font=("Consolas", 9), wrap="none"); self.sum_txt.pack(fill="both", expand=True)
        # text view (json / txt / dxf note)
        self.tv = ttk.Frame(self.stack)
        self.txt = tk.Text(self.tv, font=("Consolas", 9), wrap="none", bg="#fbfbfb")
        sb = ttk.Scrollbar(self.tv, command=self.txt.yview); self.txt.configure(yscrollcommand=sb.set)
        self.txt.pack(side="left", fill="both", expand=True); sb.pack(side="left", fill="y")
        self._show_view(None)

    def _table(self, parent, cols, heads, widths):
        t = ttk.Treeview(parent, columns=cols, show="headings")
        for c, h, w in zip(cols, heads, widths):
            t.heading(c, text=h); t.column(c, width=w, anchor="center" if c not in ("status", "ab") else "w")
        sb = ttk.Scrollbar(parent, command=t.yview); t.configure(yscrollcommand=sb.set)
        t.pack(side="left", fill="both", expand=True); sb.pack(side="left", fill="y")
        t.tag_configure("warn", background="#fde2e2"); t.tag_configure("note", background="#fff4d6")
        return t

    def _show_view(self, which):
        for w in (self.zc, self.sv, self.tv): w.pack_forget()
        if which is not None: which.pack(fill="both", expand=True)
        is_pdf = which is self.zc and self.pdf is not None
        for w in (self.btn_prev, self.btn_next): w.state(["!disabled"] if is_pdf else ["disabled"])
        if not is_pdf: self.page_lbl.config(text="")
        if which is not self.zc: self.zoom_lbl.config(text="")

    # ------------------------------------------------------------------ folder
    def set_folder(self, folder):
        self.folder = folder; self.current = None
        self.folder_lbl.config(text=folder)
        self.files.delete(*self.files.get_children())
        names = sorted(os.listdir(folder))
        kinds = {"summary": [], "figure": [], "pdf": [], "data": []}
        if os.path.exists(os.path.join(folder, "pattern_report.json")) or os.path.exists(os.path.join(folder, "summary.txt")):
            kinds["summary"].append(("__summary__", "요약표 (패턴·봉제선 검증)"))
        for n in names:
            ext = n.lower().rsplit(".", 1)[-1]
            lab = LABELS.get(n, n)
            if ext == "png": kinds["figure"].append((n, lab))
            elif ext == "pdf": kinds["pdf"].append((n, lab))
            elif ext in ("dxf", "svg", "json", "txt"): kinds["data"].append((n, lab))
        order = {"patterns_A0_1to1.pdf": 0, "patterns_overview.pdf": 1, "patterns_tiled_A4.pdf": 2}
        kinds["pdf"].sort(key=lambda x: order.get(x[0], 9))
        first = None
        for key, title in GROUPS:
            if not kinds[key]: continue
            g = self.files.insert("", "end", text=title, open=True)
            for n, lab in kinds[key]:
                iid = self.files.insert(g, "end", iid=n, text="  " + lab)
                first = first or iid
        if first:
            self.files.selection_set(first); self.files.see(first)

    def _pick_folder(self):
        d = filedialog.askdirectory(title="결과 폴더 선택 (summary.txt가 있는 폴더)", initialdir=self.initial_dir() if callable(self.initial_dir) else None)
        if d:
            if not os.path.exists(os.path.join(d, "summary.txt")) and not any(n.endswith(".pdf") for n in os.listdir(d)):
                messagebox.showwarning("결과 폴더", "Trim Pattern Studio 결과 폴더가 아닙니다 (summary.txt 없음)."); return
            self.set_folder(d)

    # ------------------------------------------------------------------ selection
    def _on_select(self, _e=None):
        sel = self.files.selection()
        if not sel or not self.folder: return
        name = sel[0]
        if name == "__summary__":
            self.current = os.path.join(self.folder, "summary.txt"); self._show_summary(); return
        if not os.path.isfile(os.path.join(self.folder, name)): return      # a group row
        self.current = os.path.join(self.folder, name)
        self.title_lbl.config(text=f"{LABELS.get(name, name)}   —   {name}")
        ext = name.lower().rsplit(".", 1)[-1]
        self._close_pdf()
        if ext == "png" and PIL_OK:
            self._show_view(self.zc); self.zc.show(Image.open(self.current).convert("RGB"))
        elif ext == "pdf":
            if PDF_OK and PIL_OK:
                self.pdf = pdfium.PdfDocument(self.current); self.page = 0
                self._show_view(self.zc); self._goto(0)
            else:
                self._text("PDF 표시 라이브러리(pypdfium2)가 없습니다. run.bat으로 다시 설치하거나 '외부 프로그램으로 열기'를 사용하세요.")
        elif ext in ("json", "txt"):
            with open(self.current, encoding="utf-8", errors="replace") as f: self._text(f.read())
        elif ext in ("dxf", "svg"):
            size = os.path.getsize(self.current) / 1024
            self._text(f"{name}  ({size:,.0f} KB)\n\n"
                       f"{'DXF: 재단기·CAD용 1:1 패턴 (레이어 CUT, STITCH, NOTCH, GRAIN, TEXT, 단위 mm).' if ext == 'dxf' else 'SVG: 1:1 패턴 (Illustrator, Inkscape, 웹 브라우저).'}\n\n"
                       "모양은 '그림 > 패턴 배치 미리보기' 또는 PDF에서 확인할 수 있습니다.\n"
                       "'외부 프로그램으로 열기' 또는 '선택 파일 다운로드'를 사용하세요.")

    def _text(self, s):
        self._show_view(self.tv); self.txt.config(state="normal"); self.txt.delete("1.0", "end"); self.txt.insert("1.0", s)

    def _show_summary(self):
        self._close_pdf(); self._show_view(self.sv); self.title_lbl.config(text="요약표   —   pattern_report.json, summary.txt")
        for t in (self.pt, self.st): t.delete(*t.get_children())
        rp = os.path.join(self.folder, "pattern_report.json")
        if os.path.exists(rp):
            rep = json.load(open(rp, encoding="utf-8"))
            for p in rep.get("pieces", []):
                tag = () if p["status"] == "ok" else ("note",)
                self.pt.insert("", "end", tags=tag, values=(p["code"], f"{p['area_cm2']:.0f}", f"{p['sew_mm']:.0f}", f"{p['cut_mm']:.0f}",
                                                            p["notches"], f"{p['strain_mean_pct']:.2f}", p["status"]))
            for s in sorted(rep.get("seams", []), key=lambda s: -abs(s["diff_mm"])):
                warn = abs(s["diff_pct"]) >= 1.0
                self.st.insert("", "end", tags=("warn",) if warn else (),
                               values=(f"{s['a']} / {s['b']}", f"{s['len3d']:.1f}", f"{s['len_a']:.1f}", f"{s['len_b']:.1f}",
                                       f"{s['diff_mm']:+.1f}", f"{s['diff_pct']:+.2f}", "확인 필요" if warn else ""))
        sp = os.path.join(self.folder, "summary.txt")
        self.sum_txt.delete("1.0", "end")
        if os.path.exists(sp):
            self.sum_txt.insert("1.0", open(sp, encoding="utf-8", errors="replace").read())

    # ------------------------------------------------------------------ pdf
    def _close_pdf(self):
        if self.pdf is not None:
            try: self.pdf.close()
            except Exception: pass
        self.pdf = None

    def _goto(self, k):
        if self.pdf is None: return
        n = len(self.pdf); self.page = max(0, min(n - 1, k))
        pg = self.pdf[self.page]; w, h = pg.get_size()          # points; 1 pt -> 1 px at scale 1
        self.page_lbl.config(text=f"{self.page + 1} / {n} 쪽")
        self.zc.show(render_cb=lambda z, pg=pg: pg.render(scale=z).to_pil(), natural=(w, h))

    # ------------------------------------------------------------------ downloads
    def _download_file(self):
        if not self.current or not os.path.exists(self.current):
            messagebox.showinfo("다운로드", "목록에서 파일을 먼저 선택하세요."); return
        name = os.path.basename(self.current)
        base, ext = os.path.splitext(name)
        prefix = os.path.basename(self.folder.rstrip("/\\"))
        dst = filedialog.asksaveasfilename(title="파일 저장 (다운로드)", initialfile=f"{prefix}_{name}",
                                           defaultextension=ext, filetypes=[(ext.upper().strip('.'), "*" + ext), ("All", "*.*")])
        if dst:
            shutil.copy2(self.current, dst)
            messagebox.showinfo("다운로드", f"저장했습니다.\n{dst}")

    def _download_zip(self):
        if not self.folder:
            messagebox.showinfo("다운로드", "표시 중인 결과가 없습니다."); return
        prefix = os.path.basename(self.folder.rstrip("/\\"))
        dst = filedialog.asksaveasfilename(title="결과 전체를 ZIP으로 저장", initialfile=f"{prefix}.zip",
                                           defaultextension=".zip", filetypes=[("ZIP", "*.zip")])
        if dst:
            base = dst[:-4] if dst.lower().endswith(".zip") else dst
            shutil.make_archive(base, "zip", os.path.dirname(self.folder.rstrip("/\\")), prefix)
            messagebox.showinfo("다운로드", f"저장했습니다.\n{base}.zip")
