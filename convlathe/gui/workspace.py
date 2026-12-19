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
* :class:`ReadoutRow` is the transport under the viewer (rev 5 P2-P10, §F 2-3):
  32-36 px step/play controls, the stop reason beside Play, a flexible
  scrubber, a speed popover with presets, the tool's controlled point in a
  labelled field and the fixed pointer Z / Ø at the right. Below
  ``layout.TRANSPORT_WRAP`` px the motion details take a second line.
* :class:`Drawer` is the bottom drawer: a one-line summary that keeps the
  highest unresolved blocker visible, and the tabs when opened.
* :class:`Collapsible` folds Quick Entry to one header line once another
  item is active.
"""

from __future__ import annotations

from typing import Dict, Optional

from PyQt5.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QSlider,
                             QSpinBox, QTabWidget, QToolButton, QVBoxLayout, QWidget, QWidgetAction)

from . import theme
from .layout import SUMMARY_H, TRANSPORT_WRAP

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
    from .quick import needs_tool
    if job.operations and any(needs_tool(job, o) for o in job.operations):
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


def stage_summary(job, pending: int = 0) -> str:
    """"3 operations · 1 needs a tool" instead of a blanket "Ready to generate"."""
    ops = [o for o in job.operations if o.enabled]
    if not ops:
        return ""
    n = len(ops)
    parts = [f"{n} operation{'s' if n != 1 else ''}"]
    from .quick import needs_tool
    need = sum(1 for o in job.operations if needs_tool(job, o))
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
    """Optional step navigation (rev 5 §2): every step selects the last item of
    its group or offers the group's creation choices; clicking never creates
    records and never generates. One visible Generate command, with a menu for
    *Save job and write NGC* and *Export NGC as…*."""
    step = pyqtSignal(str)
    generate = pyqtSignal()
    save_generate = pyqtSignal()
    export = pyqtSignal()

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
        self.hint = QLabel("")
        self.hint.setProperty("role", "muted")
        self.hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)     # never widens the window
        lay.addWidget(self.hint, 1)
        self.gen = QPushButton("Generate program")
        self.gen.setProperty("primary", True)
        self.gen.setToolTip("Plan, check and post (F5)")
        self.gen.clicked.connect(self.generate.emit)
        lay.addWidget(self.gen)
        self.gen_more = QToolButton()
        self.gen_more.setObjectName("generate_menu")
        self.gen_more.setText("▾")
        self.gen_more.setToolTip("Save job and write NGC (Ctrl+Shift+G) · Export NGC as…")
        self.gen_more.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(self.gen_more)
        m.addAction("Save job and write NGC\tCtrl+Shift+G").triggered.connect(self.save_generate.emit)
        m.addAction("Export NGC as…").triggered.connect(self.export.emit)
        self.gen_more.setMenu(m)
        lay.addWidget(self.gen_more)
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
        self.setMinimumWidth(320)
        self.setMaximumWidth(560)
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
        if self.anchor == "center" and c.minimumWidth() < c.maximumWidth():
            # the start card fits narrow canvases instead of a fixed 560 px
            w = max(c.minimumWidth(), min(c.maximumWidth(), h.width() - 24))
            lay = c.layout()
            hh = lay.totalHeightForWidth(w) if lay is not None and lay.hasHeightForWidth() else -1
            c.resize(w, hh if hh > 0 else c.sizeHint().height())
        else:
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


SPEED_PRESETS = (25, 50, 100, 150, 200)


class ReadoutRow(QWidget):
    """Transport under the viewer. Attribute names are kept for older code:
    ``speed`` is the percentage spin box inside the speed popover."""

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 3, 8, 3)
        outer.setSpacing(2)
        self.line1 = QHBoxLayout()
        self.line1.setSpacing(6)
        self.line2 = QHBoxLayout()
        self.line2.setSpacing(10)
        outer.addLayout(self.line1)
        outer.addLayout(self.line2)
        self.play_btn = QPushButton("▶")
        self.play_btn.setCheckable(True)
        self.play_btn.setToolTip("Play the toolpath")
        self.play_btn.toggled.connect(lambda on: self.play_btn.setText("❚❚" if on else "▶"))
        # single step: one motion move back / forward, pauses playback
        self.step_back = QPushButton("⏮")
        self.step_fwd = QPushButton("⏭")
        for b, tip in ((self.step_back, "Step back one move (pauses playback)"),
                       (self.step_fwd, "Step forward one move (pauses playback)")):
            b.setToolTip(tip)
            b.setEnabled(False)
        for b in (self.step_back, self.play_btn, self.step_fwd):
            b.setProperty("transport", True)
            b.setFixedSize(40, 34)
        # §F 3: the stop reason sits beside Play until resumed
        self.pause_label = QLabel("")
        self.pause_label.setObjectName("pause_reason")
        self.pause_label.setProperty("role", "pause")
        self.pause_label.hide()
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setEnabled(False)
        self.slider.setMinimumWidth(80)
        self.slider.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        # speed: percentage popover with presets (replaces the 90 px slider)
        self.speed = QSpinBox()
        self.speed.setRange(PLAY_SPEED_MIN, PLAY_SPEED_MAX)
        self.speed.setValue(PLAY_SPEED_DEFAULT)
        self.speed.setSuffix(" %")
        self.speed.setToolTip("Playback speed (1–200 %)")
        self.speed_btn = QToolButton()
        self.speed_btn.setObjectName("speed_button")
        self.speed_btn.setProperty("transport", True)
        self.speed_btn.setPopupMode(QToolButton.InstantPopup)
        self.speed_btn.setToolTip("Playback speed (1–200 %)")
        menu = QMenu(self.speed_btn)
        for pct in SPEED_PRESETS:
            menu.addAction(f"{pct} %").triggered.connect(lambda _=False, v=pct: self.speed.setValue(v))
        menu.addSeparator()
        wa = QWidgetAction(menu)
        holder = QWidget()
        hl = QHBoxLayout(holder)
        hl.setContentsMargins(10, 2, 10, 2)
        hl.addWidget(QLabel("Speed"))
        hl.addWidget(self.speed)
        wa.setDefaultWidget(holder)
        menu.addAction(wa)
        self.speed_btn.setMenu(menu)
        self.speed_label = self.speed_btn          # older name
        self.speed.valueChanged.connect(self._speed_text)
        self._speed_text(self.speed.value())
        # §F 2: the tool's controlled point, separate from the pointer readout
        self.tool_field = QLabel("Tool —")
        self.tool_field.setObjectName("tool_point")
        self.tool_field.setProperty("role", "readout")
        self.tool_field.setFont(theme.mono_font())
        self.play_label = QLabel("No moves")
        self.play_label.setProperty("role", "muted")
        self.play_label.setMinimumWidth(60)
        self.section_label = QLabel("")
        self.section_label.setProperty("role", "muted")
        self.readout = QLabel("Z —   Ø —")
        self.readout.setObjectName("cursor_readout")
        self.readout.setProperty("role", "readout")
        self.readout.setFont(theme.mono_font())
        self.readout.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.readout.setToolTip("Pointer position")
        self._size_fields()
        for wdg in (self.step_back, self.play_btn, self.step_fwd, self.pause_label):
            self.line1.addWidget(wdg)
        self.line1.addWidget(self.slider, 1)
        self.line1.addWidget(self.speed_btn)
        self.compact = None
        self.set_compact(False)

    def _speed_text(self, v: int) -> None:
        self.speed_btn.setText(f"{v} %")

    def _size_fields(self) -> None:
        # fixed widths sized to signed precision + unit, so the values never jitter
        fm = self.readout.fontMetrics()
        self.readout.setFixedWidth(fm.horizontalAdvance("Z -000.0000  Ø 000.0000 in") + 10)
        self.tool_field.setFixedWidth(self.tool_field.fontMetrics().horizontalAdvance(
            "T00  Z -000.0000  Ø 000.0000 in") + 8)
        self.speed_btn.setMinimumWidth(self.speed_btn.fontMetrics().horizontalAdvance("200 % ▾") + 18)

    def minimumSizeHint(self):
        """The compact (two-line) minimum: a narrow canvas wraps the details
        instead of forcing the window wider."""
        from PyQt5.QtCore import QSize
        line1 = sum(b.width() for b in (self.step_back, self.play_btn, self.step_fwd)) + 80 \
            + self.speed_btn.minimumSizeHint().width() + 40
        line2 = self.tool_field.width() + self.readout.width() + 40
        h = super().minimumSizeHint().height()
        return QSize(max(line1, line2), h)

    def set_compact(self, on: bool) -> None:
        """Second line for motion details below ``TRANSPORT_WRAP`` px."""
        on = bool(on)
        if on == self.compact:
            return
        self.compact = on
        for wdg in (self.tool_field, self.play_label, self.section_label, self.readout):
            for lay in (self.line1, self.line2):
                lay.removeWidget(wdg)
        if on:
            self.play_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            self.play_label.setMaximumWidth(16777215)
            self.line2.addWidget(self.tool_field)
            self.line2.addWidget(self.play_label, 1)
            self.line2.addWidget(self.section_label)
            self.line2.addWidget(self.readout)
        else:
            # one line: the scrubber takes the flexible width, details their text width
            self.play_label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
            self.play_label.setMaximumWidth(380)
            self.line1.insertWidget(self.line1.indexOf(self.speed_btn) + 1, self.tool_field)
            self.line1.insertWidget(self.line1.indexOf(self.tool_field) + 1, self.play_label)
            self.line1.addWidget(self.section_label)
            self.line1.addWidget(self.readout)

    SCRUBBER_MIN = 320          # one line only when the scrubber keeps at least this

    def one_line_width(self) -> int:
        fixed = sum(w.width() for w in (self.step_back, self.play_btn, self.step_fwd, self.tool_field,
                                        self.readout))
        # a fixed allowance for the details, so the line does not flip as the text changes
        details = self.play_label.fontMetrics().horizontalAdvance("0000/0000  G76 start 1 pass 12 (predicted)") \
            + self.section_label.fontMetrics().horizontalAdvance("section 0.005 mm")
        return fixed + self.speed_btn.sizeHint().width() + details + self.SCRUBBER_MIN + 8 * 8 + 16

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        # second line below ~850 px (rev 5 P2-P10), or earlier when the
        # details would squeeze the scrubber
        self.set_compact(self.width() < max(TRANSPORT_WRAP, self.one_line_width()))

    def set_readout(self, text: str) -> None:
        self.readout.setText(text)

    def set_tool_point(self, text: str, tip: str = "") -> None:
        self.tool_field.setText(text)
        self.tool_field.setToolTip(tip)

    def set_paused(self, text: str) -> None:
        """'Paused · Change T1 → T4' beside Play; empty hides it."""
        self.pause_label.setText(text)
        self.pause_label.setVisible(bool(text))


class Collapsible(QWidget):
    """A header button that folds its body (Quick Entry, rev 5 Q1)."""
    toggled = pyqtSignal(bool)

    def __init__(self, title: str, body: QWidget, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.head = QToolButton()
        self.head.setObjectName("collapse_head")
        self.head.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.head.setCheckable(True)
        self.head.setChecked(True)
        self.head.setAutoRaise(True)
        self.head.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.title = title
        self.head.toggled.connect(self.set_open)
        self.body = body
        lay.addWidget(self.head)
        lay.addWidget(body)
        self.set_open(True)

    def is_open(self) -> bool:
        return self.body.isVisibleTo(self)

    def set_open(self, on: bool) -> None:
        on = bool(on)
        self.head.blockSignals(True)
        self.head.setChecked(on)
        self.head.blockSignals(False)
        self.head.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self.head.setText(self.title)
        self.body.setVisible(on)
        self.toggled.emit(on)


class PinnedSketch(QWidget):
    """Holds the tool sketch above the inspector's scrolling fields (rev 5 Q1):
    220 px by default, an expand button toggles a taller view."""
    HEIGHTS = (220, 380)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("pinned_sketch")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.expand = QToolButton(self)
        self.expand.setObjectName("sketch_expand")
        self.expand.setCheckable(True)
        self.expand.setAutoRaise(True)
        self.expand.setText("⤢")
        self.expand.setToolTip("Taller tool sketch")
        self.expand.toggled.connect(lambda _on: self._size())
        self.widget = None
        self.hide()

    def set_widget(self, w) -> None:
        self.clear()
        self.widget = w
        w.setMinimumHeight(140)
        self.layout().addWidget(w)
        self.expand.raise_()
        self._size()
        self.show()

    def clear(self) -> None:
        if self.widget is not None:
            self.layout().removeWidget(self.widget)
            self.widget.hide()
            self.widget.deleteLater()
            self.widget = None
        self.hide()

    def _size(self) -> None:
        self.setFixedHeight(self.HEIGHTS[1 if self.expand.isChecked() else 0])

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self.expand.move(4, 4)


class Drawer(QWidget):
    """Bottom drawer: a one-line summary (always visible) over the tabs.

    Closed, only the summary shows: the highest unresolved blocker when there
    is one, else the findings summary. ``summary_clicked`` asks the window to
    focus that blocker."""
    opened = pyqtSignal(bool)
    summary_clicked = pyqtSignal()

    def __init__(self, tabs: QTabWidget, parent=None):
        super().__init__(parent)
        self.tabs = tabs
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.head = QWidget()
        self.head.setObjectName("drawer_head")
        self.head.setAttribute(Qt.WA_StyledBackground, True)
        self.head.setFixedHeight(SUMMARY_H)
        hl = QHBoxLayout(self.head)
        hl.setContentsMargins(6, 0, 8, 0)
        self.toggle = QToolButton()
        self.toggle.setObjectName("drawer_toggle")
        self.toggle.setAutoRaise(True)
        self.toggle.setCheckable(True)
        self.toggle.toggled.connect(self.set_open)
        self.summary = QPushButton("")
        self.summary.setObjectName("drawer_summary")
        self.summary.setProperty("flat", True)
        self.summary.setCursor(Qt.PointingHandCursor)
        self.summary.setStyleSheet("text-align: left;")
        self.summary.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.summary.clicked.connect(self.summary_clicked.emit)
        hl.addWidget(self.toggle)
        hl.addWidget(self.summary, 1)
        lay.addWidget(self.head)
        lay.addWidget(tabs, 1)
        self._open = None
        self.set_open(False)

    def is_open(self) -> bool:
        return bool(self._open)

    def set_open(self, on: bool) -> None:
        on = bool(on)
        if on == self._open:
            return
        self._open = on
        self.toggle.blockSignals(True)
        self.toggle.setChecked(on)
        self.toggle.blockSignals(False)
        self.toggle.setArrowType(Qt.DownArrow if on else Qt.UpArrow)
        self.toggle.setToolTip("Close the drawer" if on else "Open Findings, NGC and Review")
        self.tabs.setVisible(on)
        self.setMaximumHeight(16777215 if on else SUMMARY_H)
        self.setMinimumHeight(SUMMARY_H)
        self.opened.emit(on)

    def show_tab(self, widget, open_: bool = True) -> None:
        self.tabs.setCurrentWidget(widget)
        if open_:
            self.set_open(True)

    def set_summary(self, text: str, kind: str = "") -> None:
        self.summary.setText(text)
        self.summary.setProperty("role", kind)
        col = {"error": theme.current().error, "warn": theme.current().warn}.get(kind)
        self.summary.setStyleSheet("text-align: left;" + (f" color: {col}; font-weight: 600;" if col else ""))
