# -*- coding: utf-8 -*-
"""매크로 라이브러리 패널과 하위 매크로 패널.

라이브러리는 `Macros\\` 아래의 매크로 전부다. 하위 매크로는 지금 열린 매크로
가족(부모 + 하위들)만 보인다 - UE 블루프린트의 '함수' 목록에 해당한다.
"""

import os

import shared_path  # noqa: F401

from PySide6.QtCore import QMimeData, Qt
from PySide6.QtWidgets import (QLabel, QListWidget, QMenu, QPushButton,
                               QVBoxLayout, QWidget)

import workspace
from graph.view import MACRO_REF_MIME

MARK_SELF = u"● "
MARK_NONE = u"   "
LOOSE_SUFFIX = u"   ⚠ Macros 루트"
EMPTY_LIBRARY = u"   (Macros 폴더가 비어 있습니다)"
EMPTY_SUBS = u"   (없음 — [새 하위 매크로]로 추가)"


class RefList(QListWidget):
    """매크로 목록. 항목을 그래프로 끌어다 놓으면 호출 노드가 된다."""

    def __init__(self, ref_at):
        QListWidget.__init__(self)
        self.ref_at = ref_at            # 줄 번호 -> 매크로 참조 (없으면 None)
        self.setDragEnabled(True)
        self.setDragDropMode(QListWidget.DragOnly)

    def mimeTypes(self):
        return [MACRO_REF_MIME]

    def mimeData(self, items):
        data = QMimeData()
        ref = self.ref_at(self.row(items[0])) if items else None
        if ref:
            data.setData(MACRO_REF_MIME, ref.encode("utf-8"))
        return data


def _button(text, slot, tip, accent=False):
    button = QPushButton(text)
    button.setToolTip(tip)
    button.clicked.connect(lambda _checked=False: slot())
    if accent:
        button.setDefault(False)
        button.setProperty("accent", True)
    return button


class LibraryPanel(QWidget):

    def __init__(self, window):
        QWidget.__init__(self)
        self.window = window
        self.refs = []                  # [(참조, 이름)]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        self.list = RefList(self.ref_at)
        self.list.setToolTip(u"더블클릭: 편집하러 열기\n그래프로 끌어다 놓기: 호출 노드 추가")
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._on_context_menu)
        self.list.itemDoubleClicked.connect(lambda _item: self.open_selected())
        layout.addWidget(self.list)
        self.call_button = _button(
            u"호출 노드 추가", lambda: window.insert_call_node(self.selected_ref()),
            u"고른 매크로를 부르는 노드를 그래프에 추가합니다.", accent=True)
        layout.addWidget(self.call_button)

    def refresh(self):
        document = self.window.document
        self.refs = workspace.available_macros()
        self.list.clear()
        for ref, name in self.refs:
            mark = MARK_SELF if document.is_self_reference(ref) else MARK_NONE
            # Macros 루트에 그냥 놓인 파일만 경고한다. 자기 폴더 안에 있으면
            # 파일 이름이 macro.json 이 아니어도 이미지 경로는 정상이다.
            suffix = LOOSE_SUFFIX if document.is_loose_in_root(ref) else u""
            self.list.addItem(mark + workspace.ref_label(ref, name) + suffix)
        if not self.refs:
            self.list.addItem(EMPTY_LIBRARY)

    def labels(self):
        return [self.list.item(i).text() for i in range(self.list.count())]

    def ref_at(self, row):
        if row < 0 or row >= len(self.refs):
            return None
        return self.refs[row][0]

    def selected_ref(self):
        return self.ref_at(self.list.currentRow())

    def select_ref(self, ref):
        for row, (candidate, _name) in enumerate(self.refs):
            if candidate == ref:
                self.list.setCurrentRow(row)
                return True
        return False

    def open_selected(self):
        ref = self.selected_ref()
        if ref:
            self.window.open_macro_ref(ref)

    def context_actions(self, ref):
        """우클릭 메뉴 항목 [(글, 동작)]. None 은 구분선."""
        window = self.window
        entries = [
            (u"편집 (열기)", lambda: window.open_macro_ref(ref)),
            (u"호출 노드로 추가", lambda: window.insert_call_node(ref)),
            None,
            (u"이름 변경...", lambda: window.rename_macro(ref)),
            (u"복제", lambda: window.duplicate_macro(ref)),
            (u"삭제", lambda: window.delete_macro(ref)),
        ]
        if window.document.is_loose_in_root(ref):
            entries += [None, (u"폴더로 정리 (권장)",
                               lambda: window.foldarize_macro(ref))]
        entries += [None, (u"탐색기에서 열기", lambda: workspace.reveal(
            window.document.macro_path(ref)))]
        return entries

    def _on_context_menu(self, pos):
        item = self.list.itemAt(pos)
        if item is None:
            return
        self.list.setCurrentItem(item)
        ref = self.selected_ref()
        if not ref:
            return
        menu = QMenu(self)
        for entry in self.context_actions(ref):
            if entry is None:
                menu.addSeparator()
            else:
                menu.addAction(entry[0]).triggered.connect(
                    lambda _checked=False, run=entry[1]: run())
        menu.exec(self.list.mapToGlobal(pos))


class SubMacroPanel(QWidget):

    def __init__(self, window):
        QWidget.__init__(self)
        self.window = window
        self.refs = []                  # [(참조, 이름, 경로)]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        self.header = QLabel()
        self.header.setWordWrap(True)
        self.header.setEnabled(False)   # 흐린 글자
        layout.addWidget(self.header)
        self.list = RefList(self.ref_at)
        self.list.setToolTip(u"더블클릭: 편집하러 열기\n그래프로 끌어다 놓기: 호출 노드 추가\n"
                             u"우클릭: 이름 변경, 복제, 삭제")
        self.list.itemDoubleClicked.connect(lambda _item: self.open_selected())
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self.list)
        self.parent_button = _button(
            u"⬑ 부모 매크로 열기", window.open_parent_macro,
            u"이 하위 매크로를 가진 부모 매크로를 엽니다.")
        layout.addWidget(self.parent_button)
        layout.addWidget(_button(
            u"새 하위 매크로", window.new_submacro,
            u"이 매크로 가족 안에서만 부를 수 있는 매크로를 만듭니다."))
        layout.addWidget(_button(
            u"호출 노드 추가", lambda: window.insert_call_node(self.selected_ref()),
            u"고른 하위 매크로를 부르는 노드를 그래프에 추가합니다.", accent=True))

    def refresh(self):
        document = self.window.document
        self.refs = []
        self.list.clear()
        root, editing_sub = document.family_state()
        self.parent_button.setEnabled(editing_sub)
        if root is None:
            if document.path:
                self.header.setText(u"폴더형 매크로에서만 하위 매크로를 쓸 수 있습니다")
            else:
                self.header.setText(u"매크로를 저장하면 하위 매크로를 만들 수 있습니다")
            return
        self.refs = document.sub_macros()
        self.header.setText(u"'%s' 의 하위 매크로 — 이 가족 안에서만 호출됩니다"
                            % os.path.basename(root))
        current = os.path.normcase(os.path.abspath(document.path))
        for ref, name, path in self.refs:
            mark = MARK_SELF if os.path.normcase(os.path.abspath(path)) == current \
                else MARK_NONE
            plain = ref[2:]
            shown = plain if name == plain else u"%s  —  %s" % (plain, name)
            self.list.addItem(mark + shown)
        if not self.refs:
            self.list.addItem(EMPTY_SUBS)

    def labels(self):
        return [self.list.item(i).text() for i in range(self.list.count())]

    def ref_at(self, row):
        if row < 0 or row >= len(self.refs):
            return None
        return self.refs[row][0]

    def selected_ref(self):
        return self.ref_at(self.list.currentRow())

    def open_selected(self):
        ref = self.selected_ref()
        if ref:
            self.window.open_macro_path(self.window.document.macro_path(ref))

    def context_actions(self, ref):
        """우클릭 메뉴 항목 [(글, 동작)]. None 은 구분선."""
        window = self.window
        return [
            (u"편집 (열기)", lambda: window.open_macro_path(
                window.document.macro_path(ref))),
            (u"호출 노드로 추가", lambda: window.insert_call_node(ref)),
            None,
            (u"이름 변경...", lambda: window.rename_macro(ref)),
            (u"복제", lambda: window.duplicate_macro(ref)),
            (u"삭제", lambda: window.delete_macro(ref)),
            None,
            (u"탐색기에서 열기", lambda: workspace.reveal(
                window.document.macro_path(ref))),
        ]

    def _on_context_menu(self, pos):
        item = self.list.itemAt(pos)
        if item is None:
            return
        self.list.setCurrentItem(item)
        ref = self.selected_ref()
        if not ref:
            return
        menu = QMenu(self)
        for entry in self.context_actions(ref):
            if entry is None:
                menu.addSeparator()
            else:
                menu.addAction(entry[0]).triggered.connect(
                    lambda _checked=False, run=entry[1]: run())
        menu.exec(self.list.mapToGlobal(pos))
