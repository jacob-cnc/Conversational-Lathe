"""One output decision for every writer (UX review 5.2 §1 item 1, R1).

Review, Save & Generate, Export and the CLI all ask the same question: may
this program be written as the job's ``.ngc``? Before rev 5 each writer
decided for itself. The GUI checked plan blockers before posting and then
used "a post exists" as permission to write, so a hard refusal raised by the
post itself could still reach a normal ``.ngc`` while Review said blocked.

:func:`decide` is computed once, after every required stage (plan, checks,
post, native-cycle equivalence), from all findings together. It is bound to
an :class:`OutputIdentity` (job revision, machine profile digest, program
units), so a decision for an older revision or another profile or unit
system never authorises a write.

States, in operator wording:

* ``preview available`` — toolpaths exist; nothing was posted (preview run).
* ``checks pending`` — required checks have not completed for this revision.
* ``output blocked`` — a hard refusal or an unacknowledged finding; any post
  text is a *draft*, labelled as such, and never written as the normal file.
* ``ready to export`` — every stage passed; the text may be written.
* ``file written`` — :func:`write_ngc` wrote it; the path is recorded.

Ordinary warnings and tool-library mismatches stay advisory: they never
change the state. Acknowledgment rules are the existing scoped ones
(:func:`convlathe.validation.findings.blocking`).

Core module: stdlib only, no Qt.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import List, Optional

from .units import Units

DRAFT_SUFFIX = ".draft.ngc"
DRAFT_BANNER = ("(DRAFT - OUTPUT BLOCKED - NOT FOR MACHINING)",
                "(This text was produced for review only. Resolve the blocking findings,)",
                "(then generate again to write the program.)")


class OutputState(str, Enum):
    PREVIEW = "preview available"
    CHECKS_PENDING = "checks pending"
    BLOCKED = "output blocked"
    READY = "ready to export"
    WRITTEN = "file written"

    @property
    def label(self) -> str:
        return self.value[0].upper() + self.value[1:]


@dataclass(frozen=True)
class OutputIdentity:
    """What a program belongs to. One identity per document generation."""

    job_revision: int
    profile_digest: str
    units: str

    def describe(self) -> str:
        return f"revision {self.job_revision} · {self.units} · profile {self.profile_digest[:8]}"


def program_units(job, units=None) -> Units:
    return Units.parse(units) if units is not None else Units.parse(job.units)


def identity(job, profile, units=None) -> OutputIdentity:
    from .qualification import profile_digest
    try:
        pd = profile_digest(profile) if profile is not None else ""
    except Exception:          # an incomplete profile must not stop the decision
        pd = str(getattr(profile, "id", ""))
    return OutputIdentity(int(getattr(job, "revision", 0)), pd, program_units(job, units).value)


@dataclass
class OutputDecision:
    state: OutputState
    ident: OutputIdentity
    reasons: List[object] = field(default_factory=list)   # blocking Findings
    errors: List[str] = field(default_factory=list)
    digest: str = ""                                      # sha256 of the posted text, when any
    written: Optional[str] = None                         # path, once written

    @property
    def can_write(self) -> bool:
        return self.state in (OutputState.READY, OutputState.WRITTEN)

    @property
    def draft(self) -> bool:
        """Post text exists but must not be written as the program."""
        return self.state is OutputState.BLOCKED and bool(self.digest)

    def matches(self, job, profile, units=None) -> bool:
        return self.ident == identity(job, profile, units)

    def summary(self) -> str:
        s = self.state.label
        if self.state is OutputState.BLOCKED:
            n = len(self.reasons)
            s += f" · {n} blocking finding{'s' if n != 1 else ''}" if n else ""
            if self.errors:
                s += " · " + self.errors[0].splitlines()[0]
        elif self.state is OutputState.WRITTEN and self.written:
            s += f" · {Path(self.written).name}"
        return s


def decide(job, profile, units=None, *, plan=None, findings=(), post=None,
           preview_only: bool = False, checks_pending: bool = False,
           errors=(), want_post: bool = True) -> OutputDecision:
    """The single decision. ``findings`` must already include post and
    cycle-equivalence findings when a post was attempted."""
    from .validation.findings import blocking
    ident = identity(job, profile, units)
    errs = [e for e in errors if e]
    block = blocking(list(findings), set(getattr(job, "acknowledged", []) or []))
    digest = getattr(post, "digest", "") if post is not None else ""
    if plan is None and not errs:
        errs = ["no plan"]
    if block or (errs and plan is None):
        state = OutputState.BLOCKED
    elif preview_only or not want_post:
        state = OutputState.CHECKS_PENDING if checks_pending else OutputState.PREVIEW
    elif errs:
        state = OutputState.BLOCKED          # a required stage failed (checks, post)
    elif checks_pending:
        state = OutputState.CHECKS_PENDING
    elif post is None:
        state, errs = OutputState.BLOCKED, ["no program text"]
    elif getattr(post, "job_revision", ident.job_revision) != ident.job_revision:
        state, errs = OutputState.BLOCKED, ["post belongs to another revision"]
    else:
        state = OutputState.READY
    return OutputDecision(state, ident, block, errs, digest)


def draft_text(text: str) -> str:
    """Post text with an unmistakable draft label (review / ``--draft`` only)."""
    lines = text.splitlines()
    head = [ln for ln in lines[:1] if ln.strip() == "%"]
    body = lines[len(head):]
    return "\n".join(head + list(DRAFT_BANNER) + body) + "\n"


def draft_path(path) -> Path:
    p = Path(path)
    name = p.name
    for ext in (".ngc", ".nc", ".tap"):
        if name.lower().endswith(ext):
            name = name[: -len(ext)]
            break
    return p.with_name(name + DRAFT_SUFFIX)


class OutputRefused(Exception):
    """A writer asked to write a program the decision does not allow."""

    def __init__(self, decision: OutputDecision, message: str = ""):
        self.decision = decision
        super().__init__(message or f"not written: {decision.summary()}")


class WriteFailed(OSError):
    """The replacement failed. ``kept`` names the file still on disk, if any."""

    def __init__(self, path: Path, cause: BaseException, kept: Optional[str]):
        self.path, self.cause, self.kept = Path(path), cause, kept
        msg = f"Could not write {self.path.name}: {cause}."
        msg += (f" The previous {kept} is still on disk, unchanged." if kept
                else " No file was written.")
        super().__init__(msg)


def _describe_existing(path: Path) -> Optional[str]:
    try:
        st = path.stat()
    except OSError:
        return None
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))
    return f"{path.name} (written {when})"


def write_ngc(decision: OutputDecision, text: str, path, *, job=None, profile=None,
              units=None, draft: bool = False) -> OutputDecision:
    """The only way a program reaches disk.

    * A normal write requires ``decision.can_write`` and, when ``job`` is
      given, that the decision still matches the job's identity.
    * ``draft=True`` writes the labelled draft to ``<name>.draft.ngc`` (never
      the normal file), whatever the state.
    * The write is atomic (temp file + ``os.replace``); on failure the
      previous file is untouched and :class:`WriteFailed` names it.

    Returns a new decision in state ``file written`` (normal) or the same
    decision (draft)."""
    path = Path(path)
    if draft:
        path = draft_path(path)
        text = draft_text(text)
    else:
        if not decision.can_write:
            raise OutputRefused(decision)
        if job is not None and not decision.matches(job, profile, units):
            raise OutputRefused(decision, "not written: the program belongs to "
                                f"{decision.ident.describe()}, the job is now at "
                                f"{identity(job, profile, units).describe()}")
        if path.name.lower().endswith(DRAFT_SUFFIX):
            raise OutputRefused(decision, "not written: a program is never saved under a draft name")
    kept = _describe_existing(path)
    tmp = path.with_name("." + path.name + ".tmp")
    try:
        with open(tmp, "w", encoding="ascii", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except (OSError, UnicodeError) as exc:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise WriteFailed(path, exc, kept) from exc
    if draft:
        return decision
    return replace(decision, state=OutputState.WRITTEN, written=str(path))


def existing_program(path) -> Optional[dict]:
    """What the ``.ngc`` already on disk says about itself: the revision,
    machine and units from the post's header, whether it is a draft, and its
    time. None when there is no file. Lets the operator tell whether the file
    beside the job belongs to the latest revision."""
    import re
    p = Path(path)
    try:
        st = p.stat()
        with open(p, "r", encoding="ascii", errors="replace") as fh:
            head = [fh.readline() for _ in range(8)]
    except OSError:
        return None
    info = {"path": str(p), "mtime": st.st_mtime, "revision": None, "machine": None,
            "units": None, "draft": any("DRAFT" in ln for ln in head)}
    for ln in head:
        m = re.search(r"Job revision (\d+), machine (\S+), units (\w+)", ln)
        if m:
            info["revision"], info["machine"], info["units"] = int(m.group(1)), m.group(2).rstrip(","), m.group(3)
            break
    return info
