# -*- coding: utf-8 -*-
"""실행 로그 패널. 줄마다 종류(err / ok / info)에 맞는 색으로 보인다.

검사 결과 줄의 노드 id (예: n12) 는 밑줄이 그어지고, 누르면 그 노드로 간다
(`node_clicked`). 실행 로그의 "(n12)" 는 호출된 다른 매크로의 노드일 수 있어서
바로가기로 삼지 않는다 - `helptext.LINKABLE_PREFIXES` 로 시작하는 줄만이다.
"""

import shared_path  # noqa: F401

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QPlainTextEdit

import colors as theme
from helptext import LINKABLE_PREFIXES, NODE_ID_RE

import theme_qt

COLOURS = {"err": theme.ERR, "ok": theme.OK, "info": theme.ACCENT}
MAX_BLOCKS = 5000


def link_spans(text):
    """이 줄에서 바로가기로 삼을 노드 id 의 자리 [(시작, 끝, id)]."""
    if not text.startswith(LINKABLE_PREFIXES):
        return []
    return [(m.start(), m.end(), m.group(0)) for m in NODE_ID_RE.finditer(text)]


class LogPanel(QPlainTextEdit):

    node_clicked = Signal(str)

    def __init__(self):
        QPlainTextEdit.__init__(self)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setFont(theme_qt.font(mono=True))
        self.setMaximumBlockCount(MAX_BLOCKS)
        self.setMouseTracking(True)
        self.setStyleSheet("QPlainTextEdit { background: %s; border: none; }"
                           % theme.BG_DARKEST)
        self.lines = []                 # [(글, 종류)] - 화면에 넣은 순서대로

    def add(self, text, tag=None):
        self.lines.append((text, tag))
        if len(self.lines) > MAX_BLOCKS:
            del self.lines[:len(self.lines) - MAX_BLOCKS]
        plain = QTextCharFormat()
        plain.setForeground(QColor(COLOURS.get(tag, theme.FG)))
        link = QTextCharFormat()
        link.setForeground(QColor(theme.WARN))
        link.setFontUnderline(True)
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.End)
        if not self.document().isEmpty():
            cursor.insertBlock()
        for line_index, line in enumerate(text.split(u"\n")):
            if line_index:
                cursor.insertBlock()
            done = 0
            for start, end, _node_id in link_spans(line):
                cursor.insertText(line[done:start], plain)
                cursor.insertText(line[start:end], link)
                done = end
            cursor.insertText(line[done:], plain)
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())

    def texts(self):
        return [text for text, _tag in self.lines]

    def link_at(self, pos):
        """보기 좌표 pos 아래의 노드 id. 바로가기가 아니면 None."""
        cursor = self.cursorForPosition(pos)
        column = cursor.positionInBlock()
        for start, end, node_id in link_spans(cursor.block().text()):
            if start <= column < end:
                return node_id
        return None

    def mouseMoveEvent(self, event):
        over = self.link_at(event.position().toPoint()) is not None
        self.viewport().setCursor(Qt.PointingHandCursor if over else Qt.IBeamCursor)
        QPlainTextEdit.mouseMoveEvent(self, event)

    def mouseReleaseEvent(self, event):
        QPlainTextEdit.mouseReleaseEvent(self, event)
        if event.button() == Qt.LeftButton and not self.textCursor().hasSelection():
            node_id = self.link_at(event.position().toPoint())
            if node_id:
                self.node_clicked.emit(node_id)
