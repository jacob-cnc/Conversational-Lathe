"""Save and load native JSON jobs with interrupted-write protection (A9)."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

from .document import Job


def dumps(job: Job) -> str:
    return json.dumps(job.to_dict(), indent=2, sort_keys=False) + "\n"


def save(job: Job, path) -> str:
    """Atomic write. Returns the sha256 of the written bytes."""
    path = Path(path)
    data = dumps(job).encode("utf-8")
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=path.suffix, dir=str(path.parent or "."))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return hashlib.sha256(data).hexdigest()


def load(path) -> Job:
    with open(path, "r", encoding="utf-8") as fh:
        return Job.from_dict(json.load(fh))
