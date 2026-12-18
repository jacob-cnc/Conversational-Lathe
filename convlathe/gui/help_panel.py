"""Info/Help tab (rev 5 R8, ux-review-5 §3 H).

A permanent drawer tab beside Findings, NGC, Review and Setup Sheet. Works
offline, never replaces the open job just to explain a field and never
writes files or generates output.

* Contents and search (with the operator synonym index), back / forward.
* F1 (main window) opens the topic for the focused field or finding; the
  topic shows that field's one-line help and a link back to it.
* **Pin** keeps the current walkthrough while focus moves; unpinned, the
  tab follows the focused field while it is visible.
* **Expand** gives a reading view; the previous drawer size returns after.
* Each topic answers the five questions in order and offers **Open example
  as copy** (the same file Templates opens; unsaved edits are respected by
  the window) and **Show inputs** (read here, the job is not opened).
"""

from __future__ import annotations

import html
from typing import List, Optional, Tuple

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QCheckBox, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QSplitter,
                             QTextBrowser, QToolButton, QVBoxLayout, QWidget)

from .. import help as catalog
from . import theme


class HelpPanel(QWidget):
    open_example = pyqtSignal(str)          # example file path
    goto_field = pyqtSignal(str)            # field key
    expand_requested = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("help_panel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        bar = QHBoxLayout()
        self.back_btn = self._tool("◀", "Back", self.back, "help_back")
        self.fwd_btn = self._tool("▶", "Forward", self.forward, "help_forward")
        self.home_btn = self._tool("☰", "Contents", self.show_contents, "help_contents")
        for b in (self.back_btn, self.fwd_btn, self.home_btn):
            bar.addWidget(b)
        self.search = QLineEdit()
        self.search.setObjectName("help_search")
        self.search.setPlaceholderText("Search help: bore, DOC, fillet, TPI, part off …")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._search)
        bar.addWidget(self.search, 1)
        self.pin = QCheckBox("Pin")
        self.pin.setObjectName("help_pin")
        self.pin.setToolTip("Keep this walkthrough open as focus moves")
        bar.addWidget(self.pin)
        self.expand = QToolButton()
        self.expand.setObjectName("help_expand")
        self.expand.setText("Expand")
        self.expand.setCheckable(True)
        self.expand.setToolTip("Reading view; the drawer returns to its size after")
        self.expand.toggled.connect(self.expand_requested.emit)
        bar.addWidget(self.expand)
        lay.addLayout(bar)
        split = QSplitter(Qt.Horizontal)
        self.list = QListWidget()
        self.list.setObjectName("help_topics")
        self.list.currentItemChanged.connect(self._picked)
        split.addWidget(self.list)
        self.view = QTextBrowser()
        self.view.setObjectName("help_view")
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(self._anchor)
        split.addWidget(self.view)
        split.setStretchFactor(1, 3)
        split.setSizes([200, 600])
        lay.addWidget(split, 1)
        self.history: List[Tuple[str, Optional[str]]] = []
        self.pos = -1
        self.current: Optional[str] = None
        self.field: Optional[str] = None
        self.field_text = ""
        self.inputs_for: Optional[str] = None
        self._fill(catalog.contents())
        self.show_contents()

    def _tool(self, text, tip, fn, name) -> QToolButton:
        b = QToolButton()
        b.setText(text)
        b.setToolTip(tip)
        b.setObjectName(name)
        b.clicked.connect(fn)
        return b

    # ---- navigation ----------------------------------------------------------------
    def _fill(self, topics) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for t in topics:
            it = QListWidgetItem(t.title)
            it.setData(Qt.UserRole, t.id)
            if t.capability != "available":
                it.setToolTip(catalog.CAPABILITY_TEXT.get(t.capability, t.capability))
            self.list.addItem(it)
            if t.id == self.current:
                self.list.setCurrentItem(it)
        self.list.blockSignals(False)

    def _search(self, text: str) -> None:
        hits = catalog.search(text)
        self._fill(hits)
        if text.strip() and hits and self.current not in [t.id for t in hits]:
            self.show_topic(hits[0].id)

    def _picked(self, it, _prev=None) -> None:
        if it is not None:
            self.show_topic(it.data(Qt.UserRole))

    def show_contents(self) -> None:
        t = theme.current()
        rows = "".join(f"<li><a href='topic:{x.id}'>{html.escape(x.title)}</a>"
                       + (f" <span style='color:{t.muted}'>· {html.escape(', '.join(x.actions[:2]))}</span>"
                          if x.actions else "") + "</li>" for x in catalog.contents())
        self.current = None
        self.view.setHtml(f"<h3>Help</h3><p style='color:{t.muted}'>Pick an action, search, or press F1 on a "
                          f"field or finding. Opening help never changes your job.</p><ul>{rows}</ul>")
        self._sync()

    def show_topic(self, tid: str, field: Optional[str] = None, field_text: str = "", push: bool = True) -> bool:
        tp = catalog.topic(tid)
        if tp is None:
            return False
        if push:
            self.history = self.history[:self.pos + 1] + [(tid, field)]
            self.pos = len(self.history) - 1
        self.current, self.field, self.field_text = tid, field, field_text
        self.inputs_for = None
        self.view.setHtml(self.topic_html(tp))
        self._fill(catalog.search(self.search.text()))
        self._sync()
        return True

    def back(self) -> None:
        if self.pos > 0:
            self.pos -= 1
            tid, f = self.history[self.pos]
            self.show_topic(tid, f, push=False)

    def forward(self) -> None:
        if self.pos < len(self.history) - 1:
            self.pos += 1
            tid, f = self.history[self.pos]
            self.show_topic(tid, f, push=False)

    def _sync(self) -> None:
        self.back_btn.setEnabled(self.pos > 0)
        self.fwd_btn.setEnabled(self.pos < len(self.history) - 1)

    def follow(self, tid: Optional[str], field: Optional[str], field_text: str = "") -> bool:
        """Focus moved: follow it unless pinned. Returns True when shown."""
        if self.pin.isChecked() or not tid:
            return False
        if (tid, field) == (self.current, self.field):
            return False
        return self.show_topic(tid, field, field_text)

    # ---- content -------------------------------------------------------------------
    def topic_html(self, tp) -> str:
        t = theme.current()
        e = html.escape
        job = catalog.example_job(tp)
        parts = [f"<h3 style='margin:2px 0'>{e(tp.title)}</h3>"]
        if tp.capability != "available":
            parts.append(f"<p style='color:{t.warn}'>{e(catalog.CAPABILITY_TEXT.get(tp.capability, tp.capability))}. "
                         "An example never claims machine qualification.</p>")
        if self.field:
            parts.append(f"<p style='background:{t.raised};padding:4px'><b>{e(self.field)}</b>: "
                         f"{e(self.field_text or tp.fields.get(self.field, ''))} "
                         f"<a href='field:{e(self.field)}'>Back to the field</a></p>")
        if tp.changed:
            parts.append(f"<h4 style='margin:6px 0 2px'>What changed?</h4><p>{e(catalog.render(tp.changed, job)[0])}</p>")
        for i, (key, q) in enumerate(catalog.SECTIONS, 1):
            text = tp.sections.get(key)
            if not text:
                continue
            body, _bad = catalog.render(text, job)
            parts.append(f"<h4 style='margin:6px 0 2px'>{i}. {e(q)}</h4><p>{e(body)}</p>")
        if tp.examples:
            parts.append(f"<h4 style='margin:6px 0 2px'>{len(catalog.SECTIONS) + 1}. Try it</h4><ul>")
            for n in tp.examples:
                try:
                    name = catalog.load_example(n).get("name", n)
                except (OSError, ValueError):
                    continue
                parts.append(f"<li>{e(name)}: <a href='open:{e(n)}'>Open example as copy</a> · "
                             f"<a href='inputs:{e(n)}'>Show inputs</a></li>")
            parts.append(f"</ul><p style='color:{t.muted}'>The same example is in File ▸ Templates. "
                         "It opens as a new unsaved copy; the packaged original never changes.</p>")
        if self.inputs_for:
            try:
                lines = catalog.inputs_summary(catalog.load_example(self.inputs_for))
            except (OSError, ValueError):
                lines = ["Example not found."]
            parts.append("<h4 style='margin:6px 0 2px'>Inputs</h4><pre>" + e("\n".join(lines)) + "</pre>")
        if tp.related:
            rel = [catalog.topic(r) for r in tp.related]
            parts.append("<p>See also: " + " · ".join(f"<a href='topic:{x.id}'>{e(x.title)}</a>"
                                                    for x in rel if x is not None) + "</p>")
        return "".join(parts)

    def _anchor(self, url) -> None:
        s = url.toString()
        kind, _, arg = s.partition(":")
        if kind == "topic":
            self.show_topic(arg)
        elif kind == "field":
            self.goto_field.emit(arg)
        elif kind == "open":
            self.open_example.emit(str(catalog.EXAMPLES / arg))
        elif kind == "inputs":
            self.show_inputs(arg)

    def show_inputs(self, name: str) -> None:
        self.inputs_for = name
        tp = catalog.topic(self.current) if self.current else None
        if tp is not None:
            self.view.setHtml(self.topic_html(tp))
