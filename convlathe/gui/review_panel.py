"""Review step (UX17, UX19, UX21): one place to read the program before
posting.

Shows what Generate produced (operations, tools, program state), the findings
grouped by cause with counts, and a single qualification summary. Routine
"not yet qualified" notices live here instead of in the Findings list; the
evidence status itself is never changed to quiet a notice (Jacob, UX17). The
summary says what evidence is pending in operator terms, e.g. that feed per
revolution uses the spindle encoder and only its trace evidence is missing,
so it never reads as "the encoder is off".

Mounted by the main window as ``ReviewPanel(services)`` and fed with
``set_result(result, job, profile)`` after each Generate. Pure helpers
(:func:`review_summary`, :func:`capability_rows`) are Qt-free for tests.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import List, Optional

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QLabel, QScrollArea, QVBoxLayout, QWidget

from . import theme

# Operator wording per capability: what it is, and what evidence is pending.
CAPABILITY_TEXT = {
    "feed_per_rev": ("Feed per revolution (G95)",
                     "uses the spindle encoder; machine trace evidence not yet recorded"),
    "g33": ("Spindle-synchronised threading (G33)",
            "uses the spindle encoder and index; machine trace evidence not yet recorded"),
    "g76": ("Threading cycle (G76)",
            "kept unqualified until native target traces exist"),
    "g81": ("Drill cycle (G81)", "simulator replay only; machine trace evidence not yet recorded"),
    "g83": ("Peck drill cycle (G83)", "simulator replay only; machine trace evidence not yet recorded"),
    "g73": ("Chip-break cycle (G73)", "simulator replay only; machine trace evidence not yet recorded"),
    "control_comp": ("Controller compensation (G41/G42)",
                     "machine trace evidence not yet recorded"),
}

LEVEL_TEXT = {"qualified": "qualified", "verified": "verified, not qualified",
              "available": "available, evidence pending"}

_CAP_RE = re.compile(r"Output uses (\S+) \(")


@dataclass
class CapRow:
    cap: str
    title: str
    level: str          # qualified | verified | available | unavailable
    note: str


def capability_rows(result, profile, review_findings=None) -> List[CapRow]:
    """Capabilities the program uses with their evidence level. Taken from the
    post's POST_CAPABILITY_* findings (the post knows what it emitted)."""
    caps = []
    for f in list(review_findings or []) + list(getattr(result, "findings", []) or []):
        if f.code not in ("POST_CAPABILITY_UNQUALIFIED", "POST_CAPABILITY_UNAVAILABLE"):
            continue
        m = _CAP_RE.search(f.message) or re.search(r"Output uses (\S+) which", f.message)
        if m:
            cap = m.group(1).lower()
            if cap not in caps:
                caps.append(cap)
    rows = []
    for f in list(review_findings or []):
        if f.code in ("THREAD_TARGET_UNQUALIFIED", "MULTISTART_UNQUALIFIED"):
            title = "Thread target" if f.code == "THREAD_TARGET_UNQUALIFIED" else "Multi-start threading"
            rows.append(CapRow(f.code.lower(), title, "available", f.message))
    for cap in caps:
        title, pending = CAPABILITY_TEXT.get(cap, (cap.upper(), "evidence pending"))
        c = (profile.capabilities.get(cap) if profile is not None else None) or {}
        if isinstance(c, dict) and not c.get("available", True):
            rows.append(CapRow(cap, title, "unavailable", c.get("reason", "not supported on this machine")))
            continue
        lvl = profile.level(cap) if profile is not None else "available"
        rows.append(CapRow(cap, title, lvl, "" if lvl == "qualified" else pending))
    return rows


def review_summary(result, job, profile, review_findings=None) -> dict:
    """Qt-free summary used by the panel (and tests)."""
    ops = [o for o in job.operations if o.enabled]
    from ..model.profile_summary import op_tool_ids
    tools = []
    for o in ops:
        for tid in op_tool_ids(o):           # a profile's rough and finish tools both count
            t = job.tool(tid)
            if t is not None and t.number not in tools:
                tools.append(t.number)
    counts = {}
    for f in getattr(result, "findings", []) or []:
        if f.code in ("POST_CAPABILITY_UNQUALIFIED", "THREAD_TARGET_UNQUALIFIED", "MULTISTART_UNQUALIFIED") \
                and f.severity.value == "info":
            continue
        counts[f.severity.value] = counts.get(f.severity.value, 0) + 1
    post = getattr(result, "post", None)
    blocking = counts.get("refuse", 0) + sum(
        1 for f in getattr(result, "findings", []) or []
        if f.severity.value == "acknowledge" and f.key not in set(job.acknowledged))
    return {
        "revision": getattr(job, "revision", None),
        "operations": len(ops),
        "disabled": len(job.operations) - len(ops),
        "tools": tools,
        "assumed_tools": [n for n in tools if getattr(job.tool_by_number(n), "assumed", False)],
        "counts": counts,
        "blocking": blocking,
        "program": None if post is None else {
            "lines": len(post.text.splitlines()), "units": post.units.value,
            "digest": post.digest[:12], "revision": post.job_revision},
        "errors": list(getattr(result, "errors", []) or []),
        "output": _output(result),
        "capabilities": capability_rows(result, profile, review_findings),
        "encoder": bool((getattr(profile, "spindle", None) or {}).get("encoder")),
        "manual_spindle": bool((getattr(profile, "spindle", None) or {}).get("manual_speed")),
    }


def _output(result) -> Optional[dict]:
    """R1: the one output decision, as Review shows it."""
    d = getattr(result, "decision", None)
    if d is None:
        return None
    return {"state": d.state.value, "summary": d.summary(), "can_write": d.can_write,
            "draft": d.draft, "revision": d.ident.job_revision, "units": d.ident.units,
            "written": d.written}


class ReviewPanel(QScrollArea):
    """Read-only Review step: program, findings by cause, qualification."""

    def __init__(self, services=None, parent=None):
        super().__init__(parent)
        self.services = services
        self.setWidgetResizable(True)
        body = QWidget()
        self.lay = QVBoxLayout(body)
        self.banner = QLabel()
        self.banner.setObjectName("reviewPrevious")
        self.banner.setWordWrap(True)
        self.banner.setProperty("role", "error")
        self.banner.setVisible(False)
        self.lay.addWidget(self.banner)
        self.label = QLabel()
        self.label.setTextFormat(Qt.RichText)
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lay.addWidget(self.label)
        self.lay.addStretch(1)
        self.setWidget(body)
        self.summary: Optional[dict] = None
        self.set_result(None, None, None)

    def mark_previous(self, job_revision: int) -> None:
        """R1: a committed edit makes the shown review the previous revision."""
        prev = self.summary is not None and self.summary.get("revision") is not None \
            and self.summary["revision"] != job_revision
        self.banner.setVisible(bool(prev))
        if prev:
            self.banner.setText(f"Previous revision: this review is for rev {self.summary['revision']}, "
                                f"the job is now at rev {job_revision}. Generate (F5) to update.")

    def set_result(self, result, job, profile, review_findings=None) -> None:
        t = theme.current()
        self.banner.setVisible(False)
        if result is None or job is None:
            self.summary = None
            self.label.setText(f"<p style='color:{t.muted}'>Generate (F5) to review the program: "
                               "operations, findings by cause and qualification status.</p>")
            return
        s = self.summary = review_summary(result, job, profile, review_findings)
        e = html.escape
        parts = ["<h3 style='margin:2px 0'>Program</h3>"]
        prog = s["program"]
        out = s["output"]
        if out:
            col = {"ready to export": t.ok, "file written": t.ok, "output blocked": t.error}.get(
                out["state"], t.warn)
            parts.append(f"<p style='color:{col}'><b>{e(out['summary'])}</b></p>")
        if prog and out and out["draft"]:
            parts.append(f"<p style='color:{t.error}'>Draft only: {prog['lines']} lines · "
                         f"{e(prog['units'])} · revision {prog['revision']}. Shown for diagnosis; "
                         "Save &amp; Generate and Export will not write it.</p>")
        elif prog:
            parts.append(f"<p>{prog['lines']} lines · {e(prog['units'])} · revision {prog['revision']} · "
                         f"<code>{e(prog['digest'])}</code></p>")
        else:
            parts.append(f"<p style='color:{t.warn}'>No program generated"
                         + (": " + e("; ".join(s["errors"])) if s["errors"] else "") + "</p>")
        parts.append(f"<p>{s['operations']} operations"
                     + (f" ({s['disabled']} disabled)" if s["disabled"] else "")
                     + " · tools " + (", ".join(f"T{n}" for n in s["tools"]) or "none") + "</p>")
        if s.get("assumed_tools"):
            parts.append(f"<p style='color:{t.warn}'>Assumed template tools: "
                         + ", ".join(f"T{n}" for n in s["assumed_tools"])
                         + ". Their geometry is a template, not the installed tool; check each against the "
                         "turret and confirm it in the tool editor.</p>")
        if s["manual_spindle"]:
            parts.append(f"<p style='color:{t.muted}'>Manual spindle: set each speed by hand; "
                         "S words are advisory.</p>")

        parts.append("<h3 style='margin:8px 0 2px'>Findings</h3>")
        c = s["counts"]
        if c:
            sev_col = {"refuse": t.error, "acknowledge": t.accent, "warning": t.warn, "info": t.info}
            parts.append("<p>" + " · ".join(
                f"<span style='color:{sev_col.get(k, t.text)}'>{c[k]} {k}</span>"
                for k in ("refuse", "acknowledge", "warning", "info") if k in c) + "</p>")
        else:
            parts.append(f"<p style='color:{t.ok}'>No findings.</p>")
        if s["blocking"]:
            parts.append(f"<p style='color:{t.error}'>{s['blocking']} item(s) block output until "
                         "fixed or acknowledged (see Findings).</p>")

        parts.append("<h3 style='margin:8px 0 2px'>Qualification</h3>")
        caps = s["capabilities"]
        if not caps:
            parts.append(f"<p style='color:{t.muted}'>No hardware-dependent capability in this program.</p>")
        else:
            rows = []
            for r in caps:
                col = {"qualified": t.ok, "verified": t.info, "unavailable": t.error}.get(r.level, t.muted)
                rows.append(f"<tr><td style='padding-right:12px'>{e(r.title)}</td>"
                            f"<td style='color:{col};padding-right:12px'>{e(LEVEL_TEXT.get(r.level, r.level))}</td>"
                            f"<td style='color:{t.muted}'>{e(r.note)}</td></tr>")
            parts.append("<table>" + "".join(rows) + "</table>")
            if s["encoder"] and any(r.cap in ("feed_per_rev", "g33") for r in caps):
                parts.append(f"<p style='color:{t.muted}'>The spindle encoder is enabled on this "
                             "machine profile. Pending evidence does not change the program.</p>")
        self.label.setText("".join(parts))
