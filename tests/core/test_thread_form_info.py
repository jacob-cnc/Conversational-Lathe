"""Rev 5.2 §3 E: thread search and resolved values for the thread form."""

import copy

import pytest

from convlathe import thread_templates as tt
from convlathe.model import io
from convlathe.plan.job_planner import plan_job
from convlathe.profiles import get_profile
from convlathe.threads import form_info as fi
from convlathe.threads.resolve import resolve_thread

IN = 25.4


def _thread(job):
    return next(f for f in job.features if f.kind == "thread")


@pytest.mark.parametrize("query, first", [
    ("1/4-20", "1/4-20 UNC"), ("M6", "M6x1"), ("tr16", "Tr16x4"), ("3/4-6 acme", "3/4-6 ACME"),
    ("M10x1.25", "M10x1.25"), ("1/2 unf", "1/2-20 UNF")])
def test_search_by_designation_family(query, first):
    assert fi.search(query)[0].designation == first


def test_search_by_pitch_and_tpi():
    assert {m.designation for m in fi.search("20 tpi")} >= {"1/4-20 UNC", "7/16-20 UNF", "1/2-20 UNF"}
    assert all(abs(m.pitch - IN / 20) < 1e-6 for m in fi.search("20 tpi"))
    fine = fi.search("metric fine 1.5 mm")
    assert fine and all(m.family == "Metric Fine" and abs(m.pitch - 1.5) < 1e-9 for m in fine)
    assert fi.search("8")[0].tpi == 8          # a bare number is a pitch or TPI first
    assert fi.search("") == [] and fi.search("zzz") == []


def test_search_shows_provenance():
    unc = fi.search("1/4-20")[0]
    assert unc.verified and unc.entry_id == "un/1-4-20-unc-3a" and "H28" in unc.source
    m6 = fi.search("M6")[0]
    assert not m6.verified and "provisional" in m6.label()
    internal = fi.search("1/4-20", internal=True)[0]
    assert not internal.verified and internal.thread_class == "2B" and internal.entry_id is None


def test_apply_match_sets_definition_only():
    job = tt.build("un/1-2-13-unc-3a")
    before = copy.deepcopy(job.to_dict())
    f = _thread(job)
    f.params["custom"] = True                   # a custom definition is cleared
    m = fi.search("M12x1.25")[0]
    fi.apply_match(f.params, m)
    p = f.params
    assert p["designation"] == "M12x1.25" and p["form"] == "60" and p["pitch"] == pytest.approx(1.25)
    assert "custom" not in p and "d_root" not in p
    e = tt.entry(m.entry_id)
    assert p["pd_target"] == pytest.approx(e.pd_target) and p["d_major"] == pytest.approx(e.major_target)
    assert (p["z_front"], p["z_back"], p["starts"]) == (before["features"][2]["params"]["z_front"],
                                                        before["features"][2]["params"]["z_back"], 1)
    after = job.to_dict()
    # never the blank, other features, operations or tools
    assert after["setup"] == before["setup"] and after["tools"] == before["tools"]
    assert after["operations"] == before["operations"]
    assert after["features"][:2] == before["features"][:2]
    r = resolve_thread(job, f)
    assert r.status == "ok" and not r.conflicts


def test_apply_match_internal_keeps_nominal():
    job = io.load("examples/two-start.json")
    f = _thread(job)
    f.side = "id"
    m = fi.search("M30x2", internal=True)[0]
    fi.apply_match(f.params, m)
    assert "pd_target" not in f.params and "d_major" not in f.params and f.params["thread_class"] == "6H"
    assert resolve_thread(job, f).dims["internal"]


def test_summary_template_values():
    job = tt.build("acme/3-4-6-acme-3g")
    f = _thread(job)
    prof = get_profile(job.machine)
    s = fi.summary(job, f, prof, None)
    r = resolve_thread(job, f)
    assert s.status == "ok" and s.verified
    assert s.pitch == pytest.approx(IN / 6) and s.lead == pytest.approx(IN / 6)
    assert s.root_d == pytest.approx(r.final_root) and s.crest_d == pytest.approx(f.params["d_major"])
    assert s.tip_flat and s.tip_angle == 29 and not s.tip_estimated
    assert s.reliefs and s.reliefs[0].linked and s.reliefs[0].covers_end
    assert s.relief_short == "linked"
    assert s.approach.current is False and s.last_full_planned is False
    plan = plan_job(job, prof)
    s = fi.summary(job, f, prof, plan)
    op = next(o for o in plan.ops if o.op_id == s.final_op_id)
    assert s.approach.approach == pytest.approx(op.stats["approach"])
    assert s.approach_z == pytest.approx(f.params["z_front"] + op.stats["approach"])
    assert s.approach.current and s.approach.suggested is None
    assert s.last_full_planned and s.last_full_z == pytest.approx(f.params["z_back"])


def test_summary_missing_tool_marks_root_unresolved():
    job = tt.build("acme/3-4-6-acme-3g")
    next(o for o in job.operations if o.type == "thread").tool_id = None
    s = fi.summary(job, _thread(job), get_profile(job.machine))
    assert s.status == "missing_tool" and "missing" in s.root_basis and s.tip == "no tool"
    assert s.reliefs[0].floor is None and "unresolved" in s.relief_short


def test_two_start_phase_at_common_datum():
    job = io.load("examples/two-start.json")
    prof = get_profile(job.machine)
    s = fi.summary(job, _thread(job), prof, plan_job(job, prof))
    assert [(k, deg) for k, deg, _ in s.phases] == [(0, 0.0), (1, 180.0)]
    assert s.phases[1][2] == pytest.approx(3.175)          # index, not approach
    assert s.datum_z == pytest.approx(0.0)
    assert s.approach.approach == pytest.approx(12.7) and s.approach.typed


def test_approach_correction_codex_fixture():
    """Codex thread-start fixture: approach 0.75 mm, 29.5° infeed, 60 rpm,
    explicit G33, one start. The deepest entry is Z-0.351931; the suggested
    approach clears the work and the entry finding goes away."""
    job = io.load("examples/two-start.json")
    f = _thread(job)
    f.params["starts"] = 1
    op = next(o for o in job.operations if o.type == "thread")
    op.params.update(native=False, approach=0.75, infeed_angle=29.5, rpm=60)
    prof = get_profile(job.machine)
    plan = plan_job(job, prof)
    s = fi.summary(job, f, prof, plan)
    a = s.approach
    assert a.worst_entry == pytest.approx(-0.351931, abs=1e-5)
    assert "SYNC_DISPLACEMENT_IN_WORK" in a.codes
    assert a.suggested is not None and a.suggested > 0.75 + 0.351931 + a.required
    op.params["approach"] = a.suggested
    job.revision += 1
    plan = plan_job(job, prof)
    s = fi.summary(job, f, prof, plan)
    assert s.approach.suggested is None and not s.approach.codes
    assert not [x for x in plan.findings if x.code in ("SYNC_DISPLACEMENT_IN_WORK", "SYNC_SHORT_ENTRY")]


def test_stale_plan_is_not_used():
    job = tt.build("acme/3-4-6-acme-3g")
    prof = get_profile(job.machine)
    plan = plan_job(job, prof)
    job.revision += 1
    s = fi.summary(job, _thread(job), prof, plan)
    assert not s.approach.current and s.approach.worst_entry is None


def test_last_full_depth_is_the_earliest_end_across_starts():
    """R9-Q3: per start the furthest full-depth stroke; across starts the
    earliest of those in the cutting direction. Partial strokes never count."""
    from types import SimpleNamespace as NS

    def mv(kind, z, start=0, full=True):
        return NS(kind=NS(value=kind), end=(z, 10.0), expand=None,
                  cycle={"thread": {"start": start, "full": full}} if kind == "thread" else None)

    moves = [mv("rapid", 5.0), mv("thread", -20.0, 0), mv("rapid", 5.0),
             mv("thread", -19.5, 1), mv("rapid", 5.0),
             mv("thread", -22.0, 1, full=False), mv("rapid", 5.0)]
    worst, last = fi._plan_entries(NS(moves=moves), 0.0, -20.0)
    assert last == pytest.approx(-19.5) and worst == pytest.approx(5.0)
    # left-hand (cutting toward +Z): the earliest end is the lowest Z reached
    moves = [mv("rapid", -25.0), mv("thread", 0.0, 0), mv("rapid", -25.0), mv("thread", -0.4, 1)]
    _, last = fi._plan_entries(NS(moves=moves), -20.0, 0.0)
    assert last == pytest.approx(-0.4)
