"""Trim Pattern Studio - web version (Streamlit).

Same engine as the desktop program (trimcore):
STEP -> trim bodies -> visible faces -> panels -> flat patterns (seam allowance, notches) -> DXF / SVG / PDF + reports.

Run locally:  streamlit run streamlit_app.py
"""
import hashlib
import io
import json
import os
import shutil
import tempfile
import zipfile

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from trimcore import analyze, generate, DEFAULT_PARAMS, VERSION

APP_DIR = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = os.path.join(APP_DIR, "examples")
MAX_EXAMPLES = 10
WORK = os.path.join(tempfile.gettempdir(), "trim_pattern_studio_web")

st.set_page_config(page_title="Trim Pattern Studio", page_icon="🧵", layout="wide", initial_sidebar_state="expanded")

REASON_KO = {"trim": "트림 — 한쪽 면이 다른 부품 위에 얹힘",
             "structure (mostly": "구조물 — 대부분 다른 부품에 덮임/겹침",
             "structure (free": "구조물 — 아래에 받치는 부품 없음"}
PROGRESS_KO = {"Face roles (visible / back / contact)": "면 구분 중", "Proposing panels": "패널 제안 중",
               "Building pattern pieces": "패턴 생성 중 (시접·노치·봉제선 검증)", "Writing DXF / SVG / PDF": "DXF / SVG / PDF 저장 중",
               "Drawing figures": "그림 생성 중", "Reports": "리포트 저장 중", "Done": "완료"}
LABELS = {"01_bodies.png": "바디 구성·트림 판정", "02_faces_flattened.png": "CAD 면별 펼침", "03_panel_map.png": "패널 3D 배치",
          "04_panel_flat.png": "패널 펼침·변형률", "05_layout_preview.png": "패턴 배치 미리보기",
          "patterns_A0_1to1.pdf": "A0 실제 크기 (플로터)", "patterns_overview.pdf": "확인용 (패턴별 1쪽)",
          "patterns_tiled_A4.pdf": "A4 분할 (이어 붙이기)"}
PANEL_COLORS = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd", "#8c564b", "#e377c2", "#7f7f7f",
                "#bcbd22", "#17becf", "#aec7e8", "#ffbb78", "#98df8a", "#ff9896", "#c5b0d5"]


def reason_ko(r):
    for k, v in REASON_KO.items():
        if r.startswith(k): return v
    return r


# ---------------------------------------------------------------- analysis (cached per file content)
@st.cache_resource(show_spinner=False, max_entries=4)
def cached_analysis(sha, path, deflection):
    return analyze(path, deflection=deflection, log=lambda m: None)


def save_upload(upload):
    data = upload.getvalue()
    sha = hashlib.sha256(data).hexdigest()
    os.makedirs(WORK, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in upload.name)
    path = os.path.join(WORK, f"{sha[:12]}_{safe}")
    if not os.path.exists(path):
        with open(path, "wb") as f: f.write(data)
    return sha, path


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""): h.update(chunk)
    return h.hexdigest()


def list_examples():
    if not os.path.isdir(EXAMPLES): return []
    out = []
    for n in sorted(os.listdir(EXAMPLES)):
        if n.lower().endswith((".stp", ".step")):
            p = os.path.join(EXAMPLES, n); desc = ""
            txt = os.path.splitext(p)[0] + ".txt"
            if os.path.exists(txt):
                desc = open(txt, encoding="utf-8", errors="replace").read().splitlines()[0].strip()
            out.append((n, p, desc))
    return out[:MAX_EXAMPLES]


# ---------------------------------------------------------------- 3D figure (plotly)
def mesh_trace(tris, color, opacity, name):
    v = tris.reshape(-1, 3)
    n = len(tris)
    return go.Mesh3d(x=v[:, 0], y=v[:, 1], z=v[:, 2], i=np.arange(0, 3 * n, 3), j=np.arange(1, 3 * n, 3), k=np.arange(2, 3 * n, 3),
                     color=color, opacity=opacity, name=name, flatshading=True, hoverinfo="name", showlegend=True,
                     lighting=dict(ambient=0.6, diffuse=0.6, specular=0.05, roughness=0.9, fresnel=0.05))


def edge_trace(polys, color="#222", width=2, name="edges"):
    xs, ys, zs = [], [], []
    for e in polys:
        if len(e) < 2: continue
        xs += list(e[:, 0]) + [None]; ys += list(e[:, 1]) + [None]; zs += list(e[:, 2]) + [None]
    return go.Scatter3d(x=xs, y=ys, z=zs, mode="lines", line=dict(color=color, width=width), hoverinfo="skip", showlegend=False, name=name)


HILITE = "#ffcc00"
DIM = "#d6d6d6"


def figure_3d(analysis, rows, mode, result, show_struct, show_edges, sel_bodies=(), sel_panels=(), only_sel=False, view_key="v"):
    """sel_bodies: body indices to highlight (body mode); sel_panels: panel codes (panel mode).
    With a selection, the selected parts are drawn strong and everything else faded (or hidden with only_sel)."""
    model = analysis["model"]; traces = []
    sel_bodies, sel_panels = set(sel_bodies), set(sel_panels)
    if mode == "panel" and result:
        has_sel = bool(sel_panels)
        inpanel = {}
        for k, p in enumerate(q for q in result["panels"] if q["status"] != "fragment"):
            for f in p["faces"]: inpanel[(p["body"], f)] = (k, p["code"])
        for b in model.bodies:
            trim = rows[b.index]["trim"]
            if not trim and (not show_struct or (has_sel and only_sel)): continue
            groups = {}
            for fi, (P, T) in enumerate(b.faces):
                groups.setdefault(inpanel.get((b.index, fi)), []).append(P[T])
            body_selected = False
            for key, tris in groups.items():
                tris = np.vstack(tris)
                if key is None:
                    if has_sel and only_sel: continue
                    traces.append(mesh_trace(tris, "#d0d0d0" if trim else "#b4c0d6", (0.15 if has_sel else 0.5) if trim else 0.12,
                                             f"{rows[b.index]['code']} (커버 없음)" if trim else f"{rows[b.index]['code']} 구조물"))
                else:
                    is_sel = key[1] in sel_panels
                    body_selected |= is_sel
                    if has_sel and not is_sel:
                        if only_sel: continue
                        traces.append(mesh_trace(tris, DIM, 0.18, key[1]))
                    else:
                        traces.append(mesh_trace(tris, PANEL_COLORS[key[0] % len(PANEL_COLORS)], 1.0, key[1] + ("  ◀ 선택" if is_sel else "")))
            if show_edges and trim and (not has_sel or body_selected):
                traces.append(edge_trace(b.edges))
    else:
        has_sel = bool(sel_bodies)
        for b in model.bodies:
            trim = rows[b.index]["trim"]
            is_sel = b.index in sel_bodies
            if has_sel and only_sel and not is_sel: continue
            if not trim and not show_struct and not is_sel: continue
            tris = np.vstack([P[T] for P, T in b.faces])
            name = f"#{b.index} {rows[b.index]['code']} {'트림' if trim else '구조물'}"
            if is_sel:
                traces.append(mesh_trace(tris, HILITE, 1.0, name + "  ◀ 선택"))
            elif has_sel:
                traces.append(mesh_trace(tris, DIM if trim else "#b4c0d6", 0.18 if trim else 0.08, name))
            else:
                traces.append(mesh_trace(tris, "#f2a46b" if trim else "#b4c0d6", 1.0 if trim else 0.15, name))
            if show_edges and (not has_sel or is_sel):
                traces.append(edge_trace(b.edges, "#222" if trim or is_sel else "#667", 2 if trim or is_sel else 1))
    fig = go.Figure(traces)
    fig.update_layout(height=620, margin=dict(l=0, r=0, t=0, b=0), legend=dict(itemsizing="constant", font=dict(size=11)),
                      uirevision=view_key,            # keep the user's rotation / zoom when the selection changes
                      scene=dict(aspectmode="data", xaxis_title="X", yaxis_title="Y", zaxis_title="Z",
                                 camera=dict(eye=dict(x=-1.4, y=-1.2, z=0.8), up=dict(x=0, y=0, z=1))))
    return fig


# ---------------------------------------------------------------- results helpers
def zip_folder(folder):
    buf = io.BytesIO()
    base = os.path.basename(folder.rstrip("/\\"))
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in sorted(os.listdir(folder)):
            z.write(os.path.join(folder, n), f"{base}/{n}")
    return buf.getvalue()


@st.cache_data(show_spinner=False, max_entries=64)
def pdf_page_png(path, mtime, page, width_px):
    """PNG bytes of one page, number of pages, page aspect (w/h)."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(path)
    try:
        pg = doc[page]; w, h = pg.get_size()
        im = pg.render(scale=min(width_px / w, 6000 / max(w, h))).to_pil()
        buf = io.BytesIO(); im.save(buf, format="PNG"); return buf.getvalue(), len(doc), w / h
    finally:
        doc.close()


MIMES = {".pdf": "application/pdf", ".png": "image/png", ".json": "application/json", ".txt": "text/plain",
         ".svg": "image/svg+xml", ".dxf": "application/dxf"}


def result_items(out):
    """(key, label) list for the results file list, in desktop order."""
    names = sorted(os.listdir(out))
    items = [("__summary__", "📋 요약표 (패턴·봉제선 검증)")]
    items += [(n, "🖼 " + LABELS.get(n, n)) for n in names if n.endswith(".png")]
    for n in ("patterns_A0_1to1.pdf", "patterns_overview.pdf", "patterns_tiled_A4.pdf"):
        if n in names: items.append((n, "📄 " + LABELS.get(n, n)))
    data_lab = {"patterns.dxf": "DXF (재단기·CAD)", "patterns.svg": "SVG", "panels.json": "패널 데이터", "pattern_report.json": "패턴·봉제선 데이터",
                "project.json": "작업 이력·설정", "log.txt": "처리 로그", "summary.txt": "요약 원문"}
    items += [(n, "🗂 " + data_lab.get(n, n)) for n in names if n.endswith((".dxf", ".svg", ".json", ".txt"))]
    return items


def show_summary(out, H):
    rep = json.load(open(os.path.join(out, "pattern_report.json"), encoding="utf-8"))
    c1, c2 = st.columns([1.15, 1])
    with c1:
        st.markdown("**패턴 목록**")
        dfp = pd.DataFrame([dict(패턴=p["code"], 면적_cm2=round(p["area_cm2"]), 봉제선_mm=round(p["sew_mm"]), 재단선_mm=round(p["cut_mm"]),
                                 노치=p["notches"], 평균변형_pct=p["strain_mean_pct"], 판정=p["status"]) for p in rep["pieces"]])
        st.dataframe(dfp.style.apply(lambda r: ["background-color:#fff4d6" if r["판정"] != "ok" else "" for _ in r], axis=1)
                     .format({"평균변형_pct": "{:.2f}"}), hide_index=True, width="stretch", height=H["res"] - 40)
    with c2:
        st.markdown("**봉제선 길이 검증** (1% 이상 = 확인 필요)")
        seams = sorted(rep["seams"], key=lambda s: -abs(s["diff_mm"]))
        dfs = pd.DataFrame([dict(봉제선=f"{s['a']} / {s['b']}", 길이3D_mm=s["len3d"], A_mm=s["len_a"], B_mm=s["len_b"],
                                 차이_mm=s["diff_mm"], 차이_pct=s["diff_pct"], 확인="확인 필요" if abs(s["diff_pct"]) >= 1 else "")
                            for s in seams])
        st.dataframe(dfs.style.apply(lambda r: ["background-color:#fde2e2" if r["확인"] else "" for _ in r], axis=1)
                     .format({"길이3D_mm": "{:.1f}", "A_mm": "{:.1f}", "B_mm": "{:.1f}", "차이_mm": "{:+.1f}", "차이_pct": "{:+.2f}"}),
                     hide_index=True, width="stretch", height=H["res"] - 40)


# ---------------------------------------------------------------- page layout: one screen, no page scrolling
import streamlit.components.v1 as components
_viewport = components.declare_component("viewport", path=os.path.join(os.path.dirname(os.path.abspath(__file__)), "viewport"))

SCREENS = {"자동 (창 크기에 맞춤)": None, "1080p (1920×1080)": 1000, "900p (1440×900)": 820, "768p (1366×768)": 690}

def fit_layout(win_h, n_rows):
    """Heights (px) so the 3D view + table, or the results box, exactly fill the window without page scrolling."""
    win_h = max(560, min(int(win_h or 860), 2400))
    avail = win_h - 160                                   # view switch, controls row, caption, paddings
    table = min((n_rows + 1) * 35 + 4, max(150, int(avail * 0.33)))
    return dict(fig=avail - table, table=table, res=win_h - 125)

st.markdown("""<style>
.block-container {padding-top: 0.6rem !important; padding-bottom: 0 !important; max-width: 100% !important;}
header[data-testid="stHeader"] {height: 0; background: transparent;}
header[data-testid="stHeader"] [data-testid="stToolbar"], header[data-testid="stHeader"] [data-testid="stDecoration"] {visibility: hidden;}
/* keep the "open sidebar" button reachable after the sidebar is collapsed */
[data-testid="stExpandSidebarButton"] {visibility: visible !important; position: fixed; top: 0.5rem; left: 0.5rem; z-index: 999990;
  background: #c0392b; color: #fff; border-radius: 6px; padding: 2px;}
section[data-testid="stSidebar"] .block-container, div[data-testid="stSidebarContent"] {padding-top: 0.4rem !important;}
div[data-testid="stSidebarUserContent"] {padding-top: 0.6rem !important;}
div[data-testid="stVerticalBlock"] {gap: 0.45rem;}
iframe[title="streamlit_app.viewport"], div[data-testid="stCustomComponentV1"]:has(iframe[title*="viewport"]) {height: 0 !important; display: block;}
h3 {margin: 0 0 0.2rem 0 !important; padding: 0 !important;}
</style>""", unsafe_allow_html=True)

if "view" not in st.session_state: st.session_state.view = "3D 형상 / 바디"
if "goto_view" in st.session_state:                      # switch requested by the previous run
    st.session_state.view = st.session_state.pop("goto_view")

with st.sidebar:
    st.markdown(f"### 🧵 Trim Pattern Studio R{VERSION}")
    examples = list_examples()
    src = st.radio("STEP 입력", ["파일 업로드", "예제 열기"], horizontal=True, index=0 if not examples else 1)
    step_path, sha = None, None
    if src == "파일 업로드":
        up = st.file_uploader("STEP 파일 (.stp / .step)", type=["stp", "step"], label_visibility="collapsed")
        if up is not None:
            sha, step_path = save_upload(up)
    elif not examples:
        st.info("examples 폴더에 STEP 파일이 없습니다.")
    else:
        desc = {e[0]: e[2] for e in examples}
        pick = st.selectbox("예제", [e[0] for e in examples], label_visibility="collapsed",
                            format_func=lambda n: n + (f" — {desc[n]}" if desc[n] else ""))
        step_path = {e[0]: e[1] for e in examples}[pick]
        sha = file_sha(step_path)

    P = {}
    a1, a2, a3 = st.columns(3)
    P["seam_allowance"] = a1.number_input("시접 mm", 1.0, 50.0, float(DEFAULT_PARAMS["seam_allowance"]), 1.0)
    P["notch_len"] = a2.number_input("노치 mm", 1.0, 20.0, float(DEFAULT_PARAMS["notch_len"]), 0.5)
    P["notch_step"] = a3.number_input("간격 mm", 20.0, 500.0, float(DEFAULT_PARAMS["notch_step"]), 10.0)
    with st.expander("패널 병합 기준 · 정밀도 · 화면"):
        P["dihedral"] = st.number_input("최대 꺾임각 (°)", 1.0, 90.0, float(DEFAULT_PARAMS["dihedral"]), 1.0)
        P["strain_mean"] = st.number_input("평균 변형 한도 (%)", 0.1, 10.0, float(DEFAULT_PARAMS["strain_mean"]), 0.1)
        P["strain_p95"] = st.number_input("상위 5% 변형 한도 (%)", 0.5, 30.0, float(DEFAULT_PARAMS["strain_p95"]), 0.5)
        P["perim"] = st.number_input("둘레 변화 한도 (%)", 0.1, 10.0, float(DEFAULT_PARAMS["perim"]), 0.1)
        P["deflection"] = st.number_input("메쉬 정밀도 (mm)", 0.2, 5.0, float(DEFAULT_PARAMS["deflection"]), 0.1)
        P["face_figure"] = st.checkbox("CAD 면별 펼침 그림 포함 (느림)", value=False)
        screen = st.selectbox("화면 크기", list(SCREENS), index=0,
                              help="자동: 브라우저 창 높이에 맞춰 3D·표·결과 칸 크기를 조절 (창 크기를 바꾸면 다시 맞춤)")
    win_h = _viewport(key="win_h", default=None)
    win_h = SCREENS[screen] or win_h or 860
    H = fit_layout(win_h, 10)

if not step_path:
    st.info("왼쪽에서 STEP 파일을 업로드하거나 예제를 선택하세요.")
    st.stop()

key = f"{sha}_{P['deflection']}"
if st.session_state.get("key") != key:
    with st.spinner("STEP 분석 중… (처음 한 번)"):
        cached_analysis(sha, step_path, P["deflection"])
    st.session_state.key = key
    st.session_state.rows = [dict(r) for r in cached_analysis(sha, step_path, P["deflection"])["rows"]]
    st.session_state.result = None
    st.session_state.view = "3D 형상 / 바디"
analysis = cached_analysis(sha, step_path, P["deflection"])
rows = st.session_state.rows
H = fit_layout(win_h, len(rows))
step_name = os.path.basename(step_path).split("_", 1)[-1] if src == "파일 업로드" else os.path.basename(step_path)

# ---- sidebar, part 2: generate button, progress, log
with st.sidebar:
    gen = st.button("데이터 생성", type="primary", width="stretch", disabled=not any(r["trim"] for r in rows))
    prog_slot = st.empty()
    log_box = st.container(height=150, border=True)
    res = st.session_state.result
    if res and not gen:
        prog_slot.progress(100, text="완료")
        log_box.caption(f"패턴 {res['pieces']}장 · 봉제선 {res['seams']}개\n\n결과: `{os.path.basename(res['out'])}`")
    elif not gen:
        log_box.caption(f"입력: {step_name}\n\n바디 {len(rows)}개 · 트림 {sum(r['trim'] for r in rows)}개")

# ---- main: view switch (like the desktop tabs)
top1, top2 = st.columns([3, 2])
view = top1.segmented_control("화면", ["3D 형상 / 바디", "결과 보기"], key="view", label_visibility="collapsed") or "3D 형상 / 바디"
top2.markdown(f"<div style='text-align:right;color:#555;padding-top:6px'>{step_name}</div>", unsafe_allow_html=True)

if view == "3D 형상 / 바디":
    panel_ready = st.session_state.result is not None
    c = st.columns([0.9, 0.8, 1.5, 4.3, 1.1])
    show_struct = c[0].checkbox("구조물", value=True)
    show_edges = c[1].checkbox("모서리선", value=True)
    mode = c[2].radio("표시", ["바디", "패널"], horizontal=True, label_visibility="collapsed", disabled=not panel_ready,
                      index=1 if panel_ready else 0, key=f"mode_{key}")
    panel_mode = mode == "패널" and panel_ready
    hl_key, ver_key = f"hl_{key}", f"edver_{key}"
    if panel_mode:
        pinfo = {p["code"]: p for p in st.session_state.result["panels"]}
        codes = [p["code"] for p in st.session_state.result["panels"] if p["status"] != "fragment"]
        sel_p = c[3].multiselect("패널 선택", codes, key=f"selp_{key}", label_visibility="collapsed",
                                 placeholder="강조할 패널 선택", format_func=lambda x: f"{x} ({pinfo[x]['area']:.0f} cm²)")
        sel_b = []
        hl_bodies = set(st.session_state.get(hl_key, []))   # bodies ticked in the table -> their panels
        sel_p = list(dict.fromkeys(sel_p + [p["code"] for p in st.session_state.result["panels"]
                                            if p["status"] != "fragment" and p["body"] in hl_bodies]))
    else:
        order = [r["index"] for r in rows if r["trim"]] + [r["index"] for r in rows if not r["trim"]]
        pend = st.session_state.pop(f"pend_selb_{key}", None)      # selection coming from the table's 강조 column
        if pend is not None: st.session_state[f"selb_{key}"] = pend
        elif f"selb_{key}" not in st.session_state: st.session_state[f"selb_{key}"] = list(st.session_state.get(hl_key, []))
        sel_b = c[3].multiselect("바디 선택", order, key=f"selb_{key}", label_visibility="collapsed", placeholder="강조할 트림 · 바디 선택",
                                 format_func=lambda i: f"#{i} {rows[i]['code']} {'트림' if rows[i]['trim'] else '구조물'}"
                                                       + (f" {rows[i]['name']}" if rows[i]['name'] else ""))
        sel_p = []
        if sorted(sel_b) != sorted(st.session_state.get(hl_key, [])):   # list changed -> table follows
            st.session_state[hl_key] = list(sel_b); st.session_state[ver_key] = st.session_state.get(ver_key, 0) + 1
    only_sel = c[4].checkbox("선택만", value=False, disabled=not (sel_b or sel_p), help="선택한 것만 표시")

    fig = figure_3d(analysis, rows, "panel" if panel_mode else "body", st.session_state.result, show_struct, show_edges,
                    sel_b, sel_p, only_sel, view_key=key)
    fig.update_layout(height=H["fig"], legend=dict(font=dict(size=10)))
    st.plotly_chart(fig, width="stretch", key=f"fig_{key}")

    info = []
    for i in sel_b:
        r = rows[i]; info.append(f"**#{i} {r['code']}** {r['kind']} · 면 {r['faces']} · {r['area_cm2']:.0f} cm² · {reason_ko(r['reason'])}")
    for x in sel_p:
        p = pinfo[x]; info.append(f"**{x}** {p['area']:.0f} cm² · 변형 {p['mean']:.2f}% · 둘레 {p['perim']:+.2f}% · {p['status']}")
    if len(info) > 3: info = info[:3] + [f"외 {len(info) - 3}개"]
    st.caption("  |  ".join(info) if info else "드래그: 회전 · 오른쪽 드래그: 이동 · 휠: 확대 · 표의 **강조** 체크(또는 위 목록)로 노란색 강조 · 표에서 트림·코드·이름 수정")

    hl = set(st.session_state.get(hl_key, []))
    df = pd.DataFrame([dict(강조=r["index"] in hl, 트림=r["trim"], 번호=r["index"], 종류=r["kind"], 면=r["faces"], 크기_mm=" × ".join(f"{v:.0f}" for v in r["size"]),
                            면적_cm2=round(r["area_cm2"]), 얹힌비율_pct=r["share"], 자동제안=reason_ko(r["reason"]), 코드=r["code"], 이름=r["name"])
                       for r in rows])
    ed = st.data_editor(df, hide_index=True, width="stretch", height=H["table"],
                        disabled=["번호", "종류", "면", "크기_mm", "면적_cm2", "얹힌비율_pct", "자동제안"],
                        column_config={"강조": st.column_config.CheckboxColumn(width="small", help="체크하면 3D에서 노란색으로 강조"),
                                       "트림": st.column_config.CheckboxColumn(width="small"),
                                       "번호": st.column_config.NumberColumn(width="small"),
                                       "코드": st.column_config.TextColumn(help="영문·숫자 (패턴 라벨, DXF)", max_chars=12, width="small")},
                        key=f"editor_{key}_{st.session_state.get(ver_key, 0)}")
    new_hl = [int(e["번호"]) for _, e in ed.iterrows() if e["강조"]]
    if set(new_hl) != hl:                                   # ticked in the table -> highlight + sync the list
        st.session_state[hl_key] = new_hl
        st.session_state[f"pend_selb_{key}"] = new_hl
        st.session_state[ver_key] = st.session_state.get(ver_key, 0) + 1
        st.rerun()
    changed = False
    for r, (_, e) in zip(rows, ed.iterrows()):
        code = "".join(ch for ch in str(e["코드"]) if ch.isalnum() or ch in "-_")[:12] or f"B{r['index']}"
        new = (bool(e["트림"]), code, str(e["이름"] or ""))
        if new != (r["trim"], r["code"], r["name"]): changed = True
        r["trim"], r["code"], r["name"] = new
    if changed: st.rerun()

else:   # ---- results view
    res = st.session_state.result
    if not res:
        st.info("아직 결과가 없습니다. 왼쪽의 **데이터 생성**을 누르세요.")
    else:
        out = res["out"]; items = result_items(out); labels = dict(items)
        lc, rc = st.columns([1, 4.2])
        with lc:
            sel = st.radio("결과 파일", [k for k, _ in items], format_func=lambda k: labels[k], key=f"resfile_{out}",
                           label_visibility="collapsed")
        fpath = os.path.join(out, "summary.txt" if sel == "__summary__" else sel)
        with rc:
            b = st.columns([1.4, 1.4, 1.2, 2.6])
            b[0].download_button("⬇ 선택 파일 다운로드", open(fpath, "rb").read(), file_name=f"{os.path.basename(out)}_{os.path.basename(fpath)}",
                                 mime=MIMES.get(os.path.splitext(fpath)[1].lower(), "application/octet-stream"), width="stretch")
            b[1].download_button("⬇ 전체 ZIP 다운로드", zip_folder(out), file_name=f"{os.path.basename(out)}.zip",
                                 mime="application/zip", width="stretch", type="primary")
            page = 1
            if sel.endswith(".pdf"):
                _, npages, _ = pdf_page_png(fpath, os.path.getmtime(fpath), 0, 200)
                page = b[2].number_input(f"쪽 / {npages}", 1, npages, 1, key=f"pg_{sel}_{out}", label_visibility="collapsed")
                b[3].markdown(f"<div style='padding-top:8px;color:#555'>{page} / {npages} 쪽 · {labels[sel][2:]}</div>", unsafe_allow_html=True)
            else:
                b[3].markdown(f"<div style='padding-top:8px;color:#555'>{labels[sel][2:]} — {os.path.basename(fpath)}</div>", unsafe_allow_html=True)
            box = st.container(height=H["res"], border=True)
            with box:
                if sel == "__summary__":
                    show_summary(out, H)
                elif sel.endswith(".png"):
                    st.image(fpath, width="stretch")
                elif sel.endswith(".pdf"):
                    png, _, aspect = pdf_page_png(fpath, os.path.getmtime(fpath), int(page) - 1, 1700)
                    st.image(png, width=int((H["res"] - 40) * aspect))      # whole page fits the box
                elif sel.endswith((".json", ".txt")):
                    st.code(open(fpath, encoding="utf-8", errors="replace").read(), language="json" if sel.endswith(".json") else None)
                else:
                    st.markdown(f"**{os.path.basename(fpath)}** ({os.path.getsize(fpath) / 1024:,.0f} KB)\n\n"
                                + ("DXF: 재단기·CAD용 1:1 패턴 (레이어 CUT, STITCH, NOTCH, GRAIN, TEXT, 단위 mm)."
                                   if sel.endswith(".dxf") else "SVG: 1:1 패턴 (Illustrator, Inkscape, 웹 브라우저).")
                                + "\n\n모양은 '패턴 배치 미리보기' 그림이나 PDF에서 확인하고, 위 다운로드 버튼으로 받으세요.")

# ---- generation (runs after the editor so the latest table edits are used)
if gen:
    analysis_run = dict(analysis); analysis_run["rows"] = rows
    out_root = os.path.join(WORK, "out", sha[:12]); os.makedirs(out_root, exist_ok=True)
    bar = prog_slot.progress(0, text="시작"); lines = []
    log_area = log_box.empty()

    def log(m):
        lines.append(m); log_area.code("\n".join(lines[-8:]), language=None)

    def prog(p, m):
        bar.progress(int(p), text=PROGRESS_KO.get(m, m))

    try:
        res = generate(analysis_run, out_root, P, log=log, progress=prog)
        st.session_state.result = res
        st.session_state.goto_view = "결과 보기"
        st.rerun()
    except Exception as ex:
        st.sidebar.error(f"데이터 생성 실패: {ex}")
