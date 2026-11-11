# -*- coding: utf-8 -*-
"""조건 편집기. not / all / any 때문에 자기 자신을 재귀적으로 쓴다."""

import shared_path  # noqa: F401

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QGroupBox,
                               QHBoxLayout, QLabel, QListWidget, QPushButton,
                               QVBoxLayout, QWidget)

import schema

from dialogs import exec_dialog


class ConditionEditor(QWidget):

    def __init__(self, panel, get_cond, set_cond, depth=0):
        QWidget.__init__(self)
        self.panel = panel
        self.get_cond = get_cond
        self.set_cond = set_cond
        self.depth = depth
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.type_combo = None
        self.list = None
        self.rebuild()

    def _cond(self):
        cond = self.get_cond() or {}
        return cond if isinstance(cond, dict) else {}

    def rebuild(self):
        # 조건 종류를 바꾸면 아래 칸들이 통째로 갈린다. 부수기 전에 아직 안
        # 들어간 입력을 먼저 반영한다.
        panel = self.panel
        panel.flush()
        panel.clear(self.box)
        self.list = None
        cond = self._cond()

        header = QHBoxLayout()
        header.addWidget(QLabel(u"조건"))
        combo = QComboBox()
        keys = list(schema.CONDITION_TYPES)
        for key in keys:
            combo.addItem(schema.CONDITION_TYPES[key]["label"])
        combo.setCurrentIndex(keys.index(cond.get("type"))
                              if cond.get("type") in keys else -1)
        combo.activated.connect(lambda index: self.set_type(keys[index]))
        self.type_combo = combo
        header.addWidget(combo, 1)
        holder = QWidget()
        holder.setLayout(header)
        header.setContentsMargins(0, 0, 0, 0)
        self.box.addWidget(holder)

        ctype = cond.get("type")
        if ctype not in schema.CONDITION_TYPES:
            return
        body = QWidget()
        inner = QVBoxLayout(body)
        inner.setContentsMargins(14, 2, 0, 0)
        self.box.addWidget(body)
        for field in schema.CONDITION_TYPES[ctype]["fields"]:
            if not panel.field_visible(field):
                continue
            if field["type"] == "condition":
                group = QGroupBox(field["label"])
                sub = QVBoxLayout(group)
                sub.addWidget(ConditionEditor(
                    panel, lambda f=field: self._cond().get(f["name"]),
                    lambda value, f=field: self._set_sub(f["name"], value),
                    self.depth + 1))
                inner.addWidget(group)
            elif field["type"] == "condition_list":
                self._build_list(inner, field)
            else:
                panel.build_field(inner, field, self.get_cond())

    def set_type(self, new_type):
        """조건 종류를 바꾼다. 같은 종류면 아무 일도 없다."""
        if new_type == self._cond().get("type"):
            return False
        self.set_cond(schema.new_condition(new_type))
        self.rebuild()
        return True

    def _set_sub(self, name, value):
        cond = self._cond()
        cond[name] = value
        self.set_cond(cond)

    # ------------------------------------------------- 조건 목록 (AND / OR)

    def _build_list(self, layout, field):
        cond = self.get_cond() or {}
        self.items = cond.setdefault(field["name"], [])
        group = QGroupBox(field["label"])
        row = QHBoxLayout(group)
        self.list = QListWidget()
        self.list.setFixedHeight(22 * max(2, min(6, len(self.items) + 1)) + 6)
        for item in self.items:
            self.list.addItem(schema.describe_condition(item))
        row.addWidget(self.list, 1)
        buttons = QVBoxLayout()
        for text, slot in ((u"추가", self.add_item), (u"편집", self.edit_item),
                           (u"삭제", self.remove_item)):
            button = QPushButton(text)
            button.clicked.connect(lambda _checked=False, run=slot: run())
            buttons.addWidget(button)
        row.addLayout(buttons)
        layout.addWidget(group)

    def _after_list_change(self):
        self.panel.changed()
        self.rebuild()

    def add_item(self):
        new = schema.new_condition("imageExists")
        if not self.panel.window.ask_condition(new):
            return False
        self.items.append(new)
        self._after_list_change()
        return True

    def edit_item(self):
        index = self.list.currentRow()
        if index < 0 or index >= len(self.items):
            return False
        if not self.panel.window.ask_condition(self.items[index]):
            return False
        self._after_list_change()
        return True

    def remove_item(self):
        index = self.list.currentRow()
        if index < 0 or index >= len(self.items):
            return False
        self.items.pop(index)
        self._after_list_change()
        return True


def edit_condition_dialog(window, cond):
    """조건 하나를 따로 뜬 창에서 고친다. [확인] 을 누르면 cond 에 반영하고 True.

    편집은 사본에 한다. 취소하면 원본이 그대로여야 하고, 창이 쓰는 dict 와 원본이
    같은 객체면 [확인] 때 비우고 채우는 과정에서 원본까지 비워진다 (tkinter
    편집기에서 실제로 났던 버그다 - 빈 조건 {} 이 목록에 'None' 으로 떴다).
    """
    panel = window.properties
    dialog = QDialog(window)
    dialog.setWindowTitle(u"조건 편집")
    layout = QVBoxLayout(dialog)
    holder = {"cond": dict(cond)}
    editor = ConditionEditor(panel, lambda: holder["cond"],
                             lambda value: holder.update(cond=value), depth=1)
    layout.addWidget(editor)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText(u"확인")
    buttons.button(QDialogButtonBox.Cancel).setText(u"취소")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.resize(460, 380)
    # 이 창에서 고치는 것은 사본이다. 취소했는데 수정으로 기록되면 안 된다.
    panel.quiet += 1
    try:
        accepted = exec_dialog(dialog)
        if accepted:
            panel.flush()               # 칸에 치던 값까지 넣은 뒤에 가져온다
            picked = dict(holder["cond"])
            cond.clear()
            cond.update(picked)
        # 닫힌 창의 칸이 나중에 flush 될 때 값을 다시 써 넣지 않게 등록을 버린다
        panel.clear(editor.box)
    finally:
        panel.quiet -= 1
    return accepted
