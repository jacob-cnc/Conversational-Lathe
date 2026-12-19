"""One palette for the whole workspace (UX20).

Dark charcoal is the default, light is optional (View ▸ Theme). Widgets get
a Fusion ``QPalette`` plus one style sheet built from the same tokens; the
section viewer and the F12 overlay read their colours from :func:`current`,
so the drawing and the forms always agree. Toolpath colours keep their shop
meaning in both themes (feed green, rapid red dashed, entry blue, link
orange) and are paired with line styles so colour is never the only cue.

Fonts are the platform UI fonts with fallbacks (Segoe UI on Windows, Inter
or Cantarell/DejaVu Sans on Linux); numbers use tabular monospace
(Cascadia Mono/Consolas, DejaVu Sans Mono). No font or icon files are
bundled, so there is nothing to license.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict

UI_FONTS = ["Segoe UI", "Inter", "Cantarell", "Noto Sans", "DejaVu Sans", "Sans Serif"]
MONO_FONTS = ["Cascadia Mono", "Consolas", "JetBrains Mono", "DejaVu Sans Mono", "Monospace"]


@dataclass(frozen=True)
class Theme:
    name: str
    # surfaces
    window: str
    panel: str
    raised: str
    input: str
    border: str
    # text
    text: str
    muted: str
    faint: str
    # accent
    accent: str
    accent_text: str
    accent_soft: str
    # status
    ok: str
    warn: str
    error: str
    info: str
    # viewer
    view_bg: str
    grid: str
    grid_major: str
    axis: str
    label: str
    part_fill: str
    part_edge: str
    stock_fill: str
    allowance_fill: str
    residual_fill: str
    overcut_fill: str
    unknown_hatch: str
    feature: str
    feature_sel: str
    mirror_alpha: int
    paths: Dict[str, str] = field(default_factory=dict)
    rapid: str = "#ef4444"


_PATHS_DARK = {"approach": "#a78bfa", "entry": "#38bdf8", "cut": "#22c55e", "link": "#f59e0b",
               "exit": "#22d3ee", "retract": "#f59e0b", "transfer": "#94a3b8", "park": "#94a3b8",
               "tool_change": "#94a3b8", "setup": "#94a3b8", "event": "#64748b"}
_PATHS_LIGHT = {"approach": "#7c3aed", "entry": "#0284c7", "cut": "#15803d", "link": "#d97706",
                "exit": "#0891b2", "retract": "#d97706", "transfer": "#64748b", "park": "#64748b",
                "tool_change": "#64748b", "setup": "#64748b", "event": "#475569"}

DARK = Theme(
    name="dark",
    window="#16181d", panel="#1d2027", raised="#262a33", input="#12141a", border="#323844",
    text="#e6e9ef", muted="#9aa3b2", faint="#5d6677",
    accent="#3b82f6", accent_text="#ffffff", accent_soft="#1e3a5f",
    ok="#22c55e", warn="#f59e0b", error="#ef4444", info="#60a5fa",
    view_bg="#111318", grid="#1f232b", grid_major="#2a2f39", axis="#64748b", label="#8b95a7",
    part_fill="#5b7da6", part_edge="#a8c5ea", stock_fill="#59657a", allowance_fill="#c2913a",
    residual_fill="#8a6bc2", overcut_fill="#ef4444", unknown_hatch="#4b5363",
    feature="#e6e9ef", feature_sel="#60a5fa", mirror_alpha=70,
    paths=_PATHS_DARK, rapid="#ef4444",
)

LIGHT = Theme(
    name="light",
    window="#f3f5f8", panel="#ffffff", raised="#eef1f5", input="#ffffff", border="#d4dae3",
    text="#111827", muted="#556070", faint="#9aa3b2",
    accent="#2563eb", accent_text="#ffffff", accent_soft="#dbe7fd",
    ok="#15803d", warn="#b45309", error="#b91c1c", info="#2563eb",
    view_bg="#fbfcfd", grid="#edf0f4", grid_major="#dde2ea", axis="#64748b", label="#556070",
    part_fill="#7b9cc4", part_edge="#1e3a5f", stock_fill="#c9d2de", allowance_fill="#e0b25c",
    residual_fill="#a78bda", overcut_fill="#dc2626", unknown_hatch="#c3cad5",
    feature="#111827", feature_sel="#2563eb", mirror_alpha=60,
    paths=_PATHS_LIGHT, rapid="#dc2626",
)

THEMES = {"dark": DARK, "light": LIGHT}


@dataclass(frozen=True)
class TypeScale:
    """Desktop type scale (rev 5 §2 Type): labels, tabular numerals for live
    values, plot text and titles, in points."""
    name: str
    label: float
    numeral: float
    plot: float
    title: float


TYPE_SCALES = {"standard": TypeScale("standard", 10.0, 11.0, 9.0, 13.0),
               "larger": TypeScale("larger", 11.0, 12.0, 10.0, 14.5)}
_current = {"theme": DARK, "scale": TYPE_SCALES["standard"]}


def scale() -> TypeScale:
    return _current["scale"]


def set_scale(name: str) -> TypeScale:
    _current["scale"] = TYPE_SCALES.get(name, TYPE_SCALES["standard"])
    return _current["scale"]


def current() -> Theme:
    return _current["theme"]


def set_current(name: str) -> Theme:
    _current["theme"] = THEMES.get(name, DARK)
    return _current["theme"]


def stylesheet(t: Theme, ts: "TypeScale" = None) -> str:
    ts = ts or scale()
    return f"""
* {{ outline: 0; }}
QWidget {{ color: {t.text}; font-size: {ts.label:g}pt; }}
QMainWindow, QDialog {{ background: {t.window}; }}
QMenuBar {{ background: {t.window}; border-bottom: 1px solid {t.border}; }}
QMenuBar::item {{ padding: 4px 10px; background: transparent; }}
QMenuBar::item:selected {{ background: {t.raised}; border-radius: 4px; }}
QMenu {{ background: {t.panel}; border: 1px solid {t.border}; padding: 4px; }}
QMenu::item {{ padding: 5px 22px 5px 14px; border-radius: 4px; }}
QMenu::item:selected {{ background: {t.accent_soft}; }}
QMenu::separator {{ height: 1px; background: {t.border}; margin: 4px 6px; }}
QToolBar {{ background: {t.window}; border: none; border-bottom: 1px solid {t.border}; padding: 4px 6px; spacing: 4px; }}
QToolBar QToolButton {{ padding: 5px 10px; border-radius: 6px; background: transparent; }}
QToolBar QToolButton:hover {{ background: {t.raised}; }}
QToolBar QToolButton:checked {{ background: {t.accent_soft}; color: {t.text}; }}
QToolBar::separator {{ width: 1px; background: {t.border}; margin: 4px 6px; }}
QSplitter::handle {{ background: {t.window}; }}
QSplitter::handle:hover {{ background: {t.accent_soft}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: {t.panel}; border: none; }}
QTreeWidget, QListWidget, QTableWidget, QPlainTextEdit, QTextEdit {{
    background: {t.panel}; border: 1px solid {t.border}; border-radius: 6px;
    alternate-background-color: {t.raised}; selection-background-color: {t.accent_soft};
    selection-color: {t.text}; }}
QTreeView::item, QListView::item {{ padding: 3px 2px; }}
QTreeView::item:selected, QListView::item:selected {{ background: {t.accent_soft}; color: {t.text}; }}
QHeaderView::section {{ background: {t.raised}; color: {t.muted}; border: none;
    border-bottom: 1px solid {t.border}; padding: 4px 6px; font-weight: 600; }}
QTableCornerButton::section {{ background: {t.raised}; border: none; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {t.input}; border: 1px solid {t.border}; border-radius: 5px; padding: 4px 6px;
    selection-background-color: {t.accent}; }}
QLineEdit:focus, QComboBox:focus {{ border: 1px solid {t.accent}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: {t.faint}; background: {t.raised}; }}
QLineEdit[invalid="true"], QTableWidget[invalid="true"] {{ border: 1px solid {t.error}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: {t.panel}; border: 1px solid {t.border};
    selection-background-color: {t.accent_soft}; }}
QPushButton {{ background: {t.raised}; border: 1px solid {t.border}; border-radius: 6px; padding: 5px 12px; }}
QPushButton:hover {{ border-color: {t.accent}; }}
QPushButton:pressed {{ background: {t.accent_soft}; }}
QPushButton:disabled {{ color: {t.faint}; }}
QPushButton[primary="true"] {{ background: {t.accent}; color: {t.accent_text}; border: 1px solid {t.accent}; font-weight: 600; }}
QPushButton[primary="true"]:hover {{ background: {t.info}; }}
QPushButton[flat="true"] {{ background: transparent; border: none; color: {t.muted}; }}
QPushButton[step="true"] {{ background: transparent; border: none; border-bottom: 2px solid transparent;
    border-radius: 0; padding: 8px 14px; color: {t.muted}; font-weight: 600; }}
QPushButton[step="true"]:hover {{ color: {t.text}; }}
QPushButton[step="true"]:checked {{ color: {t.text}; border-bottom: 2px solid {t.accent}; }}
QGroupBox {{ border: 1px solid {t.border}; border-radius: 8px; margin-top: 14px; padding: 10px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {t.muted}; font-weight: 600; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {t.muted}; padding: 6px 14px; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {t.text}; border-bottom: 2px solid {t.accent}; }}
QSlider::groove:horizontal {{ height: 4px; background: {t.border}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 14px; margin: -6px 0; border-radius: 7px; background: {t.accent}; }}
QSlider::sub-page:horizontal {{ background: {t.accent}; border-radius: 2px; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {t.border}; border-radius: 4px; background: {t.input}; }}
QCheckBox::indicator:checked {{ background: {t.accent}; border-color: {t.accent}; }}
QToolTip {{ background: {t.raised}; color: {t.text}; border: 1px solid {t.border}; padding: 4px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle {{ background: {t.border}; border-radius: 4px; min-height: 24px; min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QLabel[role="title"] {{ font-size: {ts.title:g}pt; font-weight: 600; }}
QLabel[role="muted"] {{ color: {t.muted}; }}
QLabel[role="hint"] {{ color: {t.muted}; background: {t.raised}; border-radius: 6px; padding: 6px 8px; }}
QLabel[role="warn"] {{ color: {t.warn}; }}
QLabel[role="error"] {{ color: {t.error}; }}
QLabel[role="ok"] {{ color: {t.ok}; }}
QLabel[role="readout"] {{ font-family: "{MONO_FONTS[0]}", "{MONO_FONTS[1]}", "{MONO_FONTS[3]}", monospace;
    font-size: {ts.numeral:g}pt; color: {t.text}; }}
QPushButton[transport="true"] {{ min-height: 30px; padding: 2px 8px; font-size: {ts.numeral:g}pt; }}
QToolButton[transport="true"] {{ min-height: 30px; padding: 2px 8px; }}
QLabel[role="pause"] {{ color: {t.warn}; font-weight: 600; }}
QWidget#drawer_head {{ background: {t.window}; border-top: 1px solid {t.border}; }}
QLabel#plot_header {{ color: {t.muted}; background: {t.view_bg}; padding: 3px 10px; }}
QFrame[role="card"] {{ background: {t.panel}; border: 1px solid {t.border}; border-radius: 10px; }}
QFrame[role="toast"] {{ background: {t.raised}; border: 1px solid {t.border}; border-radius: 6px; }}
QWidget#stepbar {{ background: {t.window}; border-bottom: 1px solid {t.border}; }}
"""


def apply(app, name: str = "dark", type_scale: str = None) -> Theme:
    """Apply the theme to a QApplication (Fusion style, palette, style sheet,
    fonts). ``type_scale`` "standard" | "larger" (None keeps the current one)."""
    from PyQt5.QtGui import QColor, QFont, QFontDatabase, QPalette
    from PyQt5.QtWidgets import QStyleFactory
    t = set_current(name)
    if type_scale is not None:
        set_scale(type_scale)
    app.setStyle(QStyleFactory.create("Fusion"))
    pal = QPalette()
    roles = {QPalette.Window: t.window, QPalette.WindowText: t.text, QPalette.Base: t.panel,
             QPalette.AlternateBase: t.raised, QPalette.ToolTipBase: t.raised, QPalette.ToolTipText: t.text,
             QPalette.Text: t.text, QPalette.Button: t.raised, QPalette.ButtonText: t.text,
             QPalette.BrightText: t.error, QPalette.Highlight: t.accent,
             QPalette.HighlightedText: t.accent_text, QPalette.Link: t.accent,
             QPalette.PlaceholderText: t.faint}
    for role, col in roles.items():
        pal.setColor(role, QColor(col))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(t.faint))
    app.setPalette(pal)
    families = set(QFontDatabase().families())
    ui = next((f for f in UI_FONTS if f in families), None)
    if ui:
        f = QFont(ui)
        f.setPointSizeF(scale().label)
        app.setFont(f)
    app.setStyleSheet(stylesheet(t))
    return t


def mono_font(point_size: float = None):
    """Tabular numerals; default size = the type scale's numeral size."""
    from PyQt5.QtGui import QFont, QFontDatabase
    families = set(QFontDatabase().families())
    fam = next((f for f in MONO_FONTS if f in families), "Monospace")
    f = QFont(fam)
    f.setStyleHint(QFont.TypeWriter)
    f.setPointSizeF(point_size or scale().numeral)
    return f


def repolish(widget) -> None:
    """Re-apply the style sheet after changing a dynamic property."""
    st = widget.style()
    st.unpolish(widget)
    st.polish(widget)
    widget.update()
