# -*- coding: utf-8 -*-
"""트리 형식(`steps`) 매크로의 보기와 단계 조작.

트리 형식은 초기 형식이다. 새 매크로는 그래프로 만들지만 예전에 만든 것을
열어 고칠 수 있어야 한다. 단계의 자리는 경로로 가리킨다 (`model.Macro` 머리말):
`(1, "then", 0)` 은 1번 단계(조건 분기)의 [참일 때] 안 0번 단계다. 끝이 글자인
경로 `(1, "then")` 은 단계가 아니라 [참일 때] 표시줄이다.

데이터를 고친 뒤에는 `_changed()` 를 부른다. 트리를 다시 그리고
`document.mark_dirty()` (실행 취소 기록)로 이어진다.
"""

import shared_path  # noqa: F401

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QAbstractItemView, QHeaderView, QLabel, QMenu,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

import model
import schema
import colors as theme

NOTE = u"트리 형식 — [도구 > 그래프로 변환] 으로 노드 편집 가능"
PICK_STEP = u"단계를 선택하세요."
BUCKET_HINT = u"(이 자리에 단계 추가는 상단 [단계 추가])"


def is_step_path(path):
    return bool(path) and isinstance(path[-1], int)


class _Tree(QTreeWidget):
    """Delete 키를 단계 삭제로 넘기는 트리 위젯."""

    def __init__(self, owner):
        QTreeWidget.__init__(self)
        self.owner = owner

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Delete:
            self.owner.delete_step()
        else:
            QTreeWidget.keyPressEvent(self, event)


class StepTree(QWidget):

    def __init__(self, window):
        QWidget.__init__(self)
        self.window = window
        self.current_path = None
        self.items = {}                 # 경로 -> 항목
        self._paths = {}                # id(항목) -> 경로

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        note = QLabel(NOTE)
        note.setStyleSheet("QLabel { color: %s; padding: 5px 8px; }" % theme.FG_DIM)
        layout.addWidget(note)

        tree = _Tree(self)
        tree.setColumnCount(2)
        tree.setHeaderLabels([u"단계", u"사용"])
        tree.setSelectionMode(QAbstractItemView.SingleSelection)
        tree.setUniformRowHeights(True)
        tree.setFrameShape(QTreeWidget.NoFrame)
        header = tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        tree.setColumnWidth(1, 48)
        tree.setContextMenuPolicy(Qt.CustomContextMenu)
        tree.customContextMenuRequested.connect(self._on_context_menu)
        tree.currentItemChanged.connect(self._on_current_changed)
        layout.addWidget(tree, 1)
        self.tree = tree

    # ------------------------------------------------------------------ 표시

    @property
    def macro(self):
        return self.window.document.macro

    def reset(self):
        """다른 매크로를 열었다. 예전 선택을 끌고 가지 않는다."""
        self.current_path = None

    def refresh(self, keep=None):
        """매크로에서 트리를 다시 짓는다. `keep` 경로(없으면 지금 선택)를 고른다."""
        keep = keep if keep is not None else self.current_path
        tree = self.tree
        tree.blockSignals(True)
        try:
            tree.clear()
            self.items = {}
            self._paths = {}
            self._insert(tree.invisibleRootItem(), self.macro.steps, ())
            tree.expandAll()
            item = self.items.get(keep) if keep else None
            self.current_path = keep if item is not None else None
            tree.setCurrentItem(item)
            if item is not None:
                tree.scrollToItem(item)
        finally:
            tree.blockSignals(False)
        self.window.on_step_selected()

    def _insert(self, parent, steps, prefix):
        for index, step in enumerate(steps):
            path = prefix + (index,)
            item = QTreeWidgetItem(parent)
            self._remember(item, path)
            self._paint(item, step)
            for key in schema.containers_for(step.get("type")):
                bucket = QTreeWidgetItem(item)
                bucket.setText(0, u"[%s]" % schema.container_label(
                    step.get("type"), key))
                bucket.setForeground(0, QBrush(QColor(theme.ACCENT)))
                self._remember(bucket, path + (key,))
                self._insert(bucket, step.get(key) or [], path + (key,))

    def _remember(self, item, path):
        self.items[path] = item
        self._paths[id(item)] = path

    @staticmethod
    def _paint(item, step):
        """단계 한 줄의 글과 색. 쓰지 않는 단계는 흐리게, 묶음 단계는 강조색."""
        enabled = step.get("enabled") is not False
        item.setText(0, schema.summarize(step))
        item.setText(1, u"O" if enabled else u"—")
        item.setTextAlignment(1, Qt.AlignCenter)
        colour = theme.FG_FAINT if not enabled else \
            theme.ACCENT if schema.containers_for(step.get("type")) else theme.FG
        brush = QBrush(QColor(colour))
        item.setForeground(0, brush)
        item.setForeground(1, brush)

    def refresh_labels(self):
        """값이 바뀐 뒤 글만 다시 맞춘다. 구조는 그대로다."""
        for path, item in self.items.items():
            if is_step_path(path):
                step = self.safe_get(path)
                if step is not None:
                    self._paint(item, step)

    def labels(self):
        """보이는 순서대로 (경로, 글). 테스트용."""
        out = []

        def walk(parent):
            for index in range(parent.childCount()):
                item = parent.child(index)
                out.append((self._paths.get(id(item)), item.text(0)))
                walk(item)

        walk(self.tree.invisibleRootItem())
        return out

    # ------------------------------------------------------------------ 선택

    def _on_current_changed(self, current, _previous):
        self.current_path = self._paths.get(id(current)) if current else None
        self.window.on_step_selected()

    def select(self, path):
        """경로의 항목을 고른다. 없으면 선택을 비운다."""
        self.tree.setCurrentItem(self.items.get(path) if path else None)
        return self.current_path == path

    def safe_get(self, path):
        """경로가 낡았을 수 있는 자리에서 쓰는 조회. 실패하면 None."""
        if not path:
            return None
        try:
            return self.macro.get(path)
        except (model.MacroError, AttributeError, KeyError, TypeError):
            return None

    def selected_step(self):
        """고른 단계. 표시줄을 골랐거나 아무것도 안 골랐으면 None."""
        path = self.current_path
        return self.safe_get(path) if is_step_path(path) else None

    def bucket_label(self):
        """표시줄([참일 때] 등)을 골랐으면 그 이름, 아니면 None."""
        path = self.current_path
        if not path or is_step_path(path):
            return None
        parent = self.safe_get(path[:-1])
        if parent is None:
            return None
        return schema.container_label(parent.get("type"), path[-1])

    # ------------------------------------------------------------- 단계 조작

    def _changed(self, keep=None):
        self.current_path = keep
        self.refresh(keep)
        self.window.document.mark_dirty()

    def _insert_target(self):
        """새 단계가 들어갈 자리 (부모 경로, 묶음 이름). 묶음 안이 아니면 (None, None)."""
        path = self.current_path
        if not path:
            return None, None
        if not is_step_path(path):
            # [참일 때] 같은 표시줄을 고른 상태
            if self.safe_get(path[:-1]) is None:
                return None, None
            return path[:-1], path[-1]
        step = self.safe_get(path)
        if step is None:
            return None, None
        containers = schema.containers_for(step.get("type"))
        if containers:
            return path, containers[0]
        return None, None

    def add_step(self, stype):
        """단계를 더한다. 묶음 단계나 표시줄을 골랐으면 그 안에, 보통 단계를
        골랐으면 바로 아래에, 아무것도 안 골랐으면 맨 끝에 넣는다."""
        step = schema.new_step(stype)
        macro = self.macro
        parent, key = self._insert_target()
        if parent is not None:
            new_path = macro.append(parent, key, step)
        elif is_step_path(self.current_path) and \
                self.safe_get(self.current_path) is not None:
            path = self.current_path
            new_path = macro.insert(path[:-1] + (path[-1] + 1,), step)
        else:
            new_path = macro.append(None, None, step)
        self._changed(new_path)
        self.window.set_status(u"추가: %s" % schema.step_label(stype))
        return step

    def delete_step(self):
        path = self.current_path
        step = self.selected_step()
        if step is None:
            return False
        keys = schema.containers_for(step.get("type"))
        if any(step.get(key) for key in keys) and not self.window.ask_yes_no(
                u"확인", u"자식 단계가 함께 삭제됩니다. 계속할까요?"):
            return False
        self.macro.remove(path)
        self._changed(None)
        self.window.set_status(u"삭제됨")
        return True

    def move_step(self, delta):
        """같은 묶음 안에서 위(-1)·아래(+1)로 옮긴다. 끝이면 그대로 둔다."""
        path = self.current_path
        if self.selected_step() is None:
            return False
        new_path = self.macro.move(path, delta)
        if new_path == path:
            return False
        self._changed(new_path)
        return True

    def duplicate_step(self):
        path = self.current_path
        if self.selected_step() is None:
            return False
        self._changed(self.macro.duplicate(path))
        self.window.set_status(u"복제됨")
        return True

    def toggle_step(self):
        path = self.current_path
        step = self.selected_step()
        if step is None:
            return False
        if step.get("enabled") is False:
            del step["enabled"]         # 쓰는 것이 기본이라 적지 않는다
        else:
            step["enabled"] = False
        self._changed(path)
        return True

    # ------------------------------------------------------------ 우클릭 메뉴

    def menu_entries(self):
        """지금 선택에 대한 메뉴 [(글, 동작)]. None 은 구분선, 동작이 None 이면 안내 글."""
        if self.current_path is None:
            return []
        if self.selected_step() is None:
            return [(BUCKET_HINT, None)]
        return [(u"위로", lambda: self.move_step(-1)),
                (u"아래로", lambda: self.move_step(1)),
                (u"복제 (Ctrl+D)", self.duplicate_step),
                (u"사용/해제", self.toggle_step),
                None,
                (u"삭제 (Delete)", self.delete_step)]

    def _on_context_menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is not None:
            self.tree.setCurrentItem(item)
        entries = self.menu_entries()
        if not entries:
            return
        menu = QMenu(self)
        for entry in entries:
            if entry is None:
                menu.addSeparator()
                continue
            text, run = entry
            action = menu.addAction(text)
            if run is None:
                action.setEnabled(False)
            else:
                action.triggered.connect(lambda _checked=False, r=run: r())
        menu.exec(self.tree.viewport().mapToGlobal(pos))
