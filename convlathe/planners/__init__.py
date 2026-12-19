"""Operation planners. Register with ``@register("type")`` (see base.py).

Importing the package registers the turning, hole, groove and parting
planners (W1). The job planner also imports every module here.
"""

from .base import PlanContext, Planner, register, get_planner, REGISTRY  # noqa: F401
from . import face, rough, finish, drill, groove  # noqa: F401,E402
