"""Visual debug aid: a short, stable code on every panel and control.

Purpose: let a person and an AI talk about the same on-screen element
("move I14 above I9") instead of describing pixels. Same tool, keys and
format as the Conversational Mill GUI (convmill/gui/inspect.py), adapted to
this window:

* F12 toggles the overlay: outlines and a code such as ``T3`` on each
  named widget. Shift+F12 opens a legend window (code, element, text).
* ``assign_names(win)`` gives every widget a dotted name from the Python
  attribute path that holds it (``form.f_feed``). Widgets held only by a
  layout are named from their owner and a fixed ``inspectKey`` property (or
  a form field's ``f:<key>`` object name), else their text
  (``main.b_generate_program``). Names live in the Qt property
  ``inspectName``; ``objectName`` is left alone.
* Codes come from ``inspect_codes.json``, which is append-only, so ``T3``
  means the same control in every later build. New names show a
  provisional code with ``*`` until registered with
  ``python -m convlathe.gui.inspect --update-codes``.
* ``capture_sheet(win, outdir)`` saves each bottom tab with and without
  codes, plus ``names.txt`` (code, name, class, geometry, text).
  CLI: ``python -m convlathe.gui.inspect --sheet DIR [job.json]``.

The toolpath and material debug layers (move ids, nose and tip points,
cells, contacts) are separate: View > Toolpath debug layers (Ctrl+F12).

Display only: nothing here changes the job.
"""

from __future__ import annotations

import json
import os
import re
import sys
from typing import Optional

from PyQt5 import sip
from PyQt5.QtCore import QEvent, QPoint, QRect, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter, QPen
from PyQt5.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractScrollArea, QAbstractSpinBox,
                             QApplication, QComboBox, QFrame, QGroupBox, QLabel, QLineEdit,
                             QPlainTextEdit, QShortcut, QTabBar, QTableWidget,
                             QTableWidgetItem, QTabWidget, QTextEdit, QVBoxLayout, QWidget)

PROP = "inspectName"
_OWN_MODULE = "convlathe.gui."

# Window attribute -> name prefix, in naming order.
ROOTS = (("steps", "steps"), ("tree", "tree"), ("view", "view"), ("readout_row", "playback"),
         ("quick", "quick"), ("form", "form"), ("findings", "findings"), ("ngc", "ngc"),
         ("review", "review"), ("empty_card", "start"))

# Name prefix -> code letter.
LETTERS = {"main": "W", "steps": "S", "tree": "T", "view": "V", "playback": "P",
           "quick": "Q", "form": "I", "findings": "F", "ngc": "F", "review": "R", "start": "E"}

# Kinds that get a fallback name when no attribute holds them.
_FALLBACK = ((QAbstractButton, "b"), (QGroupBox, "box"), (QComboBox, "combo"),
             (QLineEdit, "field"), (QAbstractSpinBox, "spin"), (QAbstractItemView, "view"),
             (QPlainTextEdit, "text"), (QTextEdit, "text"))

# Children Qt builds inside these are implementation detail.
_QT_INTERNAL = (QAbstractSpinBox, QAbstractItemView, QComboBox, QTabWidget, QTabBar)

CODES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inspect_codes.json")
_registry: Optional[dict] = None


def _slug(text: str, words: int = 3) -> str:
    parts = re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split()[:words]
    return "_".join(parts)[:24].rstrip("_")


def name_of(w: QWidget) -> str:
    v = w.property(PROP)
    return v if isinstance(v, str) else ""


# ------------------------------------------------------------------ codes
def load_codes(path: str = CODES_FILE) -> dict:
    """{letter: {name: number}} from the committed registry ({} if missing)."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _letter(name: str) -> str:
    return LETTERS.get(name.split(".", 1)[0], "X")


def assign_codes(names, registry: Optional[dict] = None) -> dict:
    """{name: code}. Unregistered names get a provisional code marked '*'."""
    global _registry
    if registry is None:
        if _registry is None:
            _registry = load_codes()
        registry = _registry
    out, extra = {}, {}
    for name in sorted(names):
        letter = _letter(name)
        table = registry.get(letter, {})
        if name in table:
            out[name] = f"{letter}{table[name]}"
        else:
            extra[letter] = extra.get(letter, 0) + 1
            out[name] = f"{letter}{max(table.values(), default=0) + extra[letter]}*"
    return out


def update_codes(names, path: str = CODES_FILE) -> int:
    """Append codes for names not yet registered; never renumber."""
    global _registry
    registry = load_codes(path)
    added = 0
    for name in sorted(names):
        table = registry.setdefault(_letter(name), {})
        if name not in table:
            table[name] = max(table.values(), default=0) + 1
            added += 1
    with open(path, "w", encoding="utf-8") as f:
        json.dump({k: registry[k] for k in sorted(registry)}, f, indent=1)
        f.write("\n")
    _registry = None
    return added


# ------------------------------------------------------------------ names
def _walk_attrs(obj, prefix: str, taken: dict, seen: set) -> None:
    for attr, val in sorted(vars(obj).items()):
        if attr.startswith("__"):
            continue
        label = attr.lstrip("_")
        items = []
        if isinstance(val, QWidget):
            items = [(f"{prefix}.{label}", val)]
        elif isinstance(val, (list, tuple)):
            items = [(f"{prefix}.{label}{i}", v) for i, v in enumerate(val)
                     if isinstance(v, QWidget)]
        elif isinstance(val, dict):
            items = [(f"{prefix}.{label}_{_slug(str(k)) or i}", v)
                     for i, (k, v) in enumerate(val.items()) if isinstance(v, QWidget)]
        for name, w in items:
            _claim(w, name, taken, seen, recurse=True)


def _claim(w: QWidget, name: str, taken: dict, seen: set, recurse: bool) -> None:
    if id(w) in seen or sip.isdeleted(w):     # forms keep stale refs to rebuilt widgets
        return
    seen.add(id(w))
    base, n = name, 2
    while name in taken:
        name = f"{base}_{n}"
        n += 1
    taken[name] = w
    w.setProperty(PROP, name)
    if recurse and type(w).__module__.startswith(_OWN_MODULE):
        _walk_attrs(w, name, taken, seen)


def _owner_name(w: QWidget) -> str:
    p = w.parentWidget()
    while p is not None:
        n = name_of(p)
        if n:
            return n
        p = p.parentWidget()
    return "main"


def _key(w: QWidget) -> str:
    """A fixed key set by the code that built the widget (a form field's name)."""
    v = w.property("inspectKey")
    if isinstance(v, str) and v:
        return v
    on = w.objectName() or ""
    return on[2:] if on.startswith("f:") else ""


def _fallback_text(w: QWidget) -> str:
    if isinstance(w, QGroupBox):
        return w.title()
    if isinstance(w, QAbstractButton):
        return w.text() or w.toolTip()
    if isinstance(w, QComboBox):
        return w.currentText()
    if isinstance(w, QLineEdit) and w.placeholderText():
        return w.placeholderText()
    return w.accessibleName() or w.toolTip()


def assign_names(win) -> dict:
    """Give stable names; returns {name: widget}. Safe to call again.

    Crash-safe walk (intermittent segfault in w.parentWidget()): retired
    panels are deleted first (DeferredDelete) and garbage-collected, then the
    cyclic GC is paused for the walk, so a Python-owned widget cannot be
    collected (deleting its C++ children) while we hold wrappers to them.
    Wrappers already deleted are skipped."""
    import gc
    from PyQt5.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    gc.collect()
    was = gc.isenabled()
    gc.disable()
    try:
        return _assign_names(win)
    finally:
        if was:
            gc.enable()


def _assign_names(win) -> dict:
    taken: dict = {}
    seen: set = {id(win)}
    for attr in ("inspect_overlay", "inspect_legend"):
        extra = getattr(win, attr, None)
        if extra is not None:
            seen.add(id(extra))
    for attr, prefix in ROOTS:
        root = getattr(win, attr, None)
        if isinstance(root, QWidget) and not sip.isdeleted(root):
            _claim(root, prefix, taken, seen, recurse=True)
    _walk_attrs(win, "main", taken, seen)
    for w in win.findChildren(QWidget):          # widget-tree order: stable
        if id(w) in seen or isinstance(w, InspectOverlay) or sip.isdeleted(w):
            continue
        try:
            if isinstance(w.parentWidget(), _QT_INTERNAL) or w.objectName().startswith("qt_"):
                continue
        except RuntimeError:                     # deleted under the wrapper
            continue
        for kind, short in _FALLBACK:
            if isinstance(w, kind):
                words = 2 if isinstance(w, QGroupBox) else 3
                slug = _slug(_key(w), 4) or _slug(_fallback_text(w), words) or "unnamed"
                _claim(w, f"{_owner_name(w)}.{short}_{slug}", taken, seen, recurse=False)
                break
    return taken


# ------------------------------------------------------------------ overlay
SMALL_AREA = 200 * 200


def _inside_small_named(w: QWidget) -> bool:
    p = w.parentWidget()
    while p is not None:
        if name_of(p) and p.width() * p.height() < SMALL_AREA:
            return True
        p = p.parentWidget()
    return False


def _is_container(w: QWidget) -> bool:
    if isinstance(w, (QLabel, QAbstractItemView, QPlainTextEdit, QTextEdit)):
        return type(w).__module__.startswith(_OWN_MODULE)
    return isinstance(w, (QGroupBox, QFrame, QTabWidget)) or \
        type(w).__module__.startswith(_OWN_MODULE)


class InspectOverlay(QWidget):
    """Transparent layer that outlines named widgets and prints their codes.

    While on, names are re-read every half second so panels rebuilt by an
    edit (the inspector's forms) keep their codes.
    """

    def __init__(self, win) -> None:
        super().__init__(win)
        self.win = win
        self.names: dict = {}
        self.codes: dict = {}
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.NoFocus)
        self.font_ = QFont()
        self.font_.setPixelSize(12)
        self.font_.setBold(True)
        self._timer = QTimer(self, interval=500)
        self._timer.timeout.connect(self._rescan)
        win.installEventFilter(self)
        self.hide()

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.win and ev.type() == QEvent.Resize and self.isVisible():
            self.setGeometry(self.win.rect())
        return False

    def _rescan(self) -> None:
        self.names = assign_names(self.win)
        self.codes = assign_codes(self.names)
        self.raise_()
        self.update()

    def set_on(self, on: bool) -> None:
        if on:
            self.setGeometry(self.win.rect())
            self._rescan()
            self.show()
            self._timer.start()
        else:
            self._timer.stop()
            self.hide()

    def toggle(self) -> bool:
        self.set_on(not self.isVisible())
        return self.isVisible()

    def visible_items(self) -> list:
        """[(name, widget, rect in window coordinates)] for what is on screen."""
        out = []
        for name, w in self.names.items():
            try:
                if sip.isdeleted(w) or w is self or not w.isVisible() or w.window() is not self.win:
                    continue
                # a scroll area (the section view) is fully covered by its viewport
                shown = w.viewport() if isinstance(w, QAbstractScrollArea) else w
                if _inside_small_named(w) or shown.visibleRegion().isEmpty():
                    continue
            except RuntimeError:                  # deleted since the last scan
                continue
            r = QRect(w.mapTo(self.win, QPoint(0, 0)), w.size())
            if r.width() >= 4 and r.height() >= 4:
                out.append((name, w, r))
        return out

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setFont(self.font_)
        fm = QFontMetrics(self.font_)
        placed: list = []
        items = self.visible_items()
        items.sort(key=lambda t: (not _is_container(t[1]), -t[2].width() * t[2].height()))
        for name, w, r in items:
            container = _is_container(w)
            edge = QColor(0, 160, 255) if container else QColor(255, 140, 0)
            p.setPen(QPen(edge, 1, Qt.DashLine if container else Qt.SolidLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(r.adjusted(0, 0, -1, -1))
            text = self.codes.get(name, name)
            tw, th = fm.horizontalAdvance(text) + 6, fm.height() + 2
            box = QRect(r.left(), r.top(), tw, th)
            if container:
                box.moveRight(r.right())
            if box.right() >= self.width():
                box.moveRight(self.width() - 1)
            for _ in range(6):
                if not any(box.intersects(b) for b in placed):
                    break
                box.translate(0, th)
            placed.append(box)
            p.fillRect(box, QColor(0, 60, 120, 225) if container else QColor(0, 0, 0, 215))
            p.setPen(edge.lighter(150))
            p.drawText(box.adjusted(3, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, text)
        p.end()


def describe(overlay: InspectOverlay) -> list:
    """Tab-separated rows: code, name, class, geometry, text; sorted by code."""
    rows = []
    for name, w, r in overlay.visible_items():
        text = w.text() if isinstance(w, QLabel) else _fallback_text(w)
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text or ""))[:60]
        code = overlay.codes.get(name, "")
        rows.append(f"{code}\t{name}\t{type(w).__name__}\t"
                    f"{r.x()},{r.y()} {r.width()}x{r.height()}\t{text}")

    def key(line):
        code = line.split("\t", 1)[0]
        return code[:1], int(re.sub(r"\D", "", code) or 0)
    return sorted(rows, key=key)


class InspectLegend(QWidget):
    """Shift+F12: a separate window listing the codes now on screen."""

    def __init__(self, win, overlay: InspectOverlay) -> None:
        super().__init__(None, Qt.Tool | Qt.WindowStaysOnTopHint)
        self.win, self.overlay = win, overlay
        self.setWindowTitle("Inspect legend")
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(("Code", "Element", "Text"))
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        QVBoxLayout(self).addWidget(self.table)
        self.resize(560, 720)
        win.bottom.currentChanged.connect(lambda _i: self.isVisible() and self.refresh())

    def refresh(self) -> None:
        self.overlay.set_on(True)
        rows = [line.split("\t") for line in describe(self.overlay)]
        self.table.setRowCount(len(rows))
        for r, (code, name, _cls, _geo, text) in enumerate(rows):
            for c, v in enumerate((code, name, text)):
                self.table.setItem(r, c, QTableWidgetItem(v))
        self.table.resizeColumnsToContents()

    def toggle(self) -> bool:
        if self.isVisible():
            self.hide()
        else:
            self.refresh()
            self.show()
        return self.isVisible()


def install(win) -> InspectOverlay:
    """Add the overlay, legend and their F12 / Shift+F12 shortcuts to ``win``."""
    overlay = InspectOverlay(win)
    win.inspect_overlay = overlay
    win.inspect_legend = InspectLegend(win, overlay)
    for keys, slot in (("F12", overlay.toggle), ("Shift+F12", win.inspect_legend.toggle)):
        sc = QShortcut(QKeySequence(keys), win)
        sc.setContext(Qt.ApplicationShortcut)
        sc.activated.connect(slot)
    return overlay


def capture_sheet(win, outdir: str, settle=None) -> list:
    """Save each bottom tab, with and without codes, plus names.txt.
    Returns the files written."""
    settle = settle or QApplication.processEvents
    os.makedirs(outdir, exist_ok=True)
    overlay = getattr(win, "inspect_overlay", None) or install(win)
    written, txt = [], []
    for i in range(win.bottom.count()):
        win.bottom.setCurrentIndex(i)
        settle()
        title = win.bottom.tabText(i)
        stem = os.path.join(outdir, f"{i + 1:02d}-{_slug(title)}")
        overlay.set_on(False)
        settle()
        win.grab().save(stem + "-plain.png")
        overlay.set_on(True)
        settle()
        win.grab().save(stem + ".png")
        written += [stem + ".png", stem + "-plain.png"]
        txt.append(f"## {i + 1}: {title}  ({os.path.basename(stem)}.png)")
        txt += describe(overlay)
        txt.append("")
    overlay.set_on(False)
    win.bottom.setCurrentIndex(0)
    path = os.path.join(outdir, "names.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("code\tname\tclass\tx,y wxh\ttext\n" + "\n".join(txt))
    written.append(path)
    return written


_EXAMPLES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                             "examples")
EXAMPLE = os.path.join(_EXAMPLES_DIR, "bead-contour.json")
# R9: the thread form and thread display only appear for a thread job;
# R6: the OD Profile example names the profile inspector's controls
EXAMPLES = (EXAMPLE, os.path.join(_EXAMPLES_DIR, "two-start.json"), os.path.join(_EXAMPLES_DIR, "profile-od.json"))


def _window(settings_path: str):
    from PyQt5.QtCore import QSettings
    from convlathe.gui.main_window import MainWindow
    win = MainWindow(settings=QSettings(settings_path, QSettings.IniFormat))
    win.resize(1920, 1040)
    return win


def _update_codes_main() -> int:
    """Name every element reachable from the empty window and the example job
    (each tool, feature and operation form, every bottom tab) and append the
    new names to the registry."""
    import tempfile
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("CONVLATHE_RECOVERY_DIR", tempfile.mkdtemp())
    app = QApplication.instance() or QApplication([])
    win = _window(os.path.join(tempfile.mkdtemp(), "s.ini"))
    win.show()
    app.processEvents()
    names: dict = dict(assign_names(win))               # empty state: the start card
    for example in EXAMPLES:
        win.open_path(example)
        for _ in range(20):
            app.processEvents()
        job = win.doc.job
        subjects = [("job", None)] + [("tool", t.id) for t in job.tools] + \
            [("feature", f.id) for f in job.features] + [("op", o.id) for o in job.operations]
        for kind, ident in subjects:
            try:
                win.select(kind, ident)
            except Exception:
                continue
            if win.form.vertex_table is not None:          # rev 5 R7: the row editor
                win.form.vertex_table.select_vertex(1)
                app.processEvents()
            for i in range(win.bottom.count()):
                win.bottom.setCurrentIndex(i)
                app.processEvents()
                names.update(assign_names(win))
        win.doc.svc._saved_digest = win.doc.svc._digest()     # next open: no discard prompt
    added = update_codes(names)
    print(f"{added} new code(s); {len(names)} elements; {CODES_FILE}", flush=True)
    os._exit(0)                                # skip a slow Qt teardown in a script


def _sheet_main(outdir: str, job: Optional[str]) -> int:
    import tempfile
    os.environ.setdefault("CONVLATHE_RECOVERY_DIR", tempfile.mkdtemp())
    app = QApplication.instance() or QApplication([])
    win = _window(os.path.join(tempfile.mkdtemp(), "s.ini"))
    win.show()
    if job:
        win.open_path(job)
    for _ in range(20):
        app.processEvents()
    for f in capture_sheet(win, outdir):
        print(f)
    os._exit(0)


if __name__ == "__main__":
    if sys.argv[1:] == ["--update-codes"]:
        sys.exit(_update_codes_main())
    if sys.argv[1:2] == ["--sheet"] and len(sys.argv) >= 3:
        sys.exit(_sheet_main(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None))
    print("usage: python -m convlathe.gui.inspect --update-codes | --sheet DIR [job.json]",
          file=sys.stderr)
    sys.exit(2)
