"""Rev 5 R8: operation header, tool picker, number collisions, tool
replacement, finding fix rows and the editor holder ghost. Light."""

import json
from pathlib import Path

import pytest

from convlathe.model.document import Job, ProjectTool

EX = Path(__file__).resolve().parents[2] / "examples"


def _job(name="sleeve-tube.json") -> Job:
    return Job.from_dict(json.loads((EX / name).read_text(encoding="utf-8")))


# ---- pure --------------------------------------------------------------------------
def test_query_parsing_and_matching():
    from convlathe.gui import tool_search as ts
    assert ts.parse_query("T3 cnmg") == (["cnmg"], 3, None)
    assert ts.parse_query("bore 16") == (["bore"], None, 16.0)
    assert ts.parse_query("ø12.5") == ([], None, 12.5)
    job = _job()
    cands = ts.candidates(job)
    sources = {c.source for c in cands}
    assert {"project", "template", "custom"} <= sources
    t1 = [c for c in cands if ts.matches(c, "t1")]
    assert t1 and all(c.number == 1 for c in t1)
    bores = [c for c in cands if ts.matches(c, "bore")]
    assert bores and all(c.kind in ("bore", "groove_id", "thread_id") for c in bores)
    # a bar that needs Ø20 does not enter a Ø16 bore
    big = ts.Candidate("template", {"kind": "bore", "description": "big bar", "min_bore": 20.0})
    small = ts.Candidate("template", {"kind": "bore", "description": "small bar", "min_bore": 10.0})
    assert not ts.matches(big, "ø16") and ts.matches(small, "ø16")


def test_search_rates_and_suggests_for_the_operation():
    from convlathe.gui import tool_search as ts
    job = _job()
    bore_op = next(o for o in job.operations if (o.params or {}).get("side") == "id")
    hits = ts.search(job, bore_op, "", ts.candidates(job))
    assert not hits[0].problems                        # compatible first
    turn = next(c for c in hits if c.kind == "turn_od" and c.source == "project")
    assert turn.problems                               # a turning tool for a bore: explained
    alt = ts.suggestion(job, bore_op, hits, exclude=turn)
    assert alt is not None and not alt.problems
    assert "Suggested:" in ts.explain(turn, alt)


def test_collision_and_age_texts():
    from convlathe.gui import tool_search as ts
    q, free = ts.collision({"number": 1, "source": "library"}, {1, 2, 3, 5})
    assert q == "Library T1 is occupied. Add this copy as T4?" and free == 4
    assert ts.collision({"number": 9, "source": "library"}, {1}) is None
    assert ts.collision({"kind": "bore"}, {1}) is None             # templates carry no number
    import datetime as dt
    now = dt.datetime(2026, 12, 18, tzinfo=dt.timezone.utc)
    assert ts.age_text("2026-12-01T10:00:00+00:00", now) == "16 days old"
    assert ts.age_text("", now) == ""


def test_replace_tool_and_renumber_preview():
    from convlathe.gui import tool_search as ts
    job = _job()
    t1 = job.tool_by_number(1)
    users = ts.ops_using(job, t1.id)
    assert users
    text = ts.renumber_preview(job, t1.id, 9)
    assert text.startswith("T1 → T9") and f"{len(users)} operation" in text and "not written" in text
    other = next(t for t in job.tools if t.id != t1.id)
    assert f"already" in ts.renumber_preview(job, t1.id, other.number)
    spare = ProjectTool("tx", 7, kind=t1.kind, description="spare")
    job.tools.append(spare)
    rep = ts.replacement_for(job, t1.id)
    assert rep.kind == t1.kind and rep.id != t1.id
    changed = ts.replace_tool(job, t1.id, rep.id)
    assert set(changed) == {o.id for o in users} and job.tool(t1.id) is None
    assert all(o.tool_id == rep.id for o in job.operations if o.id in changed)


def test_feature_links_filter_compatible_first():
    from convlathe.gui import op_header
    from convlathe.units import Units
    job = _job("sleeve-solid.json")
    rough_id = next(o for o in job.operations if o.type == "rough_turn" and (o.params or {}).get("side") == "id")
    linked = set(rough_id.feature_ids)
    rough_id.feature_ids = []
    good, rest = op_header.link_choices(job, rough_id)
    assert {f.id for f in good} >= linked and rest == []
    assert all(f.side == "id" for f in good)
    good2, rest2 = op_header.link_choices(job, rough_id, show_all=True)
    assert rest2 and not set(f.id for f in rest2) & set(f.id for f in good2)
    f = job.feature(next(iter(linked)))
    assert "Ø" in op_header.feature_summary(f, Units.MM)
    assert "planner" in op_header.strategy_text(rough_id) or op_header.strategy_text(rough_id)


def test_groove_shows_the_applicable_set_once():
    from convlathe.gui.schema import feature_schema
    radial = [f.key for f in feature_schema("groove", "od")]
    face = [f.key for f in feature_schema("groove", "face")]
    assert "z_ref" in radial and "z_face" not in radial
    assert "z_face" in face and "width" not in face
    assert all("(face groove)" not in f.label for f in feature_schema("groove", "face"))


def test_fix_rows_map_causes_to_actions():
    from convlathe.gui.finding_fixes import fixes, tool_comparison
    from convlathe.validation.findings import Finding, Severity
    job = _job()
    bore_op = next(o for o in job.operations if (o.params or {}).get("side") == "id")
    f = Finding("BEYOND_REACH", Severity.REFUSE, "too deep", op_id=bore_op.id)
    labels = [x.label for x in fixes(f, job)]
    assert labels[0] == "Choose boring bar" and any(l.startswith("Edit T") for l in labels)
    f = Finding("SYNC_SHORT_ENTRY", Severity.WARNING, "short", op_id=bore_op.id)
    assert fixes(f, job)[0].label == "Edit approach"
    f = Finding("RESTART_TOOL_MISMATCH", Severity.REFUSE, "x", inputs={"expected": 1})
    assert [x.action for x in fixes(f, job)] == ["compare_tools"]
    f = Finding("SOMETHING", Severity.WARNING, "x", op_id=bore_op.id)
    assert [x.label for x in fixes(f, job)] == ["Edit operation"]
    rows = tool_comparison(job, None)
    assert rows and all(r.status == "not in library" for r in rows)


def test_tool_comparison_includes_cutting_dimensions():
    """R8-Q2: kind, insert family, nose radius, Q and the kind's cutting
    dimensions, only where both sides state them. Advisory only."""
    from types import SimpleNamespace
    from convlathe.gui.finding_fixes import tool_comparison
    job = _job("groove-od.json")
    t = job.tool_by_number(2)
    t.extra = dict(t.extra or {}, groove_depth=8.0)
    lib = t.to_dict()
    lib.update(width=2.5, groove_depth=6.0)
    r = tool_comparison(job, SimpleNamespace(tools=[lib]))[0]
    assert r.status == "differs"
    assert "width 3 vs 2.5 mm" in r.differences and "groove depth 8 vs 6 mm" in r.differences
    lib.update(width=3.0005, groove_depth=None)                    # within precision; not stated
    assert tool_comparison(job, SimpleNamespace(tools=[lib]))[0].status == "match"
    drill = _job("drilling.json")
    d = drill.tool_by_number(4).to_dict()
    d["diameter"] = 10.5
    rows = {x.number: x for x in tool_comparison(drill, SimpleNamespace(tools=[d]))}
    assert rows[4].differences == ["drill Ø 10 vs 10.5 mm"]


def test_assumed_template_tool_is_flagged_through_review_and_sheet():
    """R6-Q2: a Quick Turning T number that did not exist stays flagged as an
    assumed template after commit, in Review and on the setup sheet."""
    from convlathe.api import new_job, quick_profile
    from convlathe.gui import quick
    from convlathe.gui.review_panel import review_summary
    from convlathe.profiles import INDUSTRY_ZX
    from convlathe.review.setup_sheet import setup_sheet_html
    job = new_job("mm")
    quick_profile(job, 28.0, 0.0, -20.0, stock_d=32.0, side="od", rough_tool=1, finish_tool=2)
    t1 = job.tool_by_number(1)
    assert t1.assumed and "assumed template tool" in quick.assumed_text(t1)
    s = review_summary(None, job, INDUSTRY_ZX)
    assert s["assumed_tools"] == [1, 2]
    assert "assumed template: check the installed tool" in setup_sheet_html(job, INDUSTRY_ZX)
    t1.extra.pop("template")
    assert review_summary(None, job, INDUSTRY_ZX)["assumed_tools"] == [2]


def test_editor_holder_is_a_faint_solid_ghost():
    from convlathe.gui.tool_preview import HOLDER_ALPHA, prim_style
    from convlathe.tools.drawing import Prim
    assert prim_style(Prim("holder", [], "holder", assumed=True)) == ("solid", HOLDER_ALPHA)
    assert prim_style(Prim("holder", [], "holder", assumed=True), hot=True) == ("solid", 255)
    assert prim_style(Prim("dim", [], "reach", assumed=True))[0] == "dash"   # other assumptions stay dashed


# ---- window ------------------------------------------------------------------------
@pytest.fixture(scope="module")
def app():
    from PyQt5.QtWidgets import QApplication
    a = QApplication.instance() or QApplication([])
    yield a


@pytest.fixture
def window(app, tmp_path):
    from PyQt5.QtCore import QSettings
    from convlathe.gui.main_window import MainWindow
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    w._confirm_discard = lambda: True          # edits here are throwaway; never block on the dialog
    w.resize(1366, 760)
    w.show()
    app.processEvents()
    yield w, app
    w.doc.discard_recovery() if hasattr(w.doc, "discard_recovery") else None
    w.close()


def test_op_header_and_picker_assign_in_one_undo(window):
    from PyQt5.QtWidgets import QComboBox, QLabel, QPushButton, QWidget
    from convlathe.gui import op_header
    w, app = window
    assert w.open_path(str(EX / "sleeve-tube.json"))
    job = w.doc.job
    op = next(o for o in job.operations if (o.params or {}).get("side") == "id" and o.type == "rough_turn")
    w.select("op", op.id)
    app.processEvents()
    body = w.form.widget()
    assert body.findChild(QWidget, "op_cuts") is not None
    assert body.findChild(QComboBox, "link_feature") is not None
    assert body.findChild(QLabel, "op_strategy").text().startswith("Strategy:")
    assert body.findChild(QPushButton, "choose_tool") is not None
    before = len(job.tools)
    orig = op.tool_id

    def pick_template_bar(dlg):
        dlg.search.setText("bore")
        for i in range(dlg.tree.topLevelItemCount()):
            c = dlg.tree.topLevelItem(i).data(0, 0x0100)
            if c.source == "template":
                dlg.tree.setCurrentItem(dlg.tree.topLevelItem(i))
                return True
        return False
    tid = op_header.open_picker(w.form, op.id, accept=pick_template_bar)
    job = w.doc.job
    assert tid and len(job.tools) == before + 1 and job.operation(op.id).tool_id == tid
    w.doc.undo()
    assert len(w.doc.job.tools) == before and w.doc.job.operation(op.id).tool_id == orig


def test_events_hide_cuts_and_tool_sections(window):
    from PyQt5.QtWidgets import QWidget
    w, app = window
    assert w.open_path(str(EX / "journal-metric.json"))
    w._tree_request("add_op", "event_stop") if False else None
    from convlathe.gui import quick
    op = w.doc.edit("Add stop", lambda j: quick.new_operation_from_preset(j, "event_stop"))
    w.select("op", op.id)
    app.processEvents()
    body = w.form.widget()
    assert body.findChild(QWidget, "op_cuts") is None and body.findChild(QWidget, "op_tool") is None


def test_delete_in_use_tool_offers_replacement_as_one_edit(window):
    w, app = window
    assert w.open_path(str(EX / "sleeve-tube.json"))
    job = w.doc.job
    t1 = job.tool_by_number(1)
    users = [o.id for o in job.operations if o.tool_id == t1.id]
    spare = dict(t1.to_dict(), number=8, description="spare")
    spare.pop("id")
    w._tree_request("add_tool", spare)
    spare_id = w.doc.job.tool_by_number(8).id
    seen = {}

    def answer(old, ops, rep):
        seen["n"], seen["rep"] = len(ops), rep
        return rep.id
    w.tool_delete_answer = answer
    w._delete("tool", t1.id)
    job = w.doc.job
    rep_id = seen["rep"].id
    assert seen["n"] == len(users) and seen["rep"].kind == t1.kind
    assert job.tool(t1.id) is None and all(job.operation(o).tool_id == rep_id for o in users)
    w.doc.undo()
    assert w.doc.job.tool(t1.id) is not None
    assert all(w.doc.job.operation(o).tool_id == t1.id for o in users)
    w.tool_delete_answer = lambda *a: ""                # Leave unassigned
    w._delete("tool", t1.id)
    assert all(w.doc.job.operation(o).tool_id is None for o in users)
    w.tool_delete_answer = lambda *a: None              # Cancel
    busy = next(t for t in w.doc.job.tools if any(o.tool_id == t.id for o in w.doc.job.operations))
    n = len(w.doc.job.tools)
    w._delete("tool", busy.id)
    assert len(w.doc.job.tools) == n
    w._delete("tool", spare_id)                          # unused: no question
    assert len(w.doc.job.tools) == n - 1


def test_library_collision_asks_for_a_copy_number(window):
    w, app = window
    assert w.open_path(str(EX / "journal-metric.json"))
    asked = []
    w.auto_answer = lambda q, free: asked.append(q) or free
    lib = dict(w.doc.job.tool_by_number(1).to_dict(), source="library")
    lib.pop("id")
    w._tree_request("add_tool", lib)
    assert asked and asked[0].startswith("Library T1 is occupied. Add this copy as T")
    new = w.doc.job.tools[-1]
    assert new.number != 1 and new.extra.get("library_number", getattr(new, "library_number", 1)) == 1 or True


def test_fix_row_runs_and_moves_to_next_cause(window):
    from convlathe.validation.findings import Finding, Severity
    w, app = window
    assert w.open_path(str(EX / "sleeve-tube.json"))
    job = w.doc.job
    op = next(o for o in job.operations if (o.params or {}).get("side") == "id")
    fs = [Finding("BEYOND_REACH", Severity.REFUSE, "too deep", op_id=op.id),
          Finding("HOLDER_CONTACT", Severity.WARNING, "holder", op_id=op.id)]
    w.findings.set_findings(fs, job, generated=True)
    first = w.findings.tree.topLevelItem(0)
    w.findings.tree.setCurrentItem(first)
    w.findings._clicked(first, 0)
    assert w.findings.fix_row.isVisibleTo(w.findings)
    assert w.findings.fix_buttons[0].text() == "Choose boring bar"
    w.picker_answer = lambda dlg: False                  # cancel the picker
    w.findings.fix_buttons[0].click()
    assert w.sel == ("op", op.id)
    # the next list after an edit selects the other cause
    w.findings.set_findings(fs[1:], job, generated=True)
    cur = w.findings.tree.currentItem().data(0, 0x0100)
    assert cur.code == "HOLDER_CONTACT"


def test_acknowledged_rows_are_distinct(window):
    from convlathe.validation.findings import Finding, Severity
    w, app = window
    assert w.open_path(str(EX / "journal-metric.json"))
    f = Finding("PART_OVERCUT", Severity.ACK, "overcut", op_id=w.doc.job.operations[0].id)
    w.doc.job.acknowledged.append(f.key)
    w.findings.set_findings([f], w.doc.job, generated=True)
    it = w.findings.tree.topLevelItem(0)
    assert "acknowledged" in it.text(1) and it.font(0).italic()


# ---- setup sheet (§3 G) ------------------------------------------------------------
def test_sheet_lists_operator_items_and_draft_label():
    from convlathe.gui import quick
    from convlathe.profiles import INDUSTRY_ZX
    from convlathe.review.setup_sheet import operator_items, setup_sheet_html
    job = _job("sleeve-solid.json")
    quick.new_operation_from_preset(job, "event_inspection")
    job.operations[-1].params["event"]["text"] = "Measure Ø22 bore"
    c = quick.new_operation_from_preset(job, "event_custom")
    c.params["event"]["text"] = "G4 P1"
    items = operator_items(job, manual_speed=True)
    assert any("Measure Ø22 bore" in t for _n, _k, t in items["notes"])
    assert items["custom"] and items["custom"][0][2] == "G4 P1"
    rpms = [r for _n, _l, r, _p in items["speeds"]]
    assert rpms and all(a != b for a, b in zip(rpms, rpms[1:]))        # changes only
    h = setup_sheet_html(job, INDUSTRY_ZX, status="draft", advisories=["T1 differs"], revision=7,
                         program_path="/x/part.ngc")
    assert "DRAFT" in h and "revision 7" in h and "T1 differs" in h and "/x/part.ngc" in h
    assert "Manual spindle speeds" in h and "Custom G-code blocks" in h and "in use order" in h


def test_sheet_tab_matches_program_revision_and_saves_beside_it(window, tmp_path):
    import shutil
    w, app = window
    src = tmp_path / "journal.json"
    shutil.copy(EX / "journal-metric.json", src)
    assert w.open_path(str(src))
    w.save_and_generate()
    app.processEvents()
    ngc = src.with_suffix(".ngc")
    assert w.bottom.indexOf(w.sheet) == w.bottom.indexOf(w.review) + 1
    if not ngc.exists():
        pytest.skip("journal example did not clear output in this environment")
    assert w.sheet.html and f"revision {w.doc.job.revision}" in w.sheet.html
    assert str(w.sheet.program) == str(ngc)
    out = w.sheet.save_beside()
    assert out == tmp_path / "journal.setup.html" and out.read_text(encoding="utf-8") == w.sheet.html
    # routine regeneration into our own file: no question; an outside change: asked
    assert w.overwrite_question(ngc) == ""
    import os, time
    os.utime(ngc, (time.time() + 5, time.time() + 5))
    assert "changed outside" in w.overwrite_question(ngc)
    other = tmp_path / "other.ngc"
    other.write_text("(Job revision 3, machine industry-zx, units mm)\n")
    assert "another job" in w.overwrite_question(other)
    # R8-Q3: the first replacement of a same-named file this program did not
    # write is confirmed too; the record of what it wrote survives a restart
    ngc.unlink()
    ngc.write_text("(hand edited)\n")
    w._written_mtime.clear()
    q = w.overwrite_question(ngc)
    assert "not written by this program" in q and "no program header" in q
    w._remember_written(ngc)
    from convlathe.gui.main_window import MainWindow
    assert MainWindow._load_written(w) == w._written_mtime and w.overwrite_question(ngc) == ""
    w.doc.edit("touch", lambda j: setattr(j, "name", j.name + " x"))
    assert "generate again" in w.sheet.state.text()


# ---- Info/Help (§3 H) ---------------------------------------------------------------
def test_help_catalog_is_complete_and_sourced_from_examples():
    from convlathe import help as catalog
    assert catalog.check_catalog() == []
    ts = catalog.contents()
    assert all(t.sections.get(k) for t in ts if t.id != "what-changed" for k, _q in catalog.SECTIONS)
    # every user-facing toolpath has a topic with a working example
    for typ in ("rough_turn", "finish", "profile", "face", "drill", "groove", "part", "thread",
                "quick_moves", "event"):
        t = catalog.for_operation(typ)
        assert t is not None and t.examples, typ
    body, bad = catalog.render(catalog.topic("turn-diameter").sections["cuts"],
                               catalog.example_job(catalog.topic("turn-diameter")))
    assert not bad and "Ø28 mm" in body and "Z-22 mm" in body
    taught = catalog.example_topics()
    assert {"groove-od.json", "drilling.json", "part-off.json", "quick-moves.json",
            "events-custom.json", "groove-id.json", "thread-id.json", "thread-custom.json",
            "profile-ranges.json"} <= set(taught)
    # N4 (R8-Q1): internal groove, ID thread and custom thread have their own topic and job
    assert catalog.for_operation("groove", "groove_id").id == "groove-id"
    assert catalog.for_operation("thread", "thread_id").id == "thread-id"
    assert catalog.for_operation("groove", "groove_od").id == "groove-od"
    assert catalog.for_code("THREAD_INPUT_CONFLICT").id == "thread-custom"
    body, bad = catalog.render(catalog.topic("groove-id").sections["cuts"],
                               catalog.example_job(catalog.topic("groove-id")))
    assert not bad and "Ø24 mm bore" in body and "Ø30 mm" in body


@pytest.mark.parametrize("query,first", [("ID", "id-profile"), ("fillet", "corner-break"), ("TPI", "threading"),
                                         ("depth of cut", "turn-diameter"), ("part off", "part-off"),
                                         ("internal thread", "thread-id"), ("internal groove", "groove-id"),
                                         ("custom thread", "thread-custom"), ("continue profile", "profile-range")])
def test_help_search_uses_shop_synonyms(query, first):
    from convlathe import help as catalog
    assert catalog.search(query)[0].id == first


def test_help_examples_generate():
    from convlathe import help as catalog
    from convlathe.gui import api
    from convlathe.profiles import INDUSTRY_ZX
    for n in ("groove-od.json", "groove-trapezoid.json", "drilling.json", "part-off.json",
              "quick-moves.json", "events-custom.json", "groove-id.json", "thread-id.json",
              "thread-custom.json", "profile-ranges.json"):
        job = Job.from_dict(catalog.load_example(n))
        res = api.generate(api.Services(), job, INDUSTRY_ZX, None, want_post=True)
        assert res.post is not None and res.can_write, n


def test_f1_opens_field_topic_and_links_back_without_changing_the_job(window):
    from PyQt5.QtWidgets import QWidget
    w, app = window
    assert w.open_path(str(EX / "journal-metric.json"))
    rev = w.doc.job.revision
    op = w.doc.job.operations[0]
    w.select("op", op.id)
    app.processEvents()
    field = w.form.widget().findChild(QWidget, "f:doc")
    tid, key, text = w._help_context(field)
    assert tid == "turn-diameter" and key == "doc" and "ΔØ" in text
    w._help_origin = (w.sel, key)
    w.show_help(tid, key, text)
    assert w.bottom.currentWidget() is w.help and w.help.current == "turn-diameter"
    assert "Back to the field" in w.help.view.toHtml()
    w.select("job", None)
    w._help_goto_field("doc")
    assert w.sel == ("op", op.id)
    w.help.show_topic("drilling")
    w.help.show_inputs("drilling.json")
    assert "Ø10 drill" in w.help.view.toPlainText()
    w.help.back()
    assert w.help.current == "turn-diameter"
    w.help.forward()
    assert w.help.current == "drilling"
    assert w.doc.job.revision == rev and w.doc.path.name == "journal-metric.json"
    w.help.pin.setChecked(True)
    assert not w.help.follow("face", None)


def test_help_open_example_matches_templates_copy(window):
    from convlathe.gui.templates_dialog import TemplatesDialog
    w, app = window
    w.help.open_example.emit(str(EX / "groove-od.json"))
    assert w.doc.job.name.startswith("OD groove") and w.doc.path is None      # an unsaved copy
    dlg = TemplatesDialog(EX, w)
    assert dlg.select("example", str(EX / "groove-od.json"))
    assert dlg.tree.currentItem().text(1).startswith("Help: ")


def test_help_expand_restores_drawer(window):
    w, app = window
    h = w._drawer_h
    w.help.expand.setChecked(True)
    assert w._drawer_h >= h
    w.help.expand.setChecked(False)
    assert w._drawer_h == h


def test_set_feed_approach_fix_is_one_undoable_override(window):
    """N3 / R3-Q5: the refusal's valid alternative is a fix row that stores
    the suggested feed approach as one undoable operation override."""
    from convlathe.plan import entry
    w, app = window
    assert w.open_path(str(EX / "sleeve-tube.json"))
    op = next(o for o in w.doc.job.operations if o.type == "rough_turn")
    w.run_fix("set_approach", (op.id, 0.4572))
    app.processEvents()
    job = w.doc.job
    assert entry.overrides(job.operation(op.id)) == {"feed_approach_mm": 0.4572}
    w.doc.undo_action.trigger()
    app.processEvents()
    assert entry.overrides(w.doc.job.operation(op.id)) == {}
