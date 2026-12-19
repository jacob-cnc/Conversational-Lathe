"""Dimensional conversion inside custom blocks (Q22, architecture A3).

``convert_block(text, src, dst)`` rewrites the dimensional words of a
handwritten G-code block from ``src`` to ``dst`` units. It resolves command
context per line: X, Z, I, K, R, Q (peck) and length words convert; F converts
under G94/G95 but not under G93 inverse time; S converts only under G96
(surface speed); P, L, H, T, M, N and dwell durations stay unchanged.
Comments and parameter expressions are left as written and reported as
ambiguous when they carry dimensional meaning.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List

from .units import FT_PER_M, Units, fmt

_WORD = re.compile(r"([A-Za-z])\s*([-+]?(?:\d+\.?\d*|\.\d+))")
_EXPR = re.compile(r"([A-Za-z])\s*([#\[])")
_COMMENT = re.compile(r"\([^)]*\)|;.*$")
_LENGTH = set("XZIKRUWQEJ")


@dataclass
class WordNote:
    """One word of the source text and what conversion does with it
    (rev 5 R4: per-word review). ``start``/``end`` index the source line."""
    line: int                 # 1-based
    start: int
    end: int
    text: str
    new: str
    status: str               # converted | kept | unresolved
    reason: str = ""


@dataclass
class BlockConversion:
    text: str
    ambiguous: List[str] = field(default_factory=list)   # "line N: reason"
    changed: int = 0
    words: List[WordNote] = field(default_factory=list)

    @property
    def unresolved(self) -> List[WordNote]:
        return [w for w in self.words if w.status == "unresolved"]


def _spans(pattern, line):
    return [(m.start(), m.end()) for m in pattern.finditer(line)]


def _inside(pos, spans):
    return any(a <= pos < b for a, b in spans)


def convert_block(text: str, src, dst) -> BlockConversion:
    """Convert ``text`` from ``src`` to ``dst`` units. With equal units the
    text is unchanged but the words are still classified, so a review can
    show which words would need attention."""
    src, dst = Units.parse(src), Units.parse(dst)
    same = src is dst
    k = src.to_mm / dst.to_mm
    out_lines, amb, changed, notes = [], [], 0, []
    mode_feed = "G95"
    css = False
    for ln, line in enumerate(text.splitlines(), 1):
        cspans = _spans(_COMMENT, line)
        code = _COMMENT.sub(lambda m: " " * len(m.group(0)), line)
        upper = code.upper()
        exprs = [m for m in _EXPR.finditer(code)]
        if exprs or "#" in code or "[" in code:
            amb.append(f"line {ln}: expression or parameter left unconverted")
        for m in exprs:
            L = m.group(1).upper()
            if L in _LENGTH or L == "F":
                end = m.end()
                depth = 0
                while end < len(code):           # extend over [ ... ] or #n
                    ch = code[end]
                    if ch == "[":
                        depth += 1
                    elif ch == "]":
                        depth -= 1
                        if depth <= 0:
                            end += 1
                            break
                    elif depth == 0 and not (ch.isalnum() or ch in "#<>_."):
                        break
                    end += 1
                notes.append(WordNote(ln, m.start(), end, line[m.start():end], line[m.start():end],
                                      "unresolved", "expression or parameter: convert by hand"))
        for g in re.finditer(r"G\s*(\d+(?:\.\d+)?)", upper):
            gv = float(g.group(1))
            if gv in (93.0, 94.0, 95.0):
                mode_feed = f"G{int(gv)}"
            if gv == 96.0:
                css = True
            if gv == 97.0:
                css = False
            if gv in (20.0, 21.0):
                amb.append(f"line {ln}: block changes units itself (G{int(gv)})")
                notes.append(WordNote(ln, g.start(), g.end(), line[g.start():g.end()], line[g.start():g.end()],
                                      "unresolved", "the block switches units itself"))
        is_dwell = bool(re.search(r"G\s*0*4(?!\d)", upper))
        pieces, last = [], 0
        for m in _WORD.finditer(line):
            if _inside(m.start(), cspans):
                continue
            letter, val = m.group(1), float(m.group(2))
            L = letter.upper()
            new = None
            reason = ""
            if L in _LENGTH and not (is_dwell and L == "P"):
                new = f"{letter}{fmt(val * k, dst)}"
                reason = "length"
            elif L == "F" and mode_feed != "G93":
                new = f"{letter}{fmt(val * k, dst, dst.decimals + 1)}"
                reason = f"feed ({mode_feed})"
            elif L == "S" and css:
                v = val / FT_PER_M if src is Units.INCH else val * FT_PER_M
                new = f"{letter}{fmt(v, dst, 1)}"
                reason = "surface speed (G96)"
            if new is None or same:
                if L in "GMNT":
                    continue
                why = {"P": "dwell time" if is_dwell else "not a length",
                       "F": "inverse time (G93)", "S": "spindle rpm"}.get(L, "not a length")
                notes.append(WordNote(ln, m.start(), m.end(), m.group(0), m.group(0), "kept",
                                      reason if new is not None else why))
                continue
            changed += 1
            pieces.append(line[last:m.start()])
            pieces.append(new)
            last = m.end()
            notes.append(WordNote(ln, m.start(), m.end(), m.group(0), new, "converted", reason))
        pieces.append(line[last:])
        out_lines.append("".join(pieces))
    if same:
        return BlockConversion(text, [], 0, notes)
    return BlockConversion("\n".join(out_lines), amb, changed, notes)
