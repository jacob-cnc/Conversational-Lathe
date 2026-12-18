"""Qt wrapper over the headless DocumentService (contracts: "the GUI should
wrap this rather than keep its own model").

Every edit is one service transaction (``edit(label, fn)``), so undo/redo,
revisions, external-change detection and recovery drafts behave the same as
in headless clients. This class only turns service events into Qt signals and
keeps the Undo/Redo actions' text and enabled state current.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtWidgets import QAction

from ..model.document import Job
from ..model.service import DocumentService


class Document(QObject):
    changed = pyqtSignal()            # job content changed (edit, undo, redo, load)
    path_changed = pyqtSignal(object)
    dirty_changed = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.svc = DocumentService.new()                  # a fresh job is clean
        self.svc.listeners.append(self._on_service)
        self.undo_action = QAction("Undo", self)
        self.redo_action = QAction("Redo", self)
        self.undo_action.triggered.connect(self.undo)
        self.redo_action.triggered.connect(self.redo)
        self._dirty = False
        self._sync_actions()

    # ---- state -----------------------------------------------------------
    @property
    def job(self) -> Job:
        return self.svc.job

    @property
    def path(self) -> Optional[Path]:
        return Path(self.svc.path) if self.svc.path else None

    @property
    def dirty(self) -> bool:
        return self.svc.dirty

    def _on_service(self, what: str) -> None:
        if what == "changed":
            self.changed.emit()
        self._sync_actions()

    def _sync_actions(self) -> None:
        u, r = self.svc.can_undo(), self.svc.can_redo()
        self.undo_action.setEnabled(u)
        self.redo_action.setEnabled(r)
        self.undo_action.setText(f"Undo {self.svc.undo_label()}" if u else "Undo")
        self.redo_action.setText(f"Redo {self.svc.redo_label()}" if r else "Redo")
        d = self.dirty
        if d != self._dirty:
            self._dirty = d
            self.dirty_changed.emit(d)

    def edit(self, label: str, fn: Callable[[Job], object], merge=None):
        """Run ``fn(job)`` as one transaction; returns its result. If ``fn``
        raises, the job is restored and the exception propagates. ``merge``:
        see ``DocumentService.transaction`` (consecutive edits from one live
        source become one undo step)."""
        try:
            return self.svc.edit(label, fn, merge)
        finally:
            self._sync_actions()

    def mark_clean(self) -> None:
        self.svc.mark_clean()
        self._sync_actions()

    def undo(self) -> bool:
        return self.svc.undo()

    def redo(self) -> bool:
        return self.svc.redo()

    # ---- file ------------------------------------------------------------
    def _replace(self, svc: DocumentService) -> None:
        self.svc.listeners.remove(self._on_service)
        self.svc = svc
        svc.listeners.append(self._on_service)
        self._dirty = not svc.dirty          # force a dirty_changed emit
        self._sync_actions()
        self.changed.emit()
        self.path_changed.emit(self.path)

    def new(self, job: Optional[Job] = None) -> None:
        self._replace(DocumentService.new(job or Job()))

    def open(self, path) -> None:
        self._replace(DocumentService.open(str(path)))

    def restore(self, recovery_file: str) -> None:
        self._replace(DocumentService.restore(recovery_file))

    def save(self, path=None, overwrite_external: bool = False) -> str:
        target = self.svc.save(str(path) if path else None, overwrite_external=overwrite_external)
        self._sync_actions()
        self.path_changed.emit(self.path)
        return target

    def write_recovery(self) -> None:
        if self.dirty:
            self.svc.write_recovery()

    def discard_recovery(self) -> None:
        self.svc.clear_recovery()
