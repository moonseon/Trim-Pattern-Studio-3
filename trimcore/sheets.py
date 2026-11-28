"""Output files for finished pieces:
* patterns.dxf / patterns.svg / patterns_tiled_A4.pdf : all pieces on one 1:1 sheet (DXF/SVG for CAD, PDF tiled on A4)
* patterns_overview.pdf  : one piece per A4 page, fitted (not to scale), with summary page
* patterns_A0_1to1.pdf   : full size on A0 landscape, no piece split across sheets (plotter)
Text is ASCII only (PDF base font)."""
import numpy as np
from . import pattern_io as pio

PT = 72.0 / 25.4


def _esc(s):
    return s.encode("latin-1", "replace").decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class Page:
    def __init__(self, w, h):
        self.w, self.h, self.ops = w, h, []

    def line(self, pts, rgb=(0, 0, 0), lw=0.4, dash=None, closed=False):
        c = ["%.3f %.3f %.3f RG %.3f w" % (*rgb, lw * PT), ("[%s] 0 d" % " ".join("%.2f" % (d * PT) for d in dash)) if dash else "[] 0 d"]
        for i, (x, y) in enumerate(pts):
            c.append("%.2f %.2f %s" % (x * PT, y * PT, "m" if i == 0 else "l"))
        c.append("s" if closed else "S"); self.ops += c

    def text(self, x, y, s, size=3.5, rgb=(0.15, 0.15, 0.15)):
        self.ops.append("%.3f %.3f %.3f rg BT /F1 %.2f Tf %.2f %.2f Td (%s) Tj ET" % (*rgb, size * PT, x * PT, y * PT, _esc(s)))

    def rect(self, x, y, w, h, rgb=(0.6, 0.6, 0.6), lw=0.2):
        self.ops.append("%.3f %.3f %.3f RG %.3f w [] 0 d %.2f %.2f %.2f %.2f re S" % (*rgb, lw * PT, x * PT, y * PT, w * PT, h * PT))


def write_pdf(pages, path):
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>"]
    n = len(pages); font = 3 + 2 * n
    objs.append(("<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join(f"{3 + 2 * i} 0 R" for i in range(n)), n)).encode())
    for i, pg in enumerate(pages):
        st = "\n".join(pg.ops).encode("latin-1", "replace")
        objs.append((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {pg.w * PT:.2f} {pg.h * PT:.2f}] "
                     f"/Resources << /Font << /F1 {font} 0 R >> >> /Contents {4 + 2 * i} 0 R >>").encode())
        objs.append(b"<< /Length %d >>\nstream\n" % len(st) + st + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    data = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"); offs = []
    for i, ob in enumerate(objs, 1):
        offs.append(len(data)); data += f"{i} 0 obj\n".encode() + ob + b"\nendobj\n"
    x = len(data)
    data += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    data += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()
    with open(path, "wb") as f:
        f.write(data)


def _draw_piece(pg, p, ox, oy, s=1.0):
    mn = p["cut"].min(0)
    tr = lambda P: [(ox + (a - mn[0]) * s, oy + (b - mn[1]) * s) for a, b in P]
    pg.line(tr(p["cut"]), lw=0.5, closed=True)
    pg.line(tr(p["sew"]), rgb=(0.82, 0.2, 0.17), lw=0.3, dash=(3, 2), closed=True)
    for name, a, b, t in p["notches"]:
        pg.line(tr([a, b]), lw=0.5); pg.text(*tr([t])[0], name, 2.6)
    c = (p["sew"].max(0) + p["sew"].min(0)) / 2; g = p["grain"] / 2
    ga, gb = c - [g, 0], c + [g, 0]; green = (0.11, 0.54, 0.23)
    pg.line(tr([ga, gb]), rgb=green, lw=0.35)
    for e, sg in ((gb, -1), (ga, 1)):
        pg.line(tr([e + [sg * 4, 2], e, e + [sg * 4, -2]]), rgb=green, lw=0.35)
    pg.text(*tr([ga + [0, 2.5]])[0], "GRAIN / direction (check)", 2.6, green)


def write_all(pieces, out, title, sa, log=print):
    files = {}
    # ---- one 1:1 sheet (DXF, SVG, tiled A4 PDF) via the Pattern model of trim_pattern_gui
    pat = pio.Pattern(title)
    x = y = row_h = 0.0; W, GAP = 1700.0, 30.0
    layout = []
    for p in pieces:
        mn, mx = p["cut"].min(0), p["cut"].max(0); w, h = mx - mn; h += 22
        if x + w > W and x > 0: x = 0.0; y += row_h + GAP; row_h = 0.0
        ox, oy = x - mn[0], y + 22 + mx[1]
        tr = lambda P, ox=ox, oy=oy: [(ox + a, oy - b) for a, b in P]
        pat.poly(tr(p["cut"]), "cut", closed=True); pat.poly(tr(p["sew"]), "stitch", closed=True)
        for name, a, b, t in p["notches"]:
            pat.poly(tr([a, b]), "notch"); pat.text(*tr([t])[0], name, 3.0)
        c = (p["sew"].max(0) + p["sew"].min(0)) / 2; gx, gy = tr([c])[0]
        pat.grainline(gx, gy, p["grain"], 0); pat.text(gx - p["grain"] / 2, gy - 4, "GRAIN / direction (check)", 3.0)
        pat.text(ox + mn[0], y + 8, f"{p['code']}  Cut 1  |  {p['area']:.0f} cm2  |  strain {p['strain']:.2f}%", 5.0)
        if p["status"] != "ok": pat.text(ox + mn[0], y + 16, "NOTE: " + p["status"], 3.5)
        layout.append((p, ox, oy)); x += w + GAP; row_h = max(row_h, h)
    pat.notes = [f"{title} - {len(pieces)} pieces, seam allowance {sa:.0f} mm",
                 "Solid black = cut line, red dashed = sew line, short slits = notches (N# match between pieces)",
                 "Grain direction to be confirmed per material. Pieces marked NOTE need a decision."]
    pio.export_dxf(pat, f"{out}/patterns.dxf"); files["dxf"] = "patterns.dxf"
    pio.export_svg(pat, f"{out}/patterns.svg"); files["svg"] = "patterns.svg"
    n = pio.export_pdf(pat, f"{out}/patterns_tiled_A4.pdf", "A4"); files["tiled_pdf"] = f"patterns_tiled_A4.pdf ({n} pages)"

    # ---- overview: one piece per A4 landscape page
    W, H, M = 297.0, 210.0, 12.0
    pages = []; cov = Page(W, H)
    cov.text(M, H - M - 6, f"{title} - pattern overview (pages are NOT to scale)", 6); yy = H - M - 18
    for p in pieces:
        cov.text(M, yy, f"{p['code']:9s} area {p['area']:7.0f} cm2  sew {p['sew_len']:7.0f} mm  cut {p['cut_len']:7.0f} mm  "
                        f"notches {len(p['notches']):3d}  strain {p['strain']:.2f}%  {p['status']}", 3.0)
        yy -= 5.5
        if yy < M + 10:
            pages.append(cov); cov = Page(W, H); yy = H - M - 6
    cov.text(M, yy - 4, f"Seam allowance {sa:.0f} mm. Full size: patterns_A0_1to1.pdf (A0, 100%) or patterns.dxf.", 3.0)
    pages.append(cov)
    for p in pieces:
        pg = Page(W, H); ext = p["cut"].max(0) - p["cut"].min(0)
        aw, ah = W - 2 * M, H - 2 * M - 30; s = min(aw / ext[0], ah / ext[1], 1.0)
        _draw_piece(pg, p, M + (aw - ext[0] * s) / 2, M + 10 + (ah - ext[1] * s) / 2, s)
        pg.text(M, H - M - 6, f"{p['code']}   Cut 1", 7)
        pg.text(M, H - M - 13, f"Scale 1:{1 / s:.2f}  |  cut size {ext[0]:.0f} x {ext[1]:.0f} mm  |  sew line {p['sew_len']:.0f} mm  |  "
                                f"area {p['area']:.0f} cm2  |  strain {p['strain']:.2f}%", 3.5)
        if p["status"] != "ok": pg.text(M, H - M - 19, "NOTE: " + p["status"], 3.5, (0.7, 0.1, 0.1))
        pg.line([(M, M), (M + 50 * s, M)], lw=0.8); pg.text(M, M + 2, "50 mm at this scale", 2.6)
        pages.append(pg)
    write_pdf(pages, f"{out}/patterns_overview.pdf"); files["overview_pdf"] = f"patterns_overview.pdf ({len(pages)} pages)"

    # ---- A0 landscape 1:1, shelf packing, pieces never split
    W, H, M, GAP, LAB, BOTTOM = 1189.0, 841.0, 15.0, 25.0, 14.0, 130.0
    sheets, cur, x, y, row_h = [], [], M, H - M, 0.0
    too_big = []
    for p in sorted(pieces, key=lambda p: -(p["cut"].max(0) - p["cut"].min(0))[1]):
        w, h = p["cut"].max(0) - p["cut"].min(0)
        if w > W - 2 * M or h + LAB > H - M - BOTTOM:
            too_big.append(p["code"]); continue
        if x + w > W - M: x = M; y -= row_h + GAP; row_h = 0.0
        if y - h - LAB < BOTTOM:
            sheets.append(cur); cur = []; x, y, row_h = M, H - M, 0.0
        cur.append((p, x, y - LAB - h)); x += w + GAP; row_h = max(row_h, h + LAB)
    if cur: sheets.append(cur)
    pages = []
    for k, sh in enumerate(sheets, 1):
        pg = Page(W, H); pg.rect(5, 5, W - 10, H - 10)
        pg.text(10, 9, f"{title}   sheet {k}/{len(sheets)}   A0 landscape, print at 100% (actual size)   seam allowance {sa:.0f} mm", 5)
        pg.rect(W - M - 100, 15, 100, 100, (0, 0, 0), 0.3); pg.text(W - M - 96, 60, "100 x 100 mm check square", 4)
        for p, ox, oy in sh:
            _draw_piece(pg, p, ox, oy); h = (p["cut"].max(0) - p["cut"].min(0))[1]
            pg.text(ox, oy + h + 6, f"{p['code']}  Cut 1  |  {p['area']:.0f} cm2  |  strain {p['strain']:.2f}%", 6)
            if p["status"] != "ok": pg.text(ox, oy + h + 1, "NOTE: " + p["status"], 3.5, (0.7, 0.1, 0.1))
        pages.append(pg)
    if pages:
        write_pdf(pages, f"{out}/patterns_A0_1to1.pdf"); files["a0_pdf"] = f"patterns_A0_1to1.pdf ({len(pages)} sheets)"
    if too_big:
        log(f"  WARNING: larger than A0, only in DXF / tiled PDF: {', '.join(too_big)}")
    return files, layout
