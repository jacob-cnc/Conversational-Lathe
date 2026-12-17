"""Open document: the Job, its file, undo history and change signals.

Every edit goes through ``edit(text, fn)``: the job is cloned, ``fn`` mutates
the clone, and a snapshot command (before/after dicts) is pushed to the
QUndoStack. Undo and redo just swap snapshots, so any edit, however it was
made, is undoable and cannot leave the job half-changed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Optional

from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtWidgets import QUndoCommand, QUndoStack

from ..model import io as job_io
from ..model.document import Job


class SnapshotCommand(QUndoCommand):
    def __init__(self, doc: "Document", text: str, before: dict, after: dict):
        super().__init__(text)
        self.doc, self.before, self.after = doc, before, after

    def redo(self):
        self.doc._set_job(Job.from_dict(self.after))

    def undo(self):
        self.doc._set_job(Job.from_dict(self.before))


class Document(QObject):
    changed = pyqtSignal()            # job content changed (edit, undo, redo, load)
    path_changed = pyqtSignal(object)
    dirty_changed = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.job = Job()
        self.path: Optional[Path] = None
        self.undo = QUndoStack(self)
        self.undo.cleanChanged.connect(lambda clean: self.dirty_changed.emit(not clean))

    # ---- state -----------------------------------------------------------
    @property
    def dirty(self) -> bool:
        return not self.undo.isClean()

    def _set_job(self, job: Job) -> None:
        self.job = job
        self.changed.emit()

    def edit(self, text: str, fn: Callable[[Job], object]):
        """Apply ``fn`` to a clone of the job as one undoable step. Returns
        whatever ``fn`` returns. If ``fn`` raises, nothing changes."""
        before = self.job.to_dict()
        work = Job.from_dict(before)
        result = fn(work)
        work.revision = self.job.revision + 1
        after = work.to_dict()
        if json.dumps(after, sort_keys=True, default=str) == json.dumps(
                {**before, "revision": work.revision}, sort_keys=True, default=str):
            return result                      # no-op edit, keep history clean
        self.undo.push(SnapshotCommand(self, text, before, after))
        return result

    # ---- file ------------------------------------------------------------
    def new(self, job: Optional[Job] = None) -> None:
        self.undo.clear()
        self.path = None
        self._set_job(job or Job())
        self.undo.setClean()
        self.path_changed.emit(None)

    def open(self, path) -> None:
        job = job_io.load(path)
        self.undo.clear()
        self.path = Path(path)
        self._set_job(job)
        self.undo.setClean()
        self.path_changed.emit(self.path)

    def save(self, path=None) -> str:
        p = Path(path) if path else self.path
        if p is None:
            raise ValueError("no path")
        digest = job_io.save(self.job, p)
        self.path = p
        self.undo.setClean()
        self.path_changed.emit(p)
        return digest
