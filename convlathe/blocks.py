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
_COMMENT = re.compile(r"\([^)]*\)|;.*$")
_LENGTH = set("XZIKRUWQEJ")


@dataclass
class BlockConversion:
    text: str
    ambiguous: List[str] = field(default_factory=list)   # "line N: reason"
    changed: int = 0


def convert_block(text: str, src, dst) -> BlockConversion:
    src, dst = Units.parse(src), Units.parse(dst)
    if src is dst:
        return BlockConversion(text)
    k = src.to_mm / dst.to_mm
    out_lines, amb, changed = [], [], 0
    mode_feed = "G95"
    css = False
    for ln, line in enumerate(text.splitlines(), 1):
        comments = []

        def keep(m):
            comments.append(m.group(0))
            return f"\x00{len(comments) - 1}\x00"

        code = _COMMENT.sub(keep, line)
        if "[" in code or "#" in code:
            amb.append(f"line {ln}: expression or parameter left unconverted")
        upper = code.upper()
        for g in re.findall(r"G\s*(\d+(?:\.\d+)?)", upper):
            g = float(g)
            if g in (93.0, 94.0, 95.0):
                mode_feed = f"G{int(g)}"
            if g == 96.0:
                css = True
            if g == 97.0:
                css = False
            if g in (20.0, 21.0):
                amb.append(f"line {ln}: block changes units itself (G{int(g)})")
        is_dwell = bool(re.search(r"G\s*0*4(?!\d)", upper))

        def conv(m):
            nonlocal changed
            letter, val = m.group(1), float(m.group(2))
            L = letter.upper()
            if L in _LENGTH and not (is_dwell and L == "P"):
                changed += 1
                return f"{letter}{fmt(val * k, dst)}"
            if L == "F" and mode_feed != "G93":
                changed += 1
                return f"{letter}{fmt(val * k, dst, dst.decimals + 1)}"
            if L == "S" and css:
                changed += 1
                v = val / FT_PER_M if src is Units.INCH else val * FT_PER_M
                return f"{letter}{fmt(v, dst, 1)}"
            return m.group(0)

        code = _WORD.sub(conv, code)
        for i, c in enumerate(comments):
            code = code.replace(f"\x00{i}\x00", c)
        out_lines.append(code)
    return BlockConversion("\n".join(out_lines), amb, changed)
