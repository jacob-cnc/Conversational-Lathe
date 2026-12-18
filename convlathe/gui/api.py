"""Guarded access to the headless services the workspace uses.

The GUI never reaches into planner, post or check internals. It calls
``plan_job``, ``post``, ``check_plan`` and ``Section`` through this module. A
service that has not merged yet (ImportError) is reported as unavailable with
the reason, and the workspace shows "not available" instead of failing.
"""

from __future__ import annotations

import importlib
import traceback
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional


@dataclass
class Service:
    name: str
    fn: Optional[Callable] = None
    reason: str = ""

    @property
    def available(self) -> bool:
        return self.fn is not None


def _load(name: str, module: str, attr: str) -> Service:
    try:
        mod = importlib.import_module(module)
        return Service(name, getattr(mod, attr))
    except (ImportError, AttributeError) as exc:
        return Service(name, None, f"{module}.{attr} not available ({exc.__class__.__name__}: {exc})")


def _register_planners() -> List[str]:
    """Import every planner module so @register runs; return failures."""
    import pkgutil
    problems = []
    try:
        pkg = importlib.import_module("convlathe.planners")
    except ImportError as exc:  # pragma: no cover
        return [str(exc)]
    for info in pkgutil.iter_modules(pkg.__path__):
        if info.name == "base":
            continue
        try:
            importlib.import_module(f"convlathe.planners.{info.name}")
        except Exception as exc:  # a broken planner must not stop the GUI
            problems.append(f"planners.{info.name}: {exc}")
    return problems


class Services:
    """Resolved once at start-up; ``refresh()`` re-imports (useful after a pull)."""

    def __init__(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        self.planner_problems = _register_planners()
        self.plan_job = _load("plan_job", "convlathe.plan.job_planner", "plan_job")
        self.post = _load("post", "convlathe.post.linuxcnc", "post")
        self.check_plan = _load("check_plan", "convlathe.validation.checks", "check_plan")
        self.section = _load("Section", "convlathe.material.section", "Section")

    def planner_types(self) -> List[str]:
        from convlathe.planners.base import REGISTRY
        return sorted(REGISTRY)

    def summary(self) -> Dict[str, str]:
        out = {}
        for s in (self.plan_job, self.post, self.check_plan, self.section):
            out[s.name] = "available" if s.available else s.reason
        out["planners"] = ", ".join(self.planner_types()) or "none registered"
        return out


@dataclass
class GenerateResult:
    """Everything one Generate produces, for the views to share."""

    plan: object = None                     # plan.moves.Plan
    findings: list = field(default_factory=list)
    post: object = None                     # post.base.PostResult
    preview_only: bool = False              # True when plan_job was missing
    errors: List[str] = field(default_factory=list)
    section_states: list = field(default_factory=list)   # [(op_id or None, Section)] incoming per op, last = final
    decision: object = None                 # output.OutputDecision: the one answer every writer obeys

    @property
    def text(self) -> str:
        return getattr(self.post, "text", "") if self.post else ""

    @property
    def can_write(self) -> bool:
        return self.decision is not None and self.decision.can_write

    @property
    def draft(self) -> bool:
        """Post text exists but output is blocked: show it labelled, never write it."""
        return self.decision is not None and self.decision.draft


def _preview_plan(job, profile):
    """Fallback when the job planner is missing: run each registered planner
    on its own and concatenate. No transfers, tool changes or move IDs from a
    job planner, so this is a preview only."""
    from convlathe.plan.moves import Plan
    from convlathe.planners.base import PlanContext, get_planner
    from convlathe.validation.findings import Finding, Severity
    plan = Plan(job_revision=job.revision)
    for op in job.operations:
        if not op.enabled:
            continue
        planner = get_planner(op.type)
        if planner is None:
            plan.findings.append(Finding("PLANNER_MISSING", Severity.INFO,
                                         f"No planner registered for {op.type!r} yet", op_id=op.id))
            continue
        ctx = PlanContext(job=job, profile=profile, tool=job.tool(op.tool_id))
        try:
            res = planner.plan(op, ctx)
        except Exception as exc:
            plan.findings.append(Finding("PLANNER_ERROR", Severity.REFUSE, f"{op.type}: {exc}", op_id=op.id))
            continue
        for n, m in enumerate(res.moves):
            m.op_id = m.op_id or op.id
            m.move_id = m.move_id or f"{op.id}:{n}"
        plan.ops.append(res)
        plan.moves.extend(res.moves)
        plan.findings.extend(res.findings)
    return plan


def generate(services: Services, job, profile, units=None, want_post: bool = True) -> GenerateResult:
    try:
        if services.plan_job.available:
            plan, preview = services.plan_job.fn(job, profile), False
        else:
            plan, preview = _preview_plan(job, profile), True
    except Exception as exc:
        out = GenerateResult()
        out.errors.append(f"planning failed: {exc}\n{traceback.format_exc(limit=3)}")
        return _decide(out, job, profile, units, want_post)
    return complete(services, job, profile, plan, units, want_post, preview)


def _decide(out: GenerateResult, job, profile, units, want_post: bool) -> GenerateResult:
    """R1: one output decision after every stage, bound to the job revision,
    machine profile and program units (convlathe/output.py)."""
    from convlathe.output import decide
    out.decision = decide(job, profile, units, plan=out.plan, findings=out.findings, post=out.post,
                          preview_only=out.preview_only,
                          checks_pending=bool(getattr(out.plan, "checks_pending", False)),
                          errors=out.errors, want_post=want_post)
    return out


def complete(services: Services, job, profile, plan, units=None, want_post: bool = True,
             preview_only: bool = False) -> GenerateResult:
    """Findings, material states, checks and (optionally) the post for a plan
    that was already made, e.g. by the background Regenerator. The result
    carries the one output decision (``result.decision``)."""
    out = GenerateResult(plan=plan, preview_only=preview_only)
    if plan is None:
        out.errors.append("no plan")
        return _decide(out, job, profile, units, want_post)
    return _decide(_complete(services, job, profile, plan, units, want_post, out), job, profile,
                   units, want_post)


def _complete(services, job, profile, plan, units, want_post, out) -> GenerateResult:
    out.findings = list(getattr(out.plan, "findings", []))
    for opr in getattr(out.plan, "ops", []):
        for f in opr.findings:
            if f not in out.findings:
                out.findings.append(f)

    section = None
    if services.section.available:
        try:
            section = services.section.fn.from_setup(job)
            out.section_states = section_states(job, out.plan, section)
        except Exception as exc:
            out.errors.append(f"material section failed: {exc}")
            section = None
    # plan_job already runs check_plan from the pre-machining section; running it
    # again here duplicated every finding.

    if want_post and getattr(plan, "checks_pending", False):
        # W1-Q2: required checks complete for this revision before output
        try:
            from convlathe.plan.job_planner import run_checks
            found = run_checks(plan, job, profile)
            plan.findings += found
            out.findings += found
            plan.checks_pending = False
        except Exception as exc:
            out.errors.append(f"checks failed: {exc}")
            return out
    if want_post and not services.post.available:
        out.errors.append("post not available: " + services.post.reason)
    if want_post and services.post.available and not out.preview_only:
        from convlathe.validation.findings import blocking
        if blocking(out.findings, set(job.acknowledged)):
            pass        # the decision reports the blocking findings; nothing is posted
        else:
            try:
                out.post = services.post.fn(out.plan, job, profile, units)
                out.findings += list(getattr(out.post, "findings", []))
                try:
                    from convlathe.replay.cycles import check_native_cycles
                    out.findings += check_native_cycles(out.plan, out.post)
                except Exception as exc:  # equivalence check is advisory
                    out.errors.append(f"cycle check failed: {exc}")
                try:
                    # R3: feed approach re-measured on the rounded posted moves
                    from convlathe.plan.entry import check_posted
                    out.findings += check_posted(out.plan, job, profile, out.post)[0]
                except Exception as exc:
                    out.errors.append(f"posted entry check failed: {exc}")
            except Exception as exc:
                out.errors.append(f"post failed: {exc}")
    return out


HIGH_RES_DZ = 0.001     # L6: display only; never a machining tolerance


def section_states(job, plan, initial) -> list:
    """Incoming material per op in plan order, plus the final state.
    Returns [(op_id, Section)], the last entry has op_id None.

    G4: one authoritative material history. The job planner publishes the
    incoming state of every op and the outgoing state; the GUI uses those
    and only re-sweeps (through the same swept_moves) for an older plan."""
    incoming = getattr(plan, "incoming", None) or {}
    final = getattr(plan, "section", None)
    ops = getattr(plan, "ops", [])
    if final is not None and all(o.op_id in incoming for o in ops if o.moves):
        states = [(o.op_id, incoming[o.op_id]) for o in ops if o.op_id in incoming]
        states.append((None, final))
        return states
    from convlathe.plan.job_planner import swept_moves
    states = []
    cur = initial.copy()
    for opr in getattr(plan, "ops", []):
        states.append((opr.op_id, cur.copy()))
        op = job.operation(opr.op_id)
        tool = job.tool(op.tool_id) if op else None
        if tool is None and opr.tool_number is not None:
            tool = job.tool_by_number(opr.tool_number)
        cur.apply(swept_moves(opr.moves), tool)
    states.append((None, cur))
    return states


from convlathe.preview.stock import WINDOW_MARGIN_MM as REFINE_MARGIN_MM   # noqa: E402  cutter allowance


def high_res_section(job, plan, op_id, z_window, dz: float = HIGH_RES_DZ, cancel=None, seq=None,
                     replay=None):
    """L6: the material before ``op_id`` (None = final) at ``dz`` over the
    visible Z window only. Display only: posted motion and validation keep
    their own resolution and are unaffected.

    Preview E (Codex): replayed span by span from the one execution sequence,
    each span from its own start pose with its operation's effective tool, so
    a feed-first entry cuts from the true pose (operation-local replay without
    that seed skipped the first feed). Spans whose travel (start pose and arc
    extrema included) stays farther than the cutter envelope
    (``REFINE_MARGIN_MM`` + tool reach) from the window are skipped. Holder
    checks are off on this private display section only. ``cancel()`` is
    polled between spans (cycle children included); True stops the work
    early (returns None)."""
    from convlathe.preview import sequence as pseq
    from convlathe.preview.stock import Cancelled, StockReplay
    if replay is None:
        if seq is None:
            seq = pseq.build(plan, job)
        replay = StockReplay(job, plan, seq, window=z_window, dz=dz)
    seq = replay.seq
    k = len(seq.spans)
    if op_id is not None:
        order = [o.op_id for o in getattr(plan, "ops", [])]
        later = order[order.index(op_id):] if op_id in order else []
        k = next((replay.block_starts[replay.block_ops.index(o)] for o in later
                  if o in replay.block_ops), len(seq.spans))
    try:
        return replay.before(k, cancel)
    except Cancelled:
        return None
