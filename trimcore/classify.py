"""Rule-based suggestions (no AI):
* which bodies are trim (pads / covers) and which are structure (shell, rails, frame)
* for each trim body, which faces are visible (covered by trim), back (on the structure) or contact (hidden by a neighbour)

Trim rule, measured by ray casting along outward normals:
    share of the body's surface that faces another body within RAY_MM
    TRIM_MIN <= share <= TRIM_MAX  -> trim (one side sits on something, the other side is free)
    share > TRIM_MAX               -> structure wrapped by / coincident with other parts (e.g. shell)
    share < TRIM_MIN               -> free-standing structure (e.g. rails)
"""
import numpy as np
import trimesh

RAY_MM = 40.0
TRIM_MIN, TRIM_MAX = 0.25, 0.75
FACE_HIT = 0.60


def _mesh(model, ids):
    Ps, Ts, off = [], [], 0
    for bi in ids:
        for P, T in model.bodies[bi].faces:
            Ps.append(P); Ts.append(T + off); off += len(P)
    if not Ps:
        return None
    return trimesh.Trimesh(np.vstack(Ps), np.vstack(Ts), process=False)


def _hit_share(m, target, ray_mm=RAY_MM):
    """Area share of mesh m whose outward normal ray hits target within ray_mm; also per-triangle hit mask."""
    if target is None or len(m.faces) == 0:
        return 0.0, np.zeros(len(m.faces), bool)
    n = m.face_normals
    o = m.triangles_center + n * 0.5
    loc, idx, _ = target.ray.intersects_location(o, n, multiple_hits=False)
    d = np.full(len(o), np.inf)
    if len(idx):
        d[idx] = np.linalg.norm(loc - o[idx], axis=1)
    hit = d < ray_mm
    ar = m.area_faces
    return float((ar * hit).sum() / max(ar.sum(), 1e-12)), hit


def suggest_trim(model, log=print):
    """Return list of dicts per body: share, suggested (bool), reason."""
    out = []
    n = len(model.bodies)
    for b in model.bodies:
        m = _mesh(model, [b.index])
        others = _mesh(model, [i for i in range(n) if i != b.index])
        share, _ = _hit_share(m, others)
        if share > TRIM_MAX:
            sug, why = False, "structure (mostly covered by / coincident with other parts)"
        elif share < TRIM_MIN:
            sug, why = False, "structure (free-standing, nothing underneath)"
        else:
            sug, why = True, "trim (one side sits on another part)"
        out.append(dict(index=b.index, share=share, suggested=sug, reason=why))
        log(f"  body {b.index}: {b.kind:5s} faces {len(b.faces):3d}  on-other {share * 100:5.1f}%  -> {why}")
    return out


def face_roles(model, trim_ids, log=print):
    """dict (body, face) -> 'visible' | 'back' | 'contact' for every face of the trim bodies."""
    trim_ids = list(trim_ids)
    struct = _mesh(model, [b.index for b in model.bodies if b.index not in trim_ids])
    roles = {}
    for bi in trim_ids:
        other = _mesh(model, [t for t in trim_ids if t != bi])
        for fi, (P, T) in enumerate(model.bodies[bi].faces):
            m = trimesh.Trimesh(P, T, process=False)
            fs, _ = _hit_share(m, struct)
            fo, _ = _hit_share(m, other)
            role = "back" if fs > FACE_HIT else ("contact" if fo > FACE_HIT else "visible")
            roles[(bi, fi)] = role
        cnt = {r: sum(1 for (b, _), v in roles.items() if b == bi and v == r) for r in ("visible", "back", "contact")}
        log(f"  body {bi}: visible {cnt['visible']}, back {cnt['back']}, contact {cnt['contact']}")
    return roles
