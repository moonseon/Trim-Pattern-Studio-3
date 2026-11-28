"""R4.0 example library: STEP files the user places in the 'examples' folder (up to 10) for demos.

Optional description: a .txt file with the same name as the STEP file (first lines are shown).
"""
import os, datetime, sys, subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

MAX_EXAMPLES = 10
STEP_EXT = (".stp", ".step")
README_NAME = "README_examples.txt"
README_TEXT = """Trim Pattern Studio - 예제 폴더

이 폴더에 데모용 STEP 파일(.stp / .step)을 최대 10개까지 넣어 두세요.
프로그램의 [예제 열기] 버튼에서 목록으로 보이고, 선택해서 바로 열 수 있습니다.

설명을 붙이려면 STEP 파일과 같은 이름의 .txt 파일을 함께 두세요.
  예) seat_front.stp  +  seat_front.txt  (첫 줄이 목록에 설명으로 표시됨)

파일 이름은 영문/숫자를 권장합니다.
"""


def examples_dir(base):
    d = os.path.join(base, "examples")
    os.makedirs(d, exist_ok=True)
    rd = os.path.join(d, README_NAME)
    if not os.path.exists(rd):
        try:
            with open(rd, "w", encoding="utf-8") as f: f.write(README_TEXT)
        except Exception:
            pass
    return d


def list_examples(d):
    files = sorted(n for n in os.listdir(d) if n.lower().endswith(STEP_EXT) and os.path.isfile(os.path.join(d, n)))
    out = []
    for n in files:
        p = os.path.join(d, n)
        desc = ""
        txt = os.path.splitext(p)[0] + ".txt"
        if os.path.exists(txt):
            try:
                with open(txt, encoding="utf-8", errors="replace") as f:
                    desc = " ".join(l.strip() for l in f.read().splitlines()[:2] if l.strip())
            except Exception:
                pass
        st = os.stat(p)
        out.append(dict(name=n, path=p, size_mb=st.st_size / 1e6, date=datetime.datetime.fromtimestamp(st.st_mtime), desc=desc))
    return out, max(0, len(out) - MAX_EXAMPLES)


def _open_folder(path):
    try:
        if sys.platform.startswith("win"): os.startfile(path)        # noqa
        elif sys.platform == "darwin": subprocess.Popen(["open", path])
        else: subprocess.Popen(["xdg-open", path])
    except Exception as e:
        messagebox.showinfo("예제 폴더", f"{path}\n\n({e})")


class ExamplesDialog(tk.Toplevel):
    """on_open(path) is called when the user opens an example."""

    def __init__(self, master, base_dir, on_open):
        super().__init__(master)
        self.title("예제 열기"); self.geometry("820x420"); self.transient(master)
        self.dir = examples_dir(base_dir); self.on_open = on_open
        top = ttk.Frame(self, padding=(10, 10, 10, 4)); top.pack(fill="x")
        ttk.Label(top, text=f"예제 폴더: {self.dir}", foreground="#444").pack(side="left")
        cols = ("name", "size", "date", "desc")
        self.tree = ttk.Treeview(self, columns=cols, show="headings", selectmode="browse", height=10)
        for c, h, w in zip(cols, ("파일", "크기", "수정일", "설명"), (230, 70, 120, 360)):
            self.tree.heading(c, text=h); self.tree.column(c, width=w, anchor="w" if c in ("name", "desc") else "center")
        self.tree.pack(fill="both", expand=True, padx=10)
        self.tree.bind("<Double-1>", lambda e: self._open())
        self.msg = ttk.Label(self, text="", foreground="#a33"); self.msg.pack(anchor="w", padx=10, pady=(4, 0))
        bar = ttk.Frame(self, padding=10); bar.pack(fill="x")
        ttk.Button(bar, text="열기", width=12, command=self._open).pack(side="left")
        ttk.Button(bar, text="닫기", command=self.destroy).pack(side="right")
        ttk.Button(bar, text="예제 폴더 열기", command=lambda: _open_folder(self.dir)).pack(side="right", padx=6)
        self.refresh()
        self.update_idletasks()
        try:      # centre over the main window
            x = master.winfo_rootx() + (master.winfo_width() - 820) // 2
            y = master.winfo_rooty() + (master.winfo_height() - 420) // 3
            self.geometry(f"820x420+{max(x, 0)}+{max(y, 0)}")
        except Exception:
            pass
        self.grab_set()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        items, extra = list_examples(self.dir)
        for it in items[:MAX_EXAMPLES]:
            self.tree.insert("", "end", iid=it["path"], values=(it["name"], f"{it['size_mb']:.1f} MB",
                                                                 it["date"].strftime("%Y-%m-%d %H:%M"), it["desc"]))
        if not items:
            self.msg.config(text="예제가 없습니다. '예제 폴더 열기'로 폴더를 열어 STEP 파일을 넣어 주세요 (최대 10개).")
        elif extra:
            self.msg.config(text=f"예제는 최대 {MAX_EXAMPLES}개까지 표시됩니다 ({extra}개는 목록에서 제외됨).")
        else:
            self.msg.config(text="")
        kids = self.tree.get_children()
        if kids: self.tree.selection_set(kids[0])

    def _open(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("예제", "목록에서 예제를 선택하세요.", parent=self); return
        path = sel[0]; self.destroy(); self.on_open(path)
