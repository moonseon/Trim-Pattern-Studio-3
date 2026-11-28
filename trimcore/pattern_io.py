"""Pattern model + SVG/DXF/PDF exporters, taken from trim_pattern_gui.py (no GUI)."""
import math

# --------------------------------------------------------------------------
# Units
# --------------------------------------------------------------------------
UNITS = {"mm": 1.0, "cm": 10.0, "in": 25.4}


def fmt_len(mm, unit, digits=None):
    v = mm / UNITS[unit]
    if digits is None:
        digits = {"mm": 1, "cm": 2, "in": 3}[unit]
    return f"{v:.{digits}f} {unit}"


# --------------------------------------------------------------------------
# Pattern model
# --------------------------------------------------------------------------
# Line styles: (canvas colour, width px, canvas dash, svg/pdf dash in mm, rgb)
STYLES = {
    "cut":    {"color": "#000000", "w": 2, "dash": None,      "mmdash": None,     "rgb": (0, 0, 0),         "lw": 0.5},
    "stitch": {"color": "#d0342c", "w": 1, "dash": (6, 4),    "mmdash": (3, 2),   "rgb": (0.82, 0.2, 0.17), "lw": 0.3},
    "fold":   {"color": "#1f5fbf", "w": 1, "dash": (10, 3, 2, 3), "mmdash": (5, 1.5, 1, 1.5), "rgb": (0.12, 0.37, 0.75), "lw": 0.3},
    "gather": {"color": "#8a4fbf", "w": 1, "dash": (2, 3),    "mmdash": (1, 1.5), "rgb": (0.54, 0.31, 0.75), "lw": 0.3},
    "grain":  {"color": "#1d8a3a", "w": 1, "dash": None,      "mmdash": None,     "rgb": (0.11, 0.54, 0.23), "lw": 0.35},
    "notch":  {"color": "#000000", "w": 2, "dash": None,      "mmdash": None,     "rgb": (0, 0, 0),         "lw": 0.5},
    "text":   {"color": "#333333", "w": 1, "dash": None,      "mmdash": None,     "rgb": (0.2, 0.2, 0.2),   "lw": 0.2},
}

LEGEND = [("cut", "Cut line"), ("stitch", "Stitch / seam line"), ("fold", "Fold line"),
          ("gather", "Gathering rows"), ("grain", "Grainline"), ("notch", "Notch / clip")]


class Pattern:
    """A pattern is a list of polylines and text items, coordinates in mm, y down."""

    def __init__(self, title):
        self.title = title
        self.polys = []   # (points, style, closed)
        self.texts = []   # (x, y, string, height_mm, angle_deg)
        self.notes = []   # calculation summary lines

    def poly(self, pts, style="cut", closed=False):
        self.polys.append(([(float(x), float(y)) for x, y in pts], style, closed))

    def line(self, x1, y1, x2, y2, style):
        self.poly([(x1, y1), (x2, y2)], style)

    def text(self, x, y, s, h=4.0, angle=0.0):
        self.texts.append((x, y, s, h, angle))

    def grainline(self, cx, cy, length, angle_deg=0.0):
        """Double-headed grainline arrow centred at (cx, cy)."""
        a = math.radians(angle_deg)
        dx, dy = math.cos(a) * length / 2, -math.sin(a) * length / 2
        x1, y1, x2, y2 = cx - dx, cy - dy, cx + dx, cy + dy
        self.line(x1, y1, x2, y2, "grain")
        ah = min(5.0, length * 0.15)
        for (px, py, sx) in ((x2, y2, 1), (x1, y1, -1)):
            ux, uy = sx * math.cos(a), -sx * math.sin(a)          # unit along arrow
            for rot in (math.radians(150), math.radians(-150)):
                rx = ux * math.cos(rot) - uy * math.sin(rot)
                ry = ux * math.sin(rot) + uy * math.cos(rot)
                self.line(px, py, px + rx * ah, py + ry * ah, "grain")

    def bbox(self):
        xs, ys = [], []
        for pts, _, _ in self.polys:
            for x, y in pts:
                xs.append(x); ys.append(y)
        for x, y, s, h, a in self.texts:
            xs += [x, x + len(s) * h * 0.55]; ys += [y - h, y]
        if not xs:
            return 0, 0, 1, 1
        return min(xs), min(ys), max(xs), max(ys)


def arc_points(cx, cy, r, t0, t1, n=None):
    """Points on circle, param t measured from straight-down, x = cx + r sin t, y = cy + r cos t."""
    if n is None:
        n = max(8, int(abs(t1 - t0) * r / 1.5))
    return [(cx + r * math.sin(t0 + (t1 - t0) * i / n),
             cy + r * math.cos(t0 + (t1 - t0) * i / n)) for i in range(n + 1)]


# --------------------------------------------------------------------------
# Exporters
# --------------------------------------------------------------------------
def _xml(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def export_svg(p, path, margin=10):
    x0, y0, x1, y1 = p.bbox()
    w, h = x1 - x0 + 2 * margin, y1 - y0 + 2 * margin
    ox, oy = -x0 + margin, -y0 + margin
    out = [f'<?xml version="1.0" encoding="UTF-8"?>',
           f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.2f}mm" height="{h:.2f}mm" '
           f'viewBox="0 0 {w:.2f} {h:.2f}">',
           f'<title>{_xml(p.title)}</title>',
           f'<g transform="translate({ox:.3f},{oy:.3f})" fill="none" stroke-linecap="round" stroke-linejoin="round">']
    for pts, style, closed in p.polys:
        st = STYLES[style]
        col = "#%02x%02x%02x" % tuple(int(c * 255) for c in st["rgb"])
        dash = f' stroke-dasharray="{" ".join(str(x) for x in st["mmdash"])}"' if st["mmdash"] else ""
        tag = "polygon" if closed else "polyline"
        pp = " ".join(f"{x:.3f},{y:.3f}" for x, y in pts)
        out.append(f'<{tag} points="{pp}" stroke="{col}" stroke-width="{st["lw"]}"{dash}/>')
    for x, y, s, th, a in p.texts:
        rot = f' transform="rotate({-a:.1f} {x:.2f} {y:.2f})"' if a else ""
        out.append(f'<text x="{x:.2f}" y="{y:.2f}" font-family="Helvetica, Arial, sans-serif" '
                   f'font-size="{th:.2f}" fill="#333" stroke="none"{rot}>{_xml(s)}</text>')
    out.append("</g></svg>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))


DXF_LAYERS = {"cut": ("CUT", 7), "stitch": ("STITCH", 1), "fold": ("FOLD", 5), "gather": ("GATHER", 6),
              "grain": ("GRAIN", 3), "notch": ("NOTCH", 7), "text": ("TEXT", 8)}


def export_dxf(p, path):
    o = []
    a = o.append
    a("0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1009\n9\n$INSUNITS\n70\n4\n0\nENDSEC")
    a("0\nSECTION\n2\nTABLES\n0\nTABLE\n2\nLAYER\n70\n%d" % len(DXF_LAYERS))
    for name, color in DXF_LAYERS.values():
        a(f"0\nLAYER\n2\n{name}\n70\n0\n62\n{color}\n6\nCONTINUOUS")
    a("0\nENDTAB\n0\nENDSEC\n0\nSECTION\n2\nENTITIES")
    for pts, style, closed in p.polys:
        layer = DXF_LAYERS[style][0]
        seq = pts + [pts[0]] if closed else pts
        for (x1, y1), (x2, y2) in zip(seq, seq[1:]):
            a(f"0\nLINE\n8\n{layer}\n10\n{x1:.4f}\n20\n{-y1:.4f}\n30\n0.0\n11\n{x2:.4f}\n21\n{-y2:.4f}\n31\n0.0")
    for x, y, s, th, ang in p.texts:
        a(f"0\nTEXT\n8\nTEXT\n10\n{x:.4f}\n20\n{-y:.4f}\n30\n0.0\n40\n{th:.3f}\n1\n{s}\n50\n{ang:.2f}")
    a("0\nENDSEC\n0\nEOF")
    with open(path, "w", encoding="ascii", errors="replace") as f:
        f.write("\n".join(o) + "\n")


PAPER = {"A4": (210.0, 297.0), "Letter": (215.9, 279.4)}
PT = 72.0 / 25.4


def _pdf_str(s):
    s = s.encode("latin-1", "replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def export_pdf(p, path, paper="A4", margin=10.0, unit="mm"):
    pw, ph = PAPER[paper]
    tw, th_ = pw - 2 * margin, ph - 2 * margin          # printable tile size
    x0, y0, x1, y1 = p.bbox()
    x0 -= 5; y0 -= 5; x1 += 5; y1 += 5
    cols = max(1, math.ceil((x1 - x0) / tw))
    rows = max(1, math.ceil((y1 - y0) / th_))
    pages = []

    def X(x):
        return x * PT

    def Y(y):
        return (ph - y) * PT

    def draw_pattern(ox, oy):
        """Content stream drawing the pattern with tile origin (ox, oy) at the printable corner."""
        c = []
        for pts, style, closed in p.polys:
            st = STYLES[style]
            c.append("%.3f %.3f %.3f RG %.3f w" % (*st["rgb"], st["lw"] * PT))
            c.append("[%s] 0 d" % " ".join("%.2f" % (d * PT) for d in st["mmdash"]) if st["mmdash"] else "[] 0 d")
            first = True
            for x, y in pts:
                c.append("%.2f %.2f %s" % (X(x - ox + margin), Y(y - oy + margin), "m" if first else "l"))
                first = False
            c.append("s" if closed else "S")
        c.append("0.2 0.2 0.2 rg")
        for x, y, s, h, a in p.texts:
            c.append("BT /F1 %.2f Tf %.2f %.2f Td (%s) Tj ET" % (h * PT, X(x - ox + margin), Y(y - oy + margin), _pdf_str(s)))
        return c

    # ---- cover page
    c = ["0 0 0 rg", "BT /F1 18 Tf %.2f %.2f Td (%s) Tj ET" % (X(margin), Y(margin + 8), _pdf_str("Trim pattern: " + p.title))]
    yy = margin + 18
    for line in p.notes:
        c.append("BT /F1 10 Tf %.2f %.2f Td (%s) Tj ET" % (X(margin), Y(yy), _pdf_str(line)))
        yy += 6
    yy += 6
    c.append("BT /F1 10 Tf %.2f %.2f Td (%s) Tj ET" % (X(margin), Y(yy),
             _pdf_str("Print at 100% / Actual size (no 'fit to page'). Check the test square:")))
    yy += 4
    c.append("0 0 0 RG %.2f w [] 0 d %.2f %.2f %.2f %.2f re S" % (0.4 * PT, X(margin), Y(yy + 50), 50 * PT, 50 * PT))
    c.append("BT /F1 9 Tf %.2f %.2f Td (50 mm  /  1.97 in) Tj ET" % (X(margin + 6), Y(yy + 26)))
    yy += 62
    c.append("BT /F1 10 Tf %.2f %.2f Td (%s) Tj ET" % (X(margin), Y(yy),
             _pdf_str(f"{rows * cols} pattern page(s): {rows} row(s) x {cols} column(s). Trim on the grey frame and tape edge to edge, matching the + marks.")))
    yy += 6
    # page map
    cell = min(12.0, (pw - 2 * margin) / max(cols, 1), (ph - yy - margin - 10) / max(rows, 1))
    for r in range(rows):
        for col in range(cols):
            cx, cyy = margin + col * cell, yy + r * cell
            c.append("0.5 0.5 0.5 RG %.2f w %.2f %.2f %.2f %.2f re S" % (0.3 * PT, X(cx), Y(cyy + cell), cell * PT, cell * PT))
            c.append("0 0 0 rg BT /F1 %.1f Tf %.2f %.2f Td (%s%d) Tj ET" % (min(8, cell * 0.9), X(cx + 1), Y(cyy + cell * 0.6), chr(65 + r % 26), col + 1))
    yy += rows * cell + 8
    c.append("BT /F1 9 Tf %.2f %.2f Td (%s) Tj ET" % (X(margin), Y(yy), _pdf_str(
        "Legend: solid black = cut | red dashed = stitch | blue dash-dot = fold | purple dotted = gather | green = grainline")))
    pages.append(c)

    # ---- tiles
    for r in range(rows):
        for col in range(cols):
            ox, oy = x0 + col * tw, y0 + r * th_
            c = ["q", "%.2f %.2f %.2f %.2f re W n" % (X(margin), Y(margin + th_), tw * PT, th_ * PT)]
            c += draw_pattern(ox, oy)
            c.append("Q")
            c.append("0.6 0.6 0.6 RG %.2f w [] 0 d %.2f %.2f %.2f %.2f re S" % (0.2 * PT, X(margin), Y(margin + th_), tw * PT, th_ * PT))
            for (mx, my) in ((margin, margin), (margin + tw, margin), (margin, margin + th_), (margin + tw, margin + th_)):
                c.append("0 0 0 RG %.2f w %.2f %.2f m %.2f %.2f l S %.2f %.2f m %.2f %.2f l S" % (
                    0.2 * PT, X(mx - 4), Y(my), X(mx + 4), Y(my), X(mx), Y(my - 4), X(mx), Y(my + 4)))
            c.append("0.4 0.4 0.4 rg BT /F1 8 Tf %.2f %.2f Td (%s) Tj ET" % (
                X(margin + 1), Y(margin - 3), _pdf_str(f"{p.title}  -  page {chr(65 + r % 26)}{col + 1}  (row {r + 1}/{rows}, column {col + 1}/{cols})")))
            pages.append(c)

    # ---- assemble PDF objects
    objs = []
    n_pages = len(pages)
    page_ids = [3 + 2 * i for i in range(n_pages)]
    font_id = 3 + 2 * n_pages
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{i} 0 R" for i in page_ids)
    objs.append(f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode())
    for i, c in enumerate(pages):
        stream = "\n".join(c).encode("latin-1", "replace")
        objs.append((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {pw * PT:.2f} {ph * PT:.2f}] "
                     f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {page_ids[i] + 1} 0 R >>").encode())
        objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    data = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, ob in enumerate(objs, 1):
        offsets.append(len(data))
        data += f"{i} 0 obj\n".encode() + ob + b"\nendobj\n"
    xref = len(data)
    data += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        data += f"{off:010d} 00000 n \n".encode()
    data += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    with open(path, "wb") as f:
        f.write(data)
    return n_pages


