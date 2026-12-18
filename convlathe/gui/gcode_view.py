"""G-code text view in the style of the Industry GUI's Edit tab.

Same per-code colours as Industry ``gui/edit_tab.py`` GCodeHighlighter (rapid
red, feed green, arcs cyan/purple, comp teal, offsets slate, M sage, words
amber, S pink, T orange, N grey, comments dim green italic), a line-number
gutter, and the same playback line highlight (#4a90d9 at alpha 100 with white
text). Lathe additions: threading G33/G76 and diameter/radius G7/G8 get their
own colours, and the lathe address words (J, P, Q, L, E, H, D) are amber with
the axis words. The colours are tuned for the dark theme; the light theme
darkens them so they stay readable on white.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from PyQt5.QtCore import QRect, QRegularExpression, QSize, Qt
from PyQt5.QtGui import QColor, QFont, QPainter, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PyQt5.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from . import theme

# (pattern, colour, bold, italic) in priority order: later rules overwrite earlier ones
_GENERAL = [
    (r"\bG\d{1,3}(\.\d+)?\b", "#7BB9EE", True, False),            # other G: blue
    (r"\bM\d{1,3}\b", "#5E9E91", True, False),                     # M: sage
    (r"\b[XZIJKRFPQLEHD][+-]?\d*\.?\d+\b", "#E5A84D", False, False),  # words: amber
    (r"\bS\d+\.?\d*\b", "#D4789A", False, False),                  # S: pink
    (r"\bT\d{1,4}\b", "#E0A060", True, False),                     # T: orange
    (r"\bN\d+\b", "#7A8A9A", False, False),                        # N: grey
]
_SPECIFIC = [
    (r"\bG0?0\b", "#E06060"),        # rapid
    (r"\bG0?1\b", "#5EBB7A"),        # feed
    (r"\bG0?2\b", "#5EC4D4"),        # arc CW
    (r"\bG0?3\b", "#C07ADB"),        # arc CCW
    (r"\bG0?4\b", "#D4A054"),        # dwell
    (r"\bG0?[78]\b", "#9AAFC2"),     # lathe diameter/radius mode (with units)
    (r"\bG2[01]\b", "#9AAFC2"),      # units
    (r"\bG(28|30)\b", "#E08050"),    # home/reference
    (r"\bG33(\.1)?\b", "#D98FD0"),   # spindle-synchronised / threading
    (r"\bG76\b", "#D98FD0"),         # threading cycle
    (r"\bG4[0-3](\.\d)?\b", "#4DB8A8"),  # cutter comp / tool length
    (r"\bG5[4-9](\.\d)?\b", "#7B9ED4"),  # work offsets
    (r"\bG80\b", "#9AAFC2"),         # cancel canned cycle
    (r"\bG8[1-9]\b", "#7BB9EE"),     # canned cycles
    (r"\bG9[01]\b", "#C4A84D"),      # abs/inc
    (r"\bG9[67]\b", "#E5A84D"),      # CSS/RPM
]
_COMMENTS = [r"\([^)]*\)", r";.*$"]
_COMMENT_COLOUR = "#6B9E6B"
PLAY_HIGHLIGHT = "#4a90d9"


def _fmt(colour: str, bold=False, italic=False, light=False) -> QTextCharFormat:
    f = QTextCharFormat()
    c = QColor(colour)
    f.setForeground(c.darker(165) if light else c)
    if bold:
        f.setFontWeight(QFont.Bold)
    f.setFontItalic(italic)
    return f


class GCodeHighlighter(QSyntaxHighlighter):
    """General rules, then specific G codes, then comments over everything."""

    def __init__(self, document) -> None:
        super().__init__(document)
        self.rules: List[Tuple[QRegularExpression, QTextCharFormat]] = []
        self.restyle()

    def restyle(self) -> None:
        light = theme.current().name == "light"
        ci = QRegularExpression.CaseInsensitiveOption
        rules = [(QRegularExpression(p, ci), _fmt(c, b, i, light)) for p, c, b, i in _GENERAL]
        rules += [(QRegularExpression(p, ci), _fmt(c, True, False, light)) for p, c in _SPECIFIC]
        rules += [(QRegularExpression(p), _fmt(_COMMENT_COLOUR, False, True, light)) for p in _COMMENTS]
        self.rules = rules
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:
        for rx, fmt in self.rules:
            it = rx.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(), m.capturedLength(), fmt)


class _Gutter(QWidget):
    def __init__(self, editor: "GCodeView") -> None:
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, ev) -> None:
        self.editor.paint_gutter(ev)


class GCodeView(QPlainTextEdit):
    """Read-only program text with Edit-tab colours and line numbers."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setFont(theme.mono_font(9.5))
        self.highlighter = GCodeHighlighter(self.document())
        self.gutter = _Gutter(self)
        self.play_lines: List[int] = []           # 1-based lines of the current move
        self.blockCountChanged.connect(lambda _n: self._margins())
        self.updateRequest.connect(self._scroll_gutter)
        self._margins()

    # ---- gutter ------------------------------------------------------------
    def gutter_width(self) -> int:
        digits = max(2, len(str(self.blockCount())))
        return 6 + self.fontMetrics().horizontalAdvance("9") * (digits + 1)

    def _margins(self) -> None:
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _scroll_gutter(self, rect, dy) -> None:
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        cr = self.contentsRect()
        self.gutter.setGeometry(QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))

    def paint_gutter(self, ev) -> None:
        t = theme.current()
        p = QPainter(self.gutter)
        p.fillRect(ev.rect(), QColor(t.window))
        p.setFont(self.font())
        block = self.firstVisibleBlock()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        h = int(self.blockBoundingRect(block).height())
        while block.isValid() and top <= ev.rect().bottom():
            n = block.blockNumber() + 1
            if block.isVisible() and top + h >= ev.rect().top():
                p.setPen(QColor(t.text if n in self.play_lines else t.faint))
                p.drawText(0, top, self.gutter.width() - 4, h, Qt.AlignRight | Qt.AlignVCenter, str(n))
            block = block.next()
            top += h
            if block.isValid():
                h = int(self.blockBoundingRect(block).height())
        p.end()

    # ---- playback highlight --------------------------------------------------
    def show_lines(self, lines: List[int]) -> None:
        """Highlight the given 1-based lines the way the Industry Edit tab marks
        the playback line, and scroll the first into the middle of the view
        without moving the caret."""
        self.play_lines = list(lines)
        light = theme.current().name == "light"
        sels = []
        for ln in lines:
            block = self.document().findBlockByNumber(ln - 1)
            if not block.isValid():
                continue
            cur = QTextCursor(block)
            cur.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
            sel = QTextEdit.ExtraSelection()
            bg = QColor(PLAY_HIGHLIGHT)
            bg.setAlpha(60 if light else 100)
            sel.format.setBackground(bg)
            if not light:
                sel.format.setForeground(QColor("#FFFFFF"))
            sel.format.setProperty(QTextCharFormat.FullWidthSelection, True)
            sel.cursor = cur
            sels.append(sel)
        self.setExtraSelections(sels)
        if lines:
            bar = self.verticalScrollBar()
            rows = max(1, self.viewport().height() // max(1, self.fontMetrics().lineSpacing()))
            bar.setValue(max(0, min(bar.maximum(), lines[0] - 1 - rows // 2)))
        self.gutter.update()

    def restyle(self) -> None:
        self.highlighter.restyle()
        self.show_lines(self.play_lines)
