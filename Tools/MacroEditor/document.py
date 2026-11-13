# -*- coding: utf-8 -*-
"""열린 매크로 하나의 상태: 로드/저장, 수정 표시, 실행 취소.

화면(창, 패널)은 이 객체의 시그널을 듣고 다시 그린다. 매크로 데이터를 고친
코드는 반드시 `mark_dirty()` 를 부른다 - 실행 취소 기록이 거기에 걸려 있다.
편집 동작마다 되돌리는 코드를 두지 않고, 수정이 잠잠해지면 데이터 전체의
스냅샷을 남긴다 (`history` 모듈). 드래그나 글자 입력처럼 연달아 오는 수정은
한 단계로 묶인다.
"""

import os

import shared_path  # noqa: F401

from PySide6.QtCore import QObject, QTimer, Signal

import graph_model
import history
import model
import schema

import workspace


class Document(QObject):

    # 매크로가 통째로 바뀌었다. "new" | "open" | "restore"(실행 취소) | "reload"
    # | "convert"(트리 -> 그래프)
    changed = Signal(str)
    # 이름·수정 표시·저장 위치가 바뀌었다 (창 제목, 상태줄)
    titleChanged = Signal()
    historyChanged = Signal()

    HISTORY_DELAY_MS = 350

    def __init__(self, parent=None):
        QObject.__init__(self, parent)
        self.macro = model.Macro(graph_model.blank(u"새 매크로"))
        self.graph = None
        self.mode = "tree"
        self.history = history.History()
        # 끄는 도중인가. 화면이 채운다. 도중에 기록을 끊으면 한 번의 이동이
        # 여러 단계로 쪼개진다.
        self.is_busy = lambda: False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._commit_history)
        self._adopt()

    # ------------------------------------------------------------ 갈아 끼우기

    def _adopt(self):
        """self.macro 가 바뀐 뒤 형식과 기록을 맞춘다."""
        self._sync_mode()
        self._timer.stop()
        self.history.reset(self.macro.data)

    def _sync_mode(self):
        if self.macro.is_graph:
            self.mode = "graph"
            self.graph = graph_model.Graph(self.macro.data)
        else:
            self.mode = "tree"
            self.graph = None

    def new(self, name):
        self.macro = model.Macro(graph_model.blank(name))
        self._adopt()
        self.changed.emit("new")
        self.titleChanged.emit()
        self.historyChanged.emit()

    def load(self, path):
        """파일을 연다. 읽지 못하면 예외를 그대로 올린다 (지금 매크로는 그대로)."""
        self.macro = model.Macro.load(path)
        self._adopt()
        self.changed.emit("open")
        self.titleChanged.emit()
        self.historyChanged.emit()

    def save(self, path=None):
        """저장한다. 실패하면 예외를 올린다."""
        target = self.macro.save(path)
        self.titleChanged.emit()
        return target

    def convert_to_graph(self):
        """트리 형식을 그래프 형식으로 바꾼다. 이미 그래프면 False.

        같은 dict 를 비우고 채운다 - 실행 취소 기록이 이어져서 변환도 한 단계로
        되돌릴 수 있다. `from_tree` 는 이름·설정·단계만 옮기므로, 그 밖의 최상위
        항목(매개변수, 감시 설정 등)은 여기서 그대로 넘긴다.
        """
        if self.macro.is_graph:
            return False
        self.flush_history()
        before = self.macro.data
        after = graph_model.from_tree(before).data
        for key, value in before.items():
            if key != "steps" and key not in after:
                after[key] = value
        before.clear()
        before.update(after)
        self._sync_mode()
        self.changed.emit("convert")
        self.mark_dirty()
        return True

    # ------------------------------------------------------------------ 정보

    @property
    def name(self):
        return self.macro.data.get("name") or u"(이름 없음)"

    @property
    def path(self):
        return self.macro.path

    @property
    def dirty(self):
        return self.macro.dirty

    @property
    def resource_dir(self):
        """이미지가 놓이는 폴더. 하위 매크로면 부모 매크로 폴더다."""
        return self.macro.resource_folder

    def family_state(self):
        """(가족 루트 폴더, 하위 매크로 편집 중인가).

        폴더형(macro.json)으로 저장되기 전에는 (None, False) - 파일 하나짜리
        매크로는 폴더를 여럿이 공유해서 하위 매크로를 둘 수 없다.
        """
        if not self.macro.path or \
                os.path.basename(self.macro.path).lower() != "macro.json":
            return None, False
        folder = os.path.abspath(self.macro.folder)
        root = graph_model.family_root(folder)
        return root, os.path.normcase(root) != os.path.normcase(folder)

    def macro_path(self, ref):
        """참조 이름 -> 실제 매크로 json 파일 경로."""
        macros = workspace.MACROS_DIR
        if ref and ref.startswith("./"):
            # 하위 매크로 참조. 지금 열린 매크로의 가족 기준이다.
            base = self.macro.folder or macros
            resolved = graph_model.resolve_macro_ref(ref, base)
            if resolved:
                return resolved
            return os.path.join(graph_model.family_root(base),
                                ref[2:].strip("/"), "macro.json")
        if graph_model.is_standalone_ref(ref):
            return os.path.join(macros, ref)
        return os.path.join(macros, ref, "macro.json")

    def is_self_reference(self, ref):
        if not self.macro.path:
            return False
        return os.path.normcase(os.path.abspath(self.macro_path(ref))) == \
            os.path.normcase(os.path.abspath(self.macro.path))

    def is_loose_in_root(self, ref):
        """Macros 루트에 폴더 없이 놓인 매크로인가.

        이 경우 이미지 기준 폴더가 Macros 루트가 되어 여러 매크로의 이미지가
        한곳에 뒤섞인다. 자기 폴더 안에 있으면 파일 이름이 달라도 문제 없다.
        """
        if not graph_model.is_standalone_ref(ref):
            return False
        parent = os.path.dirname(os.path.abspath(self.macro_path(ref)))
        return os.path.normcase(parent) == os.path.normcase(
            os.path.abspath(workspace.MACROS_DIR))

    def sub_macros(self):
        """지금 가족의 하위 매크로 [(참조, 이름, 경로)]. 가족이 없으면 빈 목록."""
        root, _editing_sub = self.family_state()
        if root is None:
            return []
        try:
            return graph_model.list_sub_macros(root)
        except Exception:
            return []

    def watch_candidates(self):
        """감시로 걸 수 있는 매크로 [(참조, 표시 이름)]. 자기 자신은 뺀다.

        라이브러리 매크로와, 지금 매크로가 가족 안에 있으면 그 가족의 하위
        매크로 중 감시 조건(watch)을 가진 것만 고른다.
        """
        own = os.path.normcase(os.path.abspath(self.macro.path)) \
            if self.macro.path else None
        entries = []
        try:
            entries.extend(graph_model.list_macros(workspace.MACROS_DIR))
        except Exception:
            pass
        entries.extend(self.sub_macros())
        found = []
        for ref, name, path in entries:
            if own and os.path.normcase(os.path.abspath(path)) == own:
                continue
            data = graph_model.read_macro_file(path)
            if data is not None and graph_model.is_watch_macro(data):
                found.append((ref, name))
        return found

    def check_handler_targets(self):
        """이 매크로가 건 감시 매크로를 실제 파일과 대조한다. (오류, 경고).

        엔진도 실행 전에 같은 검사로 거부하지만, 실행할 때가 아니라 지금 알아야
        한다. 트리 형식은 Graph.validate 를 거치지 않으므로 선언 검사도 여기서 한다.
        """
        warnings = []
        errors = []
        if self.mode != "graph":
            errors.extend(graph_model.validate_handler_decl(self.macro.data,
                                                            warnings))
        base = self.macro.folder or workspace.MACROS_DIR
        found, cautions = graph_model.check_handler_refs(
            self.macro.data, base, self.macro.path)
        return errors + found, warnings + cautions

    def unknown_step_types(self):
        """편집기가 모르는 단계 종류 (다른 버전에서 만든 매크로)."""
        return sorted({s.get("type") for s in self.macro.all_steps()
                       if s.get("type") not in schema.STEP_TYPES})

    def flush_last_selected(self):
        """떠나는 매크로의 마지막 선택 노드를 파일에 남긴다. 실패하면 이유를 돌려준다.

        편의 기능이므로 실패해도 매크로를 떠나는 일을 막지 않는다.
        """
        try:
            self.macro.store_last_selected()
        except (OSError, ValueError) as exc:
            return u"%s" % exc
        return None

    # ------------------------------------------------- 수정 / 실행 취소

    def mark_dirty(self):
        self.macro.dirty = True
        self.titleChanged.emit()
        first = not self._timer.isActive()
        self._timer.start(self.HISTORY_DELAY_MS)
        if first:
            # 아직 기록되지 않았어도 되돌릴 것이 생겼다 (실행 취소 버튼을 켠다)
            self.historyChanged.emit()

    def _commit_history(self):
        if self.is_busy():
            self._timer.start(self.HISTORY_DELAY_MS)
            return
        self.history.commit(self.macro.data)
        self.historyChanged.emit()

    def flush_history(self):
        """기다리지 않고 지금까지의 수정을 한 단계로 남긴다."""
        if self._timer.isActive():
            self._timer.stop()
            self.history.commit(self.macro.data)
            self.historyChanged.emit()

    def can_undo(self):
        return self.history.can_undo() or self._timer.isActive()

    def can_redo(self):
        return self.history.can_redo()

    def undo(self):
        self.flush_history()
        return self._step(self.history.undo)

    def redo(self):
        self.flush_history()
        return self._step(self.history.redo)

    def _step(self, step):
        data = step(self.macro.data)
        if data is None:
            self.historyChanged.emit()
            return False
        # 같은 dict 를 비우고 채운다. Macro 객체가 그대로여야 기록이 이어진다.
        keep = self.macro.data.get(graph_model.LAST_SELECTED)
        self.macro.data.clear()
        self.macro.data.update(data)
        if keep:
            self.macro.data[graph_model.LAST_SELECTED] = keep
        self.macro.dirty = True
        self._sync_mode()
        self.changed.emit("restore")
        self.titleChanged.emit()
        self.historyChanged.emit()
        return True
