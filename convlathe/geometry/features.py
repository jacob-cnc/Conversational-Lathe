"""Feature -> analytic chain (A3). CONTRACT: ``feature_chain(feature)``.

Feature kinds and params (all mm, ``d`` = diameter):

* ``profile``: {"vertices": [Vertex dicts]} ordered from the front (+Z) toward
  the chuck. side "od": material lies toward the axis; side "id": material
  lies outward.
* ``span``: {"d", "z_front", "z_back"}: a straight journal or bore (Q2).
* ``face``: {"z", "d_outer", "d_inner"}.
* ``groove``: {"z_ref", "ref_edge": "front"|"back"|"center", "width", "d_floor",
  "d_top", "corners": {...}}  (geometry built by the groove planner); a
  ``profile`` vertex list (or ``wall_angle``/``floor_corner``/``top_corner``)
  makes it a profile groove (G05)
* ``thread``: {"form", "designation", "z_front", "z_back", "d_major", "pitch",
  "starts", "internal", "taper_per_dia"}  (consumed by the thread planner)
"""

from __future__ import annotations

from .entities import Chain, Line
from .profile import BuildResult, Vertex, build_chain


def feature_chain(feature) -> BuildResult:
    p = feature.params
    if feature.kind == "profile":
        return build_chain([Vertex.from_dict(v) for v in p.get("vertices", [])])
    if feature.kind == "groove" and p.get("profile"):
        return build_chain([Vertex.from_dict(v) for v in p["profile"]])
    if feature.kind == "span":
        r = p["d"] / 2.0
        return BuildResult(Chain([Line((p["z_front"], r), (p["z_back"], r))]))
    if feature.kind == "face":
        z = p["z"]
        return BuildResult(Chain([Line((z, p.get("d_outer", 0) / 2), (z, p.get("d_inner", 0) / 2))]))
    return BuildResult(Chain([]), [f"feature kind {feature.kind!r} has no section chain"])
