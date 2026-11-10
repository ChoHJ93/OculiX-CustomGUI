# -*- coding: utf-8 -*-
"""다크 테마 (Qt). 색은 tkinter 편집기와 같은 값(`theme.py`)을 쓴다."""

import shared_path  # noqa: F401  (import 경로)

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPalette

import theme

FONT_FAMILY = u"맑은 고딕"
MONO_FAMILY = "Consolas"
FONT_PIXELS = 12            # tkinter 편집기의 9pt 와 같은 크기


def font(pixels=FONT_PIXELS, bold=False, mono=False):
    made = QFont(MONO_FAMILY if mono else FONT_FAMILY)
    made.setPixelSize(pixels)
    made.setBold(bold)
    return made


def palette():
    made = QPalette()
    for role, colour in (
            (QPalette.Window, theme.BG),
            (QPalette.WindowText, theme.FG),
            (QPalette.Base, theme.BG_DARK),
            (QPalette.AlternateBase, theme.BG),
            (QPalette.Text, theme.FG),
            (QPalette.Button, theme.BG_LIGHT),
            (QPalette.ButtonText, theme.FG),
            (QPalette.ToolTipBase, theme.BG_LIGHT),
            (QPalette.ToolTipText, theme.FG),
            (QPalette.Highlight, theme.ACCENT_DARK),
            (QPalette.HighlightedText, "#ffffff"),
            (QPalette.PlaceholderText, theme.FG_FAINT),
            (QPalette.Link, theme.ACCENT)):
        made.setColor(role, QColor(colour))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        made.setColor(QPalette.Disabled, role, QColor(theme.FG_FAINT))
    return made


def apply(app):
    """앱 전체에 다크 테마를 건다."""
    app.setStyle("Fusion")
    try:
        # 제목 표시줄까지 어둡게 (Qt 6.8 이상). 없으면 창 안쪽만 어둡다.
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    except AttributeError:
        pass
    app.setPalette(palette())
    app.setFont(font())
