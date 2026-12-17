"""W1-Q2: holder and material checks run off the edit path."""

import os
import time
from pathlib import Path

import pytest

from convlathe.model import io
from convlathe.plan.job_planner import plan_job, run_checks

EX = Path(__file__).resolve().parents[2] / "examples"


def test_fast_plan_matches_full_plan_after_checks():
    job = io.load(EX / "sleeve-tube.json")
    full = plan_job(job)
    fast = plan_job(job, checks=False)
    assert fast.checks_pending and not full.checks_pending
    assert [(m.kind, m.end) for m in fast.moves] == [(m.kind, m.end) for m in full.moves]
    codes = sorted(f.code for f in fast.findings + run_checks(fast, job))
    assert codes == sorted(f.code for f in full.findings)


def test_regenerator_two_phase():
    from convlathe.regen import Regenerator
    got = []
    r = Regenerator(got.append, debounce_s=0, on_checks=got.append)
    r.request(io.load(EX / "journal-metric.json"))
    t = time.time()
    while len(got) < 2 and time.time() - t < 20:
        time.sleep(0.05)
    assert [g.phase for g in got] == ["plan", "checks"]
    assert got[0].plan is got[1].plan and got[1].findings is not None


def test_window_shows_checks_when_they_finish(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PyQt5")
    monkeypatch.setenv("CONVLATHE_HOME", str(tmp_path / "home"))
    from PyQt5.QtCore import QSettings
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from convlathe.gui.main_window import MainWindow
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    w.quick_turn(28.0, 0.0, -40.0, 32.0, "od")
    t = time.time()
    while time.time() - t < 20:
        app.processEvents()
        plan = w.result.plan if w.result else None
        if plan is not None and w.result_rev == w.doc.job.revision and not plan.checks_pending:
            break
        time.sleep(0.02)
    assert not w.result.plan.checks_pending
    assert "checked" in w.findings.status.text()
    res = w.generate(want_post=True)        # reuses the checked plan
    assert res.plan is plan
    w.doc.svc._saved_digest = w.doc.svc._digest()
    w.close()


def test_check_cache_reuses_unaffected_operations():
    from convlathe.validation.checks import CheckCache

    def sig(fs):
        return [(f.code, f.severity.value, f.message, f.op_id, tuple(f.move_ids), f.location) for f in fs]

    job = io.load(EX / "sleeve-tube.json")
    cache = CheckCache()
    plan = plan_job(job, checks=False)
    assert sig(run_checks(plan, job, cache=cache)) == sig(run_checks(plan, job))
    edited = job.clone()
    last = [o for o in edited.operations if o.enabled][-1]
    last.params["feed"] = (last.params.get("feed") or 0.1) * 1.1
    plan2 = plan_job(edited, checks=False)
    hits = cache.hits
    assert sig(run_checks(plan2, edited, cache=cache)) == sig(run_checks(plan2, edited))
    assert cache.hits - hits >= len([o for o in edited.operations if o.enabled]) - 1
