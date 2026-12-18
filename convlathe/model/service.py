"""Document service: transactions, undo/redo, save state, recovery and
explicit revisions (architecture A2 Document service, A9, Q19, Q21).

Headless; the desktop wraps it. Undo granularity is the transaction, and
a transaction snapshot is the full job dict (jobs are small). Recovery is
separate from explicit revisions and never posts or loads a program.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Hashable, List, Optional, Tuple

from . import io
from .document import Job


def _recovery_dir() -> Path:
    base = os.environ.get("CONVLATHE_HOME") or os.path.join(Path.home(), ".convlathe")
    p = Path(base) / "recovery"
    p.mkdir(parents=True, exist_ok=True)
    return p


class DocumentService:
    def __init__(self, job: Optional[Job] = None, path: Optional[str] = None,
                 revisions_kept: int = 10):
        self.job = job or Job()
        self.path = path
        self.revisions_kept = revisions_kept
        self._undo: List[Tuple[str, dict]] = []
        self._redo: List[Tuple[str, dict]] = []
        self._merge = None     # (token, label, revision) of the last mergeable transaction
        self._saved_digest: Optional[str] = None
        self._file_digest: Optional[str] = None
        self.listeners: List[Callable[[str], None]] = []
        self.untitled_id = hashlib.sha1(str(time.time()).encode()).hexdigest()[:8]

    # ---- state ------------------------------------------------------------
    @staticmethod
    def _content(d: dict) -> dict:
        """Job dict without the revision counter: revisions only move forward
        (caches key on them), so they are not content. Undoing back to the
        saved state is therefore clean again."""
        return {k: v for k, v in d.items() if k != "revision"}

    def _digest(self) -> str:
        return hashlib.sha256(json.dumps(self._content(self.job.to_dict()), sort_keys=True)
                              .encode()).hexdigest()

    @property
    def dirty(self) -> bool:
        return self._digest() != self._saved_digest

    def mark_clean(self) -> None:
        """The current job is the reference for "unsaved changes" (a fresh
        document, or a script that has just written the job elsewhere)."""
        self._saved_digest = self._digest()

    @classmethod
    def new(cls, job: Optional[Job] = None) -> "DocumentService":
        """A new, clean document (nothing to save until it is edited)."""
        svc = cls(job)
        svc.mark_clean()
        return svc

    def _emit(self, what: str) -> None:
        for fn in list(self.listeners):
            fn(what)

    # ---- transactions -----------------------------------------------------
    @contextmanager
    def transaction(self, label: str, merge: Hashable = None):
        """One undoable edit. ``merge`` (any hashable token from the editing
        source, e.g. one live field's focus session): a transaction with the
        same token and label as the immediately preceding one, with no other
        edit, undo or redo in between, joins that undo step instead of adding
        another, so typing "1.25" with pauses is one meaningful edit (UX2,
        UXB-Q3). A joined step that ends where it started stays one step
        (the edit happened; undo restores the same values)."""
        before = self.job.to_dict()
        rev0 = self.job.revision
        try:
            yield self.job
        except Exception:
            self.job = Job.from_dict(before)
            raise
        after = self.job.to_dict()
        if after == before:
            return
        join = (merge is not None and self._merge is not None and self._undo
                and self._merge == (merge, label, rev0) and self._undo[-1][0] == label)
        self.job.revision += 1
        if not join:
            self._undo.append((label, before))
        self._redo.clear()
        self._merge = (merge, label, self.job.revision) if merge is not None else None
        self._emit("changed")

    def edit(self, label: str, fn: Callable[[Job], object], merge: Hashable = None):
        """Run ``fn(job)`` as one transaction and return its result."""
        with self.transaction(label, merge) as job:
            return fn(job)

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo_label(self) -> Optional[str]:
        return self._undo[-1][0] if self._undo else None

    def redo_label(self) -> Optional[str]:
        return self._redo[-1][0] if self._redo else None

    @property
    def undo_depth(self) -> int:
        """Number of undo steps (tests and callers use this, never the stack)."""
        return len(self._undo)

    @property
    def redo_depth(self) -> int:
        return len(self._redo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._merge = None
        label, before = self._undo.pop()
        self._redo.append((label, self.job.to_dict()))
        rev = self.job.revision + 1
        self.job = Job.from_dict(before)
        self.job.revision = rev        # revisions only move forward: caches key on them
        self._emit("changed")
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._merge = None
        label, after = self._redo.pop()
        self._undo.append((label, self.job.to_dict()))
        rev = self.job.revision + 1
        self.job = Job.from_dict(after)
        self.job.revision = rev
        self._emit("changed")
        return True

    # ---- files ------------------------------------------------------------
    @classmethod
    def open(cls, path: str) -> "DocumentService":
        svc = cls(io.load(path), path)
        svc._saved_digest = svc._digest()
        svc._file_digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        return svc

    def modified_on_disk(self) -> bool:
        if not self.path or not os.path.exists(self.path) or self._file_digest is None:
            return False
        return hashlib.sha256(Path(self.path).read_bytes()).hexdigest() != self._file_digest

    def save(self, path: Optional[str] = None, overwrite_external: bool = False) -> str:
        target = path or self.path
        if not target:
            raise ValueError("Save As needs a path")
        if target == self.path and self.modified_on_disk() and not overwrite_external:
            raise FileExistsError(f"{target} changed on disk since it was opened")
        self._file_digest = io.save(self.job, target)
        self.path = target
        self._saved_digest = self._digest()
        self._keep_revision()
        self.clear_recovery()
        self._emit("saved")
        return target

    def _keep_revision(self) -> None:
        if not self.path or self.revisions_kept <= 0:
            return
        p = Path(self.path)
        rdir = p.parent / f".{p.stem}.revisions"
        rdir.mkdir(exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        io.save(self.job, rdir / f"{stamp}-r{self.job.revision}.json")
        revs = sorted(rdir.glob("*.json"))
        for old in revs[:-self.revisions_kept]:
            old.unlink()

    def revisions(self) -> List[Path]:
        if not self.path:
            return []
        p = Path(self.path)
        return sorted((p.parent / f".{p.stem}.revisions").glob("*.json"))

    # ---- recovery (separate from revisions) -------------------------------
    def _recovery_path(self) -> Path:
        key = hashlib.sha1((self.path or f"untitled-{self.untitled_id}").encode()).hexdigest()[:12]
        return _recovery_dir() / f"{key}.json"

    def write_recovery(self) -> Path:
        p = self._recovery_path()
        data = {"path": self.path, "time": time.time(), "job": self.job.to_dict()}
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, p)
        return p

    def clear_recovery(self) -> None:
        p = self._recovery_path()
        if p.exists():
            p.unlink()

    @staticmethod
    def recoverable() -> List[dict]:
        out = []
        for p in sorted(_recovery_dir().glob("*.json")):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                out.append({"file": str(p), "path": d.get("path"), "time": d.get("time"),
                            "name": d.get("job", {}).get("name")})
            except (OSError, ValueError):
                continue
        return out

    @classmethod
    def restore(cls, recovery_file: str) -> "DocumentService":
        """Restore as a draft: never saves over the original or posts."""
        d = json.loads(Path(recovery_file).read_text(encoding="utf-8"))
        svc = cls(Job.from_dict(d["job"]), d.get("path"))
        svc._saved_digest = None
        return svc
