"""R1 · one output decision for every writer (UX review 5.2 §1 item 1)."""

import pytest

from convlathe import output
from convlathe.gui import api
from convlathe.model import io
from convlathe.output import OutputState
from convlathe.post.base import PostResult
from convlathe.profiles import get_profile
from convlathe.units import Units
from convlathe.validation.findings import Finding, Severity

JOB = "examples/journal-metric.json"


def _job():
    return io.load(JOB)


def _refusing_services():
    """Real planner, a post that returns text *and* a hard refusal."""
    from convlathe.post.linuxcnc import post as real

    s = api.Services()

    def post(plan, job, profile, units=None):
        res = real(plan, job, profile, units)
        res.findings.append(Finding("POST_TEST_REFUSE", Severity.REFUSE, "post refused"))
        return res
    s.post = api.Service("post", post)
    return s


def test_ready_when_every_stage_passes():
    job = _job()
    res = api.generate(api.Services(), job, get_profile(job.machine))
    d = res.decision
    assert d.state is OutputState.READY and res.can_write and not res.draft
    assert d.ident == output.identity(job, get_profile(job.machine))


def test_post_refusal_blocks_and_keeps_draft_text():
    job = _job()
    res = api.generate(_refusing_services(), job, get_profile(job.machine))
    assert res.post is not None and res.post.text          # diagnostic text retained
    assert res.decision.state is OutputState.BLOCKED
    assert res.draft and not res.can_write
    assert [f.code for f in res.decision.reasons] == ["POST_TEST_REFUSE"]


def test_refused_post_never_replaces_normal_ngc(tmp_path):
    job = _job()
    prof = get_profile(job.machine)
    ngc = tmp_path / "part.ngc"
    ngc.write_text("%\n; Job revision 0, machine industry-zx, units mm\n%\n")
    before = ngc.read_text()
    res = api.generate(_refusing_services(), job, prof)
    with pytest.raises(output.OutputRefused):
        output.write_ngc(res.decision, res.post.text, ngc, job=job, profile=prof)
    assert ngc.read_text() == before
    output.write_ngc(res.decision, res.post.text, ngc, draft=True)     # draft goes beside it
    assert ngc.read_text() == before
    draft = (tmp_path / "part.draft.ngc").read_text()
    assert "DRAFT - OUTPUT BLOCKED" in draft.splitlines()[1]


def test_decision_bound_to_revision_profile_and_units(tmp_path):
    job = _job()
    prof = get_profile(job.machine)
    res = api.generate(api.Services(), job, prof)
    assert res.decision.matches(job, prof)
    assert not res.decision.matches(job, prof, Units.INCH)
    job.revision += 1                                  # a committed edit
    with pytest.raises(output.OutputRefused, match="revision"):
        output.write_ngc(res.decision, res.post.text, tmp_path / "a.ngc", job=job, profile=prof)
    assert not (tmp_path / "a.ngc").exists()


def test_written_state_and_existing_program(tmp_path):
    job = _job()
    prof = get_profile(job.machine)
    res = api.generate(api.Services(), job, prof)
    d = output.write_ngc(res.decision, res.post.text, tmp_path / "a.ngc", job=job, profile=prof)
    assert d.state is OutputState.WRITTEN and d.written.endswith("a.ngc")
    info = output.existing_program(tmp_path / "a.ngc")
    assert info["revision"] == job.revision and info["units"] == "mm" and not info["draft"]


def test_failed_replacement_names_file_still_on_disk(tmp_path, monkeypatch):
    job = _job()
    prof = get_profile(job.machine)
    res = api.generate(api.Services(), job, prof)
    ngc = tmp_path / "a.ngc"
    ngc.write_text("old\n")

    def boom(a, b):
        raise PermissionError("locked by another program")
    monkeypatch.setattr(output.os, "replace", boom)
    with pytest.raises(output.WriteFailed) as ei:
        output.write_ngc(res.decision, res.post.text, ngc, job=job, profile=prof)
    assert "a.ngc (written" in str(ei.value) and "still on disk" in str(ei.value)
    assert ngc.read_text() == "old\n"
    assert not list(tmp_path.glob(".*.tmp"))


def test_states_preview_pending_and_unacknowledged():
    job = _job()
    prof = get_profile(job.machine)
    plan = object()
    d = output.decide(job, prof, plan=plan, want_post=False)
    assert d.state is OutputState.PREVIEW
    d = output.decide(job, prof, plan=plan, checks_pending=True)
    assert d.state is OutputState.CHECKS_PENDING
    ack = Finding("NEEDS_ACK", Severity.ACK, "x")
    post = PostResult("%\n", Units.MM, digest="d", job_revision=job.revision)
    d = output.decide(job, prof, plan=plan, findings=[ack], post=post)
    assert d.state is OutputState.BLOCKED
    job.acknowledged.append(ack.key)
    d = output.decide(job, prof, plan=plan, findings=[ack, Finding("W", Severity.WARNING, "advisory")],
                      post=post)
    assert d.state is OutputState.READY          # warnings stay advisory


def test_cli_refusal_writes_no_program(tmp_path, monkeypatch, capsys):
    from convlathe import cli
    from convlathe.post import linuxcnc
    real = linuxcnc.post

    def post(plan, job, profile, units=None):
        res = real(plan, job, profile, units)
        res.findings.append(Finding("POST_TEST_REFUSE", Severity.REFUSE, "post refused"))
        return res
    monkeypatch.setattr(linuxcnc, "post", post)
    out = tmp_path / "j.ngc"
    out.write_text("previous\n")
    assert cli.main(["post", JOB, "-o", str(out)]) == 2
    assert out.read_text() == "previous\n"
    assert "BLOCKED POST_TEST_REFUSE" in capsys.readouterr().err
    assert cli.main(["post", JOB, "-o", str(out), "--draft"]) == 2
    assert out.read_text() == "previous\n" and (tmp_path / "j.draft.ngc").exists()
    monkeypatch.setattr(linuxcnc, "post", real)
    assert cli.main(["post", JOB, "-o", str(out)]) == 0
    assert out.read_text().startswith("%")


def test_posted_entry_findings_join_the_decision(tmp_path, monkeypatch):
    """R3's check on the rounded posted moves runs before the decision, in
    the GUI path and the CLI."""
    from convlathe import cli
    from convlathe.plan import entry
    real = entry.check_posted

    def short(plan, job, profile, post):
        found, *rest = real(plan, job, profile, post)
        return (list(found) + [Finding("ENTRY_BELOW_MINIMUM", Severity.REFUSE, "posted entry too short")],
                *rest)
    monkeypatch.setattr(entry, "check_posted", short)
    job = _job()
    res = api.generate(api.Services(), job, get_profile(job.machine))
    assert res.decision.state is OutputState.BLOCKED and res.draft
    assert "ENTRY_BELOW_MINIMUM" in [f.code for f in res.decision.reasons]
    out = tmp_path / "j.ngc"
    assert cli.main(["post", JOB, "-o", str(out)]) == 2 and not out.exists()
