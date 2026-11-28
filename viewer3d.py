"""Embedded 3D viewer for tkinter (OpenGL via pyopengltk).

Mouse: left-drag rotate (turntable, Z up) | right/middle-drag pan | wheel zoom | click pick.
Items: dict(id, tris (N,3,3) mm, color (r,g,b), alpha, edges [polyline (M,3)])
"""
import math
import tkinter as tk
import numpy as np

try:
    from OpenGL import GL
    from pyopengltk import OpenGLFrame
    GL_OK = True
except Exception as _e:          # library missing -> the app shows a message instead
    GL_OK = False
    OpenGLFrame = tk.Frame
    _GL_ERR = str(_e)


class _Item:
    def __init__(self, d):
        self.id = d["id"]
        t = np.asarray(d["tris"], np.float32).reshape(-1, 3, 3)
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
        self.v = np.ascontiguousarray(t.reshape(-1, 3))
        self.n = np.ascontiguousarray(np.repeat(n, 3, axis=0).astype(np.float32))
        segs = []
        for e in d.get("edges", []):
            e = np.asarray(e, np.float32)
            if len(e) > 1:
                segs.append(np.stack([e[:-1], e[1:]], 1).reshape(-1, 3))
        self.e = np.ascontiguousarray(np.vstack(segs)) if segs else np.zeros((0, 3), np.float32)
        self.color = tuple(d.get("color", (0.7, 0.7, 0.7)))
        self.alpha = float(d.get("alpha", 1.0))
        self.visible = True
        pts = self.v if len(self.v) else self.e
        if len(pts):
            self.lo, self.hi = pts.min(0), pts.max(0)
        else:
            self.lo = self.hi = np.zeros(3, np.float32)


class Viewer3D(OpenGLFrame):
    BG = (0.93, 0.94, 0.96)
    HILITE = (1.0, 0.82, 0.1)

    def __init__(self, master, on_pick=None, **kw):
        super().__init__(master, **kw)
        self.items = []
        self.on_pick = on_pick
        self.selected = None
        self.show_edges = True
        self.yaw, self.pitch = 40.0, 22.0
        self.scale, self.pan = 500.0, np.zeros(2)
        self.center = np.zeros(3)
        self.width = self.height = 1
        self.failed = None
        self._drag = None
        self._ready = False
        if GL_OK:
            self.bind("<ButtonPress-1>", lambda e: self._press(e, "rot"))
            self.bind("<ButtonPress-2>", lambda e: self._press(e, "pan"))
            self.bind("<ButtonPress-3>", lambda e: self._press(e, "pan"))
            for b in (1, 2, 3):
                self.bind(f"<B{b}-Motion>", self._motion)
                self.bind(f"<ButtonRelease-{b}>", self._release)
            self.bind("<MouseWheel>", lambda e: self._zoom(e, 1 if e.delta > 0 else -1))
            self.bind("<Button-4>", lambda e: self._zoom(e, 1))
            self.bind("<Button-5>", lambda e: self._zoom(e, -1))

    # ------------------------------------------------------------------ context
    def tkMap(self, evt):
        try:
            super().tkMap(evt)
            self._ready = True
        except Exception as ex:          # no usable OpenGL driver
            self.failed = str(ex)
            self.context_created = True
            tk.Label(self, text=f"3D 표시를 사용할 수 없습니다 (OpenGL).\n그래픽 드라이버를 확인하세요.\n\n{ex}",
                     bg="#eeeeee", justify="center").place(relx=0.5, rely=0.5, anchor="center")

    def tkResize(self, evt):
        if self.failed: return
        try:
            super().tkResize(evt)
        except Exception:
            pass

    def tkExpose(self, evt):
        if self.failed or not self._ready: return
        super().tkExpose(evt)

    def initgl(self):
        GL.glClearColor(*self.BG, 1.0)
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glEnable(GL.GL_LIGHTING); GL.glEnable(GL.GL_LIGHT0)
        GL.glLightModeli(GL.GL_LIGHT_MODEL_TWO_SIDE, GL.GL_TRUE)
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, (0.75, 0.75, 0.75, 1))
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, (0.35, 0.35, 0.35, 1))
        GL.glEnable(GL.GL_COLOR_MATERIAL)
        GL.glColorMaterial(GL.GL_FRONT_AND_BACK, GL.GL_AMBIENT_AND_DIFFUSE)
        GL.glEnable(GL.GL_NORMALIZE)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glEnable(GL.GL_LINE_SMOOTH)

    # ------------------------------------------------------------------ scene
    def set_scene(self, items, fit=True):
        self.items = [_Item(d) for d in items]
        self.selected = None
        if fit: self.fit()
        self.refresh()

    def set_visible(self, pred):
        for it in self.items: it.visible = bool(pred(it.id))
        self.refresh()

    def highlight(self, item_id):
        self.selected = item_id; self.refresh()

    def fit(self):
        vis = [it for it in self.items if it.visible] or self.items
        if not vis: return
        lo = np.min([it.lo for it in vis], 0); hi = np.max([it.hi for it in vis], 0)
        self.center = (lo + hi) / 2; self.pan[:] = 0
        self.scale = max(float(np.linalg.norm(hi - lo)) * 0.42, 1.0)
        self.refresh()

    def view(self, name):
        # name = direction the viewer looks FROM (car body axes: front of a seat usually faces -X)
        presets = {"iso": (40, 22), "x+": (-90, 0), "x-": (90, 0), "y+": (180, 0), "y-": (0, 0), "z+": (0, 90)}
        self.yaw, self.pitch = presets[name]; self.pan[:] = 0; self.refresh()

    def refresh(self):
        if GL_OK and self._ready and not self.failed:
            try:
                self._display()
            except Exception:
                pass

    # ------------------------------------------------------------------ drawing
    def _camera(self):
        w, h = max(self.width, 1), max(self.height, 1); a = w / h; s = self.scale
        GL.glViewport(0, 0, w, h)
        GL.glMatrixMode(GL.GL_PROJECTION); GL.glLoadIdentity()
        GL.glOrtho(-s * a, s * a, -s, s, -1e5, 1e5)
        GL.glMatrixMode(GL.GL_MODELVIEW); GL.glLoadIdentity()
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_POSITION, (0.3, 0.5, 1.0, 0.0))      # headlight
        GL.glTranslatef(self.pan[0], self.pan[1], 0)
        GL.glRotatef(self.pitch - 90.0, 1, 0, 0)
        GL.glRotatef(self.yaw, 0, 0, 1)
        GL.glTranslatef(*(-self.center))

    def _draw_items(self, items, pick=False):
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        if not pick: GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
        for k, it in items:
            if len(it.v) == 0:
                continue
            if pick:
                GL.glColor3ub((k + 1) & 255, ((k + 1) >> 8) & 255, 0)
            else:
                c = self.HILITE if it.id == self.selected else it.color
                GL.glColor4f(*c, 1.0 if it.id == self.selected else it.alpha)
                GL.glNormalPointer(GL.GL_FLOAT, 0, it.n)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, it.v)
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(it.v))
        GL.glDisableClientState(GL.GL_NORMAL_ARRAY); GL.glDisableClientState(GL.GL_VERTEX_ARRAY)

    def redraw(self):
        if self.failed: return
        GL.glClearColor(*self.BG, 1.0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        self._camera()
        vis = [(k, it) for k, it in enumerate(self.items) if it.visible]
        opaque = [x for x in vis if x[1].alpha >= 0.99 or x[1].id == self.selected]
        trans = [x for x in vis if not (x[1].alpha >= 0.99 or x[1].id == self.selected)]
        GL.glEnable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_POLYGON_OFFSET_FILL); GL.glPolygonOffset(1.0, 1.0)
        self._draw_items(opaque)
        if trans:
            GL.glEnable(GL.GL_BLEND); GL.glDepthMask(GL.GL_FALSE)
            self._draw_items(trans)
            GL.glDepthMask(GL.GL_TRUE); GL.glDisable(GL.GL_BLEND)
        GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        if self.show_edges:
            GL.glDisable(GL.GL_LIGHTING); GL.glLineWidth(1.0)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            for _, it in vis:
                if len(it.e) == 0: continue
                GL.glColor4f(0.15, 0.15, 0.2, 1.0 if it.alpha >= 0.99 else 0.35)
                if it.alpha < 0.99: GL.glEnable(GL.GL_BLEND)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, it.e)
                GL.glDrawArrays(GL.GL_LINES, 0, len(it.e))
                GL.glDisable(GL.GL_BLEND)
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        self._axes()

    def _axes(self):
        """Small XYZ triad in the lower-left corner."""
        w, h = max(self.width, 1), max(self.height, 1)
        GL.glDisable(GL.GL_LIGHTING); GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glViewport(0, 0, 90, 90)
        GL.glMatrixMode(GL.GL_PROJECTION); GL.glLoadIdentity(); GL.glOrtho(-1.4, 1.4, -1.4, 1.4, -5, 5)
        GL.glMatrixMode(GL.GL_MODELVIEW); GL.glLoadIdentity()
        GL.glRotatef(self.pitch - 90.0, 1, 0, 0); GL.glRotatef(self.yaw, 0, 0, 1)
        GL.glLineWidth(2.5); GL.glBegin(GL.GL_LINES)
        for c, d in (((0.85, 0.15, 0.15), (1, 0, 0)), ((0.1, 0.6, 0.15), (0, 1, 0)), ((0.15, 0.3, 0.9), (0, 0, 1))):
            GL.glColor3f(*c); GL.glVertex3f(0, 0, 0); GL.glVertex3f(*d)
        GL.glEnd(); GL.glLineWidth(1.0)
        GL.glEnable(GL.GL_DEPTH_TEST); GL.glViewport(0, 0, w, h)

    # ------------------------------------------------------------------ picking
    def pick(self, x, y):
        if not self.items or self.failed: return None
        self.tkMakeCurrent()
        GL.glDisable(GL.GL_LIGHTING); GL.glDisable(GL.GL_BLEND); GL.glDisable(GL.GL_LINE_SMOOTH)
        GL.glClearColor(0, 0, 0, 1); GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        self._camera()
        self._draw_items([(k, it) for k, it in enumerate(self.items) if it.visible], pick=True)
        GL.glFinish()
        px = GL.glReadPixels(int(x), int(self.height - y - 1), 1, 1, GL.GL_RGB, GL.GL_UNSIGNED_BYTE)
        px = np.frombuffer(px, np.uint8) if not isinstance(px, np.ndarray) else px.ravel()
        GL.glEnable(GL.GL_LINE_SMOOTH)
        k = int(px[0]) + (int(px[1]) << 8) - 1
        self.refresh()
        return self.items[k].id if 0 <= k < len(self.items) else None

    # ------------------------------------------------------------------ mouse
    def _press(self, e, mode):
        self._drag = (mode, e.x, e.y, e.x, e.y)

    def _motion(self, e):
        if not self._drag: return
        mode, x0, y0, lx, ly = self._drag
        dx, dy = e.x - lx, e.y - ly
        if mode == "rot":
            self.yaw += dx * 0.4; self.pitch = max(-90.0, min(90.0, self.pitch + dy * 0.4))
        else:
            k = 2 * self.scale / max(self.height, 1)
            self.pan += (dx * k, -dy * k)
        self._drag = (mode, x0, y0, e.x, e.y)
        self.refresh()

    def _release(self, e):
        if self._drag and self._drag[0] == "rot" and abs(e.x - self._drag[1]) + abs(e.y - self._drag[2]) < 4:
            hit = self.pick(e.x, e.y)
            self.selected = hit; self.refresh()
            if self.on_pick: self.on_pick(hit)
        self._drag = None

    def _zoom(self, e, step):
        f = 0.85 if step > 0 else 1 / 0.85
        # keep the point under the mouse fixed
        k = 2 * self.scale / max(self.height, 1)
        mx = (e.x - self.width / 2) * k; my = -(e.y - self.height / 2) * k
        self.pan = np.array([mx, my]) + (self.pan - [mx, my]) * f
        self.scale *= f
        self.refresh()
