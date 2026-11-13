# -*- coding: utf-8 -*-
"""검색 팔레트 - 글자를 쳐서 목록에서 하나 고르는 작은 창.

노드 추가(Tab)와 노드 찾기(Ctrl+F)가 함께 쓴다. Enter 나 클릭으로 고르면
`on_pick(값)` 을 부르고 닫힌다. Esc 를 누르거나 다른 곳을 누르면 그냥 닫힌다.
걸러내는 규칙은 `textsearch.filter_items` 다 (화면 없이 `selftest` 가 본다).
"""

import shared_path  # noqa: F401

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QFrame, QLabel, QLineEdit, QListWidget,
                               QVBoxLayout)

import colors as theme
from textsearch import filter_items

WIDTH = 400
ROWS = 12


def row_text(item):
    title, extra = item[0], item[1]
    return u"%s    %s" % (title, extra) if extra else title


class SearchPalette(QFrame):

    def __init__(self, parent, items, on_pick, global_pos=None,
                 hint=u"이름으로 검색"):
        # Qt.Popup: 바깥을 누르면 닫히고, 작업 표시줄에 뜨지 않는다
        QFrame.__init__(self, parent, Qt.Popup)
        self.items = list(items)
        self.shown = []
        self.on_pick = on_pick
        self.setStyleSheet(
            "SearchPalette { background: %s; border: 1px solid %s; }"
            % (theme.BG_LIGHT, theme.BORDER))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 8)
        label = QLabel(hint)
        label.setStyleSheet("color: %s;" % theme.FG_DIM)
        layout.addWidget(label)
        self.entry = QLineEdit()
        self.entry.textChanged.connect(lambda _text: self.refresh())
        self.entry.installEventFilter(self)
        layout.addWidget(self.entry)
        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.NoFocus)        # 글자는 늘 입력칸으로 간다
        self.list.itemClicked.connect(lambda _item: self.confirm())
        layout.addWidget(self.list)
        self.refresh()
        self.setFixedWidth(WIDTH)
        self.list.setFixedHeight(self.list.sizeHintForRow(0) * ROWS + 6
                                 if self.list.count() else 120)
        self._place(parent, global_pos)
        self.show()
        self.entry.setFocus()

    def _place(self, parent, global_pos):
        self.adjustSize()
        if global_pos is None:
            top = parent.window() if parent is not None else None
            if top is not None:
                global_pos = top.mapToGlobal(
                    QPoint((top.width() - WIDTH) // 2, 90))
            else:
                global_pos = QPoint(100, 100)
        screen = QGuiApplication.screenAt(global_pos) or \
            QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = max(area.left(), min(global_pos.x(), area.right() - WIDTH - 8))
        y = max(area.top(), min(global_pos.y(), area.bottom() - self.height() - 8))
        self.move(x, y)

    def refresh(self):
        self.shown = filter_items(self.items, self.entry.text())
        self.list.clear()
        for item in self.shown:
            self.list.addItem(u"  " + row_text(item))
        if self.shown:
            self.list.setCurrentRow(0)

    def rows(self):
        return [self.list.item(i).text() for i in range(self.list.count())]

    def move_selection(self, delta):
        if not self.shown:
            return
        row = max(0, min(len(self.shown) - 1, self.list.currentRow() + delta))
        self.list.setCurrentRow(row)

    def confirm(self):
        row = self.list.currentRow()
        if row < 0 or row >= len(self.shown):
            return False
        value = self.shown[row][2]
        self.close()
        self.on_pick(value)
        return True

    def eventFilter(self, watched, event):
        if watched is self.entry and event.type() == event.Type.KeyPress:
            key = event.key()
            if key == Qt.Key_Down:
                self.move_selection(1)
                return True
            if key == Qt.Key_Up:
                self.move_selection(-1)
                return True
            if key in (Qt.Key_Return, Qt.Key_Enter):
                self.confirm()
                return True
            if key == Qt.Key_Escape:
                self.close()
                return True
        return QFrame.eventFilter(self, watched, event)
