"""Findings (architecture A8, Q10, Q20).

Four levels: information, warning, acknowledgment, hard refusal. A finding
names its cause, the affected inputs and locations and the actions available.
Acknowledgment is scoped and keyed by an input digest so it lapses when the
relevant inputs change.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Tuple


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ACK = "acknowledge"   # needs a scoped acknowledgment before generation
    REFUSE = "refuse"     # blocks affected generation

    @property
    def rank(self) -> int:
        return ["info", "warning", "acknowledge", "refuse"].index(self.value)


@dataclass
class Finding:
    code: str                      # stable machine code, e.g. "RAPID_INTO_MATERIAL"
    severity: Severity
    message: str
    op_id: Optional[str] = None
    feature_id: Optional[str] = None
    move_ids: List[str] = field(default_factory=list)
    location: Optional[Tuple[float, float]] = None   # (z, r) mm
    actions: List[str] = field(default_factory=list)
    inputs: dict = field(default_factory=dict)       # facts the finding depends on
    stage: Optional[str] = None    # profile stage key ("rough", "finish", ...) under op_id

    @property
    def key(self) -> str:
        """Identity for scoped acknowledgment; changes when inputs change."""
        ident = [self.code, self.op_id, self.feature_id, self.inputs]
        if self.stage:
            ident.append(self.stage)
        blob = json.dumps(ident, sort_keys=True, default=str)
        return hashlib.sha1(blob.encode()).hexdigest()[:16]

    def to_dict(self) -> dict:
        return {"code": self.code, "severity": self.severity.value, "message": self.message,
                "op_id": self.op_id, "feature_id": self.feature_id, "move_ids": self.move_ids,
                "location": self.location, "actions": self.actions, "key": self.key,
                "stage": self.stage}


def blocking(findings: List[Finding], acknowledged: set) -> List[Finding]:
    out = []
    for f in findings:
        if f.severity is Severity.REFUSE:
            out.append(f)
        elif f.severity is Severity.ACK and f.key not in acknowledged:
            out.append(f)
    return out
