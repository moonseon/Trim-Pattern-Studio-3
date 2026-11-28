"""Own ARAP flattening engine (local-global), numpy/scipy only.

Kept independent of libigl's ARAP so it can later take material stretch
(anisotropic target metric) and grain direction.
"""
import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla


def _local_frames(V, F):
    """Each 3D triangle isometrically placed in its own 2D frame."""
    p0, p1, p2 = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    e1 = p1 - p0
    e2 = p2 - p0
    x = e1 / np.linalg.norm(e1, axis=1)[:, None]
    n = np.cross(e1, e2)
    n /= np.linalg.norm(n, axis=1)[:, None]
    y = np.cross(n, x)
    X = np.zeros((len(F), 3, 2))
    X[:, 1, 0] = np.linalg.norm(e1, axis=1)
    X[:, 2, 0] = (e2 * x).sum(1)
    X[:, 2, 1] = (e2 * y).sum(1)
    return X


def _cot_weights(X):
    """Cotangent of the angle opposite each edge (i, i+1) of every triangle, clamped."""
    W = np.zeros((len(X), 3))
    for i in range(3):
        a, b, c = X[:, i], X[:, (i + 1) % 3], X[:, (i + 2) % 3]
        u, v = a - c, b - c
        cross = np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
        W[:, i] = (u * v).sum(1) / np.maximum(cross, 1e-12)
    return np.clip(W, 1e-3, 1e3)   # keep the system positive definite on needle triangles


def lscm_init(V, F):
    """Conformal (LSCM) start, rescaled to true size; falls back to plane projection."""
    try:
        import igl
        b = boundary_loop(F)
        if len(b) > 2:
            pin = np.array([b[0], b[len(b) // 2]], dtype=np.int64)
            uv, _ = igl.lscm(np.asarray(V, float), np.asarray(F, np.int64), pin, np.array([[0., 0.], [1., 0.]]))
            if np.all(np.isfinite(uv)):
                s = edge_lengths(V, F).sum() / max(edge_lengths(uv, F).sum(), 1e-12)
                return uv * s
    except Exception:
        pass
    c = V.mean(0)
    _, _, vt = np.linalg.svd(V - c, full_matrices=False)
    return (V - c) @ vt[:2].T


def arap(V, F, iters=60, uv=None, tol=1e-7):
    V = np.asarray(V, float)
    F = np.asarray(F, np.int64)
    n = len(V)
    X = _local_frames(V, F)
    W = _cot_weights(X)
    if uv is None:
        uv = lscm_init(V, F)
    # global matrix (pin vertex 0 for translation)
    rows, cols, vals = [], [], []
    for i in range(3):
        a, b, w = F[:, i], F[:, (i + 1) % 3], W[:, i]
        rows += [a, b, a, b]
        cols += [a, b, b, a]
        vals += [w, w, -w, -w]
    L = sp.csr_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n))
    L = L + sp.csr_matrix(([1e8], ([0], [0])), shape=(n, n))
    solve = spla.factorized(L.tocsc())
    anchor = uv[0].copy()
    prev = np.inf
    for _ in range(iters):
        # local step: best rotation per triangle
        R = np.zeros((len(F), 2, 2))
        S = np.zeros((len(F), 2, 2))
        for i in range(3):
            j = (i + 1) % 3
            du = uv[F[:, i]] - uv[F[:, j]]
            dx = X[:, i] - X[:, j]
            S += W[:, i][:, None, None] * np.einsum('ni,nj->nij', du, dx)
        U, _, Vt = np.linalg.svd(S)
        D = np.ones((len(F), 2))
        D[:, 1] = np.sign(np.linalg.det(U @ Vt))
        R = U @ (D[:, :, None] * Vt)
        # global step
        rhs = np.zeros((n, 2))
        for i in range(3):
            j = (i + 1) % 3
            dx = X[:, i] - X[:, j]
            t = W[:, i][:, None] * np.einsum('nij,nj->ni', R, dx)
            np.add.at(rhs, F[:, i], t)
            np.add.at(rhs, F[:, j], -t)
        rhs[0] += 1e8 * anchor
        uv = np.column_stack([solve(rhs[:, 0]), solve(rhs[:, 1])])
        e = energy(V, F, uv)
        if abs(prev - e) < tol * max(e, 1e-12):
            break
        prev = e
    return uv


def edge_lengths(P, F):
    return np.stack([np.linalg.norm(P[F[:, (i + 1) % 3]] - P[F[:, i]], axis=1) for i in range(3)], 1)


def energy(V, F, uv):
    return float(((edge_lengths(uv, F) - edge_lengths(V, F)) ** 2).sum())


def strain(V, F, uv):
    l3, l2 = edge_lengths(V, F), edge_lengths(uv, F)
    return (l2 - l3) / np.maximum(l3, 1e-12)


def boundary_loop(F):
    from collections import Counter
    c = Counter()
    for f in F:
        for i in range(3):
            a, b = f[i], f[(i + 1) % 3]
            c[(min(a, b), max(a, b))] += 1
    nxt = {}
    for f in F:
        for i in range(3):
            a, b = f[i], f[(i + 1) % 3]
            if c[(min(a, b), max(a, b))] == 1:
                nxt[a] = b
    if not nxt:
        return []
    start = next(iter(nxt))
    loop = [start]
    while nxt.get(loop[-1]) is not None and nxt[loop[-1]] != start and len(loop) <= len(nxt):
        loop.append(nxt[loop[-1]])
    return loop
