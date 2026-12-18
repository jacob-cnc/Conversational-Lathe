"""N5 (rev 5 follow-up, R6-Q1): one Quick Turning creator for CLI and
desktop, and undo merge keys / labels / clean state owned by the service."""

import json

import pytest

from convlathe import cli
from convlathe.api import new_job, quick_turning
from convlathe.model import io
from convlathe.model.service import DocumentService


def _ops(job):
    return [(o.type, o.name) for o in job.operations]


def test_cli_journal_makes_the_desktop_profile(tmp_path):
    out = tmp_path / "j.json"
    assert cli.main(["journal", "1.25", "0", "-1", "--stock", "1.5", "--units", "in",
                     "-o", str(out)]) == 0
    job = io.load(str(out))
    ref = new_job("in", "Journal")
    quick_turning(ref, 1.25 * 25.4, 0.0, -25.4, 1.5 * 25.4, name_units="in")
    assert _ops(job) == _ops(ref) == [("profile", "OD Profile · Ø1.25 in")]
    a, b = job.operations[0], ref.operations[0]
    assert json.dumps(a.params, sort_keys=True, default=str).replace(a.params["rough"]["tool_id"], "T") == \
        json.dumps(b.params, sort_keys=True, default=str).replace(b.params["rough"]["tool_id"], "T")
    assert job.tools[0].number == 1 and job.tools[0].extra.get("template")      # R6-Q2: flagged


def test_cli_journal_options_and_refusal(tmp_path, capsys):
    out = tmp_path / "b.json"
    assert cli.main(["journal", "20", "0", "-30", "--stock", "12", "--side", "id", "--stages", "finish",
                     "--rough-tool", "4", "-o", str(out)]) == 0
    op = io.load(str(out)).operations[0]
    assert op.params["rough"]["enabled"] is False and op.params["finish"]["enabled"] is True
    assert op.name.startswith("ID Profile")
    bad = tmp_path / "bad.json"
    assert cli.main(["journal", "20", "0", "-30", "--stock", "25", "--side", "id", "-o", str(bad)]) == 2
    assert not bad.exists() and "Existing bore" in capsys.readouterr().err


def test_quick_turning_checks_entry():
    with pytest.raises(ValueError):
        quick_turning(new_job(), 28.0, 0.0, 0.0)
    with pytest.raises(ValueError):
        quick_turning(new_job(), 28.0, 0.0, -10.0, stages="neither")


def test_merge_tokens_join_one_undo_step():
    svc = DocumentService.new(new_job())
    assert not svc.dirty and svc.undo_depth == 0
    for v in ("J", "Jo", "Job"):
        svc.edit("Name", lambda j, v=v: setattr(j, "name", v), merge="name-field")
    assert svc.undo_depth == 1 and svc.undo_label() == "Name" and svc.dirty
    svc.edit("Units", lambda j: setattr(j, "name", "Other"))           # different source
    svc.edit("Name", lambda j: setattr(j, "name", "X"), merge="name-field")
    assert svc.undo_depth == 3                                          # not joined across another edit
    svc.undo()
    assert svc.redo_label() == "Name" and svc.job.name == "Other"
    svc.edit("Name", lambda j: setattr(j, "name", "Y"), merge="name-field")
    assert svc.undo_depth == 3 and not svc.can_redo()                   # not joined across undo
    svc.undo(); svc.undo(); svc.undo()
    assert svc.job.name == "Untitled" and not svc.dirty                 # undo back to clean is clean


def test_merge_typed_back_is_one_clean_step():
    svc = DocumentService.new(new_job())
    svc.edit("Name", lambda j: setattr(j, "name", "A"), merge="f")
    svc.edit("Name", lambda j: setattr(j, "name", "Untitled"), merge="f")
    assert svc.undo_depth == 1 and not svc.dirty          # content is back to the saved state


def test_mark_clean_and_revision_moves_forward():
    svc = DocumentService.new(new_job())
    svc.edit("Name", lambda j: setattr(j, "name", "A"))
    r = svc.job.revision
    svc.mark_clean()
    assert not svc.dirty
    svc.undo()
    assert svc.dirty and svc.job.revision > r
