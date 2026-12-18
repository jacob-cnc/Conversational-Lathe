"""Main window: tree (left), section (centre), contextual form (right),
findings and NGC (bottom), file actions, units toggle and playback."""

from __future__ import annotations

import copy
from collections import OrderedDict
import os
from pathlib import Path
from typing import Optional

from PyQt5.QtCore import QByteArray, QSettings, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (QAction, QActionGroup, QApplication, QFileDialog, QLabel, QMainWindow, QMenu,
                             QMessageBox, QSplitter, QTabWidget, QToolBar, QVBoxLayout, QWidget)

from ..model.document import Feature, ProjectTool, new_id
from ..profiles import INDUSTRY_ZX, get_profile
from ..units import Kind, Units, from_internal
from ..api import quick_turning
from . import api, quick, theme
from . import inspect as inspect_tool
from .document import Document
from .refine import INSPECT_DZ, INSPECT_MAX_WINDOW, SETUP, Refiner, StockWorker, auto_spacing, snap_window
from .workspace import (PLAY_SPEED_DEFAULT, PLAY_SPEED_MAX, PLAY_SPEED_MIN, Collapsible, Drawer, EmptyCard,
                        PinnedSketch, ReadoutRow, StepStrip, Toast, attach_overlay, is_empty, stage_summary,
                        step_status)
from . import layout as space
from ..preview.timing import FRAME_MS, Player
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



STOCK_INTERVAL_S = 0.15     # Preview E: progressive stock updates at most ~6-7 times a second


def _safe_emit(signal, value) -> None:
    """Emit from a worker thread; a window deleted mid-plan drops the result."""
    try:
        signal.emit(value)
    except RuntimeError:
        pass

def _safe_emit_attr(owner, name: str, value) -> None:
    """As _safe_emit, but also survives reading the signal off a deleted window."""
    try:
        getattr(owner, name).emit(value)
    except RuntimeError:
        pass


class MainWindow(QMainWindow):
    _regen_result = pyqtSignal(object)
    _checks_result = pyqtSignal(object)
    _refined = pyqtSignal(object)
    _stocked = pyqtSignal(object)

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
        self._pending_n = 0            # R1: incomplete local entries, shown outside the form
        self.sel = ("job", None)
        self._seq = None               # preview.sequence.Sequence: slider positions are its spans
        self._play_cur = None          # (span, fraction) or None for the overview

        self.tree = JobTree()

        self.tree.settings = self.settings          # tool library snapshot choice (TE-5)
        self.tree.setMinimumWidth(space.TREE_MIN)
        self.tree.set_op_types(self.services.planner_types())
        self.view = SectionView()
        self.form = ContextForm(self.doc)
        self.form.plan_source = lambda: self.result.plan if getattr(self, "result", None) else None
        from .vertex_editor import VertexPrefs
        self.vertex_prefs = VertexPrefs(self.settings, self)     # rev 5 R7: Vertices / Show IDs
        self.form.prefs = self.vertex_prefs
        self.form.select_item = lambda kind, ident: self.select(kind, ident, from_view=True)   # R8 links
        self.form.settings = self.settings
        self.form.profile_source = self._profile
        self.quick = QuickEntry()
        self.findings = FindingsPanel()
        self.touch = TouchTracker()          # UX21: quiet until edited or generated
        self._known_ids: set = set()
        self.review = ReviewPanel(self.services)
        from .setup_sheet_panel import SetupSheetPanel
        self.sheet = SetupSheetPanel()           # R8 (§3 G): setup sheet beside Review
        self._sheet_src = None                   # (result, job snapshot) the sheet describes
        self._written_mtime = self._load_written()   # program path -> mtime after our last write (R8-Q3)
        self.ngc = NgcPanel()
        self._build_layout()
        self._build_actions()
        inspect_tool.install(self)            # F12 codes + Shift+F12 legend, as in the mill app
        self._connect()
        self._pending_timer = QTimer(self)
        self._pending_timer.setInterval(400)
        self._pending_timer.timeout.connect(self._poll_pending)
        self._pending_timer.start()

        # background preview: Regenerator plans on a worker thread and drops
        # stale results; the signal marshals the result to the Qt thread.
        self._regen_result.connect(self._on_regen)
        self._regen = None
        if self.services.plan_job.available:
            from ..regen import Regenerator
            # W1-Q2: toolpaths first, material and holder checks after, both off the edit path
            self._checks_result.connect(self._on_checks)
            self._regen = Regenerator(lambda r: _safe_emit_attr(self, "_regen_result", r),
                                      on_checks=lambda r: _safe_emit_attr(self, "_checks_result", r))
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
        self._play_timer.setInterval(FRAME_MS)       # PR C: frame clock; speed scales preview time
        self._player = None
        self._play_timer.timeout.connect(self._play_step)

        # UX7: finer sections of the visible window are computed off the GUI thread
        self._refined.connect(self._on_refined)
        self.refiner = Refiner(lambda r: _safe_emit_attr(self, "_refined", r))
        self.destroyed.connect(self.refiner.cancel)
        self._refine_key = None
        self._stage = None             # (before stage, after stage, allowance, op_id)
        self._zones_cache = {}
        self.touched = self.touch.touched      # ids the user edited (UX21 hook, same set)
        self.view.viewport_changed.connect(self._schedule_refine)
        self._refine_timer = QTimer(self)
        self._refine_timer.setSingleShot(True)
        self._refine_timer.setInterval(250)
        self._refine_timer.timeout.connect(self._refine)
        # Preview E: progressive stock during playback, replayed off the GUI thread
        self._stocked.connect(self._on_stocked)
        self.stock_worker = StockWorker(lambda r: _safe_emit_attr(self, "_stocked", r),
                                        min_interval=STOCK_INTERVAL_S)
        self.fine_stock_worker = StockWorker(lambda r: _safe_emit_attr(self, "_stocked", r), name="stock-replay-fine")
        self.destroyed.connect(self.stock_worker.cancel)
        self.destroyed.connect(self.fine_stock_worker.cancel)
        self._stock_replays = OrderedDict()     # (rev, plan id, window, dz) -> StockReplay
        self._stock_job = None                  # job snapshot the replays read
        self._stock_shown = None                # key of the progressive base layer on screen
        self._stock_label = ""                  # label of the stock on screen

        self.statusBar().hide()        # UX6: readout under the viewer, notices as toasts
        self.toast = Toast(self.view)
        self.empty_card = EmptyCard(templates=True)       # thread templates always exist
        attach_overlay(self.view, self.empty_card)
        self.empty_card.action.connect(self._empty_action)
        missing = [k for k, v in self.services.summary().items() if k != "planners" and v != "available"]
        if missing:
            self.notify("Not available yet: " + ", ".join(missing), 8000, "warn")
        self._restore_layout()
        self._on_doc_changed()
        self._update_title()

    # ---- layout -------------------------------------------------------------
    def _build_layout(self) -> None:
        right = QWidget()
        right.setObjectName("inspector")
        right.setMinimumWidth(space.INSPECTOR_MIN)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        # rev 5 Q1: Quick Entry folds to one line once another item is active
        self.quick_box = Collapsible("Quick turning", self.quick)
        rl.addWidget(self.quick_box)
        self.pin = PinnedSketch()
        self.form.pin = self.pin
        rl.addWidget(self.pin)
        rl.addWidget(self.form, 1)
        self.inspector = right

        self.bottom = QTabWidget()
        self.bottom.addTab(self.findings, "Findings")
        self.bottom.addTab(self.ngc, "NGC")
        self.bottom.addTab(self.review, "Review")     # moves to the step strip (UX19)
        self.bottom.addTab(self.sheet, "Setup Sheet")
        from .help_panel import HelpPanel
        self.help = HelpPanel()                  # R8 (§3 H): permanent Info/Help tab
        self.bottom.addTab(self.help, "Help")
        self._help_origin = None                 # (selection, field key) F1 came from
        self._help_saved_h = None                # drawer height before Expand
        self.drawer = Drawer(self.bottom)
        self.drawer.opened.connect(self._drawer_opened)
        self.drawer.summary_clicked.connect(self._drawer_summary_clicked)

        centre = QWidget()
        cl = QVBoxLayout(centre)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        # rev 5 V1: the header sits outside the plot, so it never fights the legend
        self.plot_header = QLabel("")
        self.plot_header.setObjectName("plot_header")
        self.view.header_label = self.plot_header
        cl.addWidget(self.plot_header)
        cl.addWidget(self.view, 1)
        self.readout_row = ReadoutRow()
        self.play_btn = self.readout_row.play_btn
        self.slider = self.readout_row.slider
        self.step_back_btn = self.readout_row.step_back
        self.step_fwd_btn = self.readout_row.step_fwd
        self.play_label = self.readout_row.play_label
        self.speed_slider = self.readout_row.speed
        try:
            sp = int(self.settings.value("playback_pct", PLAY_SPEED_DEFAULT))
        except (TypeError, ValueError):
            sp = PLAY_SPEED_DEFAULT
        self.speed_slider.setValue(min(max(sp, PLAY_SPEED_MIN), PLAY_SPEED_MAX))
        self.speed_slider.valueChanged.connect(self._set_play_speed)
        cl.addWidget(self.readout_row)

        self.vsplit = QSplitter(Qt.Vertical)
        self.vsplit.addWidget(centre)
        self.vsplit.addWidget(self.drawer)
        self.vsplit.setChildrenCollapsible(False)
        self.vsplit.setStretchFactor(0, 1)
        self.hsplit = QSplitter(Qt.Horizontal)
        self.hsplit.addWidget(self.tree)
        self.hsplit.addWidget(self.vsplit)
        self.hsplit.addWidget(right)
        self.hsplit.setStretchFactor(1, 1)
        self.hsplit.setCollapsible(1, False)
        self._drawer_h = 220             # last open drawer height
        self._focus_saved = None         # splitter state before Focus preview
        self.steps = StepStrip()
        self.steps.step.connect(self.go_step)
        self.steps.generate.connect(lambda: self.generate(want_post=True))
        self.steps.save_generate.connect(self.save_and_generate)
        self.steps.export.connect(self.export_ngc)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        bl.addWidget(self.steps)
        bl.addWidget(self.hsplit, 1)
        self.setCentralWidget(body)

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
        self._act("&Templates…", self.open_templates, None, fm)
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
        self.hires_action = QAction("Inspect 0.001 mm", self, checkable=True)
        self.hires_action.setToolTip("Display only: computes the visible material at 0.001 mm in the "
                                     "background (zoom to 10 mm or less). Zooming in refines automatically "
                                     "anyway. Never changes posted motion or validation.")
        self.hires_action.toggled.connect(lambda _on: self._schedule_refine(now=True))
        vm.addAction(self.hires_action)
        tb.addAction(self.hires_action)
        self.progressive_action = QAction("Stock removal during playback", self, checkable=True)
        self.progressive_action.setToolTip("Display only: during playback the stock shows material removed "
                                           "up to the tool position (replayed in the background). Off: the "
                                           "stock before the operation is shown and labelled.")
        self.progressive_action.setChecked(self.settings.value("progressive_stock", True, type=bool))
        self.progressive_action.toggled.connect(self._progressive_toggled)
        vm.addAction(self.progressive_action)
        lm = vm.addMenu("&Layers")
        self.layer_actions = {}
        from .section_view import LAYERS
        for key, (label, on) in LAYERS.items():
            a = QAction(label, self, checkable=True)
            a.setChecked(on)
            a.toggled.connect(lambda v, k=key: self.view.set_layer(k, v))
            lm.addAction(a)
            self.layer_actions[key] = a
        # rev 5 R7: same preferences as the checkboxes above the vertex table
        lm.addSeparator()
        for key, label, val in (("vertex_dots", "Vertices (while editing a profile)", self.vertex_prefs.dots),
                                ("vertex_ids", "Show vertex IDs", self.vertex_prefs.ids)):
            a = QAction(label, self, checkable=True)
            a.setChecked(val)
            a.toggled.connect(lambda v, k=key: self.vertex_prefs.set(**{"dots" if k == "vertex_dots" else "ids": v}))
            lm.addAction(a)
            self.layer_actions[key] = a
        # rev 5.2 §F 4: Target / Stock at cursor / Overlay for thread sections
        from .thread_layer import MODE_LABELS, MODES
        tm = vm.addMenu("&Thread display")
        tg = QActionGroup(self)
        self.thread_mode_actions = {}
        for m in MODES:
            a = QAction(MODE_LABELS[m], self, checkable=True)
            tg.addAction(a)
            tm.addAction(a)
            a.triggered.connect(lambda _on=False, m=m: self.view.set_thread_mode(m))
            self.thread_mode_actions[m] = a
        self.view.thread_mode_changed.connect(self._thread_mode_changed)
        self.view.set_thread_mode(str(self.settings.value("thread_display", "target")))
        self.thread_mode_actions[self.view.threads.mode].setChecked(True)
        lay_m = vm.addMenu("La&yout")
        self.reset_layout_action = self._act("&Reset layout", self.reset_layout, None, lay_m)
        self.reset_layout_action.setToolTip("Fit the panels to this screen (rev 5 space budget)")
        self.focus_action = QAction("&Focus preview", self, checkable=True)
        self.focus_action.setShortcut(QKeySequence("Ctrl+Shift+F"))
        self.focus_action.setToolTip("Hide the tree, inspector and drawer; the same action restores them "
                                     "(Ctrl+Shift+F)")
        self.focus_action.toggled.connect(self.focus_preview)
        lay_m.addAction(self.focus_action)
        tb.addAction(self.focus_action)
        self.tree_action = QAction("Job &tree", self, checkable=True)
        self.tree_action.setShortcut(QKeySequence("Ctrl+Shift+T"))
        self.tree_action.setToolTip("Show or hide the job tree (hidden by default below 1280 px)")
        self.tree_action.setChecked(True)
        self.tree_action.toggled.connect(self._show_tree)
        self.tree_action.triggered.connect(lambda _on: setattr(self, "_auto_tree", False))
        self._auto_tree = True          # follow the window width until the operator chooses
        lay_m.addAction(self.tree_action)
        tb.insertAction(self.focus_action, self.tree_action)
        self.drawer_action = QAction("Bottom &drawer", self, checkable=True)
        self.drawer_action.setShortcut(QKeySequence("Ctrl+J"))
        self.drawer_action.toggled.connect(self.drawer.set_open)
        lay_m.addAction(self.drawer_action)
        sm = vm.addMenu("Te&xt size")
        sgrp = QActionGroup(self)
        self.scale_actions = {}
        for name, label in (("standard", "Standard"), ("larger", "Larger")):
            a = QAction(label, self, checkable=True)
            a.triggered.connect(lambda _=False, n=name: self.set_type_scale(n))
            sgrp.addAction(a)
            sm.addAction(a)
            self.scale_actions[name] = a
        self.scale_actions.get(theme.scale().name, self.scale_actions["standard"]).setChecked(True)
        tm = vm.addMenu("&Theme")
        tgrp = QActionGroup(self)
        self.theme_actions = {}
        for name, label in (("dark", "Dark"), ("light", "Light")):
            a = QAction(label, self, checkable=True)
            a.triggered.connect(lambda _=False, n=name: self.set_theme(n))
            tgrp.addAction(a)
            tm.addAction(a)
            self.theme_actions[name] = a
        self.theme_actions.get(theme.current().name, self.theme_actions["dark"]).setChecked(True)
        # F12 / Shift+F12: element codes and legend, the same tool and format as
        # the mill app (gui/inspect.py, installed in __init__). The toolpath and
        # material debug layers in the viewer are a separate toggle.
        # The keys themselves are application shortcuts made by inspect.install;
        # the menu only shows them, so they are not bound twice.
        inspect_on = QAction("Visual &debug codes\tF12", self)
        inspect_on.setToolTip("Show a stable code on every panel and control (F12); "
                              "Shift+F12 opens the legend")
        inspect_on.triggered.connect(lambda: self.inspect_overlay.toggle())
        vm.addAction(inspect_on)
        legend = QAction("Visual debug &legend\tShift+F12", self)
        legend.triggered.connect(lambda: self.inspect_legend.toggle())
        vm.addAction(legend)
        self.debug_action = QAction("&Toolpath debug layers", self, checkable=True)
        self.debug_action.setShortcut(QKeySequence("Ctrl+F12"))
        self.debug_action.setShortcutContext(Qt.ApplicationShortcut)
        self.debug_action.setToolTip("Display only: move ids, nose and tip points, tool reference corner, "
                                     "material cells, contacts and findings in the viewer (Ctrl+F12)")
        self.debug_action.toggled.connect(self.view.set_debug)
        vm.addAction(self.debug_action)
        self.addAction(self.debug_action)
        dm = vm.addMenu("Debug &layers")
        from .debug_overlay import LAYERS as DEBUG_LAYERS
        for key, (label, _c, on) in DEBUG_LAYERS.items():
            a = QAction(label, self, checkable=True)
            a.setChecked(on)
            a.toggled.connect(lambda v, k=key: (self.view.overlay.layers.__setitem__(k, v),
                                                self.view.viewport().update()))
            dm.addAction(a)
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
        # R1: Program/View badge, always visible; one click returns the view
        # to the program units when they differ.
        from PyQt5.QtWidgets import QToolButton
        self.units_badge = QToolButton()
        self.units_badge.setObjectName("unitsBadge")
        self.units_badge.setAutoRaise(True)
        self.units_badge.clicked.connect(lambda: self.override_units(self.doc.job.units))
        tb.addWidget(self.units_badge)
        self._update_units_badge()

        hm = mb.addMenu("&Help")
        self.help_action = self._act("Help for the focused field\tF1", self.help_for_focus, None, hm)
        self.help_action.setShortcut(QKeySequence.HelpContents)
        self.help_action.setShortcutContext(Qt.ApplicationShortcut)
        self._act("Help contents", lambda: self.show_help(None), None, hm)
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
        self.view.cursor_left.connect(lambda: self.readout_row.set_readout(f"Z —   Ø —  {self.units.value}"))
        self.view.context_requested.connect(self._view_menu)
        self.view.layer_toggled.connect(self._legend_layer)
        # rev 5 R7: vertex editing between the table and the drawing
        vl = self.view.vertices
        self.vertex_prefs.changed.connect(self._vertex_prefs)
        self._vertex_prefs(self.vertex_prefs.dots, self.vertex_prefs.ids)
        self.form.vertex_focus.connect(lambda fid, i: vl.set_selected(None if i < 0 else i))
        self.form.vertex_draft.connect(vl.set_draft)
        self.form.arc_candidates.connect(vl.set_candidates)
        self.form.extent_preview.connect(vl.set_preview_range)
        self.form.lost_span.connect(vl.set_lost_span)
        self.form.request_select.connect(lambda kind, ident: self.select(kind, ident, from_view=True))
        self.view.vertex_picked.connect(self.form.focus_vertex)
        self.view.arc_candidate_picked.connect(self.form.choose_arc)
        self.quick.turn.connect(self.quick_turn)
        self.quick.edit_stage.connect(self._quick_edit_stage)
        self.quick.job_source = lambda: self.doc.job
        self.quick_box.toggled.connect(self._quick_box_toggled)
        self.findings.focus_finding.connect(self._focus_finding)
        self.findings.acknowledge.connect(self._acknowledge)
        self.findings.fix_requested.connect(self.run_fix)
        self.help.open_example.connect(lambda p: self.open_templates(("example", p)))
        self.help.goto_field.connect(self._help_goto_field)
        self.help.expand_requested.connect(self._help_expand)
        app = QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._help_follow_focus)
        self.ngc.line_moves.connect(self._ngc_line)
        self.slider.valueChanged.connect(self._slider)
        self.play_btn.toggled.connect(self._play_toggled)
        self.step_back_btn.clicked.connect(lambda: self.step_move(-1))
        self.step_fwd_btn.clicked.connect(lambda: self.step_move(1))

    def _vertex_prefs(self, dots: bool, ids: bool) -> None:
        vl = self.view.vertices
        vl.show_dots, vl.show_ids = dots, ids
        for key, val in (("vertex_dots", dots), ("vertex_ids", ids)):
            a = self.layer_actions.get(key)
            if a is not None and a.isChecked() != val:
                a.blockSignals(True)
                a.setChecked(val)
                a.blockSignals(False)
        self.view.viewport().update()

    # ---- selection ----------------------------------------------------------
    def select(self, kind: str, ident, from_view: bool = False) -> None:
        if kind != "job" and (kind, ident) != self.sel:
            self.quick_box.set_open(False)       # rev 5 Q1: another item is active
        self.sel = (kind, ident)
        self.form.show_item(kind, ident)
        if from_view:
            self.tree.select_item(kind, ident)
        self.view.select(op_id=ident if kind == "op" else None,
                         feature_id=ident if kind == "feature" else None)
        self._show_section_for(ident if kind == "op" else None)

    HIRES_MAX_WINDOW_MM = INSPECT_MAX_WINDOW

    # ---- stage, zones and refinement (UX7, UX8) ---------------------------------
    def _stage_for(self, op_id: Optional[str]):
        """(before stage, after stage, allowance, op_id) for the selected
        operation; the whole job (declared setup to final) otherwise."""
        from ..geometry.part import op_allowance
        plan = self.result.plan if self.result else None
        order = [o.op_id for o in getattr(plan, "ops", []) or [] if o.moves]
        stages = [k for k in order if op_id is not None and k.startswith(op_id + "#")]
        if op_id is not None and op_id not in order and stages:
            # a profile: before its first stage, after its last (model/profile_op.py)
            i, j = order.index(stages[0]), order.index(stages[-1])
            after = order[j + 1] if j + 1 < len(order) else None
            return (stages[0], after, op_allowance(self.doc.job.operation(op_id)), op_id)
        if op_id is not None and op_id in order:
            i = order.index(op_id)
            after = order[i + 1] if i + 1 < len(order) else None
            o = self.doc.job.operation(op_id)
            f0 = self.doc.job.feature(o.feature_ids[0]) if o is not None and o.feature_ids else None
            return (op_id, after, op_allowance(o, f0.side if f0 is not None else ""), op_id)
        return (SETUP, None if plan is not None else SETUP, (0.0, 0.0), None)

    def _stage_section(self, stage):
        states = dict(self.result.section_states) if self.result and self.result.section_states else {}
        if stage == SETUP or not states:
            return self._initial_section()
        if stage is None:
            return states.get(None)
        return states.get(stage)

    def _show_section_for(self, op_id: Optional[str]) -> None:
        stage = self._stage_for(op_id)
        key = (self.result_rev, id(self.result.plan) if self.result else None, stage[:2], stage[2])
        if self._stage is not None and self._stage == stage and key in self._zones_cache:
            return
        if self._stock_shown is not None and self._progressive_active():
            # playback crossed into another operation with progressive stock on
            # screen: keep that image (no synchronous stage zones, no full
            # rebuild) until this operation's stock arrives, labelled as such
            self._stage = stage
            before = self._stage_section(stage[0])
            self._stage_grid = before if before is not None else self._stage_section(stage[1])
            self.view.set_section(self._stage_grid)
            self._stock_shown = None
            self._stock_label = "Stock: previous operation"
            if self.view.refined is not None:
                self.view.update_stock(refined=None, refine_note="")
            self.view.set_stock_note(self._stock_label + " · updating…")
            return
        self._stage = stage
        before = self._stage_section(stage[0])
        after = self._stage_section(stage[1]) if stage[1] != stage[0] else None
        self._stage_grid = before if before is not None else after
        self.view.set_section(self._stage_grid)
        zones = self._zones_cache.get(key)
        if zones is None:
            grid = before if before is not None else self._initial_section()
            if grid is not None:
                try:
                    from ..geometry.part import part_zones
                    zones = part_zones(self.doc.job, grid, before, after, stage[2])
                except Exception as exc:
                    zones = None
                    self.notify(f"Could not draw the part zones: {exc}", 6000, "warn")
            if len(self._zones_cache) > 32:
                self._zones_cache.clear()
            self._zones_cache[key] = zones
        self.view.refined = None
        self._stock_shown = None
        self._stock_label = "Stock: before operation" if stage[3] is not None else "Stock: as declared"
        self.view.stock_note = self._stock_label + (" · updating…" if self._progressive_active() else "")
        self.view.set_zones(zones)
        self._schedule_refine(now=True)

    def _schedule_refine(self, now: bool = False) -> None:
        if now:
            self._refine_timer.start(0)
        else:
            self._refine_timer.start()

    def _refine(self) -> None:
        """Pick a spacing for the visible window and refine in the background."""
        grid = getattr(self, "_stage_grid", None)
        if self.result is None or self.result.plan is None or grid is None or self._stage is None:
            self._set_refined(None, "")
            return
        z0, z1 = self.view.visible_z()
        width = z1 - z0
        base = getattr(grid, "dz", 0.05) or 0.05
        if self.hires_action.isChecked():
            if width > INSPECT_MAX_WINDOW:
                self._set_refined(None, f"inspection: zoom to {INSPECT_MAX_WINDOW:g} mm or less")
                return
            dz = INSPECT_DZ
        else:
            dz = auto_spacing(width, self.view.viewport().width(), base)
        if dz is None:
            self.refiner.cancel()
            self.fine_stock_worker.cancel()
            self._refine_key = None
            self._set_refined(None, "")
            return
        win = snap_window(z0, z1, dz)
        if self._progressive_active():
            self.refiner.cancel()
            self._refine_key = None
            self._request_fine_stock(win, dz, z0, z1)
            return
        cur = self.view.refined
        if cur is not None and len(cur) == 3 and cur[2] <= dz and cur[1][0] <= z0 and cur[1][1] >= z1:
            return                      # already fine enough here
        stages = (self._stage[0], self._stage[1]) if self._stage[1] != self._stage[0] else (self._stage[0],)
        self.readout_row.section_label.setText(f"refining {dz:g} mm…")
        # publish the expected identity before any callback can fire: a cache hit
        # is delivered synchronously from inside request() (Codex preview E)
        self._refine_key = self.refiner.key(self.doc.job.revision, self.result.plan, stages, win, dz)
        self.refiner.request(self.doc.job, self.result.plan, stages, win, dz)

    def _on_refined(self, r) -> None:
        if r.key != self._refine_key or self._stage is None:
            return                      # superseded: a newer request follows
        if r.error or r.section is None:
            self._set_refined(None, "")
            if r.error:
                self.notify(f"Section refinement failed: {r.error}", 8000, "warn")
            return
        secs = r.section
        before = secs[0]
        after = secs[1] if len(secs) > 1 else None
        try:
            from ..geometry.part import part_zones
            zones = part_zones(self.doc.job, before, before, after, self._stage[2])
        except Exception as exc:
            self.notify(f"Could not draw the refined zones: {exc}", 6000, "warn")
            return
        win, dz = (r.key[3], r.key[4]), r.key[5]
        self.view.section = before
        self._set_refined((zones, win, dz), f"section {dz:g} mm")

    def _set_refined(self, refined, note: str) -> None:
        base = getattr(getattr(self, "_stage_grid", None), "dz", None)
        if refined is None and getattr(self, "_stage_grid", None) is not None:
            self.view.section = self._stage_grid
        self.readout_row.section_label.setText(note or (f"section {base:g} mm" if base else ""))
        if refined is None and self.view.refined is None:
            return
        self.view.set_refined(refined, note if refined is not None else "")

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
        self.sheet.note_revision(job.revision)
        self.tree.populate(job, keep=self.sel)
        self.form.show_item(*self.sel)
        self.view.job = job
        want = self.units_override or job.units      # G1: follow program units
        if want == job.units:
            self.units_override = None
        if want != self.units:
            self.set_units(want)
        else:
            self._update_units_badge()
        prev = self.post_rev >= 0 and self.post_rev != job.revision
        self.ngc.mark_stale(prev, job.revision)          # R1: "previous revision" at once
        self.review.mark_previous(job.revision)
        if self.result_rev != job.revision:
            self.form.set_cycle_results({})       # results of an older revision are not shown
        self._zones_cache.clear()
        self._stage = None
        self._update_chrome()
        self._preview_timer.start()

    def _update_title(self) -> None:
        name = self.doc.path.name if self.doc.path else "Untitled"
        self.setWindowTitle(f"{name}{' *' if self.doc.dirty else ''} — Conversational Lathe")

    def override_units(self, units: Units) -> None:
        """Toolbar choice: a temporary display override; choosing the program
        units again returns to following them (G1)."""
        self.units_override = None if units == self.doc.job.units else units
        self.set_units(units)

    def _update_units_badge(self) -> None:
        prog, view = self.doc.job.units, self.units
        b = getattr(self, "units_badge", None)
        if b is None:
            return
        if prog is view:
            b.setText(f"Program {prog.value.upper()}")
            b.setToolTip("Program units set the exported G-code (Setup). View units change entry "
                         "and display and follow the program units.")
            b.setProperty("role", "")
        else:
            b.setText(f"Program {prog.value.upper()} · View {view.value.upper()}  ↩")
            b.setToolTip(f"Program units set the exported G-code ({prog.value}). View units change "
                         f"entry and display ({view.value}). Click to view in {prog.value} again.")
            b.setProperty("role", "warn")
        theme.repolish(b)

    def set_units(self, units: Units) -> None:
        self.units = units
        self.unit_actions[units].setChecked(True)
        self._update_units_badge()
        self.tree.set_units(units)
        self.tree.populate(self.doc.job, keep=self.sel)
        self.form.set_units(units)
        self.quick.set_units(units)
        self.view.set_units(units)
        self.findings.units = units
        if self.result:
            self.findings.refresh_units()

    def _cursor(self, z: float, r: float) -> None:
        from ..units import display
        u = self.units
        # fixed digits so the readout does not jitter; the shared formatter
        self.readout_row.set_readout(f"Z {display(z, Kind.AXIAL, u, unit=False, trim=False)}   "
                                     f"Ø {display(abs(2 * r), Kind.DIAMETER, u, unit=False, trim=False)}"
                                     f"  {u.value}")

    # ---- workspace (UX6, UX19, UX20) ---------------------------------------------
    def notify(self, text: str, ms: int = 5000, kind: str = "") -> None:
        self.toast.show_message(text, ms, kind)

    def set_theme(self, name: str) -> None:
        app = QApplication.instance()
        if app is not None:
            theme.apply(app, name)
        else:
            theme.set_current(name)
        self.settings.setValue("theme", name)
        if name in self.theme_actions:
            self.theme_actions[name].setChecked(True)
        self.view.apply_theme()
        self.ngc.restyle()
        self.tree.populate(self.doc.job, keep=self.sel)

    def go_step(self, key: str) -> None:
        """Rev 5 §2 step contract: select the last item of the group, or show
        the group's creation choices. Never creates records, never generates."""
        job = self.doc.job
        self.steps.set_current(key)
        btn = self.steps.buttons.get(key)
        at = btn.mapToGlobal(btn.rect().bottomLeft()) if btn is not None else None
        if key == "setup":
            self.select("job", None, from_view=True)
        elif key == "part":
            if job.features:
                self.select("feature", job.features[-1].id, from_view=True)
            else:
                self._step_menu("features", at)
        elif key == "tools":
            if job.tools:
                self.select("tool", sorted(job.tools, key=lambda t: t.number)[-1].id, from_view=True)
            else:
                self._step_menu("tools", at)
        elif key == "ops":
            if job.operations:
                self.select("op", job.operations[-1].id, from_view=True)
            else:
                self._step_menu("ops", at)
        elif key == "review":
            # shows the last review; Generate (F5) is the one command that runs it
            self.drawer.show_tab(self.review if self.result and self.result.can_write else self.findings)
            if not (self.result and self.result.post):
                self.notify("Generate (F5) plans, checks and posts; the review appears here", 6000)

    def _step_menu(self, group: str, at) -> None:
        """Creation choices for an empty group (the tree's Add menu)."""
        m = self.tree.build_add_menu(group)
        self.last_step_menu = m
        if at is None or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return                       # headless: build only (tests inspect it)
        m.exec_(at)

    def _templates_dir(self):
        here = Path(__file__).resolve().parents[2] / "examples"
        return here if here.is_dir() and any(here.glob("*.json")) else None

    def _quick_box_toggled(self, on: bool) -> None:
        if on:
            self.quick.focus_entry()          # rev 5 §3 A: Ø has focus on entry

    def _empty_action(self, key: str) -> None:
        if key == "quick":
            self.quick_box.set_open(True)
            self.quick.focus_entry()
            self.notify("Enter Ø, Z front and Z back, then Return (Ctrl+Enter adds from any field)", 6000)
        elif key == "profile":
            self._tree_request("add_feature", "profile")
        elif key == "new":
            self.go_step("setup")
        elif key == "open":
            self.file_open()
        elif key == "templates":
            self.open_templates()
        self._update_chrome()

    def _update_chrome(self) -> None:
        job = self.doc.job
        st = step_status(job, self.result if self.result_rev == job.revision else None)
        nxt = next((k for k in ("setup", "part", "tools", "ops") if st[k] == "todo"), None)
        hints = {"setup": "Next: declare stock or a blank", "part": "Next: describe the part",
                 "tools": "Next: add a tool", "ops": "Next: add an operation"}
        hint = hints.get(nxt) or stage_summary(job, getattr(self, "_pending_n", 0))
        if nxt and getattr(self, "_pending_n", 0):
            hint += f" · {self._pending_n} unfinished entr{'y' if self._pending_n == 1 else 'ies'} in the form"
        self.steps.set_status(st, hint)
        self.empty_card.setVisible(is_empty(job))
        if self.empty_card.isVisible():
            self.empty_card.raise_()
        try:
            prof = self._profile()
            self.view.set_x_down(bool((getattr(prof, "display", None) or {}).get("x_down", False)))
            self.form.x_down = self.view.x_down
        except Exception:
            pass

    def _view_menu(self, hit, gpos) -> None:
        m = QMenu(self)
        if hit and hit[0] in ("move", "feature") and hit[1]:
            kind = "op" if hit[0] == "move" else "feature"
            ident = hit[1]
            self.select(kind, ident, from_view=True)
            m.addAction("Duplicate").triggered.connect(lambda: self._duplicate(kind, ident))
            m.addAction("Delete").triggered.connect(lambda: self._delete(kind, ident))
            m.addSeparator()
        m.addAction("Fit (F)").triggered.connect(self.view.fit)
        half = m.addAction("Half section")
        half.setCheckable(True)
        half.setChecked(self.view.half_section)
        half.toggled.connect(lambda on: self.layer_actions["mirror"].setChecked(not on))
        m.exec_(gpos)

    # ---- edits from tree / quick entry ---------------------------------------
    def quick_turn(self, d, zf, zb, stock, side, **opts) -> Optional[str]:
        """Quick Turning (rev 5 §3 A): one OD or ID Profile with rough and
        finish on, linked to a new straight span, as ONE undoable edit.
        ``opts`` (or the Quick Turning options) choose the stages, the tool
        pair and the layer direction. Returns the new operation id."""
        problem = quick.check_journal(d, zf, zb, stock, side)
        if problem:
            self.quick.report(problem, ok=False)
            return None
        o = {**self.quick.options(), **opts}
        label = "Quick turning: " + ("OD" if side == "od" else "ID") + " Profile"
        ids = self.doc.edit(label, lambda j: quick_turning(
            j, d, zf, zb, stock, side, stages=o.get("stages") or "both", rough_tool=o.get("rough_tool"),
            finish_tool=o.get("finish_tool"), direction=o.get("direction") or "z", name_units=self.units))
        op = self.doc.job.operation(ids["op"])
        from ..model import profile_summary as ps
        s = ps.describe(self.doc.job, op, self.units)
        if s.rough_on and s.finish_on:
            what = f"T{s.rough_t} rough and finish" if s.rough_t == s.finish_t else \
                f"T{s.rough_t} rough, T{s.finish_t} finish"
        else:
            what = f"T{s.rough_t} rough only" if s.rough_on else f"T{s.finish_t} finish only"
        text = f"Added {op.name} ({what})."
        if ids["new_tools"]:
            text += " " + ", ".join(f"T{self.doc.job.tool(t).number}" for t in ids["new_tools"]) + \
                " was added as an assumed template: check it under Tools."
        self.select("op", ids["op"], from_view=True)
        self.quick_box.set_open(True)          # keep the follow-ups (Edit rough, Add next diameter) in view
        self.quick.committed(ids["op"], text)
        return ids["op"]

    def _quick_edit_stage(self, key: str) -> None:
        """Edit rough / Edit finish after Quick Turning: open that section only."""
        oid = self.quick.last_op
        if oid is None or self.doc.job.operation(oid) is None:
            return
        opened = self.form.__dict__.setdefault("_profile_open", {})
        opened[(oid, "rough")] = key == "rough"
        opened[(oid, "finish")] = key == "finish"
        self.select("op", oid, from_view=True)
        self.form.refresh()
        self.quick_box.set_open(False)
        from .forms import ParamForm
        pf = self.form.widget().findChild(ParamForm, f"profile_{key}_fields")
        if pf is not None and pf.widgets:
            w = pf.widgets.get("doc") or pf.widgets.get("passes") or next(iter(pf.widgets.values()))
            self.form.ensureWidgetVisible(w)
            w.setFocus()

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
            if isinstance(payload, dict) and isinstance(payload.get("number"), int):
                # R8 (§3 C): "Library T1 is occupied. Add this copy as T6?"
                from .op_header import ask_number
                n = ask_number(self, payload, {t.number for t in job.tools})
                if n is None:
                    return
                if n != payload["number"]:
                    payload = {**payload, "number": n, "library_number": payload["number"]}

            def fn(j):
                from .tool_editor import new_tool_from_payload
                j.tools.append(new_tool_from_payload(payload, tid, {t.number for t in j.tools}))
            self.doc.edit("Add tool", fn)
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
            # R8 (§3 C): an in-use tool offers Replace in N operations /
            # Leave unassigned / Cancel, applied as one undoable edit
            from . import tool_search as ts
            users = ts.ops_using(job, ident)
            rep = None
            if users:
                answer = self.ask_tool_delete(ident)
                if answer is None:
                    return
                rep = answer
            old_t = job.tool(ident)
            new_t = job.tool(rep) if rep else None

            def fn(j):
                ts.replace_tool(j, ident, rep or None)
            label = f"Delete T{old_t.number}" if old_t else "Delete tool"
            if users:
                label += (f", T{new_t.number} in {len(users)} operation{'s' if len(users) != 1 else ''}"
                          if new_t else f", {len(users)} left unassigned")
            self.doc.edit(label, fn)
            return
        else:
            def fn(j):
                j.operations = [o for o in j.operations if o.id != ident]
        self.doc.edit(f"Delete {kind}", fn)

    def ask_tool_delete(self, ident: str):
        """Replacement tool id, "" to leave the operations unassigned, or None
        to cancel. ``self.tool_delete_answer`` (tests) answers instead."""
        from . import tool_search as ts
        job = self.doc.job
        users = ts.ops_using(job, ident)
        old = job.tool(ident)
        rep = ts.replacement_for(job, ident)
        hook = getattr(self, "tool_delete_answer", None)
        if hook is not None:
            return hook(old, users, rep)
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return rep.id if rep is not None else ""      # headless: never block on a dialog
        n = len(users)
        names = ", ".join(o.name or o.type for o in users)
        box = QMessageBox(QMessageBox.Question, "Delete tool",
                          f"T{old.number} is used by {n} operation{'s' if n != 1 else ''}: {names}.", parent=self)
        others = [t for t in sorted(job.tools, key=lambda t: t.number) if t.id != ident]
        replace = box.addButton(f"Replace with T{rep.number} in {n} operation{'s' if n != 1 else ''}",
                                QMessageBox.AcceptRole) if rep is not None else None
        choose = box.addButton("Replace with…", QMessageBox.ActionRole) if others else None
        leave = box.addButton("Leave unassigned", QMessageBox.DestructiveRole)
        box.addButton(QMessageBox.Cancel)
        box.exec_()
        b = box.clickedButton()
        if replace is not None and b is replace:
            return rep.id
        if choose is not None and b is choose:
            from PyQt5.QtWidgets import QInputDialog
            labels = [f"T{t.number}  {t.description or t.kind}" for t in others]
            pick, ok = QInputDialog.getItem(self, "Replace tool", f"Use instead of T{old.number}:", labels, 0, False)
            return others[labels.index(pick)].id if ok else None
        if b is leave:
            return ""
        return None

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

    # ---- R8 (§3 G): finding fix rows ----------------------------------------------
    def focus_field(self, key: Optional[str]) -> bool:
        """Put keyboard focus on the inspector field ``key`` (objectName f:key)."""
        if not key:
            return False
        from PyQt5.QtWidgets import QWidget
        body = self.form.widget()
        w = body.findChild(QWidget, "f:" + key) if body is not None else None
        if w is None:
            return False
        self.form.ensureWidgetVisible(w)
        w.setFocus()
        return True

    def run_fix(self, action: str, payload) -> None:
        """Run a finding fix. The view is left where it is; after the edit the
        findings list moves to the next unresolved cause."""
        job = self.doc.job
        if action == "set_approach":
            oid, mm = payload
            from ..plan import entry
            self.doc.edit("Set feed approach",
                          lambda j: entry.set_override(j.operation(oid), "feed_approach_mm", mm))
            self.select("op", oid, from_view=True)
        elif action == "edit_op":
            oid, key = payload
            self.select("op", oid, from_view=True)
            self.focus_field(key)
        elif action == "choose_tool":
            oid, query = payload
            self.select("op", oid, from_view=True)
            from .op_header import open_picker
            open_picker(self.form, oid, query, accept=getattr(self, "picker_answer", None))
        elif action == "edit_tool" and job.tool(payload):
            self.select("tool", payload, from_view=True)
        elif action == "edit_feature" and job.feature(payload):
            self.select("feature", payload, from_view=True)
        elif action == "edit_stock":
            self.select("job", None, from_view=True)
            self.focus_field("d_outer")
        elif action == "compare_tools":
            self.compare_tools()

    # ---- R8 (§3 H): Info/Help ------------------------------------------------------
    def _help_context(self, w=None):
        """(topic id, field key, field text) for widget ``w`` (default: the
        focused one): a findings row by its code, an inspector field by its
        key and the selected operation, else the selected operation."""
        from .. import help as catalog
        from . import quick
        w = w if w is not None else QApplication.focusWidget()
        if w is not None and (w is self.findings.tree or self.findings.isAncestorOf(w)):
            it = self.findings.tree.currentItem()
            f = it.data(0, Qt.UserRole) if it is not None else None
            if f is not None:
                t = catalog.for_code(f.code)
                return (t.id if t else None), None, ""
        job = self.doc.job
        op = job.operation(self.sel[1]) if self.sel[0] == "op" else None
        preset = (op.extra or {}).get("preset", "") if op is not None else ""
        name = w.objectName() if w is not None else ""
        if name.startswith("f:") and self.form.isAncestorOf(w):
            key = name[2:]
            t, text = catalog.for_field(key, op.type if op else "", preset)
            return (t.id if t else None), key, text
        if op is not None:
            t = catalog.for_operation(op.type, preset)
            return (t.id if t else None), None, ""
        return None, None, ""

    def help_for_focus(self) -> None:
        """F1: the topic for the focused field or finding, opened in the Help
        tab without changing the job."""
        tid, key, text = self._help_context()
        self._help_origin = (self.sel, key) if key else None
        self.show_help(tid, key, text)

    def show_help(self, tid=None, key=None, text: str = "") -> None:
        if not self.drawer.is_open():
            self.drawer.set_open(True)
        self.drawer.show_tab(self.help)
        if tid:
            self.help.show_topic(tid, key, text)
        else:
            self.help.show_contents()

    def _help_follow_focus(self, _old, new) -> None:
        if new is None or self.bottom.currentWidget() is not self.help or self.help.pin.isChecked():
            return
        if not new.objectName().startswith("f:") or not self.form.isAncestorOf(new):
            return
        tid, key, text = self._help_context(new)
        if self.help.follow(tid, key, text):
            self._help_origin = (self.sel, key)

    def _help_goto_field(self, key: str) -> None:
        """'Back to the field': reselect the item F1 came from, focus the field."""
        if self._help_origin is not None and self._help_origin[1] == key and self.sel != self._help_origin[0]:
            self.select(*self._help_origin[0], from_view=True)
        self.focus_field(key)

    def _help_expand(self, on: bool) -> None:
        """Reading view: a tall drawer; the previous size comes back after."""
        if on:
            self._help_saved_h = self._drawer_h
            total = sum(self.vsplit.sizes()) or self.vsplit.height()
            self._drawer_h = max(self._drawer_h, int(total * 0.75))
            self.drawer.set_open(True)
            self.drawer.show_tab(self.help)
        elif self._help_saved_h is not None:
            self._drawer_h = self._help_saved_h
            self._help_saved_h = None
        self._fit_drawer()

    def compare_tools(self) -> list:
        """Job T numbers against the machine library (advisory, read offline)."""
        from .finding_fixes import tool_comparison
        from .tool_editor import machine_library
        try:
            src = machine_library(self.settings, self.doc.job.machine or "industry-zx")
        except Exception:
            src = None
        rows = tool_comparison(self.doc.job, src)
        self.last_tool_comparison = rows
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return rows
        head = f"Compared with {src.label}." if src is not None else "No machine library found."
        lines = [f"T{r.number}: {r.status}" + (" · " + "; ".join(r.differences) if r.differences else "")
                 + f"\n    job: {r.job}" + (f"\n    library: {r.library}" if r.library else "") for r in rows]
        QMessageBox.information(self, "Compare T numbers",
                                head + "\n\n" + ("\n".join(lines) or "No tools in this job.")
                                + "\n\nAdvisory: generation is not blocked; offsets stay in the controller.")
        return rows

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

    def _ask_pending(self, items) -> str:
        """Generate found entries kept locally: correct them or revert them.
        Returns "correct" or "revert" (tests replace this)."""
        names = "; ".join(d for _w, d in items[:3])
        box = QMessageBox(QMessageBox.Warning, "Unfinished entries",
                          f"{len(items)} entr{'y is' if len(items) == 1 else 'ies are'} incomplete and not part "
                          f"of the job yet ({names}). The preview shows the last valid values.", parent=self)
        fix = box.addButton("Correct it", QMessageBox.AcceptRole)
        box.addButton("Revert and generate", QMessageBox.DestructiveRole)
        box.setDefaultButton(fix)
        box.exec_()
        return "correct" if box.clickedButton() is fix else "revert"

    def _resolve_pending(self) -> bool:
        """R1: on Generate, commit outstanding edits; focus or revert the
        incomplete ones. False = the operator chose to correct first."""
        self.form.flush_pending()
        items = self.form.pending_items()
        if not items:
            return True
        if self._ask_pending(items) == "correct":
            self.form.focus_pending()
            self.notify("Finish or clear the highlighted entry, then Generate again", 6000, "warn")
            return False
        self.form.revert_pending()
        return True

    def _poll_pending(self) -> None:
        n = len(self.form.pending_items())
        if n != self._pending_n:
            self._pending_n = n
            self._update_chrome()

    def generate(self, want_post: bool = True) -> Optional[api.GenerateResult]:
        if want_post and not self._resolve_pending():
            return self.result if self.result_rev == self.doc.job.revision else None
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
        self.form.set_cycle_results({o.op_id: o.stats["cycle_result"] for o in getattr(res.plan, "ops", [])
                                     if "cycle_result" in (getattr(o, "stats", None) or {})})
        self.form.plan_updated()                  # R9: thread form entry check follows the plan
        self.view.set_data(job, res.plan, None)
        self._show_section_for(self.sel[1] if self.sel[0] == "op" else None)
        self._show_findings(res)
        self._setup_playback(res.plan)
        self._update_chrome()
        if want_post:
            self.review.set_result(res, job, self._profile(), self.findings.review_findings)
            self._sheet_src = (res, copy.deepcopy(job))
            self._update_sheet()
            if res.post is not None:
                # R1: a blocked post is shown as a labelled draft, never as the program
                self.post_rev = job.revision
                self.ngc.set_result(res.post, draft=res.draft, decision=res.decision)
                self.drawer.show_tab(self.findings if res.draft else self.ngc)
            else:
                note = "; ".join(self._notes()) or "No program"
                if res.decision is not None:
                    note = res.decision.summary() + (f" · {note}" if self._notes() else "")
                self.ngc.set_result(None, note=note)
                self.drawer.show_tab(self.findings)       # a blocked output needs attention
        self._update_drawer_summary()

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
        self._update_drawer_summary()

    def save_and_generate(self) -> None:
        """Save the editable job (always allowed, even while output is
        blocked), then write the ``.ngc`` only if the one output decision for
        this revision says ready (R1)."""
        if not self.file_save():
            return
        res = self.generate(want_post=True)
        ngc = self.doc.path.with_suffix(".ngc")
        if res is None or not res.can_write:
            self._not_written(res, ngc, f"Saved {self.doc.path.name}.")
            return
        if self._write_program(ngc, res):
            self.notify(f"Saved {self.doc.path.name} and {ngc.name}", 8000, "ok")

    def export_ngc(self) -> None:
        job = self.doc.job
        res = self.result
        if res is None or res.decision is None or res.post is None or not res.decision.matches(
                job, self._profile()) or self.post_rev != job.revision:
            res = self.generate(want_post=True)
        start = self.doc.path.with_suffix(".ngc") if self.doc.path else Path("program.ngc")
        if res is None or not res.can_write:
            self._not_written(res, start, "")
            QMessageBox.information(self, "Export NGC", self._blocked_text(res, start))
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export NGC", str(start), "NGC (*.ngc *.nc *.tap)")
        if path:
            self._write_program(Path(path), res)

    def _blocked_text(self, res, path: Path) -> str:
        from convlathe.output import existing_program
        d = getattr(res, "decision", None)
        msg = (d.summary() if d is not None else "No program") + ". See Findings."
        old = existing_program(path)
        if old is not None:
            rev = old.get("revision")
            same = rev == self.doc.job.revision
            msg += (f" {path.name} on disk is from revision {rev}" if rev is not None
                    else f" {path.name} on disk is from an unknown revision")
            msg += " (current)." if same else f"; the job is at revision {self.doc.job.revision}."
        return msg

    def _not_written(self, res, path: Path, prefix: str) -> None:
        self.notify((prefix + " Program not written: " if prefix else "Program not written: ")
                    + self._blocked_text(res, path), 10000, "warn")

    def _write_program(self, path: Path, res) -> bool:
        from convlathe.output import OutputRefused, WriteFailed, write_ngc
        q = self.overwrite_question(path)
        if q:
            from .op_header import confirm
            if not confirm(self, "Replace program", q):
                return False
        try:
            res.decision = write_ngc(res.decision, res.post.text, path, job=self.doc.job,
                                     profile=self._profile())
        except (OutputRefused, WriteFailed) as exc:
            QMessageBox.warning(self, "NGC not written", str(exc))
            self.notify(str(exc), 10000, "error")
            return False
        self.review.set_result(res, self.doc.job, self._profile(), self.findings.review_findings)
        self._remember_written(path)
        if self._sheet_src is not None and self._sheet_src[0] is res:
            self._update_sheet()
        return True

    @staticmethod
    def _mtime(path) -> Optional[float]:
        try:
            return Path(path).stat().st_mtime
        except OSError:
            return None

    WRITTEN_KEY = "written_programs"
    WRITTEN_MAX = 200

    def _load_written(self) -> dict:
        """Destinations this program wrote, with the file time after the
        write, kept across sessions so an unchanged known destination stays
        frictionless after a restart (R8-Q3)."""
        import json
        try:
            d = json.loads(self.settings.value(self.WRITTEN_KEY, "{}", type=str) or "{}")
            return {str(k): (float(v) if v is not None else None) for k, v in d.items()} \
                if isinstance(d, dict) else {}
        except (TypeError, ValueError):
            return {}

    def _remember_written(self, path) -> None:
        import json
        key = str(Path(path).resolve())
        self._written_mtime.pop(key, None)
        self._written_mtime[key] = self._mtime(path)          # most recent last
        while len(self._written_mtime) > self.WRITTEN_MAX:
            self._written_mtime.pop(next(iter(self._written_mtime)))
        self.settings.setValue(self.WRITTEN_KEY, json.dumps(self._written_mtime))

    def overwrite_question(self, path: Path) -> str:
        """R8-Q3 (§3 G): '' for routine regeneration of a known destination
        that is unchanged since this program wrote it (frictionless). Asks
        before replacing a file changed outside since then, and before the
        first replacement of any existing file this program did not write,
        even when its name matches the job's."""
        from convlathe.output import existing_program
        old = existing_program(path)
        if old is None:
            return ""
        key = str(Path(path).resolve())
        if key in self._written_mtime:
            if self._written_mtime[key] is None or old["mtime"] != self._written_mtime[key]:
                return f"{path.name} was changed outside this program since it was written. Replace it?"
            return ""
        mine = self.doc.path is not None and Path(path).stem == self.doc.path.stem
        if not mine:
            return f"{path.name} looks like another job's program. Replace it?"
        said = (f" It says job revision {old['revision']}, machine {old['machine']}." if old.get("revision")
                is not None else " It has no program header from this application.")
        return (f"{path.name} already exists and was not written by this program on this computer."
                + said + " Replace it?")

    def _update_sheet(self) -> None:
        if self._sheet_src is None:
            self.sheet.set_result(None, None, None)
            return
        res, job = self._sheet_src
        try:
            from .tool_editor import machine_library
            src = machine_library(self.settings, job.machine or "industry-zx")
        except Exception:
            src = None
        self.sheet.set_result(res, job, self._profile(), res.findings, src, self.doc.path,
                              current_revision=self.doc.job.revision)

    # ---- playback -------------------------------------------------------------
    def _setup_playback(self, plan) -> None:
        """Slider positions are spans of the one execution sequence (preview PR A):
        first approach, native cycle children and the final park included."""
        seq = self.view.sequence if self.view.plan is plan else None
        if seq is None:
            from ..preview import sequence as pseq
            seq = pseq.build(plan, self.doc.job, self._profile())
        same = self._seq is not None and seq is self._seq
        if not same:
            self.play_btn.setChecked(False)          # a replaced plan stops the clock
            self._seq = seq
            self._play_cur = None
            self._player = Player(seq, speed=self.speed_slider.value())
            self._reset_stock()
        n = len(seq.spans)
        self.slider.blockSignals(True)
        self.slider.setEnabled(bool(n))
        self.step_back_btn.setEnabled(bool(n))
        self.step_fwd_btn.setEnabled(bool(n))
        self.slider.setRange(0, max(0, n - 1))
        if not same:
            self.slider.setValue(0)
        self.slider.blockSignals(False)
        if not same:
            self.view.set_playback(None)
            self.play_label.setText(f"{n} moves" if n else "No moves")

    def _slider(self, pos: int) -> None:
        self._seek(pos, 1.0)

    def _seek(self, span: Optional[int], fraction: float = 1.0, from_player: bool = False) -> None:
        """Move the one playback cursor. Works even when the slider value does
        not change (explicit seeks to span 0)."""
        seq = self._seq
        if not from_player and self._player is not None and span is not None and seq is not None and seq.spans:
            self._player.seek_span(min(max(int(span), 0), len(seq.spans) - 1), fraction)
        if seq is None or not seq.spans or self.result is None:
            return
        if span is None:                          # back to the overview
            self._play_cur = None
            if self._player is not None:
                self._player.pause()
                self._player.started, self._player.t = False, 0.0
            self.view.set_playback(None)
            self.readout_row.set_tool_point("Tool —")
            self.readout_row.set_paused("")
            self._leave_progressive()
            return
        span = min(max(int(span), 0), len(seq.spans) - 1)
        prev = self._play_cur
        self._play_cur = (span, fraction)
        if self.slider.value() != span:
            self.slider.blockSignals(True)
            self.slider.setValue(span)
            self.slider.blockSignals(False)
        sp = seq.spans[span]
        self.view.set_playback(span, fraction)
        if prev is None or seq.spans[prev[0]].parent_id != sp.parent_id:
            cyc = seq.cycle_parents.get(sp.parent_id) if sp.parent_id else None
            if self.post_rev == self.doc.job.revision:   # R1: ids of another revision may collide
                self.ngc.show_move(sp.parent_id, cycle=cyc)
            else:
                self.ngc.show_move(None)
        u = self.units
        p = sp.point_at(fraction)
        dec = 4 if u is Units.INCH else 3           # §F 2: one precision for pointer and tool
        what = f"{sp.kind.value}/{sp.purpose.value}"
        if sp.cycle:
            what = f"{sp.cycle} " + (f"start {sp.thread_start + 1} " if sp.thread_start is not None else "") \
                + (f"{'pass' if sp.cycle == 'G76' else 'peck'} {sp.stroke}" if sp.stroke else sp.kind.value) \
                + " (predicted)"
        tno = f"T{sp.tool}" if sp.tool is not None else "T—"
        note = f"  · {self.view.tool_note}" if self.view.tool_note else ""
        point = "tip" if sp.ref == "tip" else "nose centre"
        self.readout_row.set_tool_point(
            f"{tno}  Z {from_internal(p[0], Kind.AXIAL, u):.{dec}f}  "
            f"Ø {from_internal(2 * p[1], Kind.DIAMETER, u):.{dec}f} {u.value}",
            f"Tool controlled point ({point}) at the playback position")
        self.play_label.setText(f"{span + 1}/{len(seq.spans)}  {what}{note}")
        self.play_label.setToolTip(f"move {sp.move_id}" if sp.move_id else "")
        if sp.op_id and (prev is None or seq.spans[prev[0]].op_id != sp.op_id):
            self._show_section_for(sp.op_id)
        self._request_stock()

    # ---- progressive stock (Preview E) ------------------------------------------
    def _progressive_active(self) -> bool:
        return (self.progressive_action.isChecked() and self._play_cur is not None
                and self.result is not None and self.result.plan is not None
                and bool(getattr(self.result.plan, "incoming", None)))

    def _progressive_toggled(self, on: bool) -> None:
        self.settings.setValue("progressive_stock", bool(on))
        if on:
            self._request_stock()
            self._schedule_refine(now=True)
        else:
            self._leave_progressive()

    def _reset_stock(self) -> None:
        """A replaced plan: stop replays and forget their checkpoints."""
        self.stock_worker.cancel()
        self.fine_stock_worker.cancel()
        self._stock_replays.clear()
        self._stock_job = None
        self._stock_shown = None

    def _leave_progressive(self) -> None:
        """Back to the labelled stage stock (overview, or progressive turned off)."""
        self.stock_worker.cancel()
        self.fine_stock_worker.cancel()
        if self._stock_shown is not None or (self.view.refined is not None and len(self.view.refined) > 3):
            op = self.sel[1] if self.sel[0] == "op" else None
            if self._play_cur is not None and self._seq is not None:
                # still playing: the operation under the cursor
                op = self._seq.spans[self._play_cur[0]].op_id or (self._stage[3] if self._stage else op)
            self._stage = None
            self._stock_shown = None
            self._show_section_for(op)
        elif self._stage is not None:
            self.view.set_stock_note(self._stock_label)
        self._stock_shown = None

    def _replay(self, window=None, dz=None):
        """StockReplay for the shown plan, cached per resolution (bounded)."""
        from ..preview.stock import StockReplay
        plan = self.result.plan
        key = (self.result_rev, id(plan), window, dz)
        r = self._stock_replays.get(key)
        if r is None:
            if self._stock_job is None:
                self._stock_job = self.doc.job.clone()
                self._stock_job.revision = self.doc.job.revision
            r = StockReplay(self._stock_job, plan, self._seq, window=window, dz=dz)
            self._stock_replays[key] = r
            while len(self._stock_replays) > 3:          # base + the last inspection windows
                self._stock_replays.popitem(last=False)
        else:
            self._stock_replays.move_to_end(key)
        return r

    def _stock_job_fn(self, replay, span, frac, stage, after_fn, r_cap):
        """Worker job: stock at the cursor plus its zones and traced loops."""
        from ..geometry.part import part_zones
        job = self._stock_job

        def fn(cancel):
            snap = replay.state(span, frac, cancel)
            after = after_fn(cancel)
            zones = part_zones(job, snap.section, snap.section, after, stage[2])
            return snap, zones, zones.loops(r_cap), r_cap
        return fn

    def _request_stock(self) -> None:
        """Ask for the stock at the playback cursor (base resolution). Results
        arrive in order; the stock and its label change together."""
        if not self._progressive_active() or self._stage is None or self._seq is None:
            return
        span, frac = self._play_cur
        plan = self.result.plan
        key = ("base", self.result_rev, id(plan), self._stage, span, round(float(frac), 6))
        if key == self._stock_shown:
            return
        self.refiner.cancel()               # stage refinement never paints over progressive stock
        self._refine_key = None
        refined = self.view.refined
        if refined is not None and (len(refined) < 4 or refined[3] != key[3:]):
            # the inspection layer shows another position: drop it
            self.view.update_stock(refined=None, refine_note="")
            self._set_refined(None, "")
        self._schedule_refine()             # debounced: the fine layer follows once paused
        replay = self._replay()
        stage = self._stage
        after_sec = self._stage_section(stage[1]) if stage[1] != stage[0] else None
        self.stock_worker.request(key, self._stock_job_fn(replay, span, frac, stage,
                                                          lambda _c: after_sec, self.view._r_cap()))
        self.view.set_stock_note(self._stock_label + " · updating…")

    def _request_fine_stock(self, win, dz, z0, z1) -> None:
        span, frac = self._play_cur
        plan = self.result.plan
        cur = self.view.refined
        pos = (self._stage, span, round(float(frac), 6))
        if cur is not None and len(cur) > 3 and cur[3] == pos and cur[2] <= dz \
                and cur[1][0] <= z0 and cur[1][1] >= z1:
            return
        replay = self._replay(win, dz)
        key = ("fine", self.result_rev, id(plan), self._stage, span, round(float(frac), 6), win, dz)
        self.readout_row.section_label.setText(f"refining {dz:g} mm…")
        self.fine_stock_worker.request(key, self._stock_job_fn(
            replay, span, frac, self._stage, lambda c: replay.block_after(span, c), self.view._r_cap()))

    def _on_stocked(self, r) -> None:
        from ..preview.stock import stock_label
        key = r.key
        plan = self.result.plan if self.result else None
        if not self._progressive_active() or plan is None or key[1:4] != (self.result_rev, id(plan), self._stage):
            return                      # stale: replanned, another operation, or playback left
        if r.error or r.section is None:
            if r.error:
                self.notify(f"Stock replay failed: {r.error}", 8000, "warn")
            return
        snap, zones, loops, r_cap = r.section
        self.view.prime_loops(zones, r_cap, loops)
        label = stock_label(snap)
        if key[0] == "base":
            self._stock_shown = key
            self._stock_label = label
            current = (snap.span, round(snap.fraction, 6)) == (self._play_cur[0], round(float(self._play_cur[1]), 6))
            note = label if current else label + " · updating…"
            self.view.update_stock(zones=zones, note=note)
            return
        win, dz = key[6], key[7]
        if (key[3], key[4], key[5]) != (self._stage, self._play_cur[0], round(float(self._play_cur[1]), 6)):
            return                      # the cursor moved on: refined again when paused
        self.view.section = snap.section
        self.readout_row.section_label.setText(f"section {dz:g} mm")
        self.view.update_stock(refined=(zones, win, dz, (key[3], key[4], key[5])),
                               refine_note=f"section {dz:g} mm")

    def _thread_mode_changed(self, mode: str) -> None:
        a = self.thread_mode_actions.get(mode)
        if a is not None:
            a.setChecked(True)
        self.settings.setValue("thread_display", mode)

    def _set_play_speed(self, percent: int) -> None:
        if getattr(self, "_player", None) is not None:
            self._player.set_speed(percent)          # rebase: the tool stays put
        self.settings.setValue("playback_pct", int(percent))

    def _play_toggled(self, on: bool) -> None:
        if on:
            self.readout_row.set_paused("")
        p = self._player
        if on and p is not None and self._seq is not None and self._seq.spans:
            if self._play_cur is not None and not p.started:
                p.seek_span(*self._play_cur)
            p.play()
            self._play_timer.start()
        else:
            if p is not None:
                p.pause()
            self._play_timer.stop()
            if on:
                self.play_btn.setChecked(False)

    def _play_step(self) -> None:
        """Frame tick: distance-based preview time (PR C). Stops exactly at tool
        changes and programmed stops, and at the end."""
        p = self._player
        if p is None or self._seq is None or not self._seq.spans:
            self.play_btn.setChecked(False)
            return
        if not p.playing and not p.started:      # direct call from the overview
            p.play()
        before = self._seq.spans[self._play_cur[0]].tool if self._play_cur else None
        events = p.tick()
        span, frac = p.position()
        self._seek(span, frac, from_player=True)
        if not p.playing:
            self.play_btn.setChecked(False)
            stop = next((e for e in reversed(events) if e.stops), None)
            if stop is not None:
                # §F 3: the stop reason beside Play until resumed
                out = f"T{before} → " if before is not None and before != stop.tool else ""
                what = {"tool_change": f"Change {out}T{stop.tool}", "first_tool": f"First tool T{stop.tool}",
                        "stop": "Program stop (M0)", "optional_stop": "Optional stop (M1)",
                        "inspection": "Inspection stop"}
                self.readout_row.set_paused("Paused · " + what.get(stop.type, stop.type.replace("_", " ")))

    def step_move(self, delta: int) -> None:
        """Single step: pause playback and visit exact motion boundaries
        (cycle children included). From the overview, Forward shows move 1."""
        from ..preview import sequence as pseq
        seq = self._seq
        if seq is None or not seq.spans:
            return
        self.play_btn.setChecked(False)
        self.readout_row.set_paused("")
        cur = pseq.Cursor(*self._play_cur) if self._play_cur else pseq.Cursor(None)
        nxt = pseq.step(seq, cur, delta)
        self._seek(nxt.span, nxt.fraction)

    def _ngc_line(self, move_ids) -> None:
        seq = self._seq
        if not self.result or seq is None:
            return
        if self.post_rev != self.doc.job.revision:
            # R1: an old line and a new pass can share an id; no cross-highlight
            if move_ids:
                self.notify("This NGC is from a previous revision. Generate (F5) to link it again.", 5000, "warn")
            return
        for mid in move_ids:
            i = seq.first_span_of(mid)
            if i is not None:
                self._seek(i)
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
        draft = self.quick.has_draft()
        if not self.doc.dirty:
            if draft:     # R1: warn before leaving unfinished entry behind
                r = QMessageBox.question(self, "Unfinished entry",
                                         "Quick entry has values that were not added to the job. "
                                         "Discard them?", QMessageBox.Discard | QMessageBox.Cancel,
                                         QMessageBox.Cancel)
                return r == QMessageBox.Discard
            return True
        r = QMessageBox.question(self, "Unsaved changes", "Save changes to the current job?"
                                 + ("\nQuick entry values not yet added will be cleared." if draft else ""),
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

    def open_templates(self, choice=None) -> None:
        """Templates picker (start card and File menu): example jobs and the OD
        thread templates. The new job is unsaved; templates are never changed."""
        if choice is None:
            from .templates_dialog import TemplatesDialog
            dlg = TemplatesDialog(self._templates_dir(), self)
            if not dlg.exec_():
                return
            choice = dlg.choice()
        if not choice or not self._confirm_discard():
            return
        kind, value = choice
        try:
            if kind == "thread":
                from .. import thread_templates as tt
                e = tt.entry(value)
                job = tt.build(value, machine=self.doc.job.machine or "industry-zx")
            else:
                import json
                from ..model.document import Job
                e = None
                with open(value, encoding="utf-8") as fh:
                    job = Job.from_dict(json.load(fh))
        except Exception as exc:
            QMessageBox.critical(self, "Template", f"Could not open {value}:\n{exc}")
            return
        self.doc.new(job)                 # a copy: saving never overwrites the template
        self._reset_after_load()
        if e is not None and not e.verified:
            self.notify(f"{e.designation}: provisional data - {e.note}", 10000)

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
        self.quick.clear_draft()             # R1: the draft belonged to the replaced job
        self.result, self.post_rev = None, -1
        self.ngc.set_result(None)
        self.review.set_result(None, None, None)
        self._sheet_src = None
        self.sheet.set_result(None, None, None)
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
        self.notify(f"Saved {self.doc.path}", 5000, "ok")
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

    # ---- window state and space budget (rev 5 §2) ------------------------------------
    def _layout_key(self) -> str:
        scr = self.screen() if hasattr(self, "screen") else None
        g = scr.availableGeometry() if scr else None
        return f"layout/{g.width()}x{g.height()}" if g else "layout/default"

    def _available(self):
        scr = self.screen() if hasattr(self, "screen") else None
        g = scr.availableGeometry() if scr else None
        return (g.width(), g.height()) if g else (1920, 1040)

    def space_budget(self, width: int = None, height: int = None) -> "space.Budget":
        aw, ah = self._available()
        ratio = theme.scale().label / theme.TYPE_SCALES["standard"].label
        return space.budget(width or aw, height or ah, ratio)

    def apply_budget(self, width: int = None, height: int = None) -> "space.Budget":
        """Size the window and panels for the available area (or a given one)."""
        b = self.space_budget(width, height)
        aw, ah = self._available()
        if width is None and height is None:
            self.resize(min(aw, b.width), min(ah, b.height))
        self.tree_action.blockSignals(True)
        self.tree_action.setChecked(b.tree_visible)
        self.tree_action.blockSignals(False)
        self.tree.setVisible(b.tree_visible)
        self.hsplit.setSizes([b.tree, b.centre, b.inspector])
        self._drawer_h = b.drawer if b.drawer_open else self._drawer_h
        self.drawer.set_open(b.drawer_open)
        self._fit_drawer()
        return b

    def reset_layout(self) -> None:
        """View ▸ Layout ▸ Reset layout: forget this screen's saved splitters
        and apply the space budget."""
        key = self._layout_key()
        self._auto_tree = True
        for k in ("geometry", "split_h", "split_v", "drawer_open"):
            self.settings.remove(f"{key}/{k}")
        if self.focus_action.isChecked():
            self.focus_action.setChecked(False)
        self.apply_budget()

    def focus_preview(self, on: bool) -> None:
        """Hide tree, inspector and drawer; toggling again restores exactly."""
        if on:
            self._focus_saved = (self.hsplit.saveState(), self.vsplit.saveState(), self.tree.isVisible(),
                                 self.drawer.is_open())
            self.tree.hide()
            self.inspector.hide()
            self.drawer.set_open(False)
        else:
            self.inspector.show()
            if self._focus_saved is not None:
                h, v, tree_on, drawer_on = self._focus_saved
                self.tree.setVisible(tree_on)
                self.hsplit.restoreState(h)
                self.drawer.set_open(drawer_on)
                self.vsplit.restoreState(v)
            self._focus_saved = None

    def _show_tree(self, on: bool) -> None:
        self.tree.setVisible(bool(on))
        if on and self.hsplit.sizes()[0] < space.TREE_MIN:
            sz = self.hsplit.sizes()
            take = space.TREE_MIN + 20
            self.hsplit.setSizes([take, max(sz[1] - take, 200), sz[2]])

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        # below 1280 px the tree is revealed on demand; wider windows show it,
        # unless the operator chose otherwise (View ▸ Layout ▸ Job tree)
        if getattr(self, "_auto_tree", False) and not self.focus_action.isChecked():
            want = self.width() >= space.TABLE[-1][0]
            if want != self.tree.isVisibleTo(self):
                self.tree_action.blockSignals(True)
                self.tree_action.setChecked(want)
                self.tree_action.blockSignals(False)
                self._show_tree(want)
        self._fit_drawer_later()

    def _fit_drawer_later(self) -> None:
        if not self.drawer.is_open():
            QTimer.singleShot(0, self._fit_drawer)

    def _drawer_opened(self, on: bool) -> None:
        if hasattr(self, "drawer_action"):
            self.drawer_action.blockSignals(True)
            self.drawer_action.setChecked(on)
            self.drawer_action.blockSignals(False)
        if not on and hasattr(self, "vsplit"):
            sz = self.vsplit.sizes()
            if len(sz) == 2 and sz[1] > space.SUMMARY_H + 20:
                self._drawer_h = sz[1]
        self._fit_drawer()

    def _fit_drawer(self) -> None:
        if not hasattr(self, "vsplit"):
            return
        total = sum(self.vsplit.sizes()) or self.vsplit.height()
        if total <= 0:
            return
        want = self._drawer_h if self.drawer.is_open() else space.SUMMARY_H
        # short windows: never squeeze the section below CANVAS_MIN_H for the drawer
        want = min(want, max(space.SUMMARY_H, total - space.CANVAS_MIN_H)) if self.drawer.is_open() else want
        self.vsplit.setSizes([max(total - want, 1), want])

    def _drawer_summary_clicked(self) -> None:
        f = self.findings.top_blocker()
        if f is not None:
            self._focus_finding(f)
        if not self.drawer.is_open():
            self.drawer.show_tab(self.findings)

    def _update_drawer_summary(self) -> None:
        """One status line: the highest unresolved blocker stays visible with
        the drawer shut (rev 5 F1)."""
        f = self.findings.top_blocker()
        c = self.findings.counts()
        tail = " · ".join(f"{c[k]} {k}" for k in ("refuse", "acknowledge", "warning") if c.get(k))
        if f is not None:
            op = self.doc.job.operation(f.op_id) if f.op_id else None
            sev = f.severity.value
            glyph = {"refuse": "✖", "acknowledge": "◆", "warning": "▲"}.get(sev, "•")
            text = f"{glyph} {f.message}" + (f" — {op.name}" if op is not None and op.name else "")
            self.drawer.set_summary(text + (f"   ({tail})" if tail else ""),
                                    "error" if sev in ("refuse", "acknowledge") else "warn")
        else:
            self.drawer.set_summary(self.findings.status.text() or "No findings")

    def _legend_layer(self, key: str, on: bool) -> None:
        a = self.layer_actions.get(key)
        if a is not None:
            a.blockSignals(True)
            a.setChecked(on)
            a.blockSignals(False)

    def set_type_scale(self, name: str) -> None:
        app = QApplication.instance()
        theme.set_scale(name)
        if app is not None:
            theme.apply(app, theme.current().name)
        self.settings.setValue("type_scale", theme.scale().name)
        if name in self.scale_actions:
            self.scale_actions[name].setChecked(True)
        for f in (self.readout_row.readout, self.readout_row.tool_field):
            f.setFont(theme.mono_font())
        self.readout_row._size_fields()
        self.view.viewport().update()

    def _restore_layout(self) -> None:
        key = self._layout_key()
        geo = self.settings.value(key + "/geometry")
        if not isinstance(geo, QByteArray):
            self.apply_budget()           # first run on this screen: the space budget
            return
        self.restoreGeometry(geo)
        for name, sp in (("h", self.hsplit), ("v", self.vsplit)):
            st = self.settings.value(f"{key}/split_{name}")
            if isinstance(st, QByteArray):
                sp.restoreState(st)
        drawer_on = self.settings.value(key + "/drawer_open", False, type=bool)
        if drawer_on:
            self._drawer_h = max(self.vsplit.sizes()[1], 120)
        self.drawer.set_open(drawer_on)

    def closeEvent(self, ev) -> None:
        if not self._confirm_discard():
            ev.ignore()
            return
        if self.focus_action.isChecked():
            self.focus_action.setChecked(False)          # save the real layout, not the focus view
        key = self._layout_key()
        self.settings.setValue(key + "/geometry", self.saveGeometry())
        self.settings.setValue(key + "/split_h", self.hsplit.saveState())
        self.settings.setValue(key + "/split_v", self.vsplit.saveState())
        self.settings.setValue(key + "/drawer_open", self.drawer.is_open())

        if self._regen is not None:
            self._regen.cancel()          # drop in-flight results; the window is going away
        ev.accept()
