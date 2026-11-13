# -*- coding: utf-8 -*-
"""프로젝트 패널 - Macros 폴더의 구조와 이미지 미리보기."""

import os

import shared_path  # noqa: F401

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMenu, QPushButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

import graph_model
import colors as theme

import workspace

ICON_FOLDER = u"📁"
ICON_MACRO = u"🧩"
ICON_IMAGE = u"🖼"
ICON_FILE = u"📄"
IMAGE_EXT = (".png", ".gif")

PREVIEW_W, PREVIEW_H = 220, 96
COLOURS = {"folder": theme.FG, "macro": "#9ecbff", "image": "#c3e88d",
           "other": theme.FG_FAINT}
PATH_ROLE = Qt.UserRole


def kind_of(path):
    if os.path.isdir(path):
        return "folder"
    lower = os.path.basename(path).lower()
    if lower == "macro.json":
        return "macro"
    if lower.endswith(IMAGE_EXT):
        return "image"
    return "other"


class ProjectPanel(QWidget):

    def __init__(self, window):
        QWidget.__init__(self)
        self.window = window
        self._items = {}                # 정규화한 경로 -> 항목
        self._drawn = False
        self._pending_expanded = None   # None = 지정 없음, [] = 전부 접기

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        self.tree.currentItemChanged.connect(lambda _now, _before: self._on_select())
        self.tree.itemDoubleClicked.connect(
            lambda item, _column: self.activate(item.data(0, PATH_ROLE)))
        layout.addWidget(self.tree, 1)

        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedHeight(PREVIEW_H + 10)
        self.preview.setStyleSheet("background: %s;" % theme.BG_DARKEST)
        layout.addWidget(self.preview)
        self.info = QLabel()
        self.info.setEnabled(False)
        layout.addWidget(self.info)

        buttons = QHBoxLayout()
        refresh = QPushButton(u"새로고침")
        refresh.setToolTip(u"폴더를 다시 읽습니다.")
        refresh.clicked.connect(lambda _checked=False: self.refresh())
        reveal = QPushButton(u"탐색기")
        reveal.setToolTip(u"고른 항목을 Windows 탐색기에서 엽니다.")
        reveal.clicked.connect(lambda _checked=False: self.reveal_selected())
        buttons.addWidget(refresh)
        buttons.addWidget(reveal)
        layout.addLayout(buttons)

    @property
    def root_dir(self):
        return workspace.MACROS_DIR

    @staticmethod
    def _key(path):
        return os.path.normcase(os.path.abspath(path))

    def _relative(self, path):
        return os.path.relpath(path, self.root_dir).replace("\\", "/")

    # ------------------------------------------------------------------ 트리

    def refresh(self, keep_path=None):
        keep_path = keep_path or self.selected_path()
        # 어떤 펼침 상태를 적용할지 먼저 정한다.
        #   pending 이 있으면 그것 (명시적으로 지정된 값. 빈 목록 = 전부 접기)
        #   없으면 지금 화면 상태를 그대로 유지
        #   둘 다 없으면(최초) None -> 최상위만 펼친다
        if self._pending_expanded is not None:
            target = list(self._pending_expanded)
            self._pending_expanded = None
        elif self._drawn:
            target = self.get_expanded()
        else:
            target = None

        self.tree.clear()
        self._items = {}
        if not os.path.isdir(self.root_dir):
            self._on_select()
            return
        self._insert_dir(self.tree.invisibleRootItem(), self.root_dir)
        self._drawn = True

        if target is None:
            for index in range(self.tree.topLevelItemCount()):
                self.tree.topLevelItem(index).setExpanded(True)
        else:
            self._apply_expanded(target)
        if keep_path:
            # 펼침 상태를 명시적으로 적용한 경우에는 부모를 자동으로 펼치지
            # 않는다. 그러면 방금 접은 폴더가 다시 열려 버린다.
            self.select_path(keep_path, reveal=(target is None))
        self._on_select()

    def _insert_dir(self, parent, path):
        try:
            entries = sorted(os.listdir(path), key=lambda n: (not os.path.isdir(
                os.path.join(path, n)), n.lower()))
        except OSError:
            return
        for name in entries:
            if name == graph_model.SCALED_FOLDER:
                continue                # 엔진이 만든 축소본. 손댈 일이 없다
            full = os.path.join(path, name)
            kind = kind_of(full)
            icon = {"folder": ICON_FOLDER, "macro": ICON_MACRO,
                    "image": ICON_IMAGE}.get(kind, ICON_FILE)
            item = QTreeWidgetItem(parent, [u"%s %s" % (icon, name)])
            item.setData(0, PATH_ROLE, full)
            item.setForeground(0, QColor(COLOURS[kind]))
            self._items[self._key(full)] = item
            if kind == "folder":
                self._insert_dir(item, full)

    def paths(self):
        """트리에 보이는 경로 전부."""
        return [item.data(0, PATH_ROLE) for item in self._items.values()]

    # ------------------------------------------------------------ 펼침 상태

    def get_expanded(self):
        """펼쳐 둔 폴더들의 상대 경로 목록."""
        out = []
        for item in self._items.values():
            full = item.data(0, PATH_ROLE)
            if os.path.isdir(full) and item.isExpanded():
                out.append(self._relative(full))
        return sorted(out)

    def set_expanded(self, relative_paths):
        """펼침 상태를 지정한다. 빈 목록은 '전부 접기'라는 뜻이다.

        트리를 아직 안 그렸으면 다음 refresh 때 적용되도록 기억해 둔다.
        """
        wanted = list(relative_paths or [])
        if self._drawn:
            self._apply_expanded(wanted)
            self._pending_expanded = None
        else:
            self._pending_expanded = wanted

    def _apply_expanded(self, relative_paths):
        wanted = set(relative_paths or [])
        for item in self._items.values():
            full = item.data(0, PATH_ROLE)
            if os.path.isdir(full):
                item.setExpanded(self._relative(full) in wanted)

    # ------------------------------------------------------------------ 선택

    def selected_path(self):
        item = self.tree.currentItem()
        return item.data(0, PATH_ROLE) if item is not None else None

    def select_path(self, path, reveal=True):
        """경로로 항목을 선택. reveal 이 True 면 부모를 펼쳐 보이게 한다."""
        item = self._items.get(self._key(path))
        if item is None:
            return False
        if reveal:
            parent = item.parent()
            while parent is not None:
                parent.setExpanded(True)
                parent = parent.parent()
        self.tree.setCurrentItem(item)
        if reveal:
            self.tree.scrollToItem(item)
        return True

    def _on_select(self):
        path = self.selected_path()
        self.preview.clear()
        # 미리보기 칸은 이미지를 골랐을 때만 자리를 차지한다. 늘 두면 좁은
        # 패널에서 폴더 트리가 몇 줄밖에 안 보인다.
        self.preview.setVisible(False)
        if not path:
            self.info.setText(u"")
            return
        if os.path.isdir(path):
            try:
                count = len(os.listdir(path))
            except OSError:
                count = 0
            self.info.setText(u"폴더 · 항목 %d개" % count)
            return
        try:
            size = os.path.getsize(path)
        except OSError:
            size = 0
        name = os.path.basename(path)
        if kind_of(path) == "image":
            pixmap = QPixmap(path)
            if pixmap.isNull():
                self.info.setText(u"미리보기 실패: %s" % name)
                return
            shown = pixmap
            if pixmap.width() > PREVIEW_W or pixmap.height() > PREVIEW_H:
                shown = pixmap.scaled(PREVIEW_W, PREVIEW_H, Qt.KeepAspectRatio,
                                      Qt.SmoothTransformation)
            self.preview.setPixmap(shown)
            self.preview.setVisible(True)
            self.info.setText(u"%s · %d x %d · %d bytes"
                              % (name, pixmap.width(), pixmap.height(), size))
            return
        self.info.setText(u"%s · %d bytes" % (name, size))

    # ------------------------------------------------------------------ 동작

    def activate(self, path):
        """더블클릭. 매크로면 열고, 이미지면 고른 노드의 이미지로 지정한다."""
        if not path or os.path.isdir(path):
            return
        kind = kind_of(path)
        if kind == "macro":
            self.window.open_macro_path(path)
        elif kind == "image":
            self.window.assign_image_to_selected(path)

    def context_actions(self, path):
        """우클릭 메뉴 항목 [(글, 동작)]. None 은 구분선."""
        window = self.window
        reveal = (u"탐색기에서 열기", lambda: workspace.reveal(path))
        kind = kind_of(path)
        if kind == "macro":
            return [(u"매크로 열기", lambda: window.open_macro_path(path)), reveal]
        if kind == "image":
            return [(u"선택한 노드의 이미지로 지정",
                     lambda: window.assign_image_to_selected(path)),
                    None,
                    (u"이름 변경...", lambda: window.rename_image(path)),
                    (u"삭제", lambda: window.delete_image(path)),
                    None, reveal]
        return [reveal]

    def _on_context_menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is None:
            return
        self.tree.setCurrentItem(item)
        menu = QMenu(self)
        for entry in self.context_actions(item.data(0, PATH_ROLE)):
            if entry is None:
                menu.addSeparator()
            else:
                menu.addAction(entry[0]).triggered.connect(
                    lambda _checked=False, run=entry[1]: run())
        menu.exec(self.tree.mapToGlobal(pos))

    def reveal_selected(self):
        workspace.reveal(self.selected_path() or self.root_dir)
