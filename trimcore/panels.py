"""Propose trim panels from CAD faces.

Neighbouring visible faces are merged (smoothest shared edge first) when
  * the shared edge is smooth (dihedral <= limits['dihedral'] deg), and
  * the merged piece is still one disk and flattens within the strain limits.
Otherwise the shared edge is kept as a seam. Very small faces are absorbed into a
neighbour only when that does not spoil its flattening.
"""
from collections import defaultdict, Counter
import numpy as np
from .flatten_core import arap, strain, boundary_loop

DEFAULT_LIMITS = dict(dihedral=20.0, mean=1.5, p95=5.0, perim=1.5)   # deg, %, %, %
TINY_CM2 = 2.0
FRAGMENT_CM2 = 5.0
NARROW_MM = 20.0


def weld(body, fids):
    """Weld the tessellations of faces fids of a body. Returns V, T, face-label per triangle, vertex keys."""
    key = {}; V = []; T = []; lab = []
    for fi in fids:
        P, Tf = body.faces[fi]
        ids = []
        for p in P:
            k = tuple(np.round(p, 3))
            if k not in key:
                key[k] = len(V); V.append(p)
            ids.append(key[k])
        ids = np.array(ids)
        for t in Tf:
            tt = ids[t]
            if len(set(tt)) == 3:
                T.append(tt); lab.append(fi)
    V = np.array(V)
    return V, np.array(T, np.int64), np.array(lab), [tuple(np.round(v, 3)) for v in V]


def _adjacency(V, T, lab):
    n = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    em = defaultdict(list)
    for ti, t in enumerate(T):
        for i in range(3):
            a, b = t[i], t[(i + 1) % 3]
            em[(min(a, b), max(a, b))].append(ti)
    adj = defaultdict(lambda: [0.0, 0.0])
    for (a, b), ts in em.items():
        if len(ts) != 2 or lab[ts[0]] == lab[ts[1]]:
            continue
        fa, fb = sorted((int(lab[ts[0]]), int(lab[ts[1]])))
        L = np.linalg.norm(V[a] - V[b])
        ang = np.degrees(np.arccos(np.clip(np.dot(n[ts[0]], n[ts[1]]), -1, 1)))
        adj[(fa, fb)][0] += L; adj[(fa, fb)][1] += L * ang
    return {k: (v[0], v[1] / v[0]) for k, v in adj.items()}


def evaluate(body, fids, iters=150):
    """Flatten the union of faces; None if it is not a single disk."""
    V, T, _, _ = weld(body, fids)
    if len(T) < 2:
        return None
    c = Counter()
    for t in T:
        for i in range(3):
            a, b = t[i], t[(i + 1) % 3]
            c[(min(a, b), max(a, b))] += 1
    if any(v > 2 for v in c.values()):
        return None
    bnd = [k for k, v in c.items() if v == 1]
    loop = boundary_loop(T)
    if not bnd or len(loop) != len(bnd):
        return None
    uv = arap(V, T, iters=iters)
    e = np.abs(strain(V, T, uv))
    per = lambda X: np.linalg.norm(X[np.roll(loop, -1)] - X[loop], axis=1).sum()
    area = float(np.linalg.norm(np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]]), axis=1).sum() / 2 / 100)
    return dict(mean=float(e.mean() * 100), p95=float(np.percentile(e, 95) * 100),
                perim=float((per(uv) / per(V) - 1) * 100), perim3d=float(per(V)), area=area)


def _face_area(body, fi):
    P, T = body.faces[fi]
    return float(np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1).sum() / 200)


def propose(model, trim_ids, roles, codes, limits=None, log=print):
    L = dict(DEFAULT_LIMITS, **(limits or {}))
    panels = []
    for bi in trim_ids:
        body = model.bodies[bi]
        vis = [fi for fi in range(len(body.faces)) if roles.get((bi, fi)) == "visible"]
        if not vis:
            log(f"  body {bi}: no visible faces"); continue
        V, T, lab, _ = weld(body, vis)
        adj = _adjacency(V, T, lab)
        area = {fi: _face_area(body, fi) for fi in vis}
        group = {fi: {fi} for fi in vis}; owner = {fi: fi for fi in vis}

        def join(a, b):
            ra, rb = owner[a], owner[b]
            if ra == rb: return
            group[ra] |= group.pop(rb)
            for f in group[ra]: owner[f] = ra

        # 1) tiny faces
        for fi in sorted(vis, key=lambda f: area[f]):
            if area[fi] >= TINY_CM2: continue
            nb = sorted([(Lg, (b if a == fi else a)) for (a, b), (Lg, _) in adj.items() if fi in (a, b)], reverse=True)
            for _, g in nb:
                if area[g] < TINY_CM2: continue
                base = evaluate(body, sorted(group[owner[g]]))
                r = evaluate(body, sorted(group[owner[g]] | group[owner[fi]]))
                if base and r and r["mean"] <= base["mean"] + 0.2 and r["p95"] <= base["p95"] + 1.0:
                    join(g, fi); break
        # 2) greedy merge
        for (a, b), (Lg, ang) in sorted(adj.items(), key=lambda kv: kv[1][1]):
            if owner[a] == owner[b] or ang > L["dihedral"]:
                continue
            r = evaluate(body, sorted(group[owner[a]] | group[owner[b]]))
            if r and r["mean"] <= L["mean"] and r["p95"] <= L["p95"] and abs(r["perim"]) <= L["perim"]:
                join(a, b)
        # 3) results
        ordered = sorted(group.values(), key=lambda fs: -sum(area[f] for f in fs))
        for k, fs in enumerate(ordered, 1):
            r = evaluate(body, sorted(fs), iters=200)
            if r is None:
                status = "not a disk: check faces"
                r = dict(mean=float("nan"), p95=float("nan"), perim=float("nan"), perim3d=float("nan"),
                         area=sum(area[f] for f in fs))
            else:
                width = 2 * r["area"] * 100 / max(r["perim3d"], 1e-9)
                r["mean_width_mm"] = width
                if r["area"] < FRAGMENT_CM2: status = "fragment"
                elif r["mean"] > L["mean"] or r["p95"] > L["p95"] or abs(r["perim"]) > L["perim"]:
                    status = "over limit: dart/split or material stretch"
                elif width < NARROW_MM: status = "narrow strip: edge radius or piping - decide manually"
                else: status = "ok"
            panels.append(dict(body=bi, code=f"{codes[bi]}-P{k}", faces=sorted(int(f) for f in fs), status=status,
                               **{kk: (round(v, 3) if isinstance(v, float) else v) for kk, v in r.items()}))
        log(f"  body {bi} ({codes[bi]}): {len(vis)} visible faces -> {len(ordered)} panels")
    return panels, L
