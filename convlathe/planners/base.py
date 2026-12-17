"""Planner interface and registry (architecture A2, A5, Q11).

CONTRACT: a planner is a callable class with

    plan(op: Operation, ctx: PlanContext) -> OpResult

It must not mutate the job, must return nose-centre moves (plan.moves),
must report anything it cannot do as findings rather than an empty success,
and must not add startup, tool-change or park motion: those belong to the
job planner. ``ctx.material`` is the incoming material section (may be None
when unknown) and is read-only to the planner.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, Optional, Type

from ..model.document import Job, Operation, ProjectTool
from ..plan.moves import OpResult


@dataclass
class PlanContext:
    job: Job
    profile: "object"                 # profiles.MachineProfile
    material: Optional[object] = None  # material.section.Section (incoming state)
    tool: Optional[ProjectTool] = None
    extra: Dict = field(default_factory=dict)


class Planner:
    type: str = ""
    label: str = ""

    def plan(self, op: Operation, ctx: PlanContext) -> OpResult:  # pragma: no cover
        raise NotImplementedError


REGISTRY: Dict[str, Type[Planner]] = {}


def register(type_name: str, label: str = "") -> Callable[[Type[Planner]], Type[Planner]]:
    def deco(cls: Type[Planner]) -> Type[Planner]:
        cls.type = type_name
        cls.label = label or type_name
        REGISTRY[type_name] = cls
        return cls
    return deco


def get_planner(type_name: str) -> Optional[Planner]:
    cls = REGISTRY.get(type_name)
    return cls() if cls else None
