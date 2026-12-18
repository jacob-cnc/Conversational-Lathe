"""Workspace chrome (UX6, UX19): step strip, empty-workspace card, toasts and
the readout row under the viewer.

* :class:`StepStrip` is non-modal: Setup → Part → Tools → Operations →
  Review, each with a status dot (done, attention, empty). Clicking a step
  only selects and focuses; nothing is forced in order, and the tree and
  quick entry keep working for experienced users.
* :class:`EmptyCard` sits over the viewer while the job is empty and offers
  Quick turning, Create profile, New part, Open and Templates.
* :class:`Toast` replaces status-bar messages: an unobtrusive note over the
  bottom-left of the viewer that fades after a few seconds.
* :class:`ReadoutRow` is the playback row: play, slider, move label and a
  fixed-width Z / Ø readout with the display units, plus the section spacing.
"""

from __future__ import annotations

from typing import Dict, Optional

from PyQt5.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider,
                             QVBoxLayout, QWidget)

from . import theme

STEPS = (("setup", "1  Setup"), ("part", "2  Part"), ("tools", "3  Tools"),
         ("ops", "4  Operations"), ("review", "5  Review"))


def step_status(job, result=None) -> Dict[str, str]:
    """done | todo | warn per step, from the job alone (no Qt)."""
    st = job.setup
    has_stock = bool(st.stock) or st.blank is not None
    out = {"setup": "done" if has_stock else "todo",
           "part": "done" if job.features else "todo",
           "tools": "done" if job.tools else "todo",
           "ops": "done" if job.operations else "todo",
           "review": "todo"}
    if job.operations and ops_needing_tool(job):
        out["ops"] = "warn"
    d = getattr(result, "decision", None) if result is not None else None
    if d is not None and getattr(result, "post", None) is not None:
        # R1: done only when the one output decision allows writing
        out["review"] = "done" if d.can_write else "warn"
    elif result is not None and getattr(result, "post", None) is not None and d is None:
        out["review"] = "done"
    elif result is not None and getattr(result, "errors", None):
        out["review"] = "warn"
    return out


_NO_TOOL_TYPES = ("event",)


def ops_needing_tool(job) -> list:
    """Enabled operations with no tool. A Quick Moves block without its own
    tool inherits the previous operation's tool, so it only counts when
    nothing precedes it (R1, UX review 5.2 §1 item 5)."""
    out, prev = [], None
    for o in job.operations:
        if not o.enabled:
            continue
        t = job.tool(o.tool_id) if o.tool_id else None
        if o.type not in _NO_TOOL_TYPES:
            if t is None and not (o.type == "quick_moves" and prev is not None):
                out.append(o)
        prev = t or prev
    return out


def inherited_tool(job, op):
    """The tool a toolless Quick Moves block inherits, or None."""
    prev = None
    for o in job.operations:
        if o.id == op.id:
            return prev if not op.tool_id else None
        if o.enabled and o.tool_id and job.tool(o.tool_id) is not None:
            prev = job.tool(o.tool_id)
    return None


def stage_summary(job, pending: int = 0) -> str:
    """"3 operations · 1 needs a tool" instead of a blanket "Ready to generate"."""
    ops = [o for o in job.operations if o.enabled]
    if not ops:
        return ""
    n = len(ops)
    parts = [f"{n} operation{'s' if n != 1 else ''}"]
    need = len(ops_needing_tool(job))
    if need:
        parts.append(f"{need} need{'s' if need == 1 else ''} a tool")
    if pending:
        parts.append(f"{pending} unfinished entr{'y' if pending == 1 else 'ies'} in the form")
    if not need and not pending:
        parts.append("ready to generate")
    return " · ".join(parts)


def is_empty(job) -> bool:
    st = job.setup
    return not (job.features or job.operations or job.tools or st.stock or st.blank)


class StepStrip(QWidget):
    step = pyqtSignal(str)
    generate = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("stepbar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 10, 0)
        lay.setSpacing(2)
        self.buttons: Dict[str, QPushButton] = {}
        for key, text in STEPS:
            b = QPushButton(text)
            b.setProperty("step", True)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._click(k))
            lay.addWidget(b)
            self.buttons[key] = b
        lay.addStretch(1)
        self.hint = QLabel("")
        self.hint.setProperty("role", "muted")
        lay.addWidget(self.hint)
        self.gen = QPushButton("Generate program")
        self.gen.setProperty("primary", True)
        self.gen.setToolTip("Plan, check and post (F5)")
        self.gen.clicked.connect(self.generate.emit)
        lay.addWidget(self.gen)
        self._status: Dict[str, str] = {}

    def _click(self, key: str) -> None:
        self.set_current(key)
        self.step.emit(key)

    def set_current(self, key: Optional[str]) -> None:
        for k, b in self.buttons.items():
            b.setChecked(k == key)

    def set_status(self, status: Dict[str, str], hint: str = "") -> None:
        self._status = dict(status)
        mark = {"done": "●", "todo": "○", "warn": "▲"}
        for key, text in STEPS:
            s = status.get(key, "todo")
            b = self.buttons[key]
            b.setText(f"{text}  {mark.get(s, '○')}")
            b.setToolTip({"done": "Done", "todo": "Not started", "warn": "Needs attention"}.get(s, ""))
        self.hint.setText(hint)


class EmptyCard(QFrame):
    action = pyqtSignal(str)        # quick | profile | new | open | templates

    def __init__(self, parent=None, templates: bool = True):
        super().__init__(parent)
        self.setProperty("role", "card")
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        title = QLabel("Start a part")
        title.setProperty("role", "title")
        lay.addWidget(title)
        sub = QLabel("Pick a starting point. Every step stays editable, and nothing is required "
                     "in a fixed order.")
        sub.setWordWrap(True)
        sub.setProperty("role", "muted")
        lay.addWidget(sub)
        items = [("quick", "Quick turning", "Turn or bore one diameter between two Z positions", True),
                 ("profile", "Create profile", "Draw the finished shape point by point", False),
                 ("new", "New part", "Set units, stock and work offset first", False),
                 ("open", "Open…", "Open a saved job", False)]
        if templates:
            items.append(("templates", "Templates…", "Start from an example job", False))
        for key, text, tip, primary in items:
            row = QHBoxLayout()
            b = QPushButton(text)
            b.setMinimumWidth(150)
            if primary:
                b.setProperty("primary", True)
            b.clicked.connect(lambda _=False, k=key: self.action.emit(k))
            row.addWidget(b)
            lab = QLabel(tip)
            lab.setWordWrap(True)
            lab.setProperty("role", "muted")
            row.addWidget(lab, 1)
            lay.addLayout(row)
        self.setFixedWidth(560)
        self.adjustSize()


class _Follow(QObject):
    """Keep an overlay centred (or anchored) on its host widget."""

    def __init__(self, host, child, anchor="center"):
        super().__init__(host)
        self.host, self.child, self.anchor = host, child, anchor
        host.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.Resize, QEvent.Show):
            self.place()
        return False

    def place(self):
        h, c = self.host.rect(), self.child
        c.adjustSize()
        if self.anchor == "center":
            c.move((h.width() - c.width()) // 2, max(10, (h.height() - c.height()) // 2))
        else:
            c.move(12, h.height() - c.height() - 34)


def attach_overlay(host, child, anchor="center"):
    child.setParent(host)
    f = _Follow(host, child, anchor)
    f.place()
    child.raise_()
    return f


class Toast(QFrame):
    def __init__(self, host):
        super().__init__(host)
        self.setProperty("role", "toast")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 5, 10, 5)
        self.label = QLabel("")
        lay.addWidget(self.label)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self._follow = attach_overlay(host, self, anchor="bottom-left")
        self.hide()
        self.last = ""

    def show_message(self, text: str, ms: int = 5000, kind: str = "") -> None:
        self.last = text
        self.label.setText(text)
        self.label.setProperty("role", {"error": "error", "warn": "warn", "ok": "ok"}.get(kind, ""))
        theme.repolish(self.label)
        self.adjustSize()
        self._follow.place()
        self.show()
        self.raise_()
        self._timer.start(ms)


# Playback speed (Jacob 2026-12-18): 1–200 %, saved as QSettings "playback_pct".
# 100 % is a quarter of the original rate; since preview PR C the rate is
# distance based (preview/timing.py: a 5 mm feed takes 240 ms at 100 %).
PLAY_BASE_MS = 240
PLAY_SPEED_MIN, PLAY_SPEED_MAX, PLAY_SPEED_DEFAULT = 1, 200, 100


class ReadoutRow(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 4, 8, 4)
        self.play_btn = QPushButton("▶")
        self.play_btn.setFixedWidth(36)
        self.play_btn.setCheckable(True)
        self.play_btn.setToolTip("Play the toolpath")
        # single step: one motion move back / forward, pauses playback
        self.step_back = QPushButton("⏮")
        self.step_fwd = QPushButton("⏭")
        for b, tip in ((self.step_back, "Step back one move (pauses playback)"),
                       (self.step_fwd, "Step forward one move (pauses playback)")):
            b.setFixedWidth(32)
            b.setToolTip(tip)
            b.setEnabled(False)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setEnabled(False)
        self.play_label = QLabel("No moves")
        self.play_label.setProperty("role", "muted")
        self.play_label.setMinimumWidth(200)
        self.play_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.section_label = QLabel("")
        self.section_label.setProperty("role", "muted")
        self.readout = QLabel("Z —   Ø —")
        self.readout.setProperty("role", "readout")
        self.readout.setFont(theme.mono_font(9.5))
        self.readout.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.readout.setMinimumWidth(self.readout.fontMetrics().horizontalAdvance("Z -0000.0000   Ø 0000.0000 mm") + 8)
        # playback speed, percent of the 100 % visual rate (preview/timing.py)
        self.speed = QSlider(Qt.Horizontal)
        self.speed.setRange(PLAY_SPEED_MIN, PLAY_SPEED_MAX)
        self.speed.setValue(PLAY_SPEED_DEFAULT)
        self.speed.setFixedWidth(90)
        self.speed.setToolTip("Playback speed (1–200 %)")
        self.speed_label = QLabel(f"{PLAY_SPEED_DEFAULT} %")
        self.speed_label.setProperty("role", "muted")
        self.speed_label.setMinimumWidth(self.speed_label.fontMetrics().horizontalAdvance("200 %") + 6)
        self.speed.valueChanged.connect(lambda v: self.speed_label.setText(f"{v} %"))
        lay.addWidget(self.step_back)
        lay.addWidget(self.play_btn)
        lay.addWidget(self.step_fwd)
        lay.addWidget(self.speed)
        lay.addWidget(self.speed_label)
        lay.addWidget(self.slider, 3)
        lay.addWidget(self.play_label, 2)
        lay.addWidget(self.section_label)
        lay.addWidget(self.readout)

    def set_readout(self, text: str) -> None:
        self.readout.setText(text)
