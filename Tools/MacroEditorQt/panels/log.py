# -*- coding: utf-8 -*-
"""실행 로그 패널. 줄마다 종류(err / ok / info)에 맞는 색으로 보인다."""

import shared_path  # noqa: F401

from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QPlainTextEdit

import theme

import theme_qt

COLOURS = {"err": theme.ERR, "ok": theme.OK, "info": theme.ACCENT}
MAX_BLOCKS = 5000


class LogPanel(QPlainTextEdit):

    def __init__(self):
        QPlainTextEdit.__init__(self)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setFont(theme_qt.font(mono=True))
        self.setMaximumBlockCount(MAX_BLOCKS)
        self.setStyleSheet("QPlainTextEdit { background: %s; border: none; }"
                           % theme.BG_DARKEST)
        self.lines = []                 # [(글, 종류)] - 화면에 넣은 순서대로

    def add(self, text, tag=None):
        self.lines.append((text, tag))
        if len(self.lines) > MAX_BLOCKS:
            del self.lines[:len(self.lines) - MAX_BLOCKS]
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(COLOURS.get(tag, theme.FG)))
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.End)
        if not self.document().isEmpty():
            cursor.insertBlock()
        cursor.insertText(text, fmt)
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())

    def texts(self):
        return [text for text, _tag in self.lines]
