"""PNG figures for the report folder (matplotlib, no screen needed)."""
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
from mpl_toolkits.mplot3d.art3d import Poly3DCollection, Line3DCollection
from .flatten_core import arap, strain, boundary_loop
from .panels import weld


def _limits(ax, P):
    c = P.mean(0); r = (P.max(0) - P.min(0)).max() / 2
    ax.set_xlim(c[0] - r, c[0] + r); ax.set_ylim(c[1] - r, c[1] + r); ax.set_zlim(c[2] - r, c[2] + r); ax.set_axis_off()


def bodies(model, info, codes, path, view=(20, 210)):
    n = len(model.bodies); cols = min(5, n); rows = int(np.ceil(n / cols))
    fig = plt.figure(figsize=(3.6 * cols, 3.6 * rows))
    allp = np.vstack([b.points for b in model.bodies])
    for b in model.bodies:
        ax = fig.add_subplot(rows, cols, b.index + 1, projection="3d")
        trim = info[b.index]["trim"]
        col = (0.85, 0.45, 0.25, 0.8) if trim else (0.55, 0.65, 0.8, 0.6)
        tris = np.vstack([P[T] for P, T in b.faces])
        ax.add_collection3d(Poly3DCollection(tris, facecolors=col, linewidths=0, shade=True))
        segs = [np.stack([e[:-1], e[1:]], 1) for e in b.edges if len(e) > 1]
        if segs: ax.add_collection3d(Line3DCollection(np.vstack(segs), colors="k", linewidths=0.4))
        _limits(ax, allp); ax.view_init(*view)
        ax.set_title(f"#{b.index} {b.kind} {len(b.faces)} faces\n{'TRIM ' + codes[b.index] if trim else 'structure'}",
                     fontsize=9, color="firebrick" if trim else "black")
    plt.tight_layout(); plt.savefig(path, dpi=75); plt.close(fig)


def faces_flat(model, trim_ids, roles, codes, path, min_cm2=10.0):
    rows = []
    for bi in trim_ids:
        items = []
        for fi, (P, T) in enumerate(model.bodies[bi].faces):
            a = np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1).sum() / 200
            if a < min_cm2: continue
            uv = arap(P, T, iters=150); e = strain(P, T, uv)
            c = uv - uv.mean(0); _, _, vt = np.linalg.svd(c, full_matrices=False)
            items.append((fi, c @ vt.T, T, e, roles.get((bi, fi), "?")))
        rows.append((bi, items))
    fig, axes = plt.subplots(len(rows), 1, figsize=(16, 3.6 * len(rows)), squeeze=False)
    pc = None
    for ax, (bi, items) in zip(axes[:, 0], rows):
        x0 = 0
        for fi, uv, T, e, role in items:
            uv = uv - uv.min(0) + [x0, 0]; x0 = uv[:, 0].max() + 30
            pc = PolyCollection(uv[T], array=e.mean(1) * 100, cmap="coolwarm", edgecolor="none"); pc.set_clim(-2, 2)
            if role != "visible": pc.set_alpha(0.35)
            ax.add_collection(pc); b = boundary_loop(T); ax.plot(*np.r_[uv[b], uv[b[:1]]].T, "k", lw=0.6)
            ax.text(uv[:, 0].mean(), uv[:, 1].max() + 8, f"f{fi} {np.abs(e).mean() * 100:.2f}% [{role}]", ha="center", fontsize=8)
        ax.autoscale(); ax.set_aspect("equal"); ax.set_title(f"{codes[bi]} (body {bi}) - each CAD face flattened (faded = back/contact)", loc="left")
    if pc is not None: fig.colorbar(pc, ax=axes, fraction=0.015, label="edge strain %")
    plt.savefig(path, dpi=65, bbox_inches="tight"); plt.close(fig)


def panel_map(model, trim_ids, roles, panels, path):
    cm = plt.get_cmap("tab20"); fig = plt.figure(figsize=(16, 9))
    allp = np.vstack([model.bodies[b].points for b in trim_ids])
    for k, az in enumerate((200, 160)):
        ax = fig.add_subplot(1, 2, k + 1, projection="3d")
        for bi in trim_ids:
            for fi, (P, T) in enumerate(model.bodies[bi].faces):
                if roles[(bi, fi)] != "visible":
                    ax.add_collection3d(Poly3DCollection(P[T], facecolors=[(0.8, 0.8, 0.8, 0.25)], linewidths=0))
        for i, p in enumerate(q for q in panels if q["status"] != "fragment"):
            V, T, _, _ = weld(model.bodies[p["body"]], p["faces"])
            ax.add_collection3d(Poly3DCollection(V[T], facecolors=[cm(i % 20)], linewidths=0, shade=True))
            ax.text(*V.mean(0), p["code"], fontsize=7, weight="bold")
        _limits(ax, allp); ax.view_init(18, az)
    fig.suptitle("Proposed trim panels (colour = panel, grey = back/contact faces)")
    plt.tight_layout(); plt.savefig(path, dpi=80); plt.close(fig)


def panel_flat(pieces, path):
    n = len(pieces); cols = 4; rows = int(np.ceil(n / cols))
    fig, axs = plt.subplots(rows, cols, figsize=(20, 4.6 * rows), squeeze=False)
    for ax in axs.ravel(): ax.set_axis_off()
    pc = None
    for i, p in enumerate(pieces):
        ax = axs.ravel()[i]; ax.set_axis_on(); uv, T, e = p["uv"], p["T"], p["strain_e"]
        pc = PolyCollection(uv[T], array=e.mean(1) * 100, cmap="coolwarm", edgecolor="none"); pc.set_clim(-3, 3); ax.add_collection(pc)
        ax.plot(*np.r_[p["sew"], p["sew"][:1]].T, "k", lw=0.8); ax.autoscale(); ax.set_aspect("equal")
        ax.set_title(f"{p['code']}  {p['area']:.0f} cm2  strain {p['strain']:.2f}%\n{p['status']}", fontsize=9,
                     color="black" if p["status"] == "ok" else "firebrick")
    if pc is not None: fig.colorbar(pc, ax=axs, fraction=0.01, label="edge strain %")
    plt.savefig(path, dpi=65, bbox_inches="tight"); plt.close(fig)


def layout_preview(layout, path):
    fig, ax = plt.subplots(figsize=(14, 14))
    for p, ox, oy in layout:
        tr = lambda P: np.array([(ox + a, -(oy - b)) for a, b in P])
        ax.plot(*np.r_[tr(p["cut"]), tr(p["cut"][:1])].T, "k", lw=0.7)
        ax.plot(*np.r_[tr(p["sew"]), tr(p["sew"][:1])].T, color="#d0342c", lw=0.5, ls="--")
        for name, a, b, t in p["notches"]:
            q = tr([a, b]); ax.plot(q[:, 0], q[:, 1], "k", lw=0.8)
        mn = tr(p["cut"]).min(0); mx = tr(p["cut"]).max(0)
        ax.text(mn[0], mx[1] + 6, p["code"], fontsize=8, weight="bold", color="black" if p["status"] == "ok" else "firebrick")
    ax.set_aspect("equal"); ax.set_title("Pattern layout (mm)"); plt.savefig(path, dpi=80, bbox_inches="tight"); plt.close(fig)
