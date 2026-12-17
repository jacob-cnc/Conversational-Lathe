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

from typing import Optional, Tuple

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
        return 2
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
