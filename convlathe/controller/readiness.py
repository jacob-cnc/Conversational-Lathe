"""Independent setup readiness (matrix M10, architecture "Controller").

The controller decides whether a program may start or restart from what the
program will actually execute and from the machine's own setup records. It
never relies on CAM comments, headers or a companion file:

* required tools come from executable words only: ``T`` followed by ``M6``
  (same line or later), ``M61 Q``, and ``G43 H``. Comments, a header listing
  an unused T3, and CAM_TOOL_V1 records are ignored;
* a T word given as an expression (``T#1``, ``T[...]``) or a tool call
  inside an ``o``-word conditional cannot establish a requirement: it is
  reported, never blocking;
* a required tool missing from the tool table blocks (LinuxCNC itself
  refuses it; we report it before Cycle Start);
* a required tool whose setup record says its offset is **unset** blocks.
  A zero offset is valid: zero never blocks on its own;
* geometry differences (insert, nose radius, orientation) are M09 advisory
  and never affect readiness.

Restart from line ``n``: the tool the program expects loaded at that line
(the last change before it) is required, plus every tool from the line on.
If the controller knows which tool is loaded and it differs, restart blocks.

Setup records: ``{T: "measured" | "unset"}``. Anything else (or no record)
means unknown, which does not block. The lathe GUI owns where these records
live (see agent-sync question M10-Q1).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

from ..replay.interp import strip_comments
from ..validation.findings import Finding, Severity

_WORD = re.compile(r"([A-Za-z])\s*([-+]?(?:\d+\.?\d*|\.\d+)|#\S*|\[)")


@dataclass
class ToolCall:
    number: Optional[int]       # None when the word is an expression
    line: int
    how: str                    # M6 | M61 | G43H | T-expr
    conditional: bool = False


@dataclass
class Readiness:
    ok: bool
    required: List[int] = field(default_factory=list)
    expected_loaded: Optional[int] = None       # at the start line
    calls: List[ToolCall] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)

    def blocking(self) -> List[Finding]:
        return [f for f in self.findings if f.severity is Severity.REFUSE]

    def to_dict(self) -> dict:
        return {"ok": self.ok, "required": self.required, "expected_loaded": self.expected_loaded,
                "findings": [f.to_dict() for f in self.findings]}


def _words(code: str):
    out = []
    for letter, val in _WORD.findall(code):
        out.append((letter.upper(), val))
    return out


def scan_tool_calls(text: str) -> List[ToolCall]:
    """Executable tool calls in program order (comments stripped)."""
    calls: List[ToolCall] = []
    prepared: Optional[object] = None       # int, "expr" or None
    stack: List[tuple] = []                 # open o-word blocks (number, keyword)
    percent = 0
    for ln, raw in enumerate(text.splitlines(), 1):
        if raw.strip() == "%":
            percent += 1
            if percent == 2:
                break
            continue
        code, _ = strip_comments(raw)
        code = code.strip()
        if not code:
            continue
        low = code.lower()
        m = re.match(r"o\s*(\S+)\s+(\w+)", low)
        if m:
            num, kw = m.group(1), m.group(2)
            if kw == "while" and stack and stack[-1] == (num, "do"):
                stack.pop()                 # do ... while closes the loop
            elif kw in ("if", "while", "do", "repeat", "sub"):
                stack.append((num, kw))
            elif kw in ("endif", "endwhile", "endrepeat", "endsub") and stack:
                stack.pop()
            continue
        cond = len(stack)
        if low.startswith("/"):
            # block delete: may or may not run
            code = code[1:]
            conditional = True
        else:
            conditional = cond > 0
        words = _words(code)
        tval = next((v for k, v in words if k == "T"), None)
        if tval is not None:
            prepared = _num(tval)
        ms = [v for k, v in words if k == "M"]
        gs = [v for k, v in words if k == "G"]
        if any(_is(v, 6) for v in ms):
            if prepared == "expr":
                calls.append(ToolCall(None, ln, "T-expr", conditional))
            elif prepared is not None:
                calls.append(ToolCall(prepared, ln, "M6", conditional))
        if any(_is(v, 61) for v in ms):
            q = next((v for k, v in words if k == "Q"), None)
            n = _num(q) if q is not None else None
            calls.append(ToolCall(None if n in (None, "expr") else n, ln,
                                  "M61" if n not in (None, "expr") else "T-expr", conditional))
        if any(_is(v, 43) for v in gs):
            h = next((v for k, v in words if k == "H"), None)
            if h is not None:
                n = _num(h)
                calls.append(ToolCall(None if n == "expr" else n, ln,
                                      "G43H" if n != "expr" else "T-expr", conditional))
    return calls


def _is(v: str, n: int) -> bool:
    try:
        return abs(float(v) - n) < 1e-9
    except ValueError:
        return False


def _num(v: str):
    if v.startswith("#") or v.startswith("["):
        return "expr"
    try:
        f = float(v)
    except ValueError:
        return "expr"
    return int(round(f))


def required_tools(text: str, start_line: int = 1) -> tuple:
    """(required tool numbers, tool expected loaded at start_line, calls)."""
    calls = scan_tool_calls(text)
    before = [c for c in calls if c.line < start_line and c.how in ("M6", "M61") and c.number is not None]
    expected = before[-1].number if (start_line > 1 and before) else None
    req: Set[int] = set()
    if expected is not None:
        req.add(expected)
    for c in calls:
        if c.line >= start_line and c.number is not None and not c.conditional:
            req.add(c.number)
    return sorted(req), expected, calls


def check_readiness(text: str, table: Dict[int, object], setup: Optional[Dict[int, str]] = None,
                    start_line: int = 1, loaded_tool: Optional[int] = None) -> Readiness:
    """M10 readiness for Cycle Start (``start_line`` 1) or restart.

    ``table`` maps tool number -> tool-table entry (any object; only presence
    matters, plus ``words`` X/Z for the zero-offset note when available).
    ``setup`` maps tool number -> "measured" | "unset" (else unknown).
    ``loaded_tool`` is the controller's current tool, when known.
    """
    if setup is None:
        # M10-Q1: the controller's own ice metadata (offset=measured|unset);
        # missing legacy state is unknown and never blocks
        from ..tools.tooltable import offset_status
        setup = {n: offset_status(e) for n, e in table.items()
                 if hasattr(e, "meta") and hasattr(e, "is_ice")}
    req, expected, calls = required_tools(text, start_line)
    res = Readiness(ok=True, required=req, expected_loaded=expected, calls=calls)
    for c in calls:
        if c.line < start_line:
            continue
        if c.number is None:
            res.findings.append(Finding(
                "TOOL_CALL_UNRESOLVED", Severity.INFO,
                f"Line {c.line}: the tool number is an expression; readiness cannot check it. "
                "Normal interpreter checks still apply.", inputs={"line": c.line}))
        elif c.conditional:
            res.findings.append(Finding(
                "TOOL_CALL_CONDITIONAL", Severity.INFO,
                f"Line {c.line}: T{c.number} is called inside a conditional or block-delete line; "
                "it is not treated as required.", inputs={"line": c.line, "tool": c.number}))
    for n in req:
        if n == 0:
            continue                     # T0: no tool / spindle empty in LinuxCNC
        entry = table.get(n)
        state = str(setup.get(n, "")).lower()
        where = next((c.line for c in calls if c.number == n and c.line >= start_line), None)
        at = f" (line {where})" if where else " (loaded at the restart line)"
        if entry is None:
            res.findings.append(Finding(
                "TOOL_NOT_IN_TABLE", Severity.REFUSE,
                f"T{n}{at} is not in the tool table. Add it or change the program before starting.",
                actions=["Add the tool to the library", "Edit the program"], inputs={"tool": n}))
        elif state == "unset":
            res.findings.append(Finding(
                "OFFSET_UNDEFINED", Severity.REFUSE,
                f"T{n}{at} has no measured offset in the setup records. Touch it off before starting.",
                actions=["Touch off the tool"], inputs={"tool": n}))
        elif state != "measured" and _zero(entry):
            res.findings.append(Finding(
                "OFFSET_ZERO", Severity.INFO,
                f"T{n} has a zero offset with no setup record. Zero can be valid; it does not block.",
                inputs={"tool": n}))
    if start_line > 1 and expected is not None and loaded_tool is not None and loaded_tool != expected:
        res.findings.append(Finding(
            "RESTART_TOOL_MISMATCH", Severity.REFUSE,
            f"Restart at line {start_line} expects T{expected} loaded, but T{loaded_tool} is in the "
            "spindle. Change to the expected tool first (the restart does not perform earlier changes).",
            actions=[f"Change to T{expected}", "Restart from the tool change line"],
            inputs={"expected": expected, "loaded": loaded_tool, "line": start_line}))
    res.ok = not res.blocking()
    return res


def _zero(entry) -> bool:
    words = getattr(entry, "words", None)
    if not isinstance(words, dict):
        return False
    return all(abs(float(words.get(k, 0.0) or 0.0)) < 1e-12 for k in ("X", "Z"))
