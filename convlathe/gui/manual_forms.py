"""Manual items in the inspector (rev 5 R4, Codex ux-review-5 §1 item 4, §D).

* Events: a type chooser plus a short form per type that writes exactly the
  record ``planners/manual.py`` reads (``params["event"] = {"type": ...}``).
* Custom G-code: multiline editor, source-unit badge, conversion review with
  the post's own ``blocks.convert_block`` and per-word flags. The source unit
  is set when the block is created and changes only by an explicit action.
* Quick Moves: a move table (Motion, Mode, Z, X Ø, Feed, More) in display
  units, inherited values drawn muted in empty cells, resolved start and end
  of the selected row, paste as one undo, raw data under Advanced in mm.
"""

from __future__ import annotations

import json
import re
from typing import List, Optional

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PyQt5.QtWidgets import (QComboBox, QGroupBox, QHBoxLayout, QLabel, QMenu, QPlainTextEdit,
                             QStyledItemDelegate, QTextEdit, QToolButton, QVBoxLayout, QWidget)

from ..planners.manual import EVENT_LABELS, EVENT_TYPES, custom_has_motion, event_record, resolve_moves
from ..units import Kind, Units, from_internal
from . import theme
from .forms import CellError, LiveTable, ParamForm, _num, _set_invalid, fmt_display
from .schema import F

# ---- event forms ----------------------------------------------------------------

EVENT_FIELDS = {
    "stop": [F("text", "Message", widget="text", tip="Shown on the controller before the stop (optional)"),
             F("optional", "Optional stop (M1)", widget="bool", tip="Stops only when Optional Stop is on"),
             F("spindle_stop", "Stop spindle (M5)", widget="bool")],
    "optional_stop": [F("text", "Message", widget="text")],
    "inspection": [F("text", "What to check", widget="text", tip="Shown with the stop, e.g. 'Measure Ø25 h7'"),
                   F("spindle_stop", "Stop spindle (M5)", widget="bool")],
    "message": [F("text", "Message", widget="text", tip="(MSG, ...) on the controller screen; no stop")],
    "dwell": [F("seconds", "Dwell", Kind.TIME, tip="G4 P seconds")],
    "coolant": [F("on", "On", widget="bool"),
                F("mode", "Mode", widget="choice", choices=("flood", "mist"),
                  labels={"flood": "Flood (M8)", "mist": "Mist (M7)"})],
    "spindle": [F("dir", "Spindle", widget="choice", choices=("cw", "ccw", "stop"),
                  labels={"cw": "Forward (M3)", "ccw": "Reverse (M4)", "stop": "Stop (M5)"}),
                F("rpm", "Speed (advisory)", Kind.RPM, "int",
                  tip="Manual spindle on Industry ZX: S is advisory, M3 enables encoder feedback")],
    "comment": [F("text", "Comment", widget="text", tip="Written into the program only; not shown to the operator")],
    "work_offset": [F("offset", "Work offset", widget="choice",
                      choices=("G54", "G55", "G56", "G57", "G58", "G59"))],
}
# new record when the type changes; text carries over where both have one
EVENT_DEFAULTS = {"stop": {}, "optional_stop": {}, "inspection": {"text": "Measure", "spindle_stop": True},
                  "message": {"text": ""}, "dwell": {"seconds": 1.0}, "coolant": {"on": True},
                  "spindle": {"dir": "cw"}, "comment": {"text": ""}, "work_offset": {"offset": "G54"},
                  "custom": {"text": ""}}


def retype_event(old: dict, new_type: str, job_units: str) -> dict:
    """The record after the operator picks another event type (one edit)."""
    ev = {"type": new_type, **EVENT_DEFAULTS.get(new_type, {})}
    if old.get("text") and ("text" in ev or new_type in ("stop", "optional_stop")):
        ev["text"] = old["text"]
    if new_type == "custom":
        ev["units"] = old.get("units") or job_units      # tagged once, at creation
    return ev


def build_event(form, lay, op) -> None:
    """Event type + typed fields; ``form`` is the ContextForm."""
    oid = op.id
    ev = event_record(op.params or {})
    t = ev.get("type", "")
    legacy = isinstance((op.params or {}).get("event"), str)

    row = QWidget()
    hl = QHBoxLayout(row)
    hl.setContentsMargins(0, 0, 0, 0)
    hl.addWidget(QLabel("Event"))
    combo = QComboBox()
    combo.setObjectName("event_type")
    for k in EVENT_TYPES:
        combo.addItem(EVENT_LABELS[k], k)
    if t and t not in EVENT_TYPES:
        combo.addItem(t, t)
    combo.setCurrentIndex(max(combo.findData(t), 0) if t else -1)
    hl.addWidget(combo, 1)
    lay.addWidget(row)

    def set_type(_i):
        nt = combo.currentData()
        if nt == t and not legacy:
            return
        units = form.doc.job.units.value

        def fn(j):
            o = j.operation(oid)
            o.params["event"] = retype_event(event_record(o.params), nt, units)
            for k in ("text", "seconds", "units"):       # legacy flat keys now live in the record
                o.params.pop(k, None)
        form.doc.edit("Event type", fn)
    combo.activated.connect(set_type)

    if legacy:
        note = QLabel("Saved in the older event format. Any edit stores it as a typed event; "
                      "the posted program does not change.")
        note.setWordWrap(True)
        note.setProperty("role", "hint")
        lay.addWidget(note)

    if t == "custom":
        lay.addWidget(CustomBlockEditor(form, op, ev))
        return
    fields = EVENT_FIELDS.get(t)
    if not fields:
        return
    pf = ParamForm()
    pf.setObjectName("event_fields")
    pf.build(fields, ev, form.units)

    def edit(k, v):
        def fn(j):
            o = j.operation(oid)
            rec = event_record(o.params)
            if v is None or v == "":
                rec.pop(k, None)
            else:
                rec[k] = v
            o.params["event"] = rec
            for key in ("text", "seconds"):
                o.params.pop(key, None)
        form._param_edit(pf, f"Event {k}", fn)
    pf.edited.connect(edit)
    box = QGroupBox(EVENT_LABELS.get(t, t))
    QVBoxLayout(box).addWidget(pf)
    lay.addWidget(box)


# ---- custom G-code --------------------------------------------------------------

def _line_starts(text: str) -> List[int]:
    out, n = [0], 0
    for ln in text.split("\n"):
        n += len(ln) + 1
        out.append(n)
    return out


class CustomBlockEditor(QWidget):
    """Multiline block with its source unit and a review of what the post
    writes in program units (rev 5 R4)."""

    DEBOUNCE_MS = 450

    def __init__(self, form, op, ev: dict, parent=None):
        super().__init__(parent)
        self.form, self.oid = form, op.id
        self.ev = dict(ev)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)

        top = QHBoxLayout()
        self.badge = QLabel()
        self.badge.setObjectName("custom_units")
        self.badge.setProperty("role", "readout")
        top.addWidget(self.badge)
        top.addStretch(1)
        self.unit_btn = QToolButton()
        self.unit_btn.setObjectName("custom_unit_menu")
        self.unit_btn.setText("Source unit…")
        self.unit_btn.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.unit_btn)
        for u in (Units.INCH, Units.MM):
            a = menu.addAction(f"Written in {u.value.upper()} (text unchanged)")
            a.triggered.connect(lambda _=False, u=u: self._tag(u, rewrite=False))
        menu.addSeparator()
        for u in (Units.INCH, Units.MM):
            a = menu.addAction(f"Rewrite the text in {u.value.upper()}")
            a.triggered.connect(lambda _=False, u=u: self._tag(u, rewrite=True))
        self.unit_btn.setMenu(menu)
        top.addWidget(self.unit_btn)
        lay.addLayout(top)

        self.edit = QPlainTextEdit(str(self.ev.get("text", "")))
        self.edit.setObjectName("custom_text")
        self.edit.setFont(theme.mono_font(10))
        self.edit.setPlaceholderText("G-code, one block per line, e.g.\nG0 X1.2 Z0.1\nM0 (check part)")
        self.edit.setMinimumHeight(110)
        self.edit.setProperty("orig", self.edit.toPlainText())
        lay.addWidget(self.edit)
        self._session = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self.DEBOUNCE_MS)
        self._timer.timeout.connect(self._commit)
        self.edit.textChanged.connect(self._typed)

        self.review_title = QLabel()
        self.review_title.setObjectName("custom_review_title")
        self.review_title.setWordWrap(True)
        lay.addWidget(self.review_title)
        self.review = QPlainTextEdit()
        self.review.setObjectName("custom_review")
        self.review.setReadOnly(True)
        self.review.setFont(theme.mono_font(10))
        self.review.setMaximumHeight(110)
        lay.addWidget(self.review)
        self.flags = QLabel()
        self.flags.setObjectName("custom_flags")
        self.flags.setWordWrap(True)
        self.flags.setProperty("role", "hint")
        lay.addWidget(self.flags)
        self.motion = QLabel()
        self.motion.setObjectName("custom_motion")
        self.motion.setWordWrap(True)
        self.motion.setProperty("role", "muted")
        lay.addWidget(self.motion)
        self._review()

    # ---- state ------------------------------------------------------------
    def program_units(self) -> Units:
        return self.form.doc.job.units

    def source_units(self) -> Optional[Units]:
        u = self.ev.get("units")
        try:
            return Units.parse(u) if u else None
        except ValueError:
            return None

    def _typed(self) -> None:
        self._timer.start()
        self._review()

    def _commit(self) -> None:
        self._timer.stop()
        txt = self.edit.toPlainText()
        if txt == self.edit.property("orig"):
            return
        self.edit.setProperty("orig", txt)
        self.ev["text"] = txt
        oid = self.oid

        def fn(j):
            o = j.operation(oid)
            rec = event_record(o.params)
            rec["text"] = txt
            rec.pop("motion", None)          # re-detected by the planner
            o.params["event"] = rec
        self.form.live_edit("Custom G-code", fn, merge=(id(self), self._session))

    def focusOutEvent(self, ev):          # pragma: no cover - Qt routing
        self._commit()
        self._session += 1
        super().focusOutEvent(ev)

    def _tag(self, u: Units, rewrite: bool) -> None:
        """Explicit unit change: retag only, or convert the text and retag."""
        self._commit()
        oid = self.oid
        src = self.source_units()

        def fn(j):
            o = j.operation(oid)
            rec = event_record(o.params)
            if rewrite and src is not None and src is not u:
                from ..blocks import convert_block
                rec["text"] = convert_block(rec.get("text", ""), src, u).text
            rec["units"] = u.value
            o.params["event"] = rec
        label = f"Custom G-code in {u.value.upper()}" if rewrite else f"Custom G-code written in {u.value.upper()}"
        self.form.doc.edit(label, fn)

    # ---- review -----------------------------------------------------------
    def _review(self) -> None:
        from ..blocks import convert_block
        text = self.edit.toPlainText()
        src, dst = self.source_units(), self.program_units()
        if src is None:
            self.badge.setText("Source unit: not set")
            self.badge.setToolTip("Posted exactly as written; never converted")
        else:
            self.badge.setText(f"Written in {src.value.upper()} · Program {dst.value.upper()}")
            self.badge.setToolTip("The block keeps this unit when program units change")
        conv = convert_block(text, src or dst, dst)
        t = theme.current()
        if src is None:
            self.review_title.setText("No source unit: the block is posted exactly as written. "
                                      "Set the unit it was written in so a unit change converts it.")
            self.review.setVisible(False)
        elif src is dst:
            self.review_title.setText(f"Program units match ({dst.value.upper()}): posted as written.")
            self.review.setVisible(False)
        else:
            self.review_title.setText(f"Posts in {dst.value.upper()} as (converted from "
                                      f"{src.value.upper()}, {conv.changed} word{'s' if conv.changed != 1 else ''}):")
            self.review.setVisible(True)
            self.review.setPlainText(conv.text)
        # per-word flags on the source
        sels = []
        starts = _line_starts(text)
        for w in conv.words:
            if w.status == "kept" or (w.status == "converted" and (src is None or src is dst)):
                continue
            s = QTextEdit.ExtraSelection()
            cur = QTextCursor(self.edit.document())
            base = starts[w.line - 1]
            cur.setPosition(base + w.start)
            cur.setPosition(base + w.end, QTextCursor.KeepAnchor)
            s.cursor = cur
            fmt = QTextCharFormat()
            if w.status == "unresolved":
                c = QColor(t.warn)
                c.setAlpha(90)
                fmt.setBackground(c)
                fmt.setFontUnderline(True)
            else:
                c = QColor(t.accent)
                c.setAlpha(45)
                fmt.setBackground(c)
            fmt.setToolTip(f"{w.text} → {w.new}: {w.reason}")
            s.format = fmt
            sels.append(s)
        self.edit.setExtraSelections(sels)
        bad = conv.unresolved
        self.flags.setText("" if not bad else "Check by hand:\n" + "\n".join(
            f"Line {w.line}: {w.text} · {w.reason}" for w in bad))
        self.flags.setVisible(bool(bad))
        if custom_has_motion(text):
            self.motion.setText("Moves an axis: the preview shows a gap after this block and later checks "
                                "do not know where the tool is. Check clearance yourself.")
        else:
            self.motion.setText("No axis motion found: later checks assume the tool stays put.")


# ---- Quick Moves table ------------------------------------------------------------

MOTIONS = {"rapid": "Rapid", "feed": "Feed", "arc_cw": "Arc CW", "arc_ccw": "Arc CCW",
           "dwell": "Dwell", "retract": "Retract"}
_MOTION_IN = {"0": "rapid", "g0": "rapid", "r": "rapid", "rapid": "rapid",
              "1": "feed", "g1": "feed", "f": "feed", "feed": "feed", "line": "feed",
              "2": "arc_cw", "g2": "arc_cw", "cw": "arc_cw", "arc cw": "arc_cw", "arccw": "arc_cw",
              "3": "arc_ccw", "g3": "arc_ccw", "ccw": "arc_ccw", "arc ccw": "arc_ccw", "arcccw": "arc_ccw",
              "4": "dwell", "g4": "dwell", "d": "dwell", "dwell": "dwell",
              "retract": "retract", "ret": "retract"}
MODES = {("abs", "abs"): "Abs", ("inc", "inc"): "Inc", ("abs", "inc"): "Z abs · X inc",
         ("inc", "abs"): "Z inc · X abs"}
_ABS = ("a", "abs", "absolute", "90", "g90")
_INC = ("i", "inc", "incremental", "91", "g91")
INHERIT_ROLE = Qt.UserRole + 7
_MOVE_KEYS = ("kind", "z", "d", "dz", "dd", "feed", "radius", "large", "seconds", "distance")


def parse_motion(text: str) -> str:
    k = _MOTION_IN.get(re.sub(r"\s+", " ", text.strip().lower()))
    if k is None:
        raise ValueError(text)
    return k


def parse_mode(text: str, prev=("abs", "abs")):
    t = text.strip().lower()
    if not t:
        return prev
    if t in _ABS:
        return ("abs", "abs")
    if t in _INC:
        return ("inc", "inc")
    m = re.fullmatch(r"z\s*(abs|inc|a|i)\W*x\s*(abs|inc|a|i)", t)
    if not m:
        raise ValueError(text)
    return tuple("abs" if g in ("a", "abs") else "inc" for g in m.groups())


class _InheritDelegate(QStyledItemDelegate):
    """Empty cells show the value they inherit, muted and italic."""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        if index.data(Qt.DisplayRole):
            return
        inh = index.data(INHERIT_ROLE)
        if not inh:
            return
        painter.save()
        f = QFont(option.font)
        f.setItalic(True)
        painter.setFont(f)
        painter.setPen(QColor(theme.current().faint))
        painter.drawText(option.rect.adjusted(4, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft, inh)
        painter.restore()


class MoveTable(LiveTable):
    """Quick Moves rows. Motion accepts number-pad codes (0 rapid, 1 feed,
    2 arc CW, 3 arc CCW, 4 dwell). Mode carries forward (blank = previous
    row, first row absolute). Blank Z / X / Feed inherit. More = arc radius
    (``R3``, add ``L`` for the long way), dwell seconds or retract ΔØ."""

    COLUMNS = ("Motion", "Mode", "Z ({u})", "X Ø ({u})", "Feed ({u}/rev)", "More")
    REQUIRED = (0,)

    def __init__(self, parent=None):
        super().__init__("Moves (controlled point)", parent)
        self.table.setItemDelegate(_InheritDelegate(self.table))
        self.table.setMinimumHeight(170)
        self.start = None              # (z, r) tip frame, mm
        self.feed0 = None
        self.clear = 1.0
        self._prev_mode = ("abs", "abs")
        self.table.setToolTip("Motion: 0 rapid · 1 feed · 2 arc CW · 3 arc CCW · 4 dwell.\n"
                              "Mode: A / I (blank = previous row). Empty Z, X or Feed = unchanged (shown faint).\n"
                              "More: arc radius R3 (R3L = long way), dwell seconds, retract ΔØ.")

    # ---- texts --------------------------------------------------------------
    def row_texts(self, v: dict) -> List[str]:
        k = v.get("kind", "feed")
        u = self.units
        zm = "abs" if "z" in v else "inc" if "dz" in v else None
        xm = "abs" if "d" in v else "inc" if "dd" in v else None
        mode = ""
        if zm or xm:
            mode = MODES.get((zm or xm, xm or zm), "")
        z = fmt_display(v.get("z", v.get("dz")), Kind.AXIAL, u)
        x = fmt_display(v.get("d", v.get("dd")), Kind.DIAMETER, u)
        more = ""
        if k in ("arc_cw", "arc_ccw"):
            if "radius" in v:
                more = "R" + fmt_display(v["radius"], Kind.RADIUS, u) + ("L" if v.get("large") else "")
            elif "cz" in v:
                more = "centre"
        elif k == "dwell":
            more = fmt_display(v.get("seconds"), Kind.TIME, u)
        elif k == "retract" and v.get("distance") is not None:
            more = fmt_display(2 * float(v["distance"]), Kind.DIAMETER, u)
        return [MOTIONS.get(k, k), mode, z, x, fmt_display(v.get("feed"), Kind.FEED_PER_REV, u), more]

    def row_extra(self, v: dict) -> dict:
        return {k: x for k, x in v.items() if k not in _MOVE_KEYS}

    def _parse(self):
        self._prev_mode = ("abs", "abs")
        return super()._parse()

    def parse_row(self, t: List[str], extra: dict) -> dict:
        try:
            kind = parse_motion(t[0])
        except ValueError:
            raise CellError([0])
        try:
            zm, xm = parse_mode(t[1], self._prev_mode)
        except ValueError:
            raise CellError([1])
        u = self.units
        v = {"kind": kind}
        if kind == "dwell":
            if any(t[2:5]):
                raise CellError([c for c in (2, 3, 4) if t[c]])
            if not t[5]:
                raise CellError([5])
            v["seconds"] = _num(t[5].rstrip("sS "), Kind.TIME, u, 5)
            if v["seconds"] < 0:
                raise CellError([5])
            self._prev_mode = (zm, xm)
            return {**extra, **v}
        if t[2]:
            v["z" if zm == "abs" else "dz"] = _num(t[2], Kind.AXIAL, u, 2)
        if t[3]:
            x = _num(t[3], Kind.DIAMETER, u, 3)
            if xm == "abs" and x < 0:
                raise CellError([3])
            v["d" if xm == "abs" else "dd"] = x
        if t[4]:
            v["feed"] = _num(t[4], Kind.FEED_PER_REV, u, 4)
            if v["feed"] <= 0:
                raise CellError([4])
        more = t[5].strip()
        out = dict(extra)
        if kind in ("arc_cw", "arc_ccw"):
            if not (t[2] or t[3]):
                raise CellError([2, 3])
            m = re.fullmatch(r"r?\s*([-+]?(?:\d+\.?\d*|\.\d+))\s*(l|long)?", more, re.I)
            if m:
                v["radius"] = _num(m.group(1), Kind.RADIUS, u, 5)
                if v["radius"] <= 0:
                    raise CellError([5])
                if m.group(2):
                    v["large"] = True
                out.pop("cz", None)
                out.pop("cr", None)
            elif not ("cz" in out and more.lower() in ("centre", "center", "c")):
                raise CellError([5])
        elif kind == "retract":
            if more:
                v["distance"] = _num(more, Kind.DIAMETER, u, 5) / 2
        else:
            if kind not in ("rapid", "feed"):
                raise CellError([0])
            if more:
                raise CellError([5])
            if not (t[2] or t[3]):
                raise CellError([2, 3])
            for k in ("cz", "cr"):
                out.pop(k, None)
        self._prev_mode = (zm, xm)
        out.update(v)
        return out

    # ---- inherited values / resolution --------------------------------------
    def set(self, values: list, units: Units) -> None:
        super().set(values, units)
        self.refresh_inherited()

    def commit(self) -> None:
        super().commit()
        self.refresh_inherited()

    def resolved(self):
        return resolve_moves(self._last or [], self.start, self.feed0, self.clear)

    def refresh_inherited(self) -> None:
        """Faint inherited values for empty cells of committed rows."""
        res = self.resolved()
        u = self.units
        rows = [r for r in range(self.table.rowCount()) if any(self._texts(r))]
        self.table.blockSignals(True)
        prev = ("abs", "abs")
        for idx, r in enumerate(rows):
            texts = self._texts(r)
            rm = res[idx] if idx < len(res) else None
            try:
                mode = parse_mode(texts[1], prev)
            except ValueError:
                mode = prev
            inh = {1: MODES.get(prev, "") if not texts[1] else ""}
            if rm is not None and rm.kind != "dwell":
                if rm.end is not None:
                    inh[2] = fmt_display(rm.end[0], Kind.AXIAL, u)
                    inh[3] = fmt_display(2 * rm.end[1], Kind.DIAMETER, u)
                else:
                    inh[2] = inh[3] = "?"
                if rm.kind != "rapid":
                    inh[4] = fmt_display(rm.feed, Kind.FEED_PER_REV, u) if rm.feed else "none"
            for c in range(1, 5):
                it = self.table.item(r, c)
                if it is not None:
                    it.setData(INHERIT_ROLE, inh.get(c, "") if not texts[c] else "")
            prev = mode
        self.table.blockSignals(False)
        self.table.viewport().update()

    def describe_row(self, row: int) -> str:
        """Start, resolved end and length of a table row (selected-row line)."""
        rows = [r for r in range(self.table.rowCount()) if any(self._texts(r))]
        if row not in rows:
            return ""
        idx = rows.index(row)
        res = self.resolved()
        if idx >= len(res):
            return f"Row {row + 1}: not committed yet."
        rm = res[idx]
        u = self.units

        def pose(p):
            if p is None:
                return "unknown"
            return f"Z{fmt_display(p[0], Kind.AXIAL, u)} Ø{fmt_display(2 * p[1], Kind.DIAMETER, u)}"
        if rm.kind == "dwell":
            return f"Row {row + 1}: dwell {rm.seconds:g} s at {pose(rm.start)}"
        s = f"Row {row + 1}: {pose(rm.start)} → {pose(rm.end)}"
        if rm.length is not None:
            s += f" · length {fmt_display(rm.length, Kind.LENGTH, u)} {u.value}"
        if rm.error:
            s += f" · {rm.error[1]}"
        return s


def build_quick_moves(form, lay, op) -> None:
    """From / feed / spindle, the move table and Advanced raw data."""
    job = form.doc.job
    oid = op.id
    prm = op.params or {}
    from . import quick
    from ..tools.orientation import tip_offset
    tool = job.tool(op.tool_id) or quick.inherited_tool(job, op)

    frm = prm.get("from")
    head = ParamForm()
    head.setObjectName("qm_head")
    vals = {"from_z": frm.get("z") if isinstance(frm, dict) else None,
            "from_d": frm.get("d") if isinstance(frm, dict) else None,
            "feed": prm.get("feed"), "rpm": prm.get("rpm")}
    head.build([F("from_z", "From Z", Kind.AXIAL, tip="Blank = where the previous operation leaves the tool"),
                F("from_d", "From Ø", Kind.DIAMETER, tip="Blank = where the previous operation leaves the tool"),
                F("feed", "Feed", Kind.FEED_PER_REV, tip="Used by rows with no feed of their own"),
                F("rpm", "Spindle (advisory)", Kind.RPM, "int")], vals, form.units)

    def head_edit(k, v):
        def fn(j):
            p = j.operation(oid).params
            if k in ("from_z", "from_d"):
                f = dict(p.get("from") or {}) if isinstance(p.get("from"), dict) else {}
                key = k[5:]
                if v is None:
                    f.pop(key, None)
                else:
                    f[key] = v
                if "z" in f and "d" in f:
                    p["from"] = f
                elif not f:
                    p.pop("from", None)
                else:
                    p["from"] = f       # half a From: planner refuses until both are given
            elif v is None:
                p.pop(k, None)
            else:
                p[k] = v
        form._param_edit(head, f"Quick moves {k}", fn)
    head.edited.connect(head_edit)
    lay.addWidget(head)

    # start (tip frame): typed From, else the planned incoming pose
    start, src = None, ""
    if isinstance(frm, dict) and "z" in frm and "d" in frm:
        start, src = (float(frm["z"]), float(frm["d"]) / 2), "From"
    else:
        plan = form.plan_source() if callable(getattr(form, "plan_source", None)) else None
        res = next((r for r in (plan.ops if plan is not None else []) if r.op_id == oid), None)
        if res is not None and res.start is not None:
            off = tip_offset(tool)
            start, src = (res.start[0] + off[0], res.start[1] + off[1]), "previous operation (last preview)"

    info = QLabel()
    info.setObjectName("qm_start")
    info.setWordWrap(True)
    info.setProperty("role", "muted")
    tname = f"T{tool.number}" if tool else "no tool"
    if tool is not None and not op.tool_id:
        tname += " (inherited)"
    if start is not None:
        info.setText(f"Starts at Z{fmt_display(start[0], Kind.AXIAL, form.units)} "
                     f"Ø{fmt_display(2 * start[1], Kind.DIAMETER, form.units)} ({src}) · {tname}, controlled point")
    else:
        info.setText(f"Start: where the previous operation leaves the tool (generate to see it) · {tname}, "
                     "controlled point")
    lay.addWidget(info)

    table = MoveTable()
    table.setObjectName("qm_table")
    table.start = start
    table.feed0 = prm.get("feed")
    table.clear = 1.0
    table.set(list(prm.get("moves") or []), form.units)
    sel = QLabel()
    sel.setObjectName("qm_row")
    sel.setWordWrap(True)
    sel.setProperty("role", "readout")

    def show_row(*_):
        sel.setText(table.describe_row(table.table.currentRow()))
    table.table.currentCellChanged.connect(show_row)

    def moves_edit(rows):
        form.live_edit("Quick moves", lambda j: j.operation(oid).params.__setitem__("moves", list(rows)))
        show_row()
        raw.set_value(rows)
    table.edited.connect(moves_edit)
    lay.addWidget(table)
    lay.addWidget(sel)

    raw = RawMoves()
    raw.set_value(prm.get("moves") or [])

    def raw_edit(rows):
        form.live_edit("Quick moves (raw)", lambda j: j.operation(oid).params.__setitem__("moves", list(rows)),
                       keep=False)
    raw.edited_rows = raw_edit
    lay.addWidget(raw)


class RawMoves(QGroupBox):
    """Advanced: the stored moves as JSON in internal units (mm, Ø)."""

    def __init__(self, parent=None):
        super().__init__("Advanced · raw moves (mm; z, dz axial; d, dd diameter; radius mm; seconds)", parent)
        self.setObjectName("qm_raw")
        self.setCheckable(True)
        self.setChecked(False)
        lay = QVBoxLayout(self)
        self.text = QPlainTextEdit()
        self.text.setObjectName("qm_raw_text")
        self.text.setFont(theme.mono_font(9))
        self.text.setMaximumHeight(120)
        lay.addWidget(self.text)
        self.text.setVisible(False)
        self.toggled.connect(self.text.setVisible)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(600)
        self._timer.timeout.connect(self._apply)
        self.text.textChanged.connect(self._timer.start)
        self._orig = "[]"
        self.edited_rows = None

    def set_value(self, rows) -> None:
        self.text.blockSignals(True)
        self._orig = json.dumps(list(rows), indent=1)
        self.text.setPlainText(self._orig)
        self.text.blockSignals(False)
        _set_invalid(self.text, False)

    def _apply(self) -> None:
        if self.text.toPlainText() == self._orig:
            return
        try:
            rows = json.loads(self.text.toPlainText() or "[]")
            if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
                raise ValueError
        except ValueError:
            _set_invalid(self.text, True)
            return
        _set_invalid(self.text, False)
        self._orig = self.text.toPlainText()
        if self.edited_rows:
            self.edited_rows(rows)
