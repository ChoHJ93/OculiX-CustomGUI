# -*- coding: utf-8 -*-
"""다크 테마 (Qt). 색은 tkinter 편집기와 같은 값(`theme.py`)을 쓴다."""

import shared_path  # noqa: F401  (import 경로)

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPalette

import colors as theme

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
    app.setStyleSheet(STYLE)


# 팔레트로 안 되는 것만 적는다. 색은 theme.py 의 상수를 쓴다.
STYLE = u"""
QToolBar { border: none; padding: 4px 6px; spacing: 4px; }
QToolBar QToolButton { padding: 4px 9px; border: 1px solid %(border)s;
                       border-radius: 3px; background: %(light)s; }
QToolBar QToolButton:hover { background: %(lighter)s; }
QToolBar QToolButton:disabled { color: %(faint)s; background: %(dark)s; }
QToolBar QToolButton[accent="true"], QPushButton[accent="true"] {
    background: %(accent_dark)s; color: #ffffff; border: 1px solid %(accent_dark)s; }
QToolBar QToolButton[accent="true"]:hover, QPushButton[accent="true"]:hover {
    background: %(accent)s; }
QToolBar QToolButton::menu-indicator { image: none; }
QDockWidget::title { background: %(dark)s; padding: 5px 8px; }
QDockWidget { color: %(dim)s; font-weight: bold; }
QDockWidget > QWidget { font-weight: normal; }
QMainWindow::separator { background: %(darkest)s; width: 5px; height: 5px; }
QMainWindow::separator:hover { background: %(accent_dark)s; }
QStatusBar { background: %(dark)s; color: %(dim)s; }
QLineEdit, QPlainTextEdit { background: %(light)s; border: 1px solid %(border)s;
                            border-radius: 2px; padding: 2px 4px; }
QLineEdit:focus, QPlainTextEdit:focus { border: 1px solid %(accent)s; }
QGroupBox { border: 1px solid %(border)s; border-radius: 3px; margin-top: 9px;
            padding-top: 6px; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; color: %(dim)s; }
QToolTip { background: %(light)s; color: %(fg)s; border: 1px solid %(border)s;
           padding: 4px 6px; }
""" % {"border": theme.BORDER, "light": theme.BG_LIGHT, "lighter": theme.BG_LIGHTER,
       "dark": theme.BG_DARK, "darkest": theme.BG_DARKEST, "faint": theme.FG_FAINT,
       "dim": theme.FG_DIM, "fg": theme.FG, "accent": theme.ACCENT,
       "accent_dark": theme.ACCENT_DARK}
