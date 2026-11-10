# -*- coding: utf-8 -*-
"""실행 취소 / 다시 실행 - 매크로 데이터의 스냅샷 기록.

편집 동작마다 되돌리는 방법을 따로 만들지 않는다. 매크로는 JSON 데이터
하나이므로, 바뀔 때마다 전체를 글자로 떠 두고 되돌릴 때 통째로 갈아 끼운다.
동작 종류가 늘어도 이 모듈은 고칠 필요가 없다.

`base` 는 "지금 화면에 있는 상태" 의 스냅샷이다. `commit()` 은 현재 데이터가
그것과 다를 때만 예전 것을 undo 쪽에 쌓는다. 그래서 같은 상태로 여러 번
불러도 기록이 늘지 않는다.

tkinter 에 의존하지 않는다. 언제 commit 할지(입력이 잠잠해졌을 때)는
편집기(`MacroEditorApp._schedule_history`)가 정한다.
"""

import json

# 마지막 선택 노드는 편집 내용이 아니다. 노드를 눌러 보기만 해도 바뀌므로
# 스냅샷에 넣으면 되돌릴 것이 없는데 기록이 생긴다.
IGNORED_KEYS = ("lastSelected",)

DEFAULT_LIMIT = 100


def snapshot(data):
    """비교하고 되살릴 수 있는 글자로. 키 순서는 그대로 둔다."""
    slim = dict((k, v) for k, v in data.items() if k not in IGNORED_KEYS)
    return json.dumps(slim, ensure_ascii=False, sort_keys=False)


class History(object):

    def __init__(self, limit=DEFAULT_LIMIT):
        self.limit = limit
        self.base = None
        self._undo = []
        self._redo = []

    def reset(self, data):
        """새 매크로를 열었을 때. 지난 매크로의 기록을 버린다."""
        self.base = snapshot(data)
        self._undo = []
        self._redo = []

    def commit(self, data):
        """현재 상태를 기록한다. 실제로 달라졌으면 True."""
        current = snapshot(data)
        if self.base is None:
            self.base = current
            return False
        if current == self.base:
            return False
        self._undo.append(self.base)
        if len(self._undo) > self.limit:
            del self._undo[:len(self._undo) - self.limit]
        self.base = current
        self._redo = []
        return True

    def can_undo(self):
        return bool(self._undo)

    def can_redo(self):
        return bool(self._redo)

    def undo(self, data):
        """한 단계 전의 데이터(dict)를 돌려준다. 없으면 None.

        아직 기록되지 않은 변경이 있으면 먼저 기록한다. 그래야 그 변경이
        되돌려지고, 다시 실행으로 돌아올 수도 있다.
        """
        self.commit(data)
        if not self._undo:
            return None
        self._redo.append(self.base)
        self.base = self._undo.pop()
        return json.loads(self.base)

    def redo(self, data):
        """되돌린 것을 다시 적용한 데이터(dict). 없으면 None.

        되돌린 뒤 무언가 고쳤으면 commit 이 다시 실행 목록을 비운다.
        """
        self.commit(data)
        if not self._redo:
            return None
        self._undo.append(self.base)
        self.base = self._redo.pop()
        return json.loads(self.base)
