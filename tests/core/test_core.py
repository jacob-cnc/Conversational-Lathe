import math

from convlathe.api import new_job, quick_journal
from convlathe.geometry.offset import offset_chain
from convlathe.geometry.profile import Vertex, build_chain
from convlathe.model.document import Job
from convlathe.threads.sync import path_k


def test_roundtrip_preserves_unknown_keys():
    j = new_job("in")
    quick_journal(j, 28, 0, -22, stock_d=32)
    d = j.to_dict()
    d["future_field"] = {"x": 1}
    d["features"][0]["future"] = 2
    j2 = Job.from_dict(d)
    assert j2.to_dict()["future_field"] == {"x": 1}
    assert j2.to_dict()["features"][0]["future"] == 2


def test_fillet_and_offset():
    ch = build_chain([Vertex(0, 28), Vertex(-22, 28, corner={"type": "fillet", "radius": 1}),
                      Vertex(-22, 40)]).chain
    assert [s.kind for s in ch] == ["line", "arc", "line"]
    off, probs = offset_chain(ch, -0.4)   # tool side is to the right travelling toward -Z
    assert not probs
    assert abs(off.segs[0].start[1] - 14.4) < 1e-9


def test_npt_k():
    assert abs(path_k(1 / 14, 1.0, 1 / 32) - 0.07146344) < 1e-8
