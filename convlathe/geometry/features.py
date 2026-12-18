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


def feature_vertices(feature):
    """Vertex dicts of a profile-like feature (profile vertices, or the two
    ends of a span), front first as drawn; None for other kinds."""
    p = feature.params
    if feature.kind == "profile":
        return list(p.get("vertices", []))
    if feature.kind == "span":
        return [{"z": p["z_front"], "d": p["d"]}, {"z": p["z_back"], "d": p["d"]}]
    return None


def extent_chain(feature, start=None, end=None) -> BuildResult:
    """Chain of one continuous vertex interval of ``feature`` (Q7). ``start``
    and ``end`` are vertex references (index, stored id or label); None
    means the profile's own end."""
    from .profile import resolve_vertex, slice_extent
    vd = feature_vertices(feature)
    if vd is None:
        return feature_chain(feature)
    try:
        a, b = resolve_vertex(vd, start), resolve_vertex(vd, end)
    except ValueError as e:
        return BuildResult(Chain([]), [str(e)])
    owners = {i: v.get("break_owner") for i, v in enumerate(vd) if isinstance(v, dict) and v.get("break_owner")}
    return slice_extent([Vertex.from_dict(v) for v in vd], a, b, owners)
