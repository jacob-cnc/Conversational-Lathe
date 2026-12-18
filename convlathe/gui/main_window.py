"""Main window: tree (left), section (centre), contextual form (right),
findings and NGC (bottom), file actions, units toggle and playback."""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Optional

from PyQt5.QtCore import QByteArray, QSettings, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (QAction, QActionGroup, QFileDialog, QHBoxLayout, QLabel, QMainWindow,
                             QMessageBox, QPushButton, QSlider, QSplitter, QTabWidget, QToolBar,
                             QVBoxLayout, QWidget)

from ..model.document import Feature, ProjectTool, new_id
from ..profiles import INDUSTRY_ZX, get_profile
from ..units import Kind, Units, from_internal
from ..api import quick_journal
from . import api, quick
from .document import Document
from .forms import ContextForm
from .panels import FindingsPanel, NgcPanel, QuickEntry, TouchTracker
from .review_panel import ReviewPanel
from .section_view import SectionView
from .tree import JobTree

APP_ORG, APP_NAME = "jacob-cnc", "convlathe"
MAX_RECENT = 8
FEATURE_DEFAULTS = {
    "span": {"d": 20.0, "z_front": 0.0, "z_back": -20.0},
    "profile": {"vertices": [{"z": 0.0, "d": 10.0}, {"z": -10.0, "d": 20.0}]},
    "face": {"z": 0.0, "d_outer": 30.0, "d_inner": 0.0},
    "groove": {"z_ref": -10.0, "ref_edge": "front", "width": 3.0, "d_floor": 16.0, "d_top": 20.0},
    "thread": {"form": "UN", "designation": "", "z_front": 0.0, "z_back": -12.0, "d_major": 12.7,
               "pitch": 25.4 / 20, "starts": 1, "internal": False},
    "hole": {"d": 8.0, "z_front": 0.0, "depth": 20.0},
}



def _safe_emit(signal, value) -> None:
    """Emit from a worker thread; a window deleted mid-plan drops the result."""
    try:
        signal.emit(value)
    except RuntimeError:
        pass

class MainWindow(QMainWindow):
    _regen_result = pyqtSignal(object)
    _checks_result = pyqtSignal(object)

    def __init__(self, services: Optional[api.Services] = None, settings: Optional[QSettings] = None):
        super().__init__()
        self.services = services or api.Services()
        self.settings = settings or QSettings(APP_ORG, APP_NAME)
        self.doc = Document(self)
        self.units = Units.MM
        self.units_override: Optional[Units] = None   # G1: toolbar = temporary display override
        self.result: Optional[api.GenerateResult] = None
        self.result_rev = -1
        self.post_rev = -1
        self.sel = ("job", None)
        self._motion_idx = []          # plan.moves indices of motion moves (slider positions)

        self.tree = JobTree()
        self.tree.setMinimumWidth(260)
        self.tree.set_op_types(self.services.planner_types())
        self.view = SectionView()
        self.form = ContextForm(self.doc)
        self.quick = QuickEntry()
        self.findings = FindingsPanel()
        self.touch = TouchTracker()          # UX21: quiet until edited or generated
        self._known_ids: set = set()
        self.review = ReviewPanel(self.services)
        self.ngc = NgcPanel()
        self._build_layout()
        self._build_actions()
        self._connect()

        # background preview: Regenerator plans on a worker thread and drops
        # stale results; the signal marshals the result to the Qt thread.
        self._regen_result.connect(self._on_regen)
        self._regen = None
        if self.services.plan_job.available:
            from ..regen import Regenerator
            # W1-Q2: toolpaths first, material and holder checks after, both off the edit path
            self._checks_result.connect(self._on_checks)
            self._regen = Regenerator(lambda r: _safe_emit(self._regen_result, r),
                                      on_checks=lambda r: _safe_emit(self._checks_result, r))
            self.destroyed.connect(self._regen.cancel)
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(200)
        self._preview_timer.timeout.connect(self._request_preview)
        self._recovery_timer = QTimer(self)
        self._recovery_timer.setInterval(30_000)
        self._recovery_timer.timeout.connect(self.doc.write_recovery)
        self._recovery_timer.start()
        self._play_timer = QTimer(self)
        self._play_timer.setInterval(60)
        self._play_timer.timeout.connect(self._play_step)

        self.cursor_label = QLabel("")
        self.statusBar().addPermanentWidget(self.cursor_label)
        missing = [k for k, v in self.services.summary().items() if k != "planners" and v != "available"]
        self.statusBar().showMessage(("Not available yet: " + ", ".join(missing)) if missing else "Ready", 8000)
        self.resize(1800, 980)
        self._restore_layout()
        self._on_doc_changed()
        self._update_title()

    # ---- layout -------------------------------------------------------------
    def _build_layout(self) -> None:
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.quick)
        rl.addWidget(self.form, 1)

        self.bottom = QTabWidget()
        self.bottom.addTab(self.findings, "Findings")
        self.bottom.addTab(self.ngc, "NGC")
        self.bottom.addTab(self.review, "Review")     # moves to the step strip (UX19)

        centre = QWidget()
        cl = QVBoxLayout(centre)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(self.view, 1)
        play = QHBoxLayout()
        self.play_btn = QPushButton("▶")
        self.play_btn.setFixedWidth(36)
        self.play_btn.setCheckable(True)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setEnabled(False)
        self.play_label = QLabel("No plan")
        self.play_label.setMinimumWidth(360)
        play.addWidget(self.play_btn)
        play.addWidget(self.slider, 1)
        play.addWidget(self.play_label)
        cl.addLayout(play)

        self.vsplit = QSplitter(Qt.Vertical)
        self.vsplit.addWidget(centre)
        self.vsplit.addWidget(self.bottom)
        self.vsplit.setSizes([680, 260])
        self.hsplit = QSplitter(Qt.Horizontal)
        self.hsplit.addWidget(self.tree)
        self.hsplit.addWidget(self.vsplit)
        self.hsplit.addWidget(right)
        self.hsplit.setSizes([330, 1080, 400])
        self.hsplit.setStretchFactor(1, 1)
        self.setCentralWidget(self.hsplit)

    def _act(self, text, slot, shortcut=None, menu=None, tb=None):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.triggered.connect(slot)
        if menu is not None:
            menu.addAction(a)
        if tb is not None:
            tb.addAction(a)
        return a

    def _build_actions(self) -> None:
        mb = self.menuBar()
        tb = QToolBar("Main")
        tb.setObjectName("main_toolbar")
        self.addToolBar(tb)
        fm = mb.addMenu("&File")
        self._act("&New", self.file_new, QKeySequence.New, fm, tb)
        self._act("&Open…", self.file_open, QKeySequence.Open, fm, tb)
        self.recent_menu = fm.addMenu("Open &Recent")
        self._act("&Save", self.file_save, QKeySequence.Save, fm, tb)
        self._act("Save &As…", self.file_save_as, QKeySequence.SaveAs, fm)
        fm.addSeparator()
        tb.addSeparator()
        self._act("&Generate", lambda: self.generate(want_post=True), "F5", fm, tb)
        self._act("Save && &Generate", self.save_and_generate, "Ctrl+Shift+G", fm, tb)
        self._act("Export &NGC…", self.export_ngc, None, fm)
        fm.addSeparator()
        self._act("E&xit", self.close, QKeySequence.Quit, fm)

        em = mb.addMenu("&Edit")
        undo, redo = self.doc.undo_action, self.doc.redo_action
        undo.setShortcut(QKeySequence.Undo)
        redo.setShortcut(QKeySequence.Redo)
        em.addAction(undo)
        em.addAction(redo)
        tb.addSeparator()
        tb.addAction(undo)
        tb.addAction(redo)
        em.addSeparator()
        self._act("Delete selected", self._delete_selected, QKeySequence.Delete, em)

        vm = mb.addMenu("&View")
        tb.addSeparator()
        self._act("&Fit section", self.view.fit, "F", vm, tb)
        self.hires_action = QAction("High resolution (0.001 mm)", self, checkable=True)
        self.hires_action.setToolTip("Display only: refines the visible material section to 0.001 mm. "
                                     "Never changes posted motion or validation. Zoom to 10 mm or less.")
        self.hires_action.toggled.connect(lambda _on: self._show_section_for(
            self.sel[1] if self.sel[0] == "op" else None))
        vm.addAction(self.hires_action)
        tb.addAction(self.hires_action)
        self.debug_action = QAction("Visual &debug overlay", self, checkable=True)
        self.debug_action.setShortcut(QKeySequence("F12"))
        self.debug_action.setShortcutContext(Qt.ApplicationShortcut)
        self.debug_action.setToolTip("Display only: move ids, nose and tip points, tool reference corner, "
                                     "material cells, contacts and findings (F12)")
        self.debug_action.toggled.connect(self.view.set_debug)
        vm.addAction(self.debug_action)
        self.addAction(self.debug_action)
        grp = QActionGroup(self)
        self.unit_actions = {}
        for u in (Units.MM, Units.INCH):
            a = QAction(u.value, self, checkable=True)
            a.setToolTip("Temporary display units (follows the program units by default; "
                          "does not change the job)")
            a.triggered.connect(lambda _=False, u=u: self.override_units(u))
            grp.addAction(a)
            vm.addAction(a)
            tb.addAction(a)
            self.unit_actions[u] = a
        self.unit_actions[Units.MM].setChecked(True)

        hm = mb.addMenu("&Help")
        self._act("Services status", self.show_services, None, hm)
        self._rebuild_recent()

    def _connect(self) -> None:
        self.doc.changed.connect(self._on_doc_changed)
        self.doc.dirty_changed.connect(lambda _d: self._update_title())
        self.doc.path_changed.connect(lambda _p: self._update_title())
        self.tree.selected.connect(self.select)
        self.tree.request.connect(self._tree_request)
        self.view.op_picked.connect(lambda oid: self.select("op", oid, from_view=True))
        self.view.feature_picked.connect(lambda fid: self.select("feature", fid, from_view=True))
        self.view.cursor_moved.connect(self._cursor)
        self.quick.turn.connect(self.quick_turn)
        self.findings.focus_finding.connect(self._focus_finding)
        self.findings.acknowledge.connect(self._acknowledge)
        self.ngc.line_moves.connect(self._ngc_line)
        self.slider.valueChanged.connect(self._slider)
        self.play_btn.toggled.connect(lambda on: self._play_timer.start() if on else self._play_timer.stop())

    # ---- selection ----------------------------------------------------------
    def select(self, kind: str, ident, from_view: bool = False) -> None:
        self.sel = (kind, ident)
        self.form.show_item(kind, ident)
        if from_view:
            self.tree.select_item(kind, ident)
        self.view.select(op_id=ident if kind == "op" else None,
                         feature_id=ident if kind == "feature" else None)
        self._show_section_for(ident if kind == "op" else None)

    HIRES_MAX_WINDOW_MM = 10.0

    def _show_section_for(self, op_id: Optional[str]) -> None:
        if getattr(self, "hires_action", None) is not None and self.hires_action.isChecked() \
                and self.result is not None and self.result.plan is not None:
            z0, z1 = self.view.visible_z()
            if z1 - z0 <= self.HIRES_MAX_WINDOW_MM:
                try:
                    sec = api.high_res_section(self.doc.job, self.result.plan, op_id, (z0, z1))
                    self.view.set_section(sec)
                    self.statusBar().showMessage(f"Section spacing {sec.dz:g} mm over Z {z0:.2f} to "
                                                 f"{z1:.2f} (display only)", 8000)
                    return
                except Exception as exc:
                    self.statusBar().showMessage(f"High resolution failed: {exc}", 8000)
            else:
                self.statusBar().showMessage(f"High resolution needs a visible window of "
                                             f"{self.HIRES_MAX_WINDOW_MM:g} mm or less; showing 0.05 mm", 8000)
        states = self.result.section_states if self.result else []
        if not states:
            self.view.set_section(self._initial_section())
            return
        for oid, sec in states:
            if oid == op_id and op_id is not None:
                self.view.set_section(sec)
                return
        self.view.set_section(states[-1][1])

    def _initial_section(self):
        if not self.services.section.available:
            return None
        try:
            return self.services.section.fn.from_setup(self.doc.job)
        except Exception:
            return None

    # ---- document -----------------------------------------------------------
    def _on_doc_changed(self) -> None:
        job = self.doc.job
        kind, ident = self.sel
        if kind == "op" and not job.operation(ident) or kind == "feature" and not job.feature(ident) \
                or kind == "tool" and not job.tool(ident):
            self.sel = ("job", None)
        ids = {o.id for o in job.operations} | {f.id for f in job.features} | {t.id for t in job.tools}
        if self._known_ids or job.revision > 0:
            self.touch.edited(*self.sel)
            self.touch.edited_new(self._known_ids, job)
        self._known_ids = ids
        self.tree.populate(job, keep=self.sel)
        self.form.show_item(*self.sel)
        self.view.job = job
        want = self.units_override or job.units      # G1: follow program units
        if want != self.units:
            self.set_units(want)
        self.ngc.mark_stale(self.post_rev >= 0 and self.post_rev != job.revision)
        self._preview_timer.start()

    def _update_title(self) -> None:
        name = self.doc.path.name if self.doc.path else "Untitled"
        self.setWindowTitle(f"{name}{' *' if self.doc.dirty else ''} — Conversational Lathe")

    def override_units(self, units: Units) -> None:
        """Toolbar choice: a temporary display override; choosing the program
        units again returns to following them (G1)."""
        self.units_override = None if units == self.doc.job.units else units
        self.set_units(units)

    def set_units(self, units: Units) -> None:
        self.units = units
        self.unit_actions[units].setChecked(True)
        self.form.set_units(units)
        self.quick.set_units(units)
        self.view.set_units(units)
        self.findings.units = units
        if self.result:
            self.findings.refresh_units()

    def _cursor(self, z: float, r: float) -> None:
        u = self.units
        self.cursor_label.setText(f"Z {from_internal(z, Kind.AXIAL, u):.4f}   "
                                  f"Ø {from_internal(2 * r, Kind.DIAMETER, u):.4f} {u.value}")

    # ---- edits from tree / quick entry ---------------------------------------
    def quick_turn(self, d, zf, zb, stock, side) -> None:
        problem = quick.check_journal(d, zf, zb, stock, side)
        if problem:
            self.quick.report(problem, ok=False)
            return
        tool = quick.turning_tool_number(self.doc.job, side)
        ids = self.doc.edit("Turn OD" if side == "od" else "Bore ID",
                            lambda j: quick_journal(j, d, max(zf, zb), min(zf, zb), stock,
                                                    rough_tool=tool, side=side))
        self.quick.report(f"Added {self.doc.job.feature(ids['feature']).name}: rough and finish with T{tool}")
        self.select("op", ids["rough"], from_view=True)

    def _tree_request(self, action: str, payload) -> None:
        job = self.doc.job
        if action == "add_op":
            fids = [self.sel[1]] if self.sel[0] == "feature" else []
            op = self.doc.edit(f"Add {payload}", lambda j: quick.new_operation(j, payload, fids))
            self.select("op", op.id, from_view=True)
        elif action == "add_feature":
            fid = new_id("feat")
            self.doc.edit(f"Add {payload} feature", lambda j: j.features.append(
                Feature(id=fid, kind=payload, name=payload.title(), params=copy.deepcopy(FEATURE_DEFAULTS.get(payload, {})))))
            self.select("feature", fid, from_view=True)
        elif action == "add_tool":
            tid = new_id("tool")

            def fn(j):
                used = {t.number for t in j.tools}
                n = next(i for i in range(1, 1000) if i not in used)
                j.tools.append(ProjectTool(id=tid, number=n, kind=payload, description=payload))
            self.doc.edit(f"Add tool {payload}", fn)
            self.select("tool", tid, from_view=True)
        elif action in ("op_up", "op_down"):
            def fn(j):
                i = next(n for n, o in enumerate(j.operations) if o.id == payload)
                k = i - 1 if action == "op_up" else i + 1
                if 0 <= k < len(j.operations):
                    j.operations[i], j.operations[k] = j.operations[k], j.operations[i]
            self.doc.edit("Reorder operation", fn)
        elif action == "op_toggle":
            self.doc.edit("Enable/disable", lambda j: setattr(j.operation(payload), "enabled",
                                                              not j.operation(payload).enabled))
        elif action == "delete":
            self._delete(*payload)
        elif action == "duplicate":
            self._duplicate(*payload)

    def _delete_selected(self) -> None:
        if self.sel[0] in ("op", "feature", "tool") and self.tree.hasFocus():
            self._delete(*self.sel)

    def _delete(self, kind, ident) -> None:
        job = self.doc.job
        if kind == "feature":
            users = [o.name for o in job.operations if ident in o.feature_ids]
            if users and QMessageBox.question(self, "Delete feature",
                                              "Used by: " + ", ".join(users) + ".\nDelete anyway?") != QMessageBox.Yes:
                return

            def fn(j):
                j.features = [f for f in j.features if f.id != ident]
                for o in j.operations:
                    o.feature_ids = [x for x in o.feature_ids if x != ident]
        elif kind == "tool":
            def fn(j):
                j.tools = [t for t in j.tools if t.id != ident]
                for o in j.operations:
                    if o.tool_id == ident:
                        o.tool_id = None
        else:
            def fn(j):
                j.operations = [o for o in j.operations if o.id != ident]
        self.doc.edit(f"Delete {kind}", fn)

    def _duplicate(self, kind, ident) -> None:
        nid = new_id({"op": "op", "feature": "feat", "tool": "tool"}[kind])

        def fn(j):
            if kind == "op":
                src = j.operation(ident)
                c = type(src).from_dict({**src.to_dict(), "id": nid, "name": src.name + " (copy)"})
                j.operations.insert(j.operations.index(src) + 1, c)
            elif kind == "feature":
                src = j.feature(ident)
                j.features.append(type(src).from_dict({**src.to_dict(), "id": nid, "name": src.name + " (copy)",
                                                       "provenance": f"copied from {src.id}"}))
            else:
                src = j.tool(ident)
                n = next(i for i in range(1, 1000) if i not in {t.number for t in j.tools})
                j.tools.append(type(src).from_dict({**src.to_dict(), "id": nid, "number": n}))
        self.doc.edit(f"Duplicate {kind}", fn)
        self.select(kind, nid, from_view=True)

    def _acknowledge(self, key: str) -> None:
        def fn(j):
            if key not in j.acknowledged:
                j.acknowledged.append(key)
        self.doc.edit("Acknowledge finding", fn)

    # ---- generate ------------------------------------------------------------
    def _profile(self):
        try:
            return get_profile(self.doc.job.machine)
        except KeyError:
            return INDUSTRY_ZX

    def _notes(self):
        notes = list(self.result.errors) if self.result else []
        if self.result and self.result.preview_only:
            notes.append("Job planner not available yet: preview of individual operations only, no NGC.")
        if not self.services.post.available:
            notes.append("Post not available yet: " + self.services.post.reason)
        if not self.services.check_plan.available:
            notes.append("Plan checks not available yet.")
        notes += self.services.planner_problems
        return notes

    def _request_preview(self) -> None:
        if self._regen is not None:
            self._regen.request(self.doc.job)
        else:
            self.generate(want_post=False)

    def _on_regen(self, r) -> None:
        if r.revision != self.doc.job.revision:
            return                       # an edit landed meanwhile; a newer result follows
        if r.error or r.plan is None:
            res = api.GenerateResult()
            res.errors.append(f"planning failed: {r.error}")
        else:
            res = api.complete(self.services, self.doc.job, self._profile(), r.plan, want_post=False)
        self._show_result(res, want_post=False)
        if getattr(r.plan, "checks_pending", False):
            self.findings.set_checking(True)

    def _on_checks(self, r) -> None:
        """Background material/holder checks finished for a revision. Drop
        them if the job or the shown plan moved on; otherwise fold them into
        the plan (so Generate can post from it without re-checking) and
        refresh findings and tree colours in place, keeping playback."""
        res = self.result
        if r.revision != self.doc.job.revision or res is None or res.plan is not r.plan:
            return
        if r.error:
            res.errors.append(f"checks failed: {r.error}")
        else:
            r.plan.findings += list(r.findings or [])
            res.findings += list(r.findings or [])
            r.plan.checks_pending = False
        self._show_findings(res)
        self.findings.set_checking(False, r.seconds if not r.error else None)

    def generate(self, want_post: bool = True) -> Optional[api.GenerateResult]:
        if want_post:
            self.touch.generated = True          # UX21: Generate shows every check
        job = self.doc.job
        cached = self.result
        if (want_post and cached is not None and cached.plan is not None and self.result_rev == job.revision
                and not cached.preview_only and not getattr(cached.plan, "checks_pending", True)
                and not cached.errors):
            # the background checks already completed for this revision
            res = api.complete(self.services, job, self._profile(), cached.plan, want_post=True)
        else:
            # full plan with checks inline: required checks complete before output
            res = api.generate(self.services, job, self._profile(), None, want_post=want_post)
        self._show_result(res, want_post)
        self.findings.set_checking(False)
        return res

    def _show_result(self, res, want_post: bool) -> None:
        job = self.doc.job
        self.result, self.result_rev = res, job.revision
        self.view.set_data(job, res.plan, None)
        self._show_section_for(self.sel[1] if self.sel[0] == "op" else None)
        self._show_findings(res)
        self._setup_playback(res.plan)
        if want_post:
            self.review.set_result(res, job, self._profile(), self.findings.review_findings)
            if res.post is not None:
                self.post_rev = job.revision
                self.ngc.set_result(res.post)
                self.bottom.setCurrentWidget(self.ngc)
            else:
                note = "; ".join(self._notes()) or "No program"
                self.ngc.set_result(None, note=note)
                self.bottom.setCurrentWidget(self.findings)

    def _show_findings(self, res) -> None:
        job = self.doc.job
        self.findings.set_findings(res.findings, job, self._notes(), touched=self.touch.touched,
                                   generated=self.touch.generated)
        from .panels import visible_findings
        self.view.set_findings(visible_findings(res.findings, job, self.touch.touched, self.touch.generated)[0])
        # tree colouring by worst finding per op
        state = {}
        for f in res.findings:
            if f.op_id:
                prev = state.get(f.op_id)
                sev = "refuse" if f.severity.value in ("refuse", "acknowledge") else \
                    "warning" if f.severity.value == "warning" else None
                if sev and prev != "refuse":
                    state[f.op_id] = sev
        planned = {o.op_id for o in getattr(res.plan, "ops", [])}
        for o in job.operations:
            if o.enabled and o.id not in planned and o.id not in state:
                state[o.id] = "missing"
        self.tree.op_state = state
        self.tree.populate(job, keep=self.sel)

    def save_and_generate(self) -> None:
        if not self.file_save():
            return
        res = self.generate(want_post=True)
        if res and res.post is not None:
            ngc = self.doc.path.with_suffix(".ngc")
            self._write_ngc(ngc, res.post.text)
            self.statusBar().showMessage(f"Saved {self.doc.path.name} and {ngc.name}", 8000)

    def export_ngc(self) -> None:
        if not self.result or self.result.post is None or self.post_rev != self.doc.job.revision:
            self.generate(want_post=True)
        if not self.result or self.result.post is None:
            QMessageBox.information(self, "Export NGC", "No program: see Findings.")
            return
        start = str(self.doc.path.with_suffix(".ngc")) if self.doc.path else "program.ngc"
        path, _ = QFileDialog.getSaveFileName(self, "Export NGC", start, "NGC (*.ngc *.nc *.tap)")
        if path:
            self._write_ngc(Path(path), self.result.post.text)

    def _write_ngc(self, path: Path, text: str) -> None:
        tmp = path.with_name("." + path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)

    # ---- playback -------------------------------------------------------------
    def _setup_playback(self, plan) -> None:
        moves = list(getattr(plan, "moves", []) or [])
        self._motion_idx = [i for i, m in enumerate(moves) if m.is_motion()]
        self.slider.blockSignals(True)
        self.slider.setEnabled(bool(self._motion_idx))
        self.slider.setRange(0, max(0, len(self._motion_idx) - 1))
        self.slider.setValue(0)
        self.slider.blockSignals(False)
        self.view.set_playback(None)
        self.play_label.setText(f"{len(self._motion_idx)} moves" if self._motion_idx else "No moves")

    def _slider(self, pos: int) -> None:
        if not self._motion_idx or self.result is None:
            return
        idx = self._motion_idx[min(pos, len(self._motion_idx) - 1)]
        m = self.result.plan.moves[idx]
        self.view.set_playback(idx)
        self.ngc.show_move(m.move_id)
        u = self.units
        loc = ""
        if m.end:
            loc = (f"Z{from_internal(m.end[0], Kind.AXIAL, u):.3f} "
                   f"Ø{from_internal(2 * m.end[1], Kind.DIAMETER, u):.3f}")
        self.play_label.setText(f"{pos + 1}/{len(self._motion_idx)}  {m.move_id or ''}  "
                                f"{m.kind.value}/{m.purpose.value}  {loc}")
        if m.op_id:
            self._show_section_for(m.op_id)

    def _play_step(self) -> None:
        if self.slider.value() >= self.slider.maximum():
            self.play_btn.setChecked(False)
            return
        self.slider.setValue(self.slider.value() + 1)

    def _ngc_line(self, move_ids) -> None:
        if not self.result or not self._motion_idx:
            return
        moves = self.result.plan.moves
        for pos, idx in enumerate(self._motion_idx):
            if moves[idx].move_id in move_ids:
                self.slider.setValue(pos)
                return

    def _focus_finding(self, f) -> None:
        if f.op_id and self.doc.job.operation(f.op_id):
            self.select("op", f.op_id, from_view=True)
        elif f.feature_id and self.doc.job.feature(f.feature_id):
            self.select("feature", f.feature_id, from_view=True)
        if f.location:
            from PyQt5.QtCore import QPointF
            self.view.centerOn(QPointF(f.location[0], -f.location[1]))
        if f.move_ids and self.result:
            self._ngc_line(list(f.move_ids))

    # ---- file -----------------------------------------------------------------
    def _confirm_discard(self) -> bool:
        if not self.doc.dirty:
            return True
        r = QMessageBox.question(self, "Unsaved changes", "Save changes to the current job?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if r == QMessageBox.Save:
            return self.file_save()
        if r == QMessageBox.Discard:
            self.doc.discard_recovery()
            return True
        return False

    def file_new(self) -> None:
        if self._confirm_discard():
            self.doc.new()
            self._reset_after_load()

    def file_open(self, path=None) -> None:
        if not self._confirm_discard():
            return
        if not path:
            start = str(self.doc.path.parent) if self.doc.path else self.settings.value("last_dir", "")
            path, _ = QFileDialog.getOpenFileName(self, "Open job", start, "Lathe job (*.json *.lathe.json);;All (*)")
            if not path:
                return
        self.open_path(path)

    def open_path(self, path) -> bool:
        try:
            self.doc.open(path)
        except Exception as exc:
            QMessageBox.critical(self, "Open", f"Could not open {path}:\n{exc}")
            return False
        self._add_recent(str(Path(path).resolve()))
        self._reset_after_load()
        return True

    def _reset_after_load(self) -> None:
        self.touch.reset()
        self._known_ids = set()
        self.sel = ("job", None)
        self.units_override = None
        self.result, self.post_rev = None, -1
        self.ngc.set_result(None)
        self.review.set_result(None, None, None)
        self.view._fitted = False
        self._on_doc_changed()
        self.touch.reset()                   # loading is not an edit
        self.generate(want_post=False)
        self.view.fit()

    def file_save(self) -> bool:
        if self.doc.path is None:
            return self.file_save_as()
        try:
            self.doc.save()
        except FileExistsError:
            r = QMessageBox.question(self, "File changed on disk",
                                     f"{self.doc.path.name} changed on disk since it was opened.\n"
                                     "Overwrite it (No = Save As instead)?",
                                     QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.No)
            if r == QMessageBox.Yes:
                self.doc.save(overwrite_external=True)
            elif r == QMessageBox.No:
                return self.file_save_as()
            else:
                return False
        except Exception as exc:
            QMessageBox.critical(self, "Save", str(exc))
            return False
        self.statusBar().showMessage(f"Saved {self.doc.path}", 5000)
        return True

    def file_save_as(self) -> bool:
        start = str(self.doc.path) if self.doc.path else os.path.join(
            self.settings.value("last_dir", "") or "", (self.doc.job.name or "job") + ".json")
        path, _ = QFileDialog.getSaveFileName(self, "Save job as", start, "Lathe job (*.json)")
        if not path:
            return False
        if not path.endswith(".json"):
            path += ".json"
        try:
            self.doc.save(path)
        except Exception as exc:
            QMessageBox.critical(self, "Save", str(exc))
            return False
        self._add_recent(str(Path(path).resolve()))
        return True

    def _recent(self):
        v = self.settings.value("recent", []) or []
        return [v] if isinstance(v, str) else list(v)

    def _add_recent(self, path: str) -> None:
        r = [p for p in self._recent() if p != path]
        r.insert(0, path)
        self.settings.setValue("recent", r[:MAX_RECENT])
        self.settings.setValue("last_dir", str(Path(path).parent))
        self._rebuild_recent()

    def _rebuild_recent(self) -> None:
        self.recent_menu.clear()
        for p in self._recent():
            a = self.recent_menu.addAction(p)
            a.triggered.connect(lambda _=False, p=p: self.file_open(p))
        self.recent_menu.setEnabled(bool(self._recent()))

    def offer_recovery(self) -> None:
        """At start-up: offer unsaved drafts left by a crash. A restored draft
        opens unsaved and never overwrites the original until saved."""
        from ..model.service import DocumentService
        drafts = DocumentService.recoverable()
        if not drafts:
            return
        d = drafts[-1]
        r = QMessageBox.question(self, "Recover unsaved work",
                                 f"An unsaved draft of {d.get('name') or 'a job'}"
                                 f"{' (' + d['path'] + ')' if d.get('path') else ''} was found.\n"
                                 "Restore it? (No deletes the draft.)",
                                 QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes)
        if r == QMessageBox.Yes:
            self.doc.restore(d["file"])
            self._reset_after_load()
        elif r == QMessageBox.No:
            os.unlink(d["file"])

    def show_services(self) -> None:
        self.services.refresh()
        self.tree.set_op_types(self.services.planner_types())
        text = "\n".join(f"{k}: {v}" for k, v in self.services.summary().items())
        if self.services.planner_problems:
            text += "\n\n" + "\n".join(self.services.planner_problems)
        QMessageBox.information(self, "Headless services", text)

    # ---- window state ------------------------------------------------------------
    def _layout_key(self) -> str:
        scr = self.screen() if hasattr(self, "screen") else None
        g = scr.availableGeometry() if scr else None
        return f"layout/{g.width()}x{g.height()}" if g else "layout/default"

    def _restore_layout(self) -> None:
        key = self._layout_key()
        geo = self.settings.value(key + "/geometry")
        if isinstance(geo, QByteArray):
            self.restoreGeometry(geo)
        for name, sp in (("h", self.hsplit), ("v", self.vsplit)):
            st = self.settings.value(f"{key}/split_{name}")
            if isinstance(st, QByteArray):
                sp.restoreState(st)

    def closeEvent(self, ev) -> None:
        if not self._confirm_discard():
            ev.ignore()
            return
        key = self._layout_key()
        self.settings.setValue(key + "/geometry", self.saveGeometry())
        self.settings.setValue(key + "/split_h", self.hsplit.saveState())
        self.settings.setValue(key + "/split_v", self.vsplit.saveState())
        if self._regen is not None:
            self._regen.cancel()          # drop in-flight results; the window is going away
        ev.accept()
