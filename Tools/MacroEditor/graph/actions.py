# -*- coding: utf-8 -*-
"""노드 그래프의 편집 동작: 추가, 삭제, 복사/붙여넣기, 복제, 정렬, 찾기.

동작은 매크로 데이터(`graph_model.Graph`)를 고친 뒤 `_commit()` 을 부른다.
`_commit()` 이 장면을 다시 짓고 `Document.mark_dirty()` 를 불러서 실행 취소
기록에 남긴다. 노드가 생기거나 사라지는 편집은 장면 항목을 하나씩 맞추지 않고
통째로 다시 짓는다 - 수십 개 규모에서는 그편이 단순하고 충분히 빠르다.

복사/붙여넣기는 클립보드에 JSON 글자로 오간다. 옮길 때 노드 id 를 새로 발급하고
이미지 파일까지 따라 옮기는 규칙은 `nodeclip` 에 있다.
"""

import copy
import os

import shared_path  # noqa: F401

from PySide6.QtWidgets import QApplication

import graph_model
import nodeclip
import schema

import workspace
from graph.items import HEADER_H, NODE_W, WireItem

ONLY_IN_GRAPH = u"노드 모드에서만 됩니다"


class GraphActions(object):

    def __init__(self, window):
        self.window = window

    # ------------------------------------------------------------------ 공통

    @property
    def graph(self):
        document = self.window.document
        return document.graph if document.mode == "graph" else None

    def ready(self):
        if self.graph is None:
            self.window.set_status(ONLY_IN_GRAPH)
            return False
        return True

    def _commit(self, select=None, active=None):
        self.window.rebuild_scene(select=select, active=active)
        self.window.document.mark_dirty()

    def _picked(self):
        return self.window.picked_ids()

    # ------------------------------------------------------------------ 추가

    def add_node(self, stype, x=None, y=None):
        """노드를 만든다. 좌표는 장면 좌표. 없으면 보이는 화면의 왼쪽 위 근처."""
        if not self.ready():
            return None
        if x is None or y is None:
            spot = self.window.view.mapToScene(80, 80)
            x, y = spot.x(), spot.y()
        node = dict(schema.new_step(stype))
        for key in ("then", "else", "steps"):      # 트리 형식 전용 필드
            node.pop(key, None)
        self.graph.add_node(node, int(x), int(y))
        self._commit(select=[node["id"]], active=node["id"])
        self.window.set_status(u"노드 추가: %s" % schema.step_label(stype))
        return node

    def add_call_node(self, ref, x=None, y=None):
        """매크로 `ref` 를 부르는 호출 노드를 만든다."""
        if not self.ready() or not ref:
            return None
        if self.window.document.is_self_reference(ref) and \
                not self.window.ask_yes_no(
                    u"자기 자신 호출",
                    u"지금 편집 중인 매크로를 호출하려 합니다.\n"
                    u"순환 호출이 되어 실행이 중단됩니다. 그래도 추가할까요?"):
            return None
        node = self.add_node("call", x, y)
        if node is None:
            return None
        node["macro"] = ref
        node["label"] = ref.split("/")[-1]
        self._commit(select=[node["id"]], active=node["id"])
        self.window.set_status(u"호출 노드 추가: %s" % ref)
        return node

    def drop_call_node(self, ref, scene_pos):
        """라이브러리에서 끌어다 놓은 자리에 호출 노드를 만든다."""
        return self.add_call_node(ref, scene_pos.x() - NODE_W / 2.0,
                                  scene_pos.y() - HEADER_H / 2.0)

    # ------------------------------------------------------------------ 삭제

    def delete_selection(self):
        """고른 노드를 지운다. 노드를 고르지 않았으면 고른 연결선을 끊는다."""
        if not self.ready():
            return False
        picked = self._picked()
        if picked:
            return self.delete_nodes(picked)
        scene = self.window.scene
        wires = [item for item in scene.selectedItems()
                 if isinstance(item, WireItem)] if scene is not None else []
        if not wires:
            return False
        for wire in wires:
            self.graph.disconnect(wire.source.node_id, wire.pin)
        self._commit()
        self.window.set_status(u"연결 %d개 삭제" % len(wires))
        return True

    def delete_nodes(self, node_ids):
        ids = [i for i in node_ids if self.graph.node(i) is not None]
        if not ids:
            return False
        for node_id in ids:
            self.graph.remove_node(node_id)
        self._commit()
        self.window.set_status(u"노드 %d개 삭제" % len(ids))
        return True

    # ------------------------------------------------------------ 노드 상태

    def set_entry(self, node_id):
        if not self.ready() or self.graph.node(node_id) is None:
            return False
        self.graph.entry = node_id
        self._commit(select=self._picked())
        return True

    def toggle_enabled(self, node_id=None):
        """노드를 쓰지 않게 하거나 다시 쓰게 한다. id 가 없으면 활성 노드."""
        if not self.ready():
            return False
        node = self.graph.node(node_id or self.window.active_id())
        if node is None:
            self.window.set_status(u"노드를 먼저 고르세요")
            return False
        if node.get("enabled") is False:
            node.pop("enabled", None)
        else:
            node["enabled"] = False
        self._commit(select=self._picked(), active=node["id"])
        return True

    def toggle_images(self, node_id):
        """이미지 미리보기를 접었다 폈다 한다.

        보기 설정이라 실행 결과에는 영향이 없다. 기본값(펼침)이면 키를 남기지 않는다.
        """
        node = self.graph.node(node_id) if self.graph is not None else None
        if node is None:
            return False
        ui = node.setdefault("ui", {})
        if ui.get("imagesCollapsed"):
            ui.pop("imagesCollapsed", None)
        else:
            ui["imagesCollapsed"] = True
        self._commit(select=self._picked())
        return True

    # ------------------------------------------------- 복사 / 붙여넣기 / 복제

    def copy_selection(self):
        """고른 노드를 클립보드에 담는다. 담은 개수를 돌려준다.

        노드 사이의 연결도 함께 담는다. 선택 밖으로 나가던 연결은 뺀다 -
        붙여넣는 곳에 그 상대가 없기 때문이다.
        """
        window = self.window
        picked = self._picked()
        if self.graph is None or not picked:
            window.log_line(u"복사할 노드를 먼저 고르세요", "err")
            return 0
        payload = nodeclip.pack(self.graph, set(picked),
                                source_dir=window.document.resource_dir,
                                source_name=window.document.macro.data.get("name") or u"")
        if payload is None:
            return 0
        QApplication.clipboard().setText(nodeclip.dumps(payload))
        window.log_line(u"노드 %d개 복사 (연결 %d개)"
                        % (len(payload["nodes"]), len(payload["links"])), "ok")
        return len(payload["nodes"])

    def paste_clipboard(self, at=None):
        """클립보드의 노드 꾸러미를 심는다. 새로 생긴 노드 id 목록.

        `at` 은 놓을 장면 좌표 (x, y) - 꾸러미의 왼쪽 위 모서리 기준. 없으면
        원래 자리에서 조금 밀어 놓는다.
        """
        window = self.window
        if not self.ready():
            return []
        payload = nodeclip.loads(QApplication.clipboard().text() or None)
        if payload is None:
            window.log_line(u"클립보드에 붙여넣을 노드가 없습니다", "err")
            return []
        image_map, notes, copied = nodeclip.import_images(
            payload, window.document.resource_dir)
        for tag, line in notes:
            window.log_line(line, tag)
        if copied:
            # 폴더에 파일이 늘었다. 프로젝트 패널이 낡은 목록을 들고 있으면
            # 방금 가져온 그림이 없는 것처럼 보인다.
            window.project.refresh()
        new_ids = nodeclip.paste(self.graph, payload, at=at, image_map=image_map)
        if not new_ids:
            return []
        self._commit(select=new_ids, active=new_ids[0])
        source = payload.get("sourceName")
        window.log_line(u"노드 %d개 붙여넣기%s"
                        % (len(new_ids), (u" (원본: %s)" % source) if source else u""),
                        "ok")
        # `./이름` 하위 매크로 참조는 그 가족 안에서만 뜻이 있어서, 다른 매크로에
        # 붙이면 가리킬 곳이 없어진다. 몰래 고치는 대신 어디가 깨졌는지 알린다.
        for line in self.check_call_targets(only=set(new_ids)):
            window.log_line(u"주의: %s" % line, "err")
        return new_ids

    def duplicate_selection(self):
        """고른 노드를 그 자리 옆에 복제한다. 새로 생긴 노드 id 목록.

        여럿이면 노드 사이의 연결까지 살려야 하는데 그 규칙은 nodeclip 에
        있으므로 복사/붙여넣기 경로를 그대로 쓴다. 그 대가로 클립보드 내용은
        덮어쓰인다.
        """
        if not self.ready():
            return []
        picked = self._picked()
        if not picked:
            self.window.log_line(u"복제할 노드를 먼저 고르세요", "err")
            return []
        if len(picked) > 1:
            return self.paste_clipboard() if self.copy_selection() else []
        clone = copy.deepcopy(self.graph.node(picked[0]))
        clone.pop("id", None)
        ui = clone.setdefault("ui", {})
        ui["x"] = ui.get("x", 0) + 30
        ui["y"] = ui.get("y", 0) + 30
        self.graph.add_node(clone)
        self._commit(select=[clone["id"]], active=clone["id"])
        self.window.set_status(u"복제됨")
        return [clone["id"]]

    # ------------------------------------------------------------------ 정렬

    def auto_layout(self):
        """시작 노드부터 폭 우선으로 훑어 열/행에 배치한다."""
        if not self.ready():
            return False
        graph = self.graph
        if not graph.entry:
            self.window.set_status(u"시작 노드가 없습니다")
            return False
        depth, order, seen = {}, [], set()
        queue = [(graph.entry, 0)]
        while queue:
            node_id, level = queue.pop(0)
            if node_id in seen or graph.node(node_id) is None:
                continue
            seen.add(node_id)
            depth[node_id] = level
            order.append(node_id)
            for link in graph.outgoing(node_id):
                queue.append((link.get("to"), level + 1))
        rows = {}
        for node_id in order:
            level = depth[node_id]
            row = rows.get(level, 0)
            rows[level] = row + 1
            graph.move_node(node_id, 60 + level * 280, 60 + row * 190)
        loose = 0
        for node in graph.nodes:
            if node.get("id") not in seen:
                graph.move_node(node["id"], 60, 60 + (len(rows) + loose) * 190)
                loose += 1
        self._commit(select=self._picked())
        self.window.view.fit_all()
        self.window.set_status(u"노드를 정렬했습니다")
        return True

    # ------------------------------------------------------- 검색 / 찾기

    def palette_items(self):
        """추가할 수 있는 것 전부 [(제목, 보조 설명, 값)].

        값은 ("node", 종류) 또는 ("call", 매크로 참조).
        """
        document = self.window.document
        items = []
        for group, entries in schema.grouped_types().items():
            for stype, label in entries:
                items.append((label, group, ("node", stype)))
        for ref, _name, _path in document.sub_macros():
            items.append((u"호출: %s" % ref[2:], u"하위 매크로", ("call", ref)))
        for ref, name in workspace.available_macros():
            if document.is_self_reference(ref):
                continue
            extra = u"매크로" if name == ref else u"매크로 — %s" % name
            items.append((u"호출: %s" % ref, extra, ("call", ref)))
        return items

    def add_from_palette(self, value, at=None):
        """팔레트에서 고른 것을 그래프에 놓는다. 만든 노드를 돌려준다."""
        kind, key = value
        x, y = at if at else (None, None)
        if kind == "call":
            return self.add_call_node(key, x, y)
        return self.add_node(key, x, y)

    def finder_items(self):
        items = []
        for node in (self.graph.nodes if self.graph is not None else []):
            title = u"%s  %s" % (node.get("id"), node.get("label")
                                 or schema.step_label(node.get("type")))
            items.append((title, schema.summarize(node), node.get("id")))
        return items

    def reveal_node(self, node_id):
        """노드를 고르고 화면 가운데로 가져온다. 없는 노드면 False."""
        window = self.window
        if self.graph is None or self.graph.node(node_id) is None \
                or window.scene is None:
            window.set_status(u"이 매크로에 없는 노드입니다: %s" % node_id)
            return False
        window.scene.active_id = node_id
        window.scene.select_ids([node_id])
        window.view.center_on_node(node_id)
        window.view.setFocus()
        return True

    # ------------------------------------------------------------------ 검사

    def check_call_targets(self, only=None):
        """호출 노드가 가리키는 매크로의 존재와 순환을 확인한다. 문제 글 목록.

        `only` 에 노드 id 집합을 주면 그 노드들만 본다. 노드를 붙여넣은
        직후처럼 방금 들어온 것만 짚어야 할 때 쓴다.
        """
        problems = []
        graph = self.graph
        if graph is None:
            return problems
        base = self.window.document.macro.folder or workspace.MACROS_DIR
        for node in graph.nodes:
            if node.get("type") != "call":
                continue
            node_id = node.get("id")
            if only is not None and node_id not in only:
                continue
            ref = node.get("macro")
            if not ref:
                problems.append(u"노드 %s: 호출할 매크로가 지정되지 않았습니다"
                                % node_id)
                continue
            resolved = graph_model.resolve_macro_ref(ref, base)
            if resolved is None:
                problems.append(u"노드 %s: 호출 대상을 찾을 수 없습니다 (%s)"
                                % (node_id, ref))
                continue
            # 하위 매크로는 그 부모/형제만 부를 수 있다. 엔진도 거부하지만
            # 실행할 때가 아니라 지금 알아야 한다.
            target_dir = os.path.dirname(os.path.abspath(resolved))
            target_owner = graph_model.family_root(target_dir)
            if target_owner != target_dir and \
                    os.path.normcase(target_owner) != \
                    os.path.normcase(graph_model.family_root(base)):
                problems.append(
                    u"노드 %s: '%s' 는 다른 매크로의 하위 매크로입니다. "
                    u"하위 매크로는 부모와 형제만 호출할 수 있습니다"
                    % (node_id, ref))
                continue
            cycle = graph_model.find_call_cycle(ref, base)
            if cycle:
                names = [os.path.basename(os.path.dirname(p)) for p in cycle]
                problems.append(u"노드 %s: 순환 호출 (%s)"
                                % (node_id, u" -> ".join(names)))
                continue
            # 넘기는 값이 대상의 선언과 맞는지. 대상 매크로에서 이름을 바꾸면
            # 여기 값이 고아가 된다.
            target = graph_model.read_macro_file(resolved)
            if target is None:
                continue
            _values, trouble = graph_model.bind_params(
                target, node.get("args"), allow_refs=True)
            for line in trouble:
                problems.append(u"노드 %s (%s): %s" % (node_id, ref, line))
        return problems

    # ------------------------------------------------------------ 우클릭 메뉴
    # [(글, 동작)] 목록을 돌려준다. None 은 구분선, 동작이 list 면 하위 메뉴다.

    def node_menu(self, node_id, at):
        window = self.window
        node = self.graph.node(node_id)
        picked = self._picked()
        count = len(picked)
        entries = []
        # 노드를 하나만 골랐을 때만. 여러 개면 어디서 시작할지 모호하다.
        if count == 1:
            entries += [(u"이 노드부터 실행 (Shift+F5)",
                         lambda: window.runs.run(start_node=node_id)), None]
        entries.append((u"시작 노드로 지정", lambda: self.set_entry(node_id)))
        entries.append((u"사용 안 함으로" if node.get("enabled") is not False
                        else u"다시 사용", lambda: self.toggle_enabled(node_id)))
        entries.append(((u"선택한 노드 %d개 복제 (Ctrl+D)" % count) if count > 1
                        else u"복제 (Ctrl+D)", self.duplicate_selection))
        entries.append(None)
        entries.append(((u"선택한 노드 %d개 복사 (Ctrl+C)" % count) if count > 1
                        else u"복사 (Ctrl+C)", self.copy_selection))
        entries.append((u"붙여넣기 (Ctrl+V)", lambda: self.paste_clipboard(at)))
        if node.get("type") == "call":
            entries += [None, (u"호출 대상 열기",
                               lambda: window.open_macro_ref(node.get("macro")))]
        entries.append(None)
        if count > 1 and node_id in picked:
            entries.append((u"선택한 노드 %d개 삭제" % count,
                            lambda: self.delete_nodes(list(picked))))
        else:
            entries.append((u"삭제", lambda: self.delete_nodes([node_id])))
        return entries

    def empty_menu(self, at, global_pos=None):
        window = self.window
        groups = []
        for group, types in schema.grouped_types().items():
            groups.append((group, [
                (label, lambda t=stype: self.add_node(t, at[0], at[1]))
                for stype, label in types]))
        return [
            (u"노드 검색해서 추가...  (Tab)",
             lambda: window.open_node_palette(at, global_pos)),
            (u"노드 추가", groups),
            (u"붙여넣기 (Ctrl+V)", lambda: self.paste_clipboard(at)),
            None,
            (u"보기 초기화", window.reset_view),
            (u"자동 정렬", self.auto_layout),
        ]
