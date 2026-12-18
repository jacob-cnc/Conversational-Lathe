"""LinuxCNC lathe tool orientation Q: the one shared mapping (L3, L-W3.5).

Q is the stored, editable orientation in the project, desktop, controller
and portable library. Hand, insert and application only *suggest* a Q; once
a Q is set, the imaginary-tip vector and the blade reference are derived
from it here and nowhere else.

Tip vectors are (z, r) signs of the controlled point relative to the nose
centre, taken from LinuxCNC 2.9.10 ``interp_queue.cc`` latheorigin_x/z
(origin = centre - r for Q 1/2/6 in X, Q 2/3/7 in Z; + r for Q 3/4/8 in X,
Q 1/4/5 in Z). X here is radius growing outward, as on the Industry ZX.
Q0 and Q9 have no tip shift. Another target translates at its adapter.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

Q_TIP = {
    0: (0.0, 0.0),
    1: (1.0, -1.0),
    2: (-1.0, -1.0),
    3: (-1.0, 1.0),
    4: (1.0, 1.0),
    5: (1.0, 0.0),
    6: (0.0, -1.0),
    7: (-1.0, 0.0),
    8: (0.0, 1.0),
    9: (0.0, 0.0),
}

BLADE_KINDS = ("groove_od", "groove_id", "part")
INTERNAL_KINDS = ("bore", "groove_id", "thread_id")

# blade reference -> Q for (external, internal) mounting
_BLADE_Q = {"back": (2, 3), "front": (1, 4), "center": (6, 8)}


def tip_vector(q: Optional[int]) -> Tuple[float, float]:
    return Q_TIP.get(int(q) if q is not None else 9, (0.0, 0.0))


def suggest_q(kind: str, hand: Optional[str] = None, blade_ref: Optional[str] = None) -> int:
    """A starting Q from the tool's kind, hand and blade reference. Only a
    suggestion: a stored orientation always wins."""
    internal = kind in INTERNAL_KINDS
    if kind in BLADE_KINDS:
        ext, inn = _BLADE_Q.get(blade_ref or "back", _BLADE_Q["back"])
        return inn if internal else ext
    if kind == "groove_face":
        # touched-off reference of a face-grooving blade (TE-2): inner (-X,
        # default) Q2, outer (+X) Q3, center (position reference) Q7
        return {"outer": 3, "center": 7}.get(blade_ref or "", 2)
    if kind == "drill":
        return 7
    if kind in ("custom",):
        return 9
    left = hand == "left"
    if internal:
        return 4 if left else 3
    return 1 if left else 2


def blade_ref_from_q(q: int) -> Optional[str]:
    """The measured blade edge implied by Q: back (-Z), front (+Z) or center."""
    for ref, qs in _BLADE_Q.items():
        if int(q) in qs:
            return ref
    return None


# Words for each Q: where the controlled (imaginary tip) point sits relative
# to the nose centre, physical axes (+X = larger radius). The screen view may
# draw +X down; that never changes these signs (UX14).
Q_LABEL = {
    0: "no tip shift (nose centre)",
    1: "tip at +Z, −X of nose centre",
    2: "tip at −Z, −X of nose centre",
    3: "tip at −Z, +X of nose centre",
    4: "tip at +Z, +X of nose centre",
    5: "tip at +Z of nose centre",
    6: "tip at −X of nose centre",
    7: "tip at −Z of nose centre",
    8: "tip at +X of nose centre",
    9: "no tip shift (nose centre)",
}


def q_label(q: int) -> str:
    return f"Q{int(q)} · {Q_LABEL.get(int(q), '')}"


def q_choices(kind: str, hand: Optional[str] = None,
              blade_ref: Optional[str] = None) -> Tuple[int, List[int], List[int]]:
    """(suggested, common, advanced) Q values for a tool (Codex UX14).

    Common choices come first in the picker; advanced holds every other
    supported orientation. RH/LH OD suggest Q2/Q1, boring Q3/Q4; blade
    references back/front/center suggest Q2/Q1/Q6 externally and Q3/Q4/Q8
    internally; drills Q7; face grooving by touched-off reference (inner Q2,
    outer Q3, center Q7). The suggestion is always first in ``common``.
    """
    sug = suggest_q(kind, hand, blade_ref)
    internal = kind in INTERNAL_KINDS
    if kind in BLADE_KINDS:
        common = [b[1] if internal else b[0] for b in _BLADE_Q.values()]
    elif kind == "groove_face":
        common = [2, 3, 7]
    elif kind == "drill":
        common = [7]
    elif kind == "custom":
        common = [9, 0]
    elif kind in ("thread_od", "thread_id"):
        common = [3, 4, 8] if internal else [2, 1, 6]
    else:
        common = [3, 4] if internal else [2, 1]
    common = [sug] + [q for q in common if q != sug]
    advanced = [q for q in range(10) if q not in common]
    return sug, common, advanced


def tip_offset(tool) -> Tuple[float, float]:
    """Controlled point minus the plan's (z, r) point, mm: the nose radius
    along the Q tip direction. The one conversion the post, replay, Quick
    Moves and previews share. Reads the tool's effective geometry (TE-4), so
    a drill's hidden turning radius never shifts its point. Zero for Q0/Q9."""
    if tool is None:
        return (0.0, 0.0)
    from .kinds import effective
    t = effective(tool)
    nr = float(getattr(t, "nose_radius", 0.0) or 0.0)
    q = t.q() if hasattr(t, "q") else getattr(t, "orientation", None)
    if not nr or q is None or int(q) in (0, 9):
        return (0.0, 0.0)
    tz, tr = tip_vector(q)
    return (tz * nr, tr * nr)

