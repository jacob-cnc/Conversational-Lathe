"""Setup Sheet tab in the drawer (rev 5 R8, ux-review-5 §3 G).

Brings the existing HTML setup sheet (``review/setup_sheet.py``) into the
desktop beside Review: *Preview* (this tab), *Print* and *Save beside
program*, the last written path and *Open folder*.

The sheet always describes the generated program's revision: it is built
from the job as it was when the result was generated and says so when the
job has been edited since. An explicit draft is labelled on the sheet.
Advisory differences (warnings that do not block output and the T number
comparison with the machine library) are listed without preventing
generation. Everything here works offline.
"""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import List, Optional

from PyQt5.QtCore import QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from . import theme


def advisories(findings, job, library_src=None) -> List[str]:
    """Non-blocking differences worth printing: warnings (not review-only
    qualification notes) and job vs library T number differences."""
    from .finding_fixes import tool_comparison
    from .panels import HINT_CODES, REVIEW_ONLY_CODES
    out = []
    seen = set()
    for f in findings or ():
        if f.severity.value != "warning" or f.code in REVIEW_ONLY_CODES or f.code in HINT_CODES:
            continue
        op = job.operation(f.op_id) if f.op_id else None
        line = (f"{op.name}: " if op is not None and op.name else "") + f.message
        if line not in seen:
            seen.add(line)
            out.append(line)
    if library_src is not None:
        for r in tool_comparison(job, library_src):
            if r.status == "differs":
                out.append(f"T{r.number} differs from the machine library: " + "; ".join(r.differences))
    return out


def sheet_path(program: Path) -> Path:
    """``part.ngc`` → ``part.setup.html`` in the same folder."""
    return program.with_name(program.stem + ".setup.html")


class SetupSheetPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("setup_sheet_panel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        row = QHBoxLayout()
        self.state = QLabel("Generate (F5) to build the setup sheet for the program.")
        self.state.setObjectName("sheet_state")
        self.state.setProperty("role", "muted")
        self.state.setWordWrap(True)
        row.addWidget(self.state, 1)
        self.print_btn = QPushButton("Print…")
        self.print_btn.setObjectName("sheet_print")
        self.print_btn.clicked.connect(self.print_sheet)
        self.save_btn = QPushButton("Save beside program")
        self.save_btn.setObjectName("sheet_save")
        self.save_btn.clicked.connect(self.save_beside)
        self.open_btn = QPushButton("Open folder")
        self.open_btn.setObjectName("sheet_open_folder")
        self.open_btn.clicked.connect(self.open_folder)
        for b in (self.print_btn, self.save_btn, self.open_btn):
            row.addWidget(b)
        lay.addLayout(row)
        self.where = QLabel("")
        self.where.setObjectName("sheet_written")
        self.where.setProperty("role", "muted")
        self.where.setWordWrap(True)
        lay.addWidget(self.where)
        self.view = QTextBrowser()
        self.view.setObjectName("sheet_preview")
        self.view.setOpenLinks(False)
        lay.addWidget(self.view, 1)
        self.html = ""
        self._rev: Optional[int] = None
        self.program: Optional[Path] = None      # last written program
        self.saved: Optional[Path] = None        # last saved sheet
        self.job_path: Optional[Path] = None
        self._sync()

    # ---- content -------------------------------------------------------------------
    def set_result(self, res, job, profile, findings=(), library_src=None, job_path=None,
                   current_revision: Optional[int] = None) -> None:
        """Build the sheet for ``res`` (a gui.api.GenerateResult) from ``job``
        as generated. ``current_revision`` is the document's revision now."""
        from ..review.setup_sheet import setup_sheet_html
        self.job_path = Path(job_path) if job_path else None
        if res is None or job is None or getattr(res, "post", None) is None:
            self.html = ""
            self._rev = None
            self.view.setHtml("")
            self.state.setText("Generate (F5) to build the setup sheet for the program.")
            self._sync()
            return
        d = getattr(res, "decision", None)
        status = "draft" if d is not None and getattr(d, "draft", False) else ""
        written = getattr(d, "written", None) if d is not None else None
        if written:
            self.program = Path(written)
        rev = d.ident.job_revision if d is not None and getattr(d, "ident", None) else job.revision
        self._rev = rev
        self.html = setup_sheet_html(job, profile, res.plan, res.post, status=status,
                                     program_path=str(self.program) if self.program else None,
                                     advisories=advisories(findings, job, library_src), revision=rev)
        self.view.setHtml(self.html)
        t = theme.current()
        state = d.state.label if d is not None else "Program generated"
        text = f"Revision {rev} · {state}"
        if current_revision is not None and current_revision != rev:
            text += f" · the job is now at revision {current_revision}: generate again for a matching sheet"
            self.state.setProperty("role", "warn")
        else:
            self.state.setProperty("role", "muted")
        self.state.setText(text)
        theme.repolish(self.state)
        self._sync()

    def note_revision(self, current: int) -> None:
        """The document changed: say so when the sheet no longer matches."""
        if not self.html or self._rev is None:
            return
        stale = current != self._rev
        base = self.state.text().split(" · the job is now")[0]
        self.state.setText(base + (f" · the job is now at revision {current}: generate again for a matching sheet"
                                   if stale else ""))
        self.state.setProperty("role", "warn" if stale else "muted")
        theme.repolish(self.state)

    def program_written(self, path) -> None:
        self.program = Path(path)
        self._sync()

    def _target(self) -> Optional[Path]:
        if self.program is not None:
            return sheet_path(self.program)
        if self.job_path is not None:
            return sheet_path(self.job_path.with_suffix(".ngc"))
        return None

    def _sync(self) -> None:
        have = bool(self.html)
        self.print_btn.setEnabled(have)
        self.save_btn.setEnabled(have and self._target() is not None)
        self.save_btn.setToolTip(f"Write {self._target()}" if self._target() else
                                 "Save the job first: the sheet is written beside its program")
        folder = self._folder()
        self.open_btn.setEnabled(folder is not None)
        bits = []
        if self.program is not None:
            bits.append(f"Last program written: {self.program}")
        if self.saved is not None:
            bits.append(f"Sheet saved: {self.saved}")
        self.where.setText("   ".join(bits))
        self.where.setVisible(bool(bits))

    def _folder(self) -> Optional[Path]:
        for p in (self.program, self.saved, self.job_path):
            if p is not None and p.parent.is_dir():
                return p.parent
        return None

    # ---- actions -------------------------------------------------------------------
    def save_beside(self) -> Optional[Path]:
        target = self._target()
        if not self.html or target is None:
            return None
        tmp = target.with_name("." + target.name + ".tmp")
        tmp.write_text(self.html, encoding="utf-8")
        os.replace(tmp, target)
        self.saved = target
        self._sync()
        note = getattr(self.window(), "notify", None)
        if note is not None:
            note(f"Setup sheet saved: {target.name}", 6000, "ok")
        return target

    def open_folder(self) -> None:
        folder = self._folder()
        if folder is not None and os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def print_sheet(self) -> bool:
        if not self.html:
            return False
        try:
            from PyQt5.QtPrintSupport import QPrintDialog, QPrinter
        except ImportError:                       # pragma: no cover - print support not installed
            return False
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return False
        printer = QPrinter(QPrinter.HighResolution)
        dlg = QPrintDialog(printer, self)
        if dlg.exec_() != QPrintDialog.Accepted:
            return False
        self.view.document().print_(printer)
        return True
