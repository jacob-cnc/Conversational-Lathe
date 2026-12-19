"""UX-B2 partial targets (Codex 2026-12-18)."""

import json
import os

from convlathe.geometry.part import part_zones
from convlathe.material.section import Section
from convlathe.model.document import Job

EX = os.path.join(os.path.dirname(__file__), "..", "..", "examples")


def _job(name):
    with open(os.path.join(EX, name)) as fh:
        return Job.from_dict(json.load(fh))


def test_id_only_target_is_outline_not_fill():
    job = _job("sleeve-solid.json")
    job.features = [f for f in job.features if f.side == "id"]
    pz = part_zones(job, Section.from_setup(job))
    assert pz.area("target") == 0.0
    assert pz.outlines() and pz.confidence()["outline_only"]


def test_thread_target_marked_approximate():
    job = _job("two-start.json")
    pz = part_zones(job, Section.from_setup(job))
    assert pz.area("approx") > 0 and pz.confidence()["approximate_features"]
