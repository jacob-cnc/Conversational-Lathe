"""Profile extent controls for an OD / ID Profile toolpath (UX review 5.2
§3 B "Profile extent", Q7, Q8, Q10; rev 5 R7).

* Profile extent: Whole profile, or Between vertices with From and To
  labelled by ID, Z and Ø. Stored as persistent vertex ids, so a range
  follows its two vertices through edits; a removed endpoint or reversed
  range is flagged for review, never widened to the whole wire.
* Finish extent: Same as profile, or a narrower range inside it. Hidden
  when finishing is off.
* Shared break at a range end: who cuts it (the following range by
  default) and one explicit change of owner.
* Continue profile: previews the next range (this end vertex to the last,
  face off) on the part before it is added.

The resolved extent is highlighted by the section view whenever the
toolpath is selected. R6's inspector (profile_form.py) hosts both groups.
"""

from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton,
                             QVBoxLayout, QWidget)

from ..geometry.features import feature_vertices
from ..geometry.profile import Vertex, build_chain_tagged, vertex_label
from ..model import extent as mx
from ..model.profile_op import normalized
from . import theme
from .vertex_editor import vertex_caption

WHOLE, BETWEEN = "Whole profile", "Between vertices"
SAME = "Same as profile"


def _combo(name: str, verts, units, lo: int, hi: int, cur: Optional[int]) -> QComboBox:
    c = QComboBox()
    c.setObjectName(name)
    for i in range(lo, hi + 1):
        c.addItem(vertex_caption(verts, i, units), i)
    if cur is not None and lo <= cur <= hi:
        c.setCurrentIndex(cur - lo)
    return c


def _break_at(verts, k) -> Optional[str]:
    """Display text of the resolved corner break at vertex k, else None."""
    try:
        _br, tags = build_chain_tagged([Vertex.from_dict(v) for v in verts])
    except Exception:
        return None
    if ("break", k) not in tags:
        return None
    c = verts[k].get("corner") or {}
    return ("C" if c.get("type") == "chamfer" else "R") + f"{float(c.get('size', c.get('radius', 0))):g}"


def build(form, lay, op) -> None:
    """Profile extent group (R6's inspector places it under the geometry
    line): range, status, shared breaks, Continue profile."""
    job = form.doc.job
    oid = op.id
    f = job.feature(op.feature_ids[0]) if op.feature_ids else None
    vd = feature_vertices(f) if f is not None else None
    box = QGroupBox("Profile extent")
    box.setObjectName("profile_extent")
    bl = QVBoxLayout(box)
    lay.addWidget(box)
    if not vd or len(vd) < 2:
        lab = QLabel("The linked geometry has no vertices; the whole feature is cut.")
        lab.setProperty("role", "muted")
        lab.setWordWrap(True)
        bl.addWidget(lab)
        return
    units = form.units
    r = mx.resolve(op, job)
    n = len(vd)
    prm = normalized(op)
    fin_on = bool(prm["finish"].get("enabled"))
    stored = prm.get("extent") or {}
    is_between = stored.get("start") is not None or stored.get("end") is not None

    fl = QFormLayout()
    bl.addLayout(fl)
    mode = QComboBox()
    mode.setObjectName("extent_mode")
    mode.addItems([WHOLE, BETWEEN])
    mode.setCurrentIndex(1 if is_between else 0)
    fl.addRow("Range", mode)
    a = r.start if r.start is not None else 0
    b = r.end if r.end is not None else n - 1
    c_from = _combo("extent_from", vd, units, 0, n - 2, min(a, n - 2))
    c_to = _combo("extent_to", vd, units, 1, n - 1, max(b, 1))
    fl.addRow("From", c_from)
    fl.addRow("To", c_to)
    for w in (c_from, c_to):
        w.setEnabled(is_between)

    def set_profile(start, end):
        form.doc.edit("Profile extent", lambda j: mx.set_extent(j, oid, start, end))

    def mode_changed(i):
        if i == 0:
            set_profile(None, None)
        else:
            # start from all but the last span; with one span the range is the whole profile
            set_profile(0, max(1, n - 2))

    def range_changed(_i=None):
        s, e = c_from.currentData(), c_to.currentData()
        if s is None or e is None:
            return
        if e <= s:
            status.setText("To must come after From in drawing order; a single vertex has no length.")
            status.setProperty("role", "warn")
            theme.repolish(status)
            return
        set_profile(s, e)
    mode.currentIndexChanged.connect(mode_changed)
    c_from.currentIndexChanged.connect(range_changed)
    c_to.currentIndexChanged.connect(range_changed)

    status = QLabel()
    status.setObjectName("extent_status")
    status.setWordWrap(True)
    if r.problems:
        status.setText("Needs review: " + " ".join(r.problems))
        status.setProperty("role", "warn")
    else:
        zs = [vd[k]["z"] for k in range(a, b + 1)]
        status.setText(f"{vertex_label(a)} → {vertex_label(b)} · {b - a} span{'s' if b - a != 1 else ''}"
                       + ("" if not r.whole else " (whole profile; follows the drawing as it grows)")
                       + ("" if max(zs) - min(zs) > 1e-9 else " · one Z: finish only"))
        status.setProperty("role", "muted")
    bl.addWidget(status)

    # ---- shared breaks at the range ends (Q8) --------------------------------------
    if f.kind == "profile" and r.ok:
        fs, fe = (r.finish_start, r.finish_end) if fin_on else (a, b)
        for k, at_start in ((fs, True), (fe, False)):
            if k is None or k in (0, n - 1):
                continue
            txt = _break_at(vd, k)
            if not txt:
                continue
            owner = vd[k].get("break_owner") or "following"
            mine = (owner != "previous") if at_start else (owner == "previous")
            row = QWidget()
            row.setObjectName(f"break_owner_{vertex_label(k)}")
            h = QVBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            lab = QLabel(f"Break {txt} at {vertex_label(k)}: "
                         + ("this range cuts it" if mine else
                            ("the preceding range cuts it" if at_start else "the following range cuts it"))
                         + (" (default)" if owner == "following" else " (changed)"))
            lab.setWordWrap(True)
            lab.setProperty("role", "muted")
            h.addWidget(lab)
            new_owner = None if owner == "previous" else "previous"
            btn = QPushButton("Give to range before" if new_owner == "previous" else "Give to range after")
            btn.setObjectName("break_owner_btn")
            btn.setToolTip("One change of ownership for the corner break shared by two ranges")
            fid = f.id

            def chg(_c=False, k=k, new_owner=new_owner):
                form.doc.edit(f"Break owner at {vertex_label(k)}",
                              lambda j: mx.set_break_owner(j, fid, k, new_owner))
            btn.clicked.connect(chg)
            # show both ranges while the pointer is on the control
            btn.installEventFilter(_Hover(btn, lambda on, k=k: form.extent_preview.emit(
                (f.id, k, n - 1) if on and at_start is False else ((f.id, 0, k) if on else None))))
            h.addWidget(btn, 0, Qt.AlignLeft)
            bl.addWidget(row)

    # ---- Continue profile (Q10) -------------------------------------------------------
    rng, why = mx.continue_range(job, oid)
    cont = QWidget()
    ch = QVBoxLayout(cont)
    ch.setContentsMargins(0, 0, 0, 0)
    cbtn = QPushButton("Continue profile…")
    cbtn.setObjectName("continue_profile")
    cbtn.setEnabled(rng is not None)
    cbtn.setToolTip(why or "Prepare the next range on the same profile, from this end vertex to the last")
    ch.addWidget(cbtn)
    prev = QWidget()
    pv = QVBoxLayout(prev)
    pv.setContentsMargins(0, 0, 0, 0)
    plab = QLabel()
    plab.setObjectName("continue_preview")
    plab.setWordWrap(True)
    plab.setProperty("role", "hint")
    pv.addWidget(plab)
    ph = QHBoxLayout()
    pv.addLayout(ph)
    ok = QPushButton("Add")
    ok.setObjectName("continue_accept")
    no = QPushButton("Cancel")
    no.setObjectName("continue_cancel")
    ph.addWidget(ok)
    ph.addWidget(no)
    ph.addStretch(1)
    prev.setVisible(False)
    ch.addWidget(prev)
    bl.addWidget(cont)
    if rng is not None:
        s, e = rng
        brk = _break_at(vd, s) if f.kind == "profile" else None
        owner = (vd[s].get("break_owner") or "following") if brk else ""
        plab.setText(f"Next range {vertex_label(s)} → {vertex_label(e)} on {f.name or 'the profile'}, "
                     "same tools and settings, front face off"
                     + (f"; the break {brk} at {vertex_label(s)} is cut by "
                        + ("the new range" if owner == "following" else "this range") if brk else "")
                     + ". The profile is not duplicated.")

    def show_preview():
        prev.setVisible(True)
        form.extent_preview.emit((f.id, rng[0], rng[1]))

    def cancel():
        prev.setVisible(False)
        form.extent_preview.emit(None)

    def accept():
        made = {}

        def fn(j):
            made["op"] = mx.continue_profile(j, oid)
        form.extent_preview.emit(None)
        form.doc.edit("Continue profile", fn)
        if made.get("op") is not None:
            form.request_select.emit("op", made["op"].id)
    cbtn.clicked.connect(show_preview)
    no.clicked.connect(cancel)
    ok.clicked.connect(accept)
    form._continue = (show_preview, accept, cancel)
    _keys(box)



def build_finish(form, lay, op) -> None:
    """Finish extent (inside R6's Finishing section, so it is hidden with
    finishing off): Same as profile, or a narrower range inside it."""
    job = form.doc.job
    oid = op.id
    f = job.feature(op.feature_ids[0]) if op.feature_ids else None
    vd = feature_vertices(f) if f is not None else None
    if not vd or len(vd) < 2:
        return
    units = form.units
    r = mx.resolve(op, job)
    n = len(vd)
    a = r.start if r.start is not None else 0
    b = r.end if r.end is not None else n - 1
    fin_on = bool(normalized(op)["finish"].get("enabled"))
    # ---- finish extent -------------------------------------------------------------
    fbox = QWidget()
    fbox.setObjectName("profile_finish_extent")
    fv = QVBoxLayout(fbox)
    fv.setContentsMargins(0, 0, 0, 0)
    ff = QFormLayout()
    ff.setRowWrapPolicy(QFormLayout.WrapLongRows)      # the finishing section is indented
    fv.addLayout(ff)
    fmode = QComboBox()
    fmode.setObjectName("finish_extent_mode")
    fmode.addItems([SAME, BETWEEN])
    fmode.setCurrentIndex(0 if r.finish_same else 1)
    ff.addRow("Finish extent", fmode)
    fa = r.finish_start if r.finish_start is not None else a
    fb = r.finish_end if r.finish_end is not None else b
    lo, hi = min(a, b), max(a, b)
    f_from = _combo("finish_from", vd, units, lo, max(lo, hi - 1), fa)
    f_to = _combo("finish_to", vd, units, min(hi, lo + 1), hi, fb)
    frng = QWidget()
    fr = QFormLayout(frng)
    fr.setRowWrapPolicy(QFormLayout.WrapLongRows)
    fr.setContentsMargins(0, 0, 0, 0)
    fr.addRow("Finish from", f_from)
    fr.addRow("Finish to", f_to)
    fv.addWidget(frng)                  # parent first: a parentless show() opens a window
    frng.setVisible(not r.finish_same)
    lay.addWidget(fbox)
    fbox.setVisible(fin_on)
    _keys(fbox)

    def fmode_changed(i):
        if i == 0:
            form.doc.edit("Finish extent", lambda j: mx.set_extent(j, oid, None, None, finish=True))
        else:
            form.doc.edit("Finish extent", lambda j: mx.set_extent(j, oid, lo, hi, finish=True))

    def frange_changed(_i=None):
        s, e = f_from.currentData(), f_to.currentData()
        if s is None or e is None or e <= s:
            return
        form.doc.edit("Finish extent", lambda j: mx.set_extent(j, oid, s, e, finish=True))
    fmode.currentIndexChanged.connect(fmode_changed)
    f_from.currentIndexChanged.connect(frange_changed)
    f_to.currentIndexChanged.connect(frange_changed)



def _keys(root) -> None:
    """Stable F12 names from the object names (the combo texts change with the data)."""
    for w in [root] + root.findChildren(QWidget):
        if w.objectName() and not w.property("inspectKey"):
            w.setProperty("inspectKey", w.objectName())


class _Hover:
    """Tiny event filter: call ``fn(True/False)`` on enter / leave."""

    def __new__(cls, parent, fn):
        from PyQt5.QtCore import QEvent, QObject

        class F(QObject):
            def eventFilter(self, obj, ev):
                if ev.type() == QEvent.Enter:
                    fn(True)
                elif ev.type() == QEvent.Leave:
                    fn(False)
                return False
        return F(parent)
