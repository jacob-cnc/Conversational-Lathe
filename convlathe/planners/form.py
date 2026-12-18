"""Form Plunge: retired (UX review 5.2 §6, "Why remove Form Plunge?").

The dedicated toolpath fed a shaped OD tool radially at a fixed Z while the
material model saw only its reference nose, so it could not verify the form
envelope. It is removed from the product scope. Custom and form *tools*
remain, and compatible width, datum and corner geometry is cut with
Grooving -> Plunge.

A saved ``form`` operation still loads and keeps all its parameters, but it
plans nothing: it reports ``FORM_RETIRED`` (a refusal, so the job is never
posted with the cut silently missing) and is never translated into an
ordinary rectangular groove. The operator deletes or disables it, or
re-creates the cut as a groove deliberately.
"""

from __future__ import annotations

from ..plan.moves import OpResult
from ._common import refuse
from .base import Planner, register


@register("form", "Form plunge (retired)")
class FormPlungeRetired(Planner):
    def plan(self, op, ctx) -> OpResult:
        res = OpResult(op_id=op.id)
        z, d = op.params.get("z"), op.params.get("d_floor")
        where = f" at Z{float(z):.3f} to Ø{float(d):.3f}" if isinstance(z, (int, float)) and \
            isinstance(d, (int, float)) else ""
        res.findings.append(refuse(
            op, "FORM_RETIRED",
            f"Form Plunge{where} is no longer supported: its material check saw only the reference nose, "
            "not the form outline. This saved operation is kept but not cut or translated. Re-create the cut "
            "as Grooving > Plunge if the tool fits, or disable or delete this operation.",
            actions=["disable toolpath", "delete", "create groove"]))
        res.stats["retired"] = True
        return res
