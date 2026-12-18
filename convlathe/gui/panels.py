"""Bottom panels (findings, NGC with line <-> move sync) and quick entry."""

from __future__ import annotations

from typing import Dict, List, Optional

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QTextCharFormat, QTextCursor, QTextFormat
from PyQt5.QtWidgets import (QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                             QPushButton, QTextEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
                             QComboBox)
from PyQt5.QtGui import QDoubleValidator

from ..units import Kind, Units, from_internal, to_internal

SEV_ORDER = ("refuse", "acknowledge", "warning", "info")


def sev_color(sev: str) -> str:
    from . import theme
    t = theme.current()
    return {"info": t.info, "warning": t.warn, "acknowledge": t.accent, "refuse": t.error}.get(sev, t.muted)


# UX17: routine qualification status moves to the Review summary; evidence
# status itself is unchanged (nothing is promoted to hide a notice).
# UXB-Q5: purely informational evidence notices.
REVIEW_ONLY_CODES = frozenset({"POST_CAPABILITY_UNQUALIFIED", "THREAD_TARGET_UNQUALIFIED",
                               "MULTISTART_UNQUALIFIED",
                               "BLADE_CAPACITY_UNCHECKED"})   # TE-3 coverage notice (PR 24)
# UX21: optional stock coverage is a contextual hint, never a row before Generate.
HINT_CODES = frozenset({"NO_STOCK", "STOCK_UNKNOWN", "STOCK_ASSUMED"})
# UX21 / UXB-Q5: interference and overcut. Refuse/acknowledge = confirmed,
# shown immediately even on untouched items; warning = estimated (uncertain
# target or estimated cutter geometry), shown with the touched item or on
# Generate and labelled as an estimate.
INTERFERENCE_CODES = frozenset({"RAPID_INTO_MATERIAL", "HOLDER_COLLISION", "HOLDER_CONTACT",
                                "START_IN_MATERIAL", "OUTSIDE_TRAVEL", "OUTSIDE_LIMITS",
                                "CROSSES_CENTRE", "COMP_OFF_OVERCUT", "PART_OVERCUT",
                                "PART_OVERCUT_SUSPECTED"})
CONFIRMED = ("refuse", "acknowledge")


def certainty(f) -> str:
    """'confirmed', 'estimated' or '' (not an interference finding)."""
    if f.code not in INTERFERENCE_CODES:
        return ""
    return "confirmed" if f.severity.value in CONFIRMED else "estimated"


def visible_findings(findings, job, touched=frozenset(), generated: bool = False):
    """Split findings for the panel and viewer (UX17, UX21, UXB-Q5).

    Returns ``(rows, hints, review, hidden)``: rows to list, info-level stock
    coverage hints, review-only evidence notices and the number held back
    until Generate. Before Generate a row is listed when it is a confirmed
    interference or overcut (any item), or a warning or worse on a touched
    item (operation, feature, or an operation using a touched tool or
    feature). Generate lists everything.
    """
    touched = set(touched or ())
    rows, hints, review, hidden = [], [], [], 0
    for f in findings:
        sev = f.severity.value
        if f.code in REVIEW_ONLY_CODES and sev == "info":
            review.append(f)
            continue
        if f.code in HINT_CODES and sev == "info":
            hints.append(f)
            continue
        if generated or (f.code in INTERFERENCE_CODES and sev in CONFIRMED) \
                or (sev != "info" and _touches(f, job, touched)):
            rows.append(f)
        else:
            hidden += 1
    return rows, hints, review, hidden


def _touches(f, job, touched: set) -> bool:
    if not touched:
        return False
    if f.op_id in touched or f.feature_id in touched:
        return True
    op = job.operation(f.op_id) if f.op_id else None
    if op is not None and (op.tool_id in touched or touched.intersection(op.feature_ids)):
        return True
    return False


def group_by_cause(findings) -> List[tuple]:
    """[(code, worst severity, [findings])], worst cause first (UX21)."""
    groups: Dict[str, list] = {}
    for f in findings:
        groups.setdefault(f.code, []).append(f)
    out = []
    for code, fs in groups.items():
        worst = min(fs, key=lambda f: SEV_ORDER.index(f.severity.value)
                    if f.severity.value in SEV_ORDER else 9).severity.value
        out.append((code, worst, fs))
    out.sort(key=lambda g: (SEV_ORDER.index(g[1]) if g[1] in SEV_ORDER else 9, g[0]))
    return out


SEV_GLYPH = {"refuse": "✖", "acknowledge": "◆", "warning": "▲", "info": "ℹ"}
WIDE, COMPACT = Qt.UserRole + 1, Qt.UserRole + 2


class FindingsPanel(QWidget):
    """Findings grouped by cause. Quiet until the operator edits something or
    generates (UX21); routine qualification notices go to Review (UX17).

    Rev 5 F1/W12: narrower than ``layout.COMPACT_FINDINGS`` the list reflows to
    one column (severity glyph, concise cause, operation); location and the
    available actions appear under the list for the selected row.
    :meth:`top_blocker` gives the drawer summary its highest unresolved
    blocker."""

    focus_finding = pyqtSignal(object)          # Finding
    acknowledge = pyqtSignal(str)               # finding key
    fix_requested = pyqtSignal(str, object)     # R8: finding_fixes.Fix action, payload

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Cause / message", "Severity", "Operation", "Location"])
        self.tree.setColumnWidth(0, 560)
        self.tree.setColumnWidth(1, 100)
        self.tree.setColumnWidth(2, 180)
        self.tree.itemClicked.connect(self._clicked)
        lay.addWidget(self.tree)
        self.detail = QLabel("")
        self.detail.setObjectName("finding_detail")
        self.detail.setWordWrap(True)
        self.detail.setProperty("role", "muted")
        self.detail.hide()
        lay.addWidget(self.detail)
        # R8 (§3 G): the selected finding's fixes as visible buttons
        self.fix_row = QWidget()
        self.fix_row.setObjectName("finding_fix_row")
        fr = QHBoxLayout(self.fix_row)
        fr.setContentsMargins(0, 0, 0, 0)
        self.fix_label = QLabel("Fix:")
        self.fix_label.setProperty("role", "muted")
        fr.addWidget(self.fix_label)
        self.fix_buttons: List[QPushButton] = []
        for i in range(3):
            b = QPushButton("")
            b.setObjectName(f"finding_fix_{i}")
            b.clicked.connect(lambda _=False, i=i: self._run_fix(i))
            fr.addWidget(b)
            self.fix_buttons.append(b)
        fr.addStretch(1)
        self.fix_row.hide()
        lay.addWidget(self.fix_row)
        self._fixes: List = []
        self._fixing: Optional[str] = None      # cause being fixed; next unresolved follows
        self.compact = False
        self.hint = QLabel("")
        self.hint.setProperty("role", "hint")
        self.hint.setWordWrap(True)
        self.hint.hide()
        lay.addWidget(self.hint)
        row = QHBoxLayout()
        self.status = QLabel("Findings appear for what you edit. Generate (F5) runs every check.")
        self.status.setProperty("role", "muted")
        self.ack_btn = QPushButton("Acknowledge selected")
        self.ack_btn.setEnabled(False)
        self.ack_btn.clicked.connect(self._ack)
        row.addWidget(self.status, 1)
        row.addWidget(self.ack_btn)
        lay.addLayout(row)
        self._findings: List = []
        self.review_findings: List = []
        self.units = Units.MM
        self._last = None

    def _loc(self, f) -> str:
        if not f.location:
            return ""
        z, r = f.location
        return (f"Z{from_internal(z, Kind.AXIAL, self.units):.4g} "
                f"Ø{from_internal(2 * r, Kind.DIAMETER, self.units):.4g}")

    def _item(self, parent, f, job, acked, text=None):
        op = job.operation(f.op_id) if f.op_id else None
        cert = certainty(f)
        sev = f.severity.value + (f" · {cert}" if cert else "") + (" ✓" if f.key in acked else "")
        opname = op.name if op else (f.op_id or "")
        cols = [text or f.message, sev, opname, self._loc(f)]
        it = QTreeWidgetItem(parent, cols) if parent is not None else QTreeWidgetItem(cols)
        it.setData(0, WIDE, cols[0])
        it.setData(0, COMPACT, f"{SEV_GLYPH.get(f.severity.value, '•')} {cols[0]}"
                   + (f"  · {cert}" if cert else "") + (f"  — {opname}" if opname else ""))
        if self.compact:
            it.setText(0, it.data(0, COMPACT))
            it.setForeground(0, QColor(sev_color(f.severity.value)))
        it.setForeground(1, QColor(sev_color(f.severity.value)))
        if f.key in acked:
            # R8: an acknowledgment is tied to the finding's inputs; shown apart
            from . import theme
            font = it.font(0)
            font.setItalic(True)
            for c in range(4):
                it.setFont(c, font)
                it.setForeground(c, QColor(theme.current().muted))
            it.setText(1, f.severity.value + " · acknowledged")
        it.setToolTip(0, f"{f.code}: {f.message}" + ("\nActions: " + ", ".join(f.actions) if f.actions else ""))
        it.setData(0, Qt.UserRole, f)
        return it

    def set_findings(self, findings, job, notes: List[str] = (), touched=frozenset(),
                     generated: bool = False) -> None:
        self._last = (list(findings), job, list(notes), set(touched or ()), generated)
        self.tree.clear()
        self.detail.setText("")
        self.detail.hide()
        self._findings = list(findings)
        rows, hints, review, hidden = visible_findings(self._findings, job, touched, generated)
        self.review_findings = review
        acked = set(job.acknowledged)
        for code, worst, fs in group_by_cause(rows):
            if len(fs) == 1:
                self.tree.addTopLevelItem(self._item(None, fs[0], job, acked))
                continue
            title = f"{_cause_title(code, fs)}  ({len(fs)})"
            head = QTreeWidgetItem([title, worst, "", ""])
            head.setData(0, WIDE, title)
            head.setData(0, COMPACT, f"{SEV_GLYPH.get(worst, '•')} {title}")
            if self.compact:
                head.setText(0, head.data(0, COMPACT))
            head.setForeground(1, QColor(sev_color(worst)))
            head.setToolTip(0, code)
            f0 = head.font(0)
            f0.setBold(True)
            head.setFont(0, f0)
            self.tree.addTopLevelItem(head)
            for f in fs:
                self._item(head, f, job, acked)
            head.setExpanded(worst in ("refuse", "acknowledge"))
        if generated or touched:
            for msg in notes:
                it = QTreeWidgetItem([msg, "note", "", ""])
                it.setForeground(1, QColor(sev_color("")))
                self.tree.addTopLevelItem(it)
        self.hint.setVisible(bool(hints))
        if hints:
            self.hint.setText("Tip: " + hints[0].message.rstrip(".") +
                              ". Declaring stock (Setup) lets roughing and rapids be checked against it.")
        counts: Dict[str, int] = {}
        for f in rows:
            counts[f.severity.value] = counts.get(f.severity.value, 0) + 1
        if not generated and not rows:
            summary = "Findings appear for what you edit. Generate (F5) runs every check."
        else:
            summary = " · ".join(f"{counts[k]} {k}" for k in SEV_ORDER if k in counts) or "No findings"
        if hidden:
            summary += f"   ({hidden} more on Generate)"
        if review:
            summary += "   · qualification status in Review"
        self._summary = summary
        self.status.setText(self._summary + self._check_note)
        self._show_fixes(None)
        if self._fixing is not None:
            self.select_next_unresolved(self._fixing)
            self._fixing = None

    # ---- R8 fix row ---------------------------------------------------------
    def _items(self):
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        out = []
        while stack:
            it = stack.pop(0)
            out.append(it)
            stack = [it.child(c) for c in range(it.childCount())] + stack
        return out

    def select_next_unresolved(self, fixed_code: Optional[str] = None):
        """After an edit, move to the next unresolved cause (a different cause
        than the one just fixed when it is still listed) without moving the
        view. Returns the finding selected, or None."""
        if self._last is None:
            return None
        job = self._last[1]
        acked = set(job.acknowledged)
        cands = [it for it in self._items() if it.data(0, Qt.UserRole) is not None]
        open_ = [it for it in cands if it.data(0, Qt.UserRole).key not in acked
                 and it.data(0, Qt.UserRole).severity.value in ("refuse", "acknowledge", "warning")]
        pick = next((it for it in open_ if it.data(0, Qt.UserRole).code != fixed_code), None) \
            or (open_[0] if open_ else None)
        if pick is None:
            return None
        self.tree.setCurrentItem(pick)
        f = pick.data(0, Qt.UserRole)
        self._describe(f)
        return f

    def _show_fixes(self, f) -> None:
        from .finding_fixes import fixes
        self._fixes = fixes(f, self._last[1]) if (f is not None and self._last is not None) else []
        for b, x in zip(self.fix_buttons, self._fixes + [None] * 3):
            b.setVisible(x is not None)
            if x is not None:
                b.setText(x.label)
        self.fix_row.setVisible(bool(self._fixes))

    def _run_fix(self, i: int) -> None:
        if i >= len(self._fixes):
            return
        it = self.tree.currentItem()
        f = it.data(0, Qt.UserRole) if it is not None else None
        self._fixing = f.code if f is not None else None
        x = self._fixes[i]
        self.fix_requested.emit(x.action, x.payload)

    def set_compact(self, on: bool) -> None:
        on = bool(on)
        if on == self.compact:
            return
        self.compact = on
        for c in (1, 2, 3):
            self.tree.setColumnHidden(c, on)
        self.tree.setHeaderHidden(on)
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            it = stack.pop()
            stack += [it.child(c) for c in range(it.childCount())]
            txt = it.data(0, COMPACT if on else WIDE)
            if txt:
                it.setText(0, txt)
        self.detail.setVisible(on and bool(self.detail.text()))

    def resizeEvent(self, ev) -> None:
        from .layout import COMPACT_FINDINGS
        super().resizeEvent(ev)
        self.set_compact(self.width() < COMPACT_FINDINGS)
        if not self.compact:
            w = self.tree.viewport().width()
            self.tree.setColumnWidth(0, max(260, int(w * 0.55)))
            self.tree.setColumnWidth(1, 110)
            self.tree.setColumnWidth(2, max(120, int(w * 0.18)))

    def top_blocker(self):
        """The highest unresolved finding on the list (refuse first, then an
        unacknowledged acknowledge, then warnings), or None."""
        if self._last is None:
            return None
        findings, job, _n, touched, generated = self._last
        rows = visible_findings(findings, job, touched, generated)[0]
        acked = set(job.acknowledged)
        open_ = [f for f in rows if not (f.severity.value == "acknowledge" and f.key in acked)
                 and f.severity.value in ("refuse", "acknowledge", "warning")]
        if not open_:
            return None
        return min(open_, key=lambda f: SEV_ORDER.index(f.severity.value))

    def counts(self) -> Dict[str, int]:
        if self._last is None:
            return {}
        findings, job, _n, touched, generated = self._last
        out: Dict[str, int] = {}
        for f in visible_findings(findings, job, touched, generated)[0]:
            out[f.severity.value] = out.get(f.severity.value, 0) + 1
        return out

    def refresh_units(self) -> None:
        if self._last is not None:
            findings, job, notes, touched, generated = self._last
            self.set_findings(findings, job, notes, touched, generated)

    _summary = "Findings appear for what you edit. Generate (F5) runs every check."
    _check_note = ""

    def set_checking(self, running: bool, seconds: Optional[float] = None) -> None:
        """W1-Q2: material and holder checks run in the background; say so
        until they report, so a short list is not read as a clean result."""
        if running:
            self._check_note = "   ⏳ checking material and holder…"
        elif seconds is not None:
            self._check_note = f"   ✓ material and holder checked ({seconds:.1f} s)"
        else:
            self._check_note = ""
        self.status.setText(self._summary + self._check_note)
        self.status.setProperty("role", "warn" if running else "muted")
        from .theme import repolish
        repolish(self.status)

    def _clicked(self, it, _col) -> None:
        f = it.data(0, Qt.UserRole)
        self._describe(f)
        if f:
            self.focus_finding.emit(f)

    def _describe(self, f) -> None:
        self.ack_btn.setEnabled(bool(f) and f.severity.value == "acknowledge")
        if f:
            loc = self._loc(f)
            self.detail.setText((f"At {loc}" if loc else "")
                                + ("   Actions: " + ", ".join(f.actions) if f.actions else ""))
        else:
            self.detail.setText("")
        self.detail.setVisible(self.compact and bool(self.detail.text()))
        self._show_fixes(f or None)

    def _ack(self) -> None:
        it = self.tree.currentItem()
        f = it.data(0, Qt.UserRole) if it else None
        if f:
            self.acknowledge.emit(f.key)


def _cause_title(code: str, fs) -> str:
    """A readable heading for a group: the code in words."""
    return code.replace("_", " ").capitalize()


class TouchTracker:
    """Which items the operator has edited since load (UX21). The main window
    feeds it the selection at each document change; ``touched`` goes to
    ``FindingsPanel.set_findings``. Loading or New resets it."""

    def __init__(self):
        self.touched: set = set()
        self.generated = False

    def reset(self) -> None:
        self.touched.clear()
        self.generated = False

    def edited(self, kind: str, ident) -> None:
        if kind in ("op", "feature", "tool") and ident:
            self.touched.add(ident)
        self.generated = False if kind == "reset" else self.generated

    def edited_new(self, before_ids: set, job) -> None:
        """Mark items that appeared in this edit (quick entry, Add, duplicate)."""
        now = {o.id for o in job.operations} | {f.id for f in job.features} | {t.id for t in job.tools}
        self.touched |= now - before_ids


class NgcPanel(QWidget):
    """Read-only program text. Clicking a line reports its move ids; the
    playback position highlights the lines of the current move."""

    line_moves = pyqtSignal(list)               # move ids for the clicked line

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        self.info = QLabel("No program")
        lay.addWidget(self.info)
        from .gcode_view import GCodeView      # Industry Edit-tab colours + line numbers
        self.text = GCodeView()
        self.text.cursorPositionChanged.connect(self._cursor)
        lay.addWidget(self.text)
        self.line_map: Dict[int, List[str]] = {}
        self.move_lines: Dict[str, List[int]] = {}
        self._quiet = False
        self.draft = False

    def set_result(self, post, stale: bool = False, note: str = "", draft: bool = False,
                   decision=None) -> None:
        """``draft``: the output decision blocked this text (R1). It is still
        shown for diagnosis, under an unmistakable label, and is never what
        Save & Generate or Export writes."""
        self._quiet = True
        self.draft = bool(post is not None and draft)
        if post is None:
            self.text.setPlainText("")
            self.line_map, self.move_lines = {}, {}
            self.info.setText(note or "No program")
        else:
            self.text.setPlainText(post.text)
            self.line_map = dict(post.line_map or {})
            self.move_lines = dict(post.move_lines or {})
            head = "DRAFT · output blocked, not written · " if self.draft else ""
            state = f" · {decision.state.value}" if decision is not None and not self.draft else ""
            self.info.setText(f"{head}{post.units.value} · {len(post.text.splitlines())} lines · "
                              f"rev {post.job_revision} · sha256 {post.digest[:12]}{state}"
                              + ("   ⚠ Previous revision. Generate (F5) to update." if stale else ""))
        self.info.setProperty("role", "error" if self.draft or stale else "")
        from .theme import repolish
        repolish(self.info)
        self._quiet = False

    def mark_stale(self, stale: bool, job_revision: Optional[int] = None) -> None:
        """R1: after a committed edit the shown program is the previous
        revision; cross-highlighting is suspended until they match."""
        t = self.info.text().split("   ⚠")[0]
        msg = ""
        if stale:
            msg = "   ⚠ Previous revision" + (f": the job is now at rev {job_revision}"
                                             if job_revision is not None else "") + ". Generate (F5) to update."
        self.info.setText(t + msg)
        self.info.setProperty("role", "error" if stale or getattr(self, "draft", False) else "")
        from .theme import repolish
        repolish(self.info)
        if stale:
            self.text.show_lines([])

    def show_move(self, move_id: Optional[str], cycle: Optional[str] = None) -> None:
        """Highlight the lines of a move. For a native cycle parent only the cycle
        line itself (G76 / G83 ...), not its plane change or G80 cancel."""
        lines = self.move_lines.get(move_id, []) if move_id else []
        if cycle and lines:
            import re
            rx = re.compile(r"\b" + re.escape(cycle) + r"\b", re.I)
            doc = self.text.document()
            hit = [ln for ln in lines if rx.search(doc.findBlockByNumber(ln - 1).text())]
            lines = hit or lines
        self.text.show_lines(lines)

    def restyle(self) -> None:
        self.text.restyle()

    def _cursor(self) -> None:
        if self._quiet:
            return
        ln = self.text.textCursor().blockNumber() + 1
        ids = self.line_map.get(ln) or self.line_map.get(str(ln)) or []
        if ids:
            self.line_moves.emit(list(ids))


class QuickEntry(QGroupBox):
    """Quick Turning (UX review 5.2 §3 A): one diameter and two Z limits make
    ONE OD or ID Profile with rough and finish on.

    Keyboard: Ø has focus on entry; the OD / ID toggle sets the side (Alt+O /
    Alt+I); Tab runs Ø, Z front, Z back, stock (Existing bore Ø for ID).
    Return moves to the next empty required field and commits once Ø and
    both Z limits are filled; Ctrl+Enter commits from any field, as does
    the Add button. A one-line consequence summary shows before commit,
    reversed Z limits show the normalized pair with Swap, and an assumed new
    tool is flagged. Options change rough only / finish only / both, the
    tool pair and the layer direction. After a commit: Edit rough, Edit
    finish and Add next diameter (previous back Z becomes the next front);
    pressing Return again on the same values does not add a duplicate.

    ``turn`` carries (d, z_front, z_back, stock_d|None, side) in mm and
    ``options`` holds the disclosure choices for the receiver."""

    turn = pyqtSignal(float, float, float, object, str)     # d, z_front, z_back, stock_d|None, side (mm)
    edit_stage = pyqtSignal(str)                            # "rough" | "finish": open that section

    def __init__(self, parent=None):
        super().__init__("", parent)
        from PyQt5.QtWidgets import QButtonGroup, QShortcut, QToolButton
        from PyQt5.QtGui import QKeySequence
        self.units = Units.MM
        self.job_source = None           # callable -> current Job (consequence summary), set by the window
        self.last_op: Optional[str] = None
        self._last_key = None            # values of the last commit (no accidental duplicate)
        self._repeat_armed = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(4)
        # OD / ID toggle
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self.od_btn, self.id_btn = QPushButton("&OD"), QPushButton("&ID")
        self.side_group = QButtonGroup(self)
        for b, key in ((self.od_btn, "od"), (self.id_btn, "id")):
            b.setCheckable(True)
            b.setObjectName(f"quick_side_{key}")
            b.setProperty("inspectKey", f"quick_side_{key}")
            b.setToolTip("Outside diameter (Alt+O)" if key == "od" else "Bore (Alt+I)")
            self.side_group.addButton(b)
            row.addWidget(b)
        self.od_btn.setChecked(True)
        row.addStretch(1)
        outer.addLayout(row)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.d, self.zf, self.zb, self.stock = (QLineEdit() for _ in range(4))
        for w, key in ((self.d, "quick_d"), (self.zf, "quick_zf"), (self.zb, "quick_zb"),
                       (self.stock, "quick_stock")):
            v = QDoubleValidator()
            v.setNotation(QDoubleValidator.StandardNotation)
            w.setValidator(v)
            w.setObjectName(key)
            w.returnPressed.connect(lambda w=w: self._return(w))
            w.textChanged.connect(self._changed)
        self.stock.setPlaceholderText("optional")
        self.labels = [QLabel() for _ in range(4)]
        for lab, w in zip(self.labels, (self.d, self.zf, self.zb, self.stock)):
            form.addRow(lab, w)
        outer.addLayout(form)
        # reversed Z limits: normalized pair + Swap
        self.swap_row = QWidget()
        sr = QHBoxLayout(self.swap_row)
        sr.setContentsMargins(0, 0, 0, 0)
        self.swap_note = QLabel("")
        self.swap_note.setWordWrap(True)
        self.swap_note.setProperty("role", "warn")
        self.swap_btn = QPushButton("Swap")
        self.swap_btn.setObjectName("quick_swap")
        self.swap_btn.clicked.connect(self.swap)
        sr.addWidget(self.swap_note, 1)
        sr.addWidget(self.swap_btn)
        outer.addWidget(self.swap_row)
        # options disclosure
        self.opt_head = QToolButton()
        self.opt_head.setObjectName("quick_options")
        self.opt_head.setText("Options")
        self.opt_head.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.opt_head.setArrowType(Qt.RightArrow)
        self.opt_head.setAutoRaise(True)
        self.opt_head.setCheckable(True)
        outer.addWidget(self.opt_head)
        self.opts = QWidget()
        ol = QFormLayout(self.opts)
        ol.setContentsMargins(12, 0, 0, 0)
        ol.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.stages = QComboBox()
        self.stages.setObjectName("quick_stages")
        for text, key in (("Rough + finish", "both"), ("Rough only", "rough"), ("Finish only", "finish")):
            self.stages.addItem(text, key)
        self.rough_t, self.finish_t = QLineEdit(), QLineEdit()
        from PyQt5.QtGui import QIntValidator
        for w, key in ((self.rough_t, "quick_rough_t"), (self.finish_t, "quick_finish_t")):
            w.setValidator(QIntValidator(1, 999))
            w.setObjectName(key)
            w.setPlaceholderText("auto")
            w.textChanged.connect(self._changed)
            w.returnPressed.connect(lambda w=w: self._return(w))
        self.finish_t.setPlaceholderText("same")
        self.direction = QComboBox()
        self.direction.setObjectName("quick_direction")
        self.direction.addItem("Along Z (turning passes)", "z")
        self.direction.addItem("Along X (facing passes)", "x")
        ol.addRow("Stages", self.stages)
        ol.addRow("Rough T", self.rough_t)
        ol.addRow("Finish T", self.finish_t)
        ol.addRow("Layers", self.direction)
        hint = QLabel("Feeds, DOC and stock to leave: edit the profile after adding it.")
        hint.setWordWrap(True)
        hint.setProperty("role", "muted")
        ol.addRow(hint)
        self.opts.setVisible(False)
        outer.addWidget(self.opts)
        self.opt_head.toggled.connect(self._toggle_options)
        for c in (self.stages, self.direction):
            c.currentIndexChanged.connect(self._changed)
        # consequence line, commit
        self.preview = QLabel("")
        self.preview.setObjectName("quick_preview")
        self.preview.setWordWrap(True)
        outer.addWidget(self.preview)
        self.assumed = QLabel("")
        self.assumed.setObjectName("quick_assumed")
        self.assumed.setWordWrap(True)
        self.assumed.setProperty("role", "hint")
        outer.addWidget(self.assumed)
        self.btn = QPushButton("Add OD Profile")
        self.btn.setObjectName("quick_add")
        self.btn.setDefault(True)
        self.btn.setToolTip("Ctrl+Enter from any field")
        self.btn.clicked.connect(lambda: self._go(explicit=True))
        outer.addWidget(self.btn)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        outer.addWidget(self.msg)
        # after a commit
        self.after = QWidget()
        from PyQt5.QtWidgets import QGridLayout
        al = QGridLayout(self.after)
        al.setContentsMargins(0, 0, 0, 0)
        self.edit_rough_btn = QPushButton("Edit rough")
        self.edit_finish_btn = QPushButton("Edit finish")
        self.next_btn = QPushButton("Add next diameter")
        for b, key, pos in ((self.edit_rough_btn, "quick_edit_rough", (0, 0, 1, 1)),
                            (self.edit_finish_btn, "quick_edit_finish", (0, 1, 1, 1)),
                            (self.next_btn, "quick_next", (1, 0, 1, 2))):
            b.setObjectName(key)
            al.addWidget(b, *pos)
        self.edit_rough_btn.clicked.connect(lambda: self.edit_stage.emit("rough"))
        self.edit_finish_btn.clicked.connect(lambda: self.edit_stage.emit("finish"))
        self.next_btn.clicked.connect(self.next_diameter)
        self.after.setVisible(False)
        outer.addWidget(self.after)
        for seq in ("Ctrl+Return", "Ctrl+Enter"):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(lambda: self._go(explicit=True))
        self.side_group.buttonToggled.connect(lambda *_: self._side_changed())
        self.setTabOrder(self.d, self.zf)
        self.setTabOrder(self.zf, self.zb)
        self.setTabOrder(self.zb, self.stock)
        self.field_units, self.exact = {}, {}     # R1: unit each draft text was typed in
        for w, _k in self._kinds():
            w.textEdited.connect(lambda _t, w=w: self._typed(w))
        self.set_units(Units.MM)
        self._side_changed()

    # ---- side, options ------------------------------------------------------------
    def side(self) -> str:
        return "id" if self.id_btn.isChecked() else "od"

    def set_side(self, side: str) -> None:
        (self.id_btn if side == "id" else self.od_btn).setChecked(True)

    def _side_changed(self) -> None:
        self.btn.setText("Add ID Profile" if self.side() == "id" else "Add OD Profile")
        self._relabel()
        self._changed()

    def _toggle_options(self, on: bool) -> None:
        self.opts.setVisible(on)
        self.opt_head.setArrowType(Qt.DownArrow if on else Qt.RightArrow)

    def options(self) -> dict:
        """Disclosure choices: stages ("both" | "rough" | "finish"), rough
        and finish T numbers (None = automatic / same) and layer direction."""
        def num(w):
            try:
                return int(w.text())
            except ValueError:
                return None
        return {"stages": self.stages.currentData(), "rough_tool": num(self.rough_t),
                "finish_tool": num(self.finish_t), "direction": self.direction.currentData()}

    def _typed(self, w) -> None:
        """Typing continues the draft in the unit it was started in (shown
        beside the field); clearing the field returns it to the view units."""
        self.exact.pop(w, None)
        if not w.text().strip() and self.field_units.get(w, self.units) is not self.units:
            self.field_units[w] = self.units
            self._relabel()

    def _kinds(self):
        return ((self.d, Kind.DIAMETER), (self.zf, Kind.AXIAL), (self.zb, Kind.AXIAL),
                (self.stock, Kind.DIAMETER))

    def set_units(self, units: Units) -> None:
        """R1 (UX review 5.2 §1 item 2): a view-unit switch never changes the
        meaning of typed text. A complete number is converted from the unit
        it was typed in (exactly, through the stored mm value); incomplete
        text keeps its original unit, shown beside the field, until resolved."""
        from ..units import convert_text
        old = getattr(self, "units", units)
        if not hasattr(self, "field_units"):
            self.field_units, self.exact = {}, {}
        for w, kind in self._kinds():
            src = self.field_units.get(w, old)
            text = w.text()
            if not text.strip() or src is units:
                self.field_units[w] = units
                continue
            exact = self.exact.get(w)
            if exact is not None and exact[1] == text:
                from ..units import display_number
                new, mm = display_number(exact[0], kind, units), exact[0]
            else:
                new, mm = convert_text(text, kind, src, units)
            if mm is None:
                self.field_units[w] = src                    # incomplete: keep its unit
                continue
            w.blockSignals(True)
            w.setText(new)
            w.blockSignals(False)
            self.exact[w] = (mm, new)
            self.field_units[w] = units
        self.units = units
        self._relabel()

    def _names(self):
        return ("Ø", "Z front", "Z back", "Stock Ø" if self.side() == "od" else "Existing bore Ø")

    def _relabel(self) -> None:
        pending = []
        for lab, name, (w, _k) in zip(self.labels, self._names(), self._kinds()):
            fu = self.field_units.get(w, self.units)
            lab.setText(f"{name} ({fu.value})" + (" ⚠" if fu is not self.units else ""))
            if fu is not self.units:
                pending.append(f"{name} is still in {fu.value}")
        if pending:
            self.report("Unfinished entry kept in its original unit: " + "; ".join(pending)
                        + ". Finish or clear it.", ok=False)
        elif self.msg.text().startswith("Unfinished entry"):
            self.report("")

    def has_draft(self) -> bool:
        return any(w.text().strip() for w, _k in self._kinds())

    def clear_draft(self) -> None:
        """Job replaced: the draft belonged to the old job."""
        for w, _k in self._kinds():
            w.clear()
        self.field_units, self.exact = {}, {}
        self._last_key, self.last_op = None, None
        self.after.setVisible(False)
        self._relabel()
        self.report("")

    def _value(self, w, kind):
        fu = self.field_units.get(w, self.units)
        exact = self.exact.get(w)
        if exact is not None and exact[1] == w.text():
            return exact[0]
        return to_internal(float(w.text()), kind, fu)

    def _values(self):
        """(d, zf, zb, stock) in mm; None where empty or not a number."""
        out = []
        for w, kind in self._kinds():
            try:
                out.append(self._value(w, kind) if w.text().strip() else None)
            except ValueError:
                out.append(None)
        return tuple(out)

    # ---- live consequence line ------------------------------------------------------
    def _changed(self, *_a) -> None:
        self._repeat_armed = False
        d, zf, zb, stock = self._values()
        from . import quick
        from ..units import display
        job = self.job_source() if self.job_source else None
        if job is None:
            from ..model.document import Job
            job = Job()
        o = self.options()
        pv = quick.journal_preview(job, d, zf, zb, stock, self.side(), o["stages"], o["rough_tool"],
                                   o["finish_tool"], o["direction"])
        self.preview.setText(pv["text"])
        self.assumed.setText("\n".join(pv["assumed"]))
        self.assumed.setVisible(bool(pv["assumed"]))
        if pv["swapped"]:
            self.swap_note.setText(f"Z limits are reversed: front Z{display(pv['front'], Kind.AXIAL, self.units)}, "
                                   f"back Z{display(pv['back'], Kind.AXIAL, self.units)}")
        self.swap_row.setVisible(bool(pv["swapped"]))

    def swap(self) -> None:
        """Exchange the Z front and Z back texts (and their typed units)."""
        a, b = self.zf.text(), self.zb.text()
        fa, fb = self.field_units.get(self.zf), self.field_units.get(self.zb)
        ea, eb = self.exact.get(self.zf), self.exact.get(self.zb)
        self.zf.setText(b)
        self.zb.setText(a)
        for w, fu, ex in ((self.zf, fb, eb), (self.zb, fa, ea)):
            self.field_units.pop(w, None)
            self.exact.pop(w, None)
            if fu is not None:
                self.field_units[w] = fu
            if ex is not None:
                self.exact[w] = ex
        self._relabel()
        self._changed()

    # ---- keyboard -------------------------------------------------------------------------
    def _return(self, w) -> None:
        """Return advances to the next empty required field; once Ø and both
        Z limits are filled it commits (never a duplicate of the last one)."""
        for f in (self.d, self.zf, self.zb):
            if not f.text().strip():
                f.setFocus()
                return
        self._go(explicit=False)

    def focus_entry(self) -> None:
        self.d.setFocus()
        self.d.selectAll()

    def _key(self, d, zf, zb, stock):
        return (round(d, 6), round(max(zf, zb), 6), round(min(zf, zb), 6),
                None if stock is None else round(stock, 6),
                self.side(), tuple(sorted(self.options().items())))

    def _go(self, explicit: bool = True) -> None:
        try:
            d = self._value(self.d, Kind.DIAMETER)
            zf = self._value(self.zf, Kind.AXIAL)
            zb = self._value(self.zb, Kind.AXIAL)
        except ValueError:
            self.report("Enter Ø, Z front and Z back.", ok=False)
            for f in (self.d, self.zf, self.zb):
                if not f.text().strip():
                    f.setFocus()
                    break
            return
        st = self.stock.text().strip()
        try:
            stock = self._value(self.stock, Kind.DIAMETER) if st else None
        except ValueError:
            self.report(f"{self._names()[3]} is not a number.", ok=False)
            return
        key = self._key(d, zf, zb, stock)
        if key == self._last_key and not (explicit and self._repeat_armed):
            self._repeat_armed = explicit
            self.report("This diameter was just added. Change a value, or press "
                        f"{self.btn.text()} again to add a second, identical toolpath.", ok=False)
            return
        if zb > zf:                       # show what is created: swap the texts first
            self.swap()
            zf, zb = zb, zf
        self.msg.setText("")
        self._pending_key = key
        self.turn.emit(d, zf, zb, stock, self.side())

    def committed(self, op_id: str, text: str) -> None:
        """The receiver created the profile: remember it, offer the follow-ups."""
        self.last_op = op_id
        self._changed()                   # the job now has the tools: refresh the consequence line
        self._last_key = getattr(self, "_pending_key", None)
        self._repeat_armed = False
        self.opt_head.setChecked(False)
        self.after.setVisible(True)
        self.report(text)

    def next_diameter(self) -> None:
        """Previous back Z becomes the next front; Ø and back Z are cleared."""
        zb_text, zb_unit, zb_exact = self.zb.text(), self.field_units.get(self.zb), self.exact.get(self.zb)
        self.zf.setText(zb_text)
        self.field_units.pop(self.zf, None)
        self.exact.pop(self.zf, None)
        if zb_unit is not None:
            self.field_units[self.zf] = zb_unit
        if zb_exact is not None:
            self.exact[self.zf] = zb_exact
        for w in (self.d, self.zb):
            w.clear()
            self.field_units.pop(w, None)
            self.exact.pop(w, None)
        self._last_key = None
        self.after.setVisible(False)
        self._relabel()
        self.report("Next diameter: front Z carried over from the previous back Z.")
        self.focus_entry()

    def report(self, text: str, ok: bool = True) -> None:
        self.msg.setText(text)
        self.msg.setProperty("role", "ok" if ok else "error")
        from .theme import repolish
        repolish(self.msg)
