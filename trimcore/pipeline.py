"""End-to-end pipeline: STEP -> trim bodies -> face roles -> panels -> patterns -> all output files.

analyze(step)                 : read + suggest trim bodies (fast step, fills the GUI table)
generate(analysis, out_root, decisions, params, log, progress) : everything else, writes the output folder
"""
import json, os, re, time, hashlib, datetime
import numpy as np

from .step_io import load_step
from . import classify, panels as panels_mod, pattern, sheets, figures

DEFAULT_PARAMS = dict(
    seam_allowance=10.0, notch_len=5.0, notch_step=120.0,
    dihedral=20.0, strain_mean=1.5, strain_p95=5.0, perim=1.5,
    deflection=1.0, face_figure=True,
)
VERSION = "4.0"


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_code(s, fallback):
    s = re.sub(r"[^A-Za-z0-9_-]", "", str(s or ""))[:12]
    return s or fallback


def analyze(step_path, deflection=1.0, log=print):
    model = load_step(step_path, deflection=deflection, log=log)
    log("Suggesting trim bodies (rule: share of surface sitting on another part)")
    sug = classify.suggest_trim(model, log=log)
    rows = []
    for b, s in zip(model.bodies, sug):
        sz = b.size
        rows.append(dict(index=b.index, kind=b.kind, faces=len(b.faces), size=[round(float(v), 1) for v in sz],
                         area_cm2=round(b.area_cm2, 1), share=round(s["share"] * 100, 1), suggested=s["suggested"],
                         reason=s["reason"], trim=s["suggested"], code=f"B{b.index}", name=""))
    return dict(model=model, rows=rows, step=str(step_path), deflection=deflection)


def generate(analysis, out_root, params=None, log=print, progress=lambda pct, msg: None):
    P = dict(DEFAULT_PARAMS, **(params or {}))
    model, rows = analysis["model"], analysis["rows"]
    t0 = time.time()
    trim_ids = [r["index"] for r in rows if r["trim"]]
    if not trim_ids:
        raise ValueError("No trim body selected.")
    codes = {r["index"]: safe_code(r["code"], f"B{r['index']}") for r in rows}
    stem = os.path.splitext(os.path.basename(analysis["step"]))[0]
    out = os.path.join(out_root, f"{re.sub(r'[^A-Za-z0-9_-]', '_', stem)[:40] or 'model'}_{datetime.datetime.now():%Y%m%d_%H%M%S}")
    os.makedirs(out, exist_ok=True)
    logf = open(os.path.join(out, "log.txt"), "w", encoding="utf-8")

    def L(msg):
        log(msg); logf.write(msg + "\n"); logf.flush()

    try:
        L(f"Trim Pattern Studio {VERSION}  |  {analysis['step']}")
        L(f"Trim bodies: {', '.join(f'{codes[i]}(#{i})' for i in trim_ids)}")
        info = {r["index"]: r for r in rows}

        progress(10, "Face roles (visible / back / contact)")
        L("[1/6] Classifying faces of trim bodies")
        roles = classify.face_roles(model, trim_ids, log=L)

        progress(25, "Proposing panels")
        L("[2/6] Proposing panels (merge smooth neighbours within strain limits)")
        limits = dict(dihedral=P["dihedral"], mean=P["strain_mean"], p95=P["strain_p95"], perim=P["perim"])
        pans, limits = panels_mod.propose(model, trim_ids, roles, codes, limits, log=L)

        progress(50, "Building pattern pieces")
        L(f"[3/6] Pattern pieces: seam allowance {P['seam_allowance']} mm, notches every {P['notch_step']} mm")
        pieces, seams = pattern.build(model, pans, P["seam_allowance"], P["notch_len"], P["notch_step"], log=L)

        progress(65, "Writing DXF / SVG / PDF")
        L("[4/6] Writing pattern files")
        files, layout = sheets.write_all(pieces, out, f"{stem} - trim patterns", P["seam_allowance"], log=L)

        progress(75, "Drawing figures")
        L("[5/6] Figures")
        figures.bodies(model, {i: dict(trim=info[i]["trim"]) for i in info}, codes, os.path.join(out, "01_bodies.png"))
        files["fig_bodies"] = "01_bodies.png"
        if P.get("face_figure", True):
            figures.faces_flat(model, trim_ids, roles, codes, os.path.join(out, "02_faces_flattened.png"))
            files["fig_faces"] = "02_faces_flattened.png"
        figures.panel_map(model, trim_ids, roles, pans, os.path.join(out, "03_panel_map.png")); files["fig_panel_map"] = "03_panel_map.png"
        figures.panel_flat(pieces, os.path.join(out, "04_panel_flat.png")); files["fig_panel_flat"] = "04_panel_flat.png"
        figures.layout_preview(layout, os.path.join(out, "05_layout_preview.png")); files["fig_layout"] = "05_layout_preview.png"

        progress(92, "Reports")
        L("[6/6] Reports")
        project = dict(app="Trim Pattern Studio", version=VERSION, created=datetime.datetime.now().isoformat(timespec="seconds"),
                       step=dict(path=analysis["step"], sha256=_sha256(analysis["step"]), deflection=analysis["deflection"]),
                       params=P, limits=limits,
                       bodies=[{k: r[k] for k in ("index", "kind", "faces", "size", "area_cm2", "share", "suggested", "trim", "code", "name")} for r in rows],
                       face_roles=[dict(body=b, face=f, role=v) for (b, f), v in sorted(roles.items())])
        json.dump(project, open(os.path.join(out, "project.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        json.dump(dict(panels=pans), open(os.path.join(out, "panels.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        rep = dict(seam_allowance_mm=P["seam_allowance"],
                   pieces=[dict(code=p["code"], body=p["body"], area_cm2=round(p["area"], 1), sew_mm=round(p["sew_len"], 1),
                                cut_mm=round(p["cut_len"], 1), notches=len(p["notches"]), strain_mean_pct=p["strain"], status=p["status"])
                           for p in pieces],
                   seams=seams)
        json.dump(rep, open(os.path.join(out, "pattern_report.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        # human readable summary
        lines = [f"Trim Pattern Studio {VERSION} - summary", f"STEP: {analysis['step']}", f"Output: {out}", "",
                 "TRIM BODIES"]
        for i in trim_ids:
            r = info[i]; lines.append(f"  {codes[i]:8s} #{i:<3d} {r['kind']:5s} {r['faces']:3d} faces  {r['name']}")
        lines += ["", "PIECES (code, area, sew line, notches, strain, status)"]
        for p in pieces:
            lines.append(f"  {p['code']:10s} {p['area']:7.0f} cm2  {p['sew_len']:7.0f} mm  {len(p['notches']):3d}  {p['strain']:5.2f}%  {p['status']}")
        frag = [p for p in pans if p["status"] == "fragment"]
        if frag: lines.append(f"  (+ {len(frag)} small fragments not drawn: {', '.join(p['code'] for p in frag)})")
        lines += ["", "SEAM LENGTH CHECK (A vs B on the sew line, same body)"]
        for s in sorted(seams, key=lambda s: -abs(s["diff_mm"])):
            flag = "  <-- CHECK" if abs(s["diff_pct"]) >= 1.0 else ""
            lines.append(f"  {s['a']:>10s} / {s['b']:<10s} 3D {s['len3d']:7.1f}  A {s['len_a']:7.1f}  B {s['len_b']:7.1f}  diff {s['diff_mm']:+6.1f} mm ({s['diff_pct']:+.2f}%){flag}")
        lines += ["", "FILES"] + [f"  {v}" for v in files.values()] + ["  panels.json, pattern_report.json, project.json, log.txt", "",
                  f"Done in {time.time() - t0:.0f} s"]
        open(os.path.join(out, "summary.txt"), "w", encoding="utf-8").write("\n".join(lines))
        L("\n".join(lines[-len(files) - 4:]))
        progress(100, "Done")
        return dict(out=out, pieces=len(pieces), seams=len(seams), files=files, summary="\n".join(lines),
                    panels=pans, roles=roles, trim_ids=trim_ids)
    finally:
        logf.close()
