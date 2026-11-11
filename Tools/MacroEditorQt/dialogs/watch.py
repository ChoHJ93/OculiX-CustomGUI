# -*- coding: utf-8 -*-
"""감시 설정 - 이 매크로가 거는 감시 목록과, 이 매크로 자신의 감시 조건.

둘은 서로 다른 역할이다. 위쪽은 '이 매크로가 도는 동안 무엇을 감시할지',
아래쪽은 '이 매크로를 다른 매크로가 감시로 걸 수 있게 할지' 다. 한 매크로가 둘 다
가질 수는 있지만, 감시로 불려서 도는 동안에는 감시하지 않으므로 그때 위쪽 목록은
쓰이지 않는다.

조건 칸은 속성 패널의 것을 빌려 쓴다 (`ConditionEditor`). 빌리는 동안 패널의
`quiet` 를 올려서 칸의 변화가 매크로 수정으로 기록되지 않게 한다 - 여기서 고치는
것은 초안이다. 끝나면 `release()` 로 돌려놓는다.
"""

import copy

import shared_path  # noqa: F401

from PySide6.QtWidgets import (QCheckBox, QDialog, QGroupBox, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QPushButton,
                               QVBoxLayout, QWidget)

import graph_model
import schema

import workspace
from dialogs import ok_cancel
from properties.condition import ConditionEditor
from properties.form import dim_label
from properties.values import value_to_text

LIST_HELP = (u"목록 순서대로 확인합니다. 이 매크로를 부른 쪽(부모)의 감시가 먼저 돌고, "
             u"이 매크로가 끝나면 이 목록은 걷힙니다. 최상위로 실행하면 실행 내내 "
             u"걸리는 전역 감시가 됩니다.")
CONDITION_HELP = (u"조건은 기다리지 않고 지금 화면만 봅니다 (제한시간은 쓰이지 않습니다). "
                  u"참이면 이 매크로의 노드를 처음부터 실행합니다. 확인할 때마다 "
                  u"화면을 읽으므로 영역을 좁게 잡으세요.")
NO_CANDIDATES = (u"걸 수 있는 감시 매크로가 없습니다.\n\n감시 매크로를 만들려면 그 "
                 u"매크로를 열고 [도구 → 감시 설정] 아래쪽에서 '감시 매크로로 쓴다' 를 "
                 u"켜고 감시 조건을 정하세요.")
MISSING_MARK = u"   ⚠ 감시 매크로가 아니거나 찾을 수 없음"


class WatchDialog(QDialog):

    def __init__(self, window):
        QDialog.__init__(self, window)
        self.window = window
        self.changed = False
        self.panel = window.properties
        self.panel.quiet += 1
        self._released = False
        document = window.document
        data = document.macro.data
        _root, self.editing_sub = document.family_state()
        current = data.get("handlers")
        self.refs = list(current) if isinstance(current, list) else []
        self.watch = copy.deepcopy(graph_model.watch_condition(data))
        self.setWindowTitle(u"감시 설정")
        layout = QVBoxLayout(self)

        # ---------------------------------------------- 이 매크로가 거는 감시
        box = QGroupBox(u"이 매크로가 도는 동안 걸 감시 매크로")
        inner = QVBoxLayout(box)
        inner.addWidget(dim_label(LIST_HELP))
        row = QHBoxLayout()
        self.list = QListWidget()
        self.list.setFixedHeight(110)
        row.addWidget(self.list, 1)
        buttons = QVBoxLayout()
        for text, slot in ((u"추가", self.add), (u"빼기", self.remove),
                           (u"위로", lambda: self.move(-1)),
                           (u"아래로", lambda: self.move(1))):
            button = QPushButton(text)
            button.clicked.connect(lambda _checked=False, run=slot: run())
            buttons.addWidget(button)
        buttons.addStretch(1)
        row.addLayout(buttons)
        inner.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel(u"확인 간격(초)"))
        self.interval = QLineEdit(
            value_to_text((data.get("settings") or {}).get("handlerInterval")))
        self.interval.setFixedWidth(70)
        row.addWidget(self.interval)
        row.addStretch(1)
        inner.addLayout(row)
        if self.editing_sub:
            self.interval.setEnabled(False)
            note = u"하위 매크로는 부모의 간격을 따릅니다"
        else:
            note = (u"비우면 %.1f초. 한 바퀴 확인이 끝난 뒤 이만큼 지나야 다시 "
                    u"확인합니다. 최상위로 실행될 때의 값 하나만 쓰입니다"
                    % graph_model.DEFAULT_HANDLER_INTERVAL)
        inner.addWidget(dim_label(note))
        layout.addWidget(box)

        # ---------------------------------------------- 이 매크로의 감시 조건
        box = QGroupBox(u"이 매크로를 감시 매크로로 쓰기")
        inner = QVBoxLayout(box)
        self.enabled = QCheckBox(u"감시 매크로로 쓴다 (다른 매크로의 감시 목록에 "
                                 u"걸 수 있게 한다)")
        self.enabled.setChecked(self.watch is not None)
        self.enabled.clicked.connect(lambda checked: self.set_watch_enabled(checked))
        inner.addWidget(self.enabled)
        self.holder = QWidget()
        self.holder_box = QVBoxLayout(self.holder)
        self.holder_box.setContentsMargins(0, 4, 0, 0)
        inner.addWidget(self.holder)
        self.editor = None
        layout.addWidget(box)

        layout.addWidget(ok_cancel(self, self.try_accept))
        self.setMinimumWidth(500)
        self._redraw()
        self._show_condition()

    # ------------------------------------------------------------ 감시 목록

    def candidates(self):
        """걸 수 있는 감시 매크로 [(참조, 이름)]."""
        return self.window.document.watch_candidates()

    def _redraw(self, select=None):
        names = dict(self.candidates())
        self.list.clear()
        for ref in self.refs:
            name = names.get(ref)
            self.list.addItem(u"%s%s" % (ref, MISSING_MARK) if name is None
                              else workspace.ref_label(ref, name))
        if select is not None and 0 <= select < self.list.count():
            self.list.setCurrentRow(select)

    def labels(self):
        return [self.list.item(i).text() for i in range(self.list.count())]

    def add(self):
        have = set(self.refs)
        choices = [(r, n) for r, n in self.candidates() if r not in have]
        if not choices:
            self.window.show_info(u"감시 추가", NO_CANDIDATES)
            return False
        picked = self.window.ask_choice(
            u"감시 매크로 추가", u"걸 감시 매크로",
            [workspace.ref_label(r, n) for r, n in choices])
        if picked is None:
            return False
        self.refs.append(choices[picked][0])
        self._redraw(len(self.refs) - 1)
        return True

    def remove(self):
        index = self.list.currentRow()
        if not 0 <= index < len(self.refs):
            return False
        self.refs.pop(index)
        self._redraw(min(index, len(self.refs) - 1))
        return True

    def move(self, delta):
        index = self.list.currentRow()
        target = index + delta
        if not 0 <= index < len(self.refs) or not 0 <= target < len(self.refs):
            return False
        self.refs[index], self.refs[target] = self.refs[target], self.refs[index]
        self._redraw(target)
        return True

    # ------------------------------------------------------------ 감시 조건

    def set_watch_enabled(self, enabled):
        if self.enabled.isChecked() != bool(enabled):
            self.enabled.setChecked(bool(enabled))
        if enabled and self.watch is None:
            self.watch = schema.new_condition("imageExists")
        elif not enabled:
            self.panel.flush()
            self.watch = None
        self._show_condition()

    def _set_watch(self, value):
        self.watch = value

    def _show_condition(self):
        self.panel.clear(self.holder_box)
        self.editor = None
        if self.watch is None:
            self.holder.hide()
            return
        self.editor = ConditionEditor(self.panel, lambda: self.watch, self._set_watch)
        self.holder_box.addWidget(self.editor)
        self.holder_box.addWidget(dim_label(CONDITION_HELP))
        self.holder.show()

    # ---------------------------------------------------------------- 끝내기

    def try_accept(self):
        if self.apply():
            self.accept()
            return True
        return False

    def apply(self):
        window = self.window
        data = window.document.macro.data
        self.panel.flush()              # 조건 칸에 치던 값까지 초안에 넣는다
        interval = None
        text = self.interval.text().strip()
        if text and not self.editing_sub:
            try:
                interval = float(text)
                if interval < 0:
                    raise ValueError
            except ValueError:
                window.show_error(u"입력 오류",
                                  u"확인 간격: 0 이상의 숫자를 적으세요 (%s)" % text)
                return False

        before = copy.deepcopy(data)
        if self.refs:
            data["handlers"] = list(self.refs)
        else:
            data.pop("handlers", None)
        if not self.editing_sub:
            if interval is not None:
                data.setdefault("settings", {})["handlerInterval"] = interval
            elif isinstance(data.get("settings"), dict):
                data["settings"].pop("handlerInterval", None)
        if self.watch is not None:
            data["watch"] = copy.deepcopy(self.watch)
        else:
            data.pop("watch", None)
        self.changed = data != before
        return True

    def release(self):
        """빌린 속성 패널을 돌려놓는다. 창을 닫은 뒤 반드시 부른다.

        닫힌 창의 칸이 나중에 flush 될 때 값을 다시 써 넣지 않게 등록도 버린다.
        """
        if self._released:
            return
        self._released = True
        self.panel.clear(self.holder_box)
        self.panel.quiet -= 1
