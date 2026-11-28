#!/usr/bin/env python3
"""Trim Pattern Studio R4.0 - desktop GUI (tkinter + embedded OpenGL 3D view + results viewer).

1. Choose a STEP file -> bodies are analysed and shown in 3D, trim bodies suggested
2. Optionally check the body table / 3D view: trim yes/no, code (ASCII), name
3. Press "데이터 생성": all outputs are written to a new folder; the 3D view can then show the panels
"""
import json, os, re, sys, threading, queue, subprocess, traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from trimcore import analyze, generate, DEFAULT_PARAMS, VERSION   # noqa: E402
from viewer3d import Viewer3D, GL_OK                               # noqa: E402
from results_view import ResultsPanel                              # noqa: E402
from examples_dialog import ExamplesDialog, examples_dir, list_examples, MAX_EXAMPLES   # noqa: E402

APP_DIR = os.path.dirname(os.path.abspath(__file__))

SETTINGS = os.path.join(os.path.expanduser("~"), ".trim_pattern_studio.json")

PARAM_FIELDS = [
    ("seam_allowance", "시접 폭", "mm"),
    ("notch_len", "노치 길이", "mm"),
    ("notch_step", "노치 간격", "mm"),
    ("dihedral", "패널 병합: 최대 꺾임각", "°"),
    ("strain_mean", "패널 병합: 평균 변형 한도", "%"),
    ("strain_p95", "패널 병합: 상위 5% 변형 한도", "%"),
    ("perim", "패널 병합: 둘레 변화 한도", "%"),
    ("deflection", "메쉬 정밀도 (작을수록 정밀·느림)", "mm"),
]
REASON_KO = {
    "trim": "트림 — 한쪽 면이 다른 부품 위에 얹힘",
    "structure (mostly": "구조물 — 대부분 다른 부품에 덮임/겹침",
    "structure (free": "구조물 — 아래에 받치는 부품 없음",
}
PROGRESS_KO = {
    "Face roles (visible / back / contact)": "면 구분 중 (보이는 면 / 뒷면 / 접촉면)",
    "Proposing panels": "패널 제안 중",
    "Building pattern pieces": "패턴 생성 중 (시접·노치·봉제선 검증)",
    "Writing DXF / SVG / PDF": "DXF / SVG / PDF 저장 중",
    "Drawing figures": "그림 생성 중",
    "Reports": "리포트 저장 중",
    "Done": "완료",
}
TRIM_COLOR = (0.88, 0.55, 0.33)
STRUCT_COLOR = (0.62, 0.68, 0.78)
PANEL_COLORS = [(0.12, 0.47, 0.71), (1.0, 0.5, 0.05), (0.17, 0.63, 0.17), (0.84, 0.15, 0.16), (0.58, 0.4, 0.74),
                (0.55, 0.34, 0.29), (0.89, 0.47, 0.76), (0.5, 0.5, 0.5), (0.74, 0.74, 0.13), (0.09, 0.75, 0.81),
                (0.68, 0.78, 0.91), (1.0, 0.73, 0.47), (0.6, 0.87, 0.54), (1.0, 0.6, 0.59), (0.77, 0.69, 0.84)]


def reason_ko(reason):
    for k, v in REASON_KO.items():
        if reason.startswith(k): return v
    return reason


def open_folder(path):
    try:
        if sys.platform.startswith("win"): os.startfile(path)        # noqa
        elif sys.platform == "darwin": subprocess.Popen(["open", path])
        else: subprocess.Popen(["xdg-open", path])
    except Exception as e:
        messagebox.showinfo("출력 폴더", f"{path}\n\n({e})")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Trim Pattern Studio R{VERSION}")
        self.geometry("1440x920"); self.minsize(1150, 760)
        self.q = queue.Queue()
        self.analysis = None; self.result = None; self.last_out = None; self.busy = False
        s = self._load_settings()
        self.step_var = tk.StringVar(value=s.get("step", ""))
        self.out_var = tk.StringVar(value=s.get("out", os.path.join(os.path.expanduser("~"), "TrimPatternOutput")))
        self.param_vars = {k: tk.StringVar(value=str(s.get("params", {}).get(k, DEFAULT_PARAMS[k]))) for k, _, _ in PARAM_FIELDS}
        self.face_fig = tk.BooleanVar(value=s.get("params", {}).get("face_figure", True))
        self.show_struct = tk.BooleanVar(value=True)
        self.show_edges = tk.BooleanVar(value=True)
        self.view_mode = tk.StringVar(value="body")
        self._build()
        self.after(100, self._poll)
        try:
            n = len(list_examples(examples_dir(APP_DIR))[0][:MAX_EXAMPLES])
            self.pmsg.config(text=f"대기 — 예제 {n}개 (예제 열기…)" if n else "대기 — examples 폴더에 STEP을 넣으면 예제로 열 수 있음")
        except Exception:
            pass

    # ------------------------------------------------------------------ settings
    def _load_settings(self):
        try: return json.load(open(SETTINGS, encoding="utf-8"))
        except Exception: return {}

    def _save_settings(self):
        try:
            json.dump(dict(step=self.step_var.get(), out=self.out_var.get(), params=self._params(silent=True) or {}),
                      open(SETTINGS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass

    # ------------------------------------------------------------------ layout
    def _build(self):
        st = ttk.Style(self)
        if "clam" in st.theme_names(): st.theme_use("clam")
        st.configure("Big.TButton", font=("Malgun Gothic", 12, "bold"), padding=8)
        st.configure("H.TLabel", font=("Malgun Gothic", 10, "bold"))
        st.configure("green.Horizontal.TProgressbar", background="#2e8b57", troughcolor="#e4e4e4")

        top = ttk.Frame(self, padding=(10, 10, 10, 4)); top.pack(fill="x")
        ttk.Label(top, text="STEP 파일", style="H.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.step_var).grid(row=0, column=1, sticky="we", padx=6)
        ttk.Button(top, text="찾아보기…", command=self._pick_step).grid(row=0, column=2)
        self.btn_ex = ttk.Button(top, text="예제 열기…", command=self._open_examples); self.btn_ex.grid(row=0, column=3, padx=(6, 0))
        self.btn_an = ttk.Button(top, text="불러오기 / 분석", command=self._run_analyze); self.btn_an.grid(row=0, column=4, padx=(6, 0))
        ttk.Label(top, text="출력 폴더", style="H.TLabel").grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(top, textvariable=self.out_var).grid(row=1, column=1, sticky="we", padx=6, pady=(6, 0))
        ttk.Button(top, text="찾아보기…", command=self._pick_out).grid(row=1, column=2, pady=(6, 0))
        top.columnconfigure(1, weight=1)

        # bottom first so it keeps its height
        bot = ttk.Frame(self, padding=(10, 4, 10, 10)); bot.pack(side="bottom", fill="x")
        pr = ttk.Frame(bot); pr.pack(fill="x")
        self.pbar = ttk.Progressbar(pr, maximum=100, style="green.Horizontal.TProgressbar"); self.pbar.pack(side="left", fill="x", expand=True)
        self.pmsg = ttk.Label(pr, text="대기", width=42); self.pmsg.pack(side="left", padx=8)
        lf = ttk.Frame(bot); lf.pack(fill="x", pady=(6, 0))
        self.log = tk.Text(lf, height=7, font=("Consolas", 9), bg="#f7f7f7", wrap="none")
        sb = ttk.Scrollbar(lf, command=self.log.yview); self.log.configure(yscrollcommand=sb.set)
        self.log.pack(side="left", fill="both", expand=True); sb.pack(side="left", fill="y")

        mid = ttk.Frame(self, padding=(10, 4)); mid.pack(fill="both", expand=True)
        right = ttk.LabelFrame(mid, text=" 설정 ", padding=8); right.pack(side="right", fill="y", padx=(10, 0))
        self._build_settings(right)

        self.nb = ttk.Notebook(mid); self.nb.pack(side="left", fill="both", expand=True)
        tab3d = ttk.Frame(self.nb); self.nb.add(tab3d, text="  3D 형상 / 바디  ")
        self.results = ResultsPanel(self.nb, initial_dir=lambda: self.out_var.get())
        self.nb.add(self.results, text="  결과 보기  ")
        pw = ttk.PanedWindow(tab3d, orient="vertical"); pw.pack(fill="both", expand=True)
        vf = ttk.LabelFrame(pw, text=" 3D 형상 ", padding=4)
        tb = ttk.Frame(vf); tb.pack(fill="x", pady=(0, 4))
        for lab, name in (("등각", "iso"), ("정면 −X", "x-"), ("후면 +X", "x+"), ("측면 −Y", "y-"), ("측면 +Y", "y+"), ("위 +Z", "z+")):
            ttk.Button(tb, text=lab, width=8, command=lambda n=name: self.viewer.view(n)).pack(side="left", padx=1)
        ttk.Button(tb, text="맞춤", width=6, command=lambda: self.viewer.fit()).pack(side="left", padx=(6, 1))
        ttk.Checkbutton(tb, text="구조물 표시", variable=self.show_struct, command=self._apply_visibility).pack(side="left", padx=(12, 2))
        ttk.Checkbutton(tb, text="모서리선", variable=self.show_edges, command=self._toggle_edges).pack(side="left", padx=2)
        ttk.Label(tb, text="  표시:").pack(side="left")
        ttk.Radiobutton(tb, text="바디", value="body", variable=self.view_mode, command=self._build_scene).pack(side="left")
        self.rb_panel = ttk.Radiobutton(tb, text="패널 (생성 후)", value="panel", variable=self.view_mode, command=self._build_scene, state="disabled")
        self.rb_panel.pack(side="left")
        self.viewer = Viewer3D(vf, on_pick=self._on_pick, width=800, height=420)
        self.viewer.pack(fill="both", expand=True)
        self.vhelp = ttk.Label(vf, foreground="#666",
                               text="왼쪽 드래그: 회전 · 오른쪽(가운데) 드래그: 이동 · 휠: 확대/축소 · 클릭: 바디 선택"
                               if GL_OK else "3D 표시 라이브러리(PyOpenGL)가 없습니다. run.bat으로 다시 설치하세요.")
        self.vhelp.pack(anchor="w", pady=(3, 0))
        pw.add(vf, weight=3)

        tf = ttk.LabelFrame(pw, text=" 바디 목록 — 트림 칸 더블클릭: 트림/구조물 전환 · 코드·이름 칸 더블클릭: 수정 ", padding=4)
        cols = ("trim", "idx", "kind", "faces", "size", "area", "share", "sug", "code", "name")
        heads = ("트림", "#", "종류", "면", "크기 X×Y×Z (mm)", "면적 cm²", "얹힌 비율 %", "자동 제안", "코드", "이름")
        widths = (44, 32, 56, 40, 130, 68, 74, 245, 58, 110)
        self.tree = ttk.Treeview(tf, columns=cols, show="headings", height=7, selectmode="browse")
        for c, h, w in zip(cols, heads, widths):
            self.tree.heading(c, text=h); self.tree.column(c, width=w, anchor="center" if c not in ("sug", "name") else "w")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", self._on_tree_double)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.tag_configure("trim", background="#fde9dc")
        ttk.Label(tf, text="코드는 영문·숫자만 (패턴 라벨과 DXF에 표시, 예: BL, BR, SC). 이름은 한글 가능 (리포트용).",
                  foreground="#666").pack(anchor="w", pady=(3, 0))
        pw.add(tf, weight=2)

    def _build_settings(self, right):
        for r, (k, lab, unit) in enumerate(PARAM_FIELDS):
            ttk.Label(right, text=lab).grid(row=r, column=0, sticky="w", pady=2)
            ttk.Entry(right, textvariable=self.param_vars[k], width=8, justify="right").grid(row=r, column=1, padx=4)
            ttk.Label(right, text=unit).grid(row=r, column=2, sticky="w")
        n = len(PARAM_FIELDS)
        ttk.Checkbutton(right, text="CAD 면별 펼침 그림 포함 (느림)", variable=self.face_fig).grid(row=n, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Button(right, text="기본값으로", command=self._defaults).grid(row=n + 1, column=0, columnspan=3, sticky="we", pady=(8, 0))
        ttk.Separator(right).grid(row=n + 2, column=0, columnspan=3, sticky="we", pady=10)
        self.btn_gen = ttk.Button(right, text="데이터 생성", style="Big.TButton", command=self._run_generate)
        self.btn_gen.grid(row=n + 3, column=0, columnspan=3, sticky="we")
        self.btn_open = ttk.Button(right, text="출력 폴더 열기", command=lambda: self.last_out and open_folder(self.last_out), state="disabled")
        self.btn_open.grid(row=n + 4, column=0, columnspan=3, sticky="we", pady=(6, 0))
        ttk.Label(right, text="STEP 파일만 고르고 바로 '데이터 생성'을\n눌러도 됩니다 (자동 제안 사용).", foreground="#666",
                  justify="left").grid(row=n + 5, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.info = ttk.Label(right, text="", foreground="#333", justify="left", wraplength=290)
        self.info.grid(row=n + 6, column=0, columnspan=3, sticky="w", pady=(12, 0))

    # ------------------------------------------------------------------ 3D scene
    def _build_scene(self, fit=False):
        if not self.analysis: return
        model = self.analysis["model"]; rows = self.analysis["rows"]
        items = []
        if self.view_mode.get() == "panel" and self.result:
            roles, pans = self.result["roles"], self.result["panels"]
            inpanel = {}
            for k, p in enumerate(q for q in pans if q["status"] != "fragment"):
                for f in p["faces"]: inpanel[(p["body"], f)] = (k, p["code"])
            for b in model.bodies:
                groups = {}
                for fi, (P, T) in enumerate(b.faces):
                    key = inpanel.get((b.index, fi))
                    groups.setdefault(key, []).append(P[T])
                for key, tris in groups.items():
                    if key is None:
                        trim = rows[b.index]["trim"]
                        items.append(dict(id=("body", b.index), tris=np.vstack(tris), alpha=0.35 if not trim else 0.55,
                                          color=(0.8, 0.8, 0.8) if trim else STRUCT_COLOR, edges=[] if trim else b.edges))
                    else:
                        items.append(dict(id=("panel", key[1]), tris=np.vstack(tris), color=PANEL_COLORS[key[0] % len(PANEL_COLORS)],
                                          alpha=1.0, edges=[]))
            for b in model.bodies:                       # CAD edges of trim bodies on top
                if rows[b.index]["trim"]:
                    items.append(dict(id=("edges", b.index), tris=np.zeros((0, 3, 3)), edges=b.edges))
        else:
            for b in model.bodies:
                trim = rows[b.index]["trim"]
                items.append(dict(id=("body", b.index), tris=np.vstack([P[T] for P, T in b.faces]),
                                  color=TRIM_COLOR if trim else STRUCT_COLOR, alpha=1.0 if trim else 0.45, edges=b.edges))
        items = [it for it in items if len(it["tris"]) or it["edges"]]
        self.viewer.set_scene(items, fit=fit)
        self._apply_visibility()

    def _apply_visibility(self):
        if not self.analysis: return
        rows = self.analysis["rows"]
        def vis(item_id):
            kind, v = item_id
            if kind == "body" and not rows[v]["trim"]: return self.show_struct.get()
            return True
        self.viewer.set_visible(vis)

    def _toggle_edges(self):
        self.viewer.show_edges = self.show_edges.get(); self.viewer.refresh()

    def _on_pick(self, item_id):
        if item_id is None:
            self.tree.selection_remove(self.tree.selection()); self.info.config(text=""); return
        kind, v = item_id
        if kind == "body":
            self.tree.selection_set(str(v)); self.tree.see(str(v)); self._show_body_info(v)
        elif kind == "panel" and self.result:
            p = next((q for q in self.result["panels"] if q["code"] == v), None)
            if p:
                self.tree.selection_set(str(p["body"])); self.tree.see(str(p["body"]))
                self.info.config(text=f"패널 {p['code']}\n면적 {p['area']:.0f} cm²  ·  평균 변형 {p['mean']:.2f}%\n"
                                      f"둘레 변화 {p['perim']:+.2f}%\n판정: {p['status']}")

    def _show_body_info(self, idx):
        r = self.analysis["rows"][idx]
        self.info.config(text=f"바디 #{idx} ({r['code']}) {r['name']}\n{r['kind']} · 면 {r['faces']}개 · {r['area_cm2']:.0f} cm²\n"
                              f"크기 {' × '.join(f'{v:.0f}' for v in r['size'])} mm\n{reason_ko(r['reason'])}")

    def _on_tree_select(self, _e=None):
        sel = self.tree.selection()
        if not sel or not self.analysis: return
        idx = int(sel[0])
        if self.view_mode.get() == "body":
            self.viewer.highlight(("body", idx))
        self._show_body_info(idx)

    # ------------------------------------------------------------------ helpers
    def _pick_step(self):
        p = filedialog.askopenfilename(title="STEP 파일 선택", filetypes=[("STEP", "*.stp *.step *.STP *.STEP"), ("All", "*.*")])
        if p:
            self.step_var.set(p); self.analysis = None; self._run_analyze()

    def _open_examples(self):
        if self.busy: return
        ExamplesDialog(self, APP_DIR, self._load_example)

    def _load_example(self, path):
        self.step_var.set(path); self.analysis = None
        self.nb.select(0)
        self._logw(f"예제 열기: {os.path.basename(path)}")
        self._run_analyze()

    def _pick_out(self):
        p = filedialog.askdirectory(title="출력 폴더 선택")
        if p: self.out_var.set(p)

    def _defaults(self):
        for k, _, _ in PARAM_FIELDS: self.param_vars[k].set(str(DEFAULT_PARAMS[k]))
        self.face_fig.set(True)

    def _params(self, silent=False):
        out = {}
        for k, lab, _ in PARAM_FIELDS:
            try:
                v = float(self.param_vars[k].get().replace(",", "."))
                if v <= 0: raise ValueError
                out[k] = v
            except ValueError:
                if silent: return None
                messagebox.showerror("설정 오류", f"'{lab}' 값을 확인하세요."); return None
        out["face_figure"] = bool(self.face_fig.get())
        return out

    def _logw(self, msg): self.q.put(("log", msg))

    def _progress(self, pct, msg): self.q.put(("prog", (pct, msg)))

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                try:
                    self._handle(kind, val)
                except Exception:
                    self.log.insert("end", traceback.format_exc() + "\n"); self.log.see("end")
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _handle(self, kind, val):
        if kind == "log":
            self.log.insert("end", val + "\n"); self.log.see("end")
        elif kind == "prog":
            self.pbar["value"] = val[0]; self.pmsg.config(text=PROGRESS_KO.get(val[1], val[1]))
        elif kind == "analysis":
            self.analysis = val; self.result = None
            self.view_mode.set("body"); self.rb_panel.config(state="disabled")
            self._fill_tree(); self._build_scene(fit=True)
        elif kind == "done":
            self._finish(val)
        elif kind == "error":
            self._set_busy(False); messagebox.showerror("오류", val)
        elif kind == "idle":
            self._set_busy(False)

    def _set_busy(self, b):
        self.busy = b
        for w in (self.btn_an, self.btn_gen, self.btn_ex): w.config(state="disabled" if b else "normal")

    # ------------------------------------------------------------------ body table
    def _fill_tree(self):
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for r in self.analysis["rows"]:
            sz = " × ".join(f"{v:.0f}" for v in r["size"])
            self.tree.insert("", "end", iid=str(r["index"]), tags=("trim",) if r["trim"] else (),
                             values=("✔" if r["trim"] else "—", r["index"], r["kind"], r["faces"], sz, f"{r['area_cm2']:.0f}",
                                     f"{r['share']:.1f}", reason_ko(r["reason"]), r["code"], r["name"]))
        if sel and self.tree.exists(sel[0]): self.tree.selection_set(sel[0])

    def _on_tree_double(self, ev):
        if self.busy or not self.analysis: return
        iid = self.tree.identify_row(ev.y); col = self.tree.identify_column(ev.x)
        if not iid: return
        r = self.analysis["rows"][int(iid)]
        if col == "#1":
            r["trim"] = not r["trim"]; self._fill_tree()
            if self.view_mode.get() == "body": self._build_scene()
            return
        if col in ("#9", "#10"):
            key = "code" if col == "#9" else "name"
            x, y, w, h = self.tree.bbox(iid, col)
            e = ttk.Entry(self.tree); e.insert(0, r[key]); e.place(x=x, y=y, width=w, height=h); e.focus(); e.select_range(0, "end")

            def done(_=None):
                v = e.get().strip()
                if key == "code":
                    v2 = re.sub(r"[^A-Za-z0-9_-]", "", v)[:12]
                    if v and v2 != v: messagebox.showinfo("코드", "코드는 영문·숫자·-·_ 만 사용할 수 있습니다 (최대 12자).")
                    v = v2 or f"B{r['index']}"
                r[key] = v; e.destroy(); self._fill_tree()
            e.bind("<Return>", done); e.bind("<FocusOut>", done); e.bind("<Escape>", lambda _: e.destroy())

    # ------------------------------------------------------------------ actions
    def _run_analyze(self, then_generate=False):
        step = self.step_var.get().strip()
        if not os.path.isfile(step):
            messagebox.showwarning("STEP 파일", "STEP 파일을 선택하세요."); return
        p = self._params()
        if p is None: return
        self._set_busy(True); self.log.delete("1.0", "end"); self._progress(2, "STEP 읽는 중…")

        def work():
            try:
                a = analyze(step, deflection=p["deflection"], log=self._logw)
                self.q.put(("analysis", a)); self._progress(8, "분석 완료 — 3D 형상과 바디 목록 확인")
                if then_generate: self._generate_work(a, p)
                else: self.q.put(("idle", None))
            except Exception as ex:
                self._logw(traceback.format_exc()); self.q.put(("error", f"STEP 분석 실패:\n{ex}"))
        threading.Thread(target=work, daemon=True).start()

    def _run_generate(self):
        if self.busy: return
        p = self._params()
        if p is None: return
        self._save_settings()
        if not self.analysis or self.analysis["step"] != self.step_var.get().strip() \
                or abs(self.analysis["deflection"] - p["deflection"]) > 1e-9:
            self._run_analyze(then_generate=True); return
        if not any(r["trim"] for r in self.analysis["rows"]):
            messagebox.showwarning("트림 바디", "트림으로 표시된 바디가 없습니다."); return
        self._set_busy(True)
        threading.Thread(target=self._generate_work, args=(self.analysis, p), daemon=True).start()

    def _generate_work(self, a, p):
        try:
            os.makedirs(self.out_var.get(), exist_ok=True)
            res = generate(a, self.out_var.get(), p, log=self._logw, progress=self._progress)
            self.q.put(("done", res))
        except Exception as ex:
            self._logw(traceback.format_exc()); self.q.put(("error", f"데이터 생성 실패:\n{ex}"))

    def _finish(self, res):
        self._set_busy(False); self.result = res; self.last_out = res["out"]
        self.btn_open.config(state="normal"); self.rb_panel.config(state="normal")
        self.view_mode.set("panel"); self._build_scene()
        self.results.set_folder(res["out"]); self.nb.select(self.results)
        self._logw(f"결과 보기 탭에 표시했습니다: {res['out']}")


if __name__ == "__main__":
    App().mainloop()
