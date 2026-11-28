"""Finished 2D pattern pieces: sew line, cut line (+seam allowance), matching notches, grainline.
Also measures every seam shared by two panels of the same body (3D vs both 2D lengths)."""
import numpy as np
from shapely.geometry import Polygon, LineString
from .flatten_core import arap, strain, boundary_loop
from .panels import weld


def _signed_area(poly):
    x, y = poly[:, 0], poly[:, 1]
    return 0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)


def _outward_normals(poly):
    ep = poly - np.roll(poly, 1, axis=0); en = np.roll(poly, -1, axis=0) - poly
    n = np.stack([ep[:, 1], -ep[:, 0]], 1) / np.maximum(np.linalg.norm(ep, axis=1), 1e-9)[:, None] \
        + np.stack([en[:, 1], -en[:, 0]], 1) / np.maximum(np.linalg.norm(en, axis=1), 1e-9)[:, None]
    return n / np.maximum(np.linalg.norm(n, axis=1), 1e-9)[:, None]


def _runs(mask):
    n = len(mask)
    if mask.all(): return [list(range(n))]
    start = int(np.argmin(mask)); out, cur = [], []
    for k in range(1, n + 1):
        i = (start + k) % n
        if mask[i]: cur.append(i)
        elif cur: out.append(cur); cur = []
    if cur: out.append(cur)
    return out


def build(model, panels, sa=10.0, notch_len=5.0, notch_step=120.0, iters=200, log=print):
    work = [dict(p) for p in panels if p["status"] != "fragment" and not p["status"].startswith("not a disk")]
    for p in work:
        body = model.bodies[p["body"]]
        V, T, _, keys = weld(body, p["faces"])
        uv = arap(V, T, iters=iters)
        a = uv[T]
        s = (a[:, 1, 0] - a[:, 0, 0]) * (a[:, 2, 1] - a[:, 0, 1]) - (a[:, 2, 0] - a[:, 0, 0]) * (a[:, 1, 1] - a[:, 0, 1])
        if (s < 0).sum() > len(s) / 2:
            uv[:, 0] *= -1                                  # face side up, never mirrored
        c = uv - uv.mean(0); _, _, vt = np.linalg.svd(c, full_matrices=False)
        R = vt if np.linalg.det(vt) > 0 else np.diag([1, -1]) @ vt
        uv = c @ R.T                                        # principal axis horizontal
        loop = boundary_loop(T); sew = uv[loop]
        if _signed_area(sew) < 0:
            loop = loop[::-1]; sew = sew[::-1]
        p.update(V=V, T=T, uv=uv, loop=loop, sew=sew, keys=keys, notch=[],
                 bkey={keys[v]: i for i, v in enumerate(loop)}, strain_e=strain(V, T, uv))

    seams, nid = [], 0
    for i, A in enumerate(work):
        for B in work[i + 1:]:
            if A["body"] != B["body"]: continue
            shared = set(A["bkey"]) & set(B["bkey"])
            if len(shared) < 3: continue
            mask = np.array([A["keys"][v] in shared for v in A["loop"]])
            for r in _runs(mask):
                if len(r) < 3: continue
                ka = [A["keys"][A["loop"][j]] for j in r]
                P3 = np.array(ka); s3 = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P3, axis=0), axis=1))]; tot = s3[-1]
                a2 = A["sew"][r]; b2 = np.array([B["sew"][B["bkey"][k]] for k in ka])
                La = np.linalg.norm(np.diff(a2, axis=0), axis=1).sum(); Lb = np.linalg.norm(np.diff(b2, axis=0), axis=1).sum()
                pos = sorted({tot / 2} | {d for d in np.arange(notch_step, tot, notch_step) if 25 < d < tot - 25})
                ids = []
                for d in pos:
                    j = int(np.argmin(np.abs(s3 - d))); nid += 1; ids.append(nid)
                    A["notch"].append((nid, r[j])); B["notch"].append((nid, B["bkey"][ka[j]]))
                seams.append(dict(a=A["code"], b=B["code"], len3d=round(float(tot), 2), len_a=round(float(La), 2),
                                  len_b=round(float(Lb), 2), diff_mm=round(float(La - Lb), 2),
                                  diff_pct=round(float((La - Lb) / max(tot, 1e-9) * 100), 2), notches=ids))

    pieces = []
    for p in work:
        sew = p["sew"]
        cutp = Polygon(sew).buffer(sa, join_style=2, mitre_limit=2.0)
        cut = np.array(cutp.exterior.coords)
        nrm = _outward_normals(sew)
        nl = [(f"N{n}", sew[i] + nrm[i] * sa, sew[i] + nrm[i] * (sa - notch_len), sew[i] + nrm[i] * (sa + 4)) for n, i in p["notch"]]
        pieces.append(dict(code=p["code"], body=p["body"], cut=cut, sew=sew, notches=nl,
                           grain=min(0.5 * (cut[:, 0].max() - cut[:, 0].min()), 150.0),
                           area=p["area"], strain=p["mean"], status=p["status"],
                           sew_len=float(LineString(np.r_[sew, sew[:1]]).length), cut_len=float(cutp.exterior.length),
                           uv=p["uv"], T=p["T"], strain_e=p["strain_e"]))
    log(f"  pieces {len(pieces)}, shared seams {len(seams)}, notches {nid}")
    return pieces, seams
