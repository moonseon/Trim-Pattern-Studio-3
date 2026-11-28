"""STEP reading and tessellation (OpenCASCADE via the OCP bindings).

A *body* is a solid, or a shell that is not part of any solid (open surface model).
Every body keeps its CAD faces separately: faces[i] = (P [n x 3] mm, T [m x 3] int).
"""
from dataclasses import dataclass, field
import numpy as np

from OCP.STEPControl import STEPControl_Reader
from OCP.IFSelect import IFSelect_RetDone
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import (TopAbs_SOLID, TopAbs_SHELL, TopAbs_FACE, TopAbs_EDGE,
                        TopAbs_FORWARD, TopAbs_REVERSED)
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRep import BRep_Tool
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.GCPnts import GCPnts_UniformAbscissa


# ---------------------------------------------------------------- version compatibility (OCP 7.x / 8.x)
def _cast(fn_name, shape):
    f = getattr(TopoDS, fn_name, None) or getattr(TopoDS, fn_name + "_s")
    return f(shape)


def shape_key(s):
    """Identity of a sub-shape, independent of orientation."""
    s = s.Oriented(TopAbs_FORWARD)
    if hasattr(s, "HashCode"):
        return (s.HashCode(2 ** 31 - 1), id(s.TShape()) if hasattr(s, "TShape") else 0)
    return hash(s)


def _iter(shape, kind):
    e = TopExp_Explorer(shape, kind)
    while e.More():
        yield e.Current()
        e.Next()


@dataclass
class Body:
    index: int
    kind: str                       # 'SOLID' or 'SHELL'
    faces: list                     # [(P, T)]
    face_types: list                # surface type names
    edges: list = field(default_factory=list)   # sampled polylines, for drawing

    @property
    def points(self):
        return np.vstack([P for P, _ in self.faces]) if self.faces else np.zeros((0, 3))

    @property
    def size(self):
        P = self.points
        return (P.max(0) - P.min(0)) if len(P) else np.zeros(3)

    @property
    def area_cm2(self):
        a = 0.0
        for P, T in self.faces:
            a += np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1).sum() / 2
        return a / 100.0


@dataclass
class Model:
    path: str
    bodies: list


def load_step(path, deflection=1.0, angle=0.3, edge_step=5.0, log=print):
    r = STEPControl_Reader()
    if r.ReadFile(str(path)) != IFSelect_RetDone:
        raise RuntimeError(f"Cannot read STEP file: {path}")
    r.TransferRoots()
    shape = r.OneShape()
    log(f"STEP read: {path}")
    BRepMesh_IncrementalMesh(shape, deflection, False, angle, True)

    shapes = [("SOLID", s) for s in _iter(shape, TopAbs_SOLID)]
    inside = {shape_key(sh) for _, s in shapes for sh in _iter(s, TopAbs_SHELL)}
    shapes += [("SHELL", sh) for sh in _iter(shape, TopAbs_SHELL) if shape_key(sh) not in inside]

    bodies = []
    for bi, (kind, s) in enumerate(shapes):
        faces, types = [], []
        for f in _iter(s, TopAbs_FACE):
            fc = _cast("Face", f)
            loc = TopLoc_Location()
            tri = BRep_Tool.Triangulation_s(fc, loc)
            if tri is None:
                continue
            tr = loc.Transformation()
            P = np.array([[q.X(), q.Y(), q.Z()] for q in
                          (tri.Node(i).Transformed(tr) for i in range(1, tri.NbNodes() + 1))])
            T = np.array([list(tri.Triangle(i).Get()) for i in range(1, tri.NbTriangles() + 1)], dtype=np.int64) - 1
            if f.Orientation() == TopAbs_REVERSED:
                T = T[:, [0, 2, 1]]
            faces.append((P, T))
            types.append(str(BRepAdaptor_Surface(fc).GetType()).split("_")[-1])
        edges = []
        for e in _iter(s, TopAbs_EDGE):
            try:
                c = BRepAdaptor_Curve(_cast("Edge", e))
                a = GCPnts_UniformAbscissa(c, edge_step)
                n = a.NbPoints() if a.IsDone() else 0
                pts = [c.Value(a.Parameter(i)) for i in range(1, n + 1)] if n > 1 else \
                      [c.Value(c.FirstParameter()), c.Value(c.LastParameter())]
                edges.append(np.array([[p.X(), p.Y(), p.Z()] for p in pts]))
            except Exception:
                pass
        if faces:
            bodies.append(Body(len(bodies), kind, faces, types, edges))
    log(f"bodies found: {len(bodies)}  ({sum(b.kind == 'SOLID' for b in bodies)} solids, "
        f"{sum(b.kind == 'SHELL' for b in bodies)} open shells)")
    return Model(str(path), bodies)
