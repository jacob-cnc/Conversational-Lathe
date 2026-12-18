"""Thread sections in the section view (Preview D). Display only.

Replaces the "approximate target" hatch over a resolved thread with its axial
section (``threads.section``): teeth in the finished-part fill, the cut
grooves between them, and the finished boundary as a line. The opposite half
is drawn at theta = pi, so a single start shows its half-pitch stagger and
two starts align; it is never a reflection of the drawn half.

Grooves are painted as declared stock while the shown stage's incoming
material still fills them (no threading pass has cut them yet), otherwise as
empty space. Overcut and the other zones stay on top or untouched.

Display modes (rev 5.2 §F 4), ``ThreadLayer.mode``:

* ``target``  the designed thread, labelled *Target* (the default);
* ``stock``   the simulated removal at the playback cursor only: no analytic
  teeth and no hatch over the thread band (R9-Q5: no dominant hatch marks);
  the planar-model limitation is a subtle muted label, so no helical flank
  is implied cut to size;
* ``overlay`` the stock at the cursor with a thin contrasting (accent)
  outline of the target on top, same muted limitation cue.

Provisional phase and missing tool dimensions stay labelled in every mode,
at every zoom, without interrupting playback.

Level of detail: below ``LOD_OFF_PX`` pixels per pitch the teeth blend into
a band between two clean crest and root outlines; detail returns above
``LOD_ON_PX`` (hysteresis, so zooming near the threshold does not flicker).
Geometry stays analytic at every zoom; only the drawing changes.
"""

from __future__ import annotations

from typing import List, Optional

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QBrush, QColor, QPainterPath, QPen

from ..threads.section import ThreadSection, caps_for, resolve_all
from . import theme

LOD_OFF_PX = 3.0
LOD_ON_PX = 5.0
CUE_PX = 12.0          # the "Phase illustrative" cue only once the teeth are legible
MODES = ("target", "stock", "overlay")
MODE_LABELS = {"target": "Target", "stock": "Stock at cursor", "overlay": "Overlay"}
STOCK_NOTE = "Stock at cursor · planar sweep, helical flanks per start not modelled"
Z_TEETH, Z_GROOVES, Z_LINE = -11.47, -11.46, -10.9     # zones: approx -11.5, overcut -11.4


def _pt(p) -> QPointF:
    return QPointF(p[0], -p[1])


def _mpt(p) -> QPointF:
    return QPointF(p[0], p[1])


def _poly(pts, f) -> QPainterPath:
    path = QPainterPath()
    if len(pts) < 3:
        return path
    path.moveTo(f(pts[0]))
    for p in pts[1:]:
        path.lineTo(f(p))
    path.closeSubpath()
    return path


def _line(pts, f) -> QPainterPath:
    path = QPainterPath()
    if len(pts) < 2:
        return path
    path.moveTo(f(pts[0]))
    for p in pts[1:]:
        path.lineTo(f(p))
    return path


class ThreadLayer:
    """Owns the thread items of one SectionView scene."""

    def __init__(self, view):
        self.view = view
        self.sections: List[ThreadSection] = []
        self.items = []
        self.detail: Optional[bool] = None
        self.cue: Optional[bool] = None
        self.mode = "target"
        self.labels = []           # label texts drawn last (tests, F12)

    def set_mode(self, mode: str) -> None:
        self.mode = mode if mode in MODES else "target"

    # -- data -------------------------------------------------------------------
    def resolve(self, job) -> None:
        try:
            self.sections = resolve_all(job) if job is not None else []
        except Exception:
            self.sections = []

    def enabled(self) -> bool:
        return bool(self.sections) and self.view.layers.get("threads", True)

    # -- hatch mask ------------------------------------------------------------
    def hatch_mask(self, mirror_flip: bool) -> QPainterPath:
        """Region where the thread-specific approximate hatch is replaced.
        Covers the thread band; for an OD thread also the core below it unless
        an ID feature there is itself nominal (and the reverse for ID). Empty
        in every mode (R9-Q5: Stock and Overlay show the simulated removal
        without a dominant hatch over the band)."""
        path = QPainterPath()
        if not self.enabled():
            return path
        zones = self.view.zones
        tc = getattr(zones, "target", None)
        f = _mpt if mirror_flip else _pt
        for s in self.sections:
            lo, hi = s.z_lo, s.z_hi
            crest = [s.crest_r(lo), s.crest_r(hi)]
            root = [s.root_r(lo), s.root_r(hi)]
            other_nominal = False
            if tc is not None:
                for i in range(tc.n):
                    if lo <= tc.z(i) <= hi and (tc.approx_outer if s.internal else tc.approx_inner)[i]:
                        other_nominal = True
                        break
            if s.internal:
                r0 = min(crest) - 1e-6
                r1 = max(root) + 1e-6 if other_nominal else 1e5
            else:
                r0 = min(root) - 1e-6 if other_nominal else 0.0
                r1 = max(crest) + 1e-6
            path.addPath(_poly([(lo, r0), (hi, r0), (hi, r1), (lo, r1)], f))
        return path

    # -- drawing ----------------------------------------------------------------
    def px_per_pitch(self) -> float:
        if not self.sections:
            return 0.0
        sx = abs(self.view.transform().m11()) or 1.0
        return min(s.pitch for s in self.sections) * sx

    def want_detail(self) -> bool:
        px = self.px_per_pitch()
        if self.detail is None:
            return px >= LOD_OFF_PX
        if self.detail:
            return px >= LOD_OFF_PX
        return px > LOD_ON_PX

    def check_lod(self) -> None:
        """Redraw the thread items only when the level of detail flips."""
        if not self.enabled():
            return
        want = self.want_detail()
        if want != self.detail or (want and (self.px_per_pitch() >= CUE_PX) != self.cue):
            self.clear()
            self.draw()

    def clear(self) -> None:
        sc = self.view.scene()
        for it in self.items:
            if it.scene() is sc:
                sc.removeItem(it)
        self.items = []

    def _groove_has_material(self, s: ThreadSection) -> bool:
        """The shown stage's incoming material still fills the grooves."""
        sec = getattr(self.view, "section", None)
        if sec is None or not hasattr(sec, "state"):
            return False
        hits = total = 0
        for zc in s.groove_centres(0.0, s.z_lo, s.z_hi)[:12]:
            if not (s.z_lo < zc < s.z_hi):
                continue
            r = s.root_r(zc) + s.s * 0.5 * s.depth
            try:
                st = sec.state(zc, r)
            except Exception:
                continue
            total += 1
            hits += getattr(st, "value", st) == "material"
        return total > 0 and hits * 2 >= total

    def draw(self) -> None:
        self.items = []
        self.labels = []
        if not self.enabled():
            return
        view = self.view
        sc = view.scene()
        t = theme.current()
        mirror = view.layers.get("mirror", True) and not view.half_section
        self.detail = self.want_detail()
        self.cue = self.detail and self.px_per_pitch() >= CUE_PX
        job = view.job
        for s in self.sections:
            try:
                caps = caps_for(job, s)
            except Exception:
                caps = []
            stock = self._groove_has_material(s)
            for flip in ((False, True) if mirror else (False,)):
                f = _mpt if flip else _pt
                alpha_k = (t.mirror_alpha / 255.0) if flip else 1.0
                theta = 3.141592653589793 if flip else 0.0
                reg = s.regions(theta, caps)
                if not reg["boundary"]:
                    continue
                teeth_c = QColor(t.part_fill)
                teeth_c.setAlpha(int(230 * alpha_k))
                if stock:
                    gc = QColor(t.stock_fill)
                    gc.setAlpha(int(150 * alpha_k))
                else:
                    gc = QColor(t.view_bg)
                edge = QPen(QColor(t.part_edge), 1.2 if not flip else 0.8)
                edge.setCosmetic(True)
                if not flip:
                    edge.setColor(QColor(t.part_edge))
                else:
                    c = QColor(t.part_edge)
                    c.setAlpha(t.mirror_alpha)
                    edge.setColor(c)
                if self.mode == "stock":
                    continue
                if self.mode == "overlay":
                    # R9-Q5: thin contrasting target outline over the stock
                    pen = QPen(QColor(t.accent), 1.0 if not flip else 0.7, Qt.SolidLine)
                    pen.setCosmetic(True)
                    if flip:
                        c = QColor(t.accent)
                        c.setAlpha(t.mirror_alpha)
                        pen.setColor(c)
                    line = reg["boundary"] if self.detail else reg["top"]
                    path = _line(line, f)
                    if not self.detail:
                        path.addPath(_line(reg["floor"], f))
                    it = sc.addPath(path, pen)
                elif self.detail:
                    it = sc.addPath(_poly(reg["grooves"], f), QPen(Qt.NoPen), QBrush(gc))
                    it.setZValue(Z_GROOVES)
                    self.items.append(it)
                    it = sc.addPath(_poly(reg["teeth"], f), QPen(Qt.NoPen), QBrush(teeth_c))
                    it.setZValue(Z_TEETH)
                    self.items.append(it)
                    it = sc.addPath(_line(reg["boundary"], f), edge)
                else:
                    # blend: band between the crest and root envelopes, two outlines
                    band, floor = reg["top"], list(reversed(reg["floor"]))
                    band_c = QColor(t.part_fill)
                    band_c.setAlpha(int((150 if not stock else 120) * alpha_k))
                    it = sc.addPath(_poly(band + floor, f), QPen(Qt.NoPen), QBrush(band_c))
                    it.setZValue(Z_GROOVES)
                    self.items.append(it)
                    path = _line(band, f)
                    path.addPath(_line(list(reversed(floor)), f))
                    it = sc.addPath(path, edge)
                it.setZValue(Z_LINE)
                if not flip:
                    it.setData(0, ("feature", s.feature_id))
                self.items.append(it)
            self._label(s)

    def label_text(self, s: ThreadSection) -> str:
        """Local label of one thread: what is drawn, then what is provisional
        or missing. Always shown (any zoom, during playback)."""
        head = {"target": "Target", "overlay": "Target outline · stock at cursor is a planar sweep",
                "stock": STOCK_NOTE}[self.mode]
        if self.mode == "target" and self._groove_has_material(s):
            head += " · not cut yet"
        cues = [head]
        if s.phase_illustrative and (self.cue or self.mode != "target" or getattr(s, "starts", 1) > 1):
            cues.append("phase provisional")
        cues += list(s.notes)
        return " · ".join(cues)

    def _label(self, s: ThreadSection) -> None:
        t = theme.current()
        text = self.label_text(s)
        lab = self.view.scene().addSimpleText(text)
        lab.setBrush(QColor(t.muted))          # R9-Q5: the cue stays subtle in every mode
        lab.setFlag(lab.ItemIgnoresTransformations, True)
        # start of the text over the back of the thread, so it runs along it
        lab.setPos(_pt((s.z_lo, s.crest_r(s.z_lo) + (-0.6 if s.internal else 0.6) * s.depth)))
        lab.setZValue(29)
        lab.setData(0, ("thread_label", s.feature_id))
        self.items.append(lab)
        self.labels.append(text)
