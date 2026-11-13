# -*- coding: utf-8 -*-
"""이미지 파일 조작: 노드에 지정, 이름 변경, 삭제, 사용처 찾기.

노드는 이미지를 **파일 이름으로만** 참조한다. 기준 폴더는 매크로 폴더이고,
하위 매크로는 부모 폴더다 (가족이 이미지 한 벌을 함께 쓴다). `@가로x세로` 폴더의
같은 이름 파일은 같은 이미지의 다른 화면용 변종이다 - 이름을 바꿀 때 함께 바꾼다.

한 노드가 이미지를 여럿 쓸 수 있다 (드래그의 시작/끝, 조건 안의 이미지).
사용처를 셀 때와 이름을 고칠 때 `schema.image_params` / `schema.rewrite_images`
를 써서 같은 자리를 훑는다.
"""

import json
import os

import shared_path  # noqa: F401

import graph_model
import schema

import workspace
from picking.images import IMAGE_EXT, copy_into_folder

WATCH_SLOT = u"감시 조건"


def _same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _read(path):
    with open(path, "rb") as handle:
        return json.loads(handle.read().decode("utf-8"))


def _steps(data):
    """매크로의 모든 단계 dict (그래프의 노드 또는 트리의 단계 전부)."""
    nodes = data.get("nodes")
    if nodes:
        return list(nodes)
    out = []

    def walk(steps):
        for step in steps or []:
            out.append(step)
            for key in ("then", "else", "steps"):
                walk(step.get(key))

    walk(data.get("steps"))
    return out


class ImageFiles(object):

    def __init__(self, window):
        self.window = window

    def _macros(self):
        """(이미지 기준 폴더, macro json 경로, 내용) - 읽을 수 있는 모든 매크로."""
        try:
            entries = graph_model.list_macros(workspace.MACROS_DIR, include_subs=True)
        except Exception:
            entries = []
        for _ref, _name, path in entries:
            try:
                data = _read(path)
            except Exception:
                continue
            # 하위 매크로의 이미지 기준은 자기 폴더가 아니라 부모 폴더다. 이걸
            # 빼먹으면 부모 이미지를 쓰는 하위가 검색에서 빠져서, '아무도 안 쓰는
            # 이미지' 로 오인해 지우는 사고가 난다.
            yield graph_model.family_root(os.path.dirname(path)), path, data

    def users(self, path):
        """이 이미지를 참조하는 곳 [(매크로 json 경로, 노드 id 또는 자리 이름)]."""
        # 노드는 이름으로 참조한다. `@폴더` 의 변종이라도 사용처는 같다
        target = graph_model.base_image_path(path)
        found = []

        def hit(folder, name):
            full = name if os.path.isabs(name) else os.path.join(folder, name)
            return _same(full, target)

        for folder, macro_path, data in self._macros():
            for step in _steps(data):
                if any(hit(folder, name) for _label, name in schema.image_params(step)):
                    found.append((macro_path, step.get("id")))
            # 감시 조건의 이미지도 사용처다. 빠뜨리면 감시에만 쓰는 이미지가
            # '아무도 안 쓰는 이미지' 로 보여 지워진다.
            if any(hit(folder, name)
                   for name in schema.condition_images(data.get("watch"))):
                found.append((macro_path, WATCH_SLOT))
        return found

    def _rewrite(self, old_name, new_name, folder):
        """`folder` 를 이미지 기준으로 쓰는 매크로들의 참조를 고친다. 고친 파일 수."""
        mapping = {old_name: new_name}
        changed = 0
        for base, macro_path, data in self._macros():
            if not _same(base, folder):
                continue
            before = json.dumps(data, sort_keys=True)
            for step in _steps(data):
                schema.rewrite_images(step, mapping)
            schema.rewrite_condition_images(data.get("watch"), mapping)
            if json.dumps(data, sort_keys=True) == before:
                continue
            try:
                with open(macro_path, "wb") as handle:
                    handle.write(json.dumps(data, ensure_ascii=False,
                                            indent=2).encode("utf-8") + b"\n")
                changed += 1
            except Exception as exc:
                self.window.log_line(u"참조를 고치지 못했습니다 (%s): %s"
                                     % (macro_path, exc), "err")
        return changed

    # ------------------------------------------------------------------ 지정

    def assign(self, path):
        """프로젝트 패널에서 고른 이미지를 지금 고른 노드의 이미지로 넣는다."""
        window = self.window
        step = window.properties.node
        if step is None:
            window.set_status(u"이미지를 지정할 노드를 먼저 선택하세요")
            return False
        if "image" not in [f["name"] for f in schema.fields_for(step.get("type"))]:
            window.set_status(u"'%s' 노드에는 이미지 매개변수가 없습니다"
                              % schema.step_label(step.get("type")))
            return False
        folder = window.document.resource_dir
        if not folder:
            window.set_status(u"매크로를 먼저 저장해야 이미지를 지정할 수 있습니다")
            return False
        path = graph_model.base_image_path(path)
        if _same(os.path.dirname(path), folder):
            value = os.path.basename(path)
        else:
            # 바깥 이미지는 절대 경로로 참조하지 않고 복사해 온다.
            # 절대 경로로 두면 매크로 폴더를 옮기는 순간 깨진다.
            if not window.ask_yes_no(
                    u"이미지 복사",
                    u"이 이미지는 다른 폴더에 있습니다.\n'%s' 로 복사해서 쓸까요?\n\n"
                    u"복사하지 않으면 매크로를 옮겼을 때 깨집니다."
                    % os.path.basename(folder)):
                return False
            value = copy_into_folder(window, folder, path)
            if not value:
                return False
            window.project.refresh()
        window.properties.flush()
        step["image"] = value
        window.properties.rebuild()
        window.node_edited(step)
        window.log_line(u"이미지 지정: %s" % value, "ok")
        return True

    # ------------------------------------------------------------- 이름 변경

    def rename(self, path):
        window = self.window
        title = u"이미지 이름 변경"
        old = os.path.basename(path)
        new = window.ask_text(title, u"새 파일 이름", old)
        new = (new or u"").strip()
        if not new or new == old:
            return False
        if set('\\/:*?"<>|') & set(new):
            window.show_error(title, u"이름에 쓸 수 없는 문자가 있습니다.")
            return False
        if not new.lower().endswith(IMAGE_EXT):
            new += os.path.splitext(old)[1]
        # 노드는 이름으로만 참조하므로 `@폴더` 의 변종도 함께 바꿔야 한다
        base = graph_model.base_image_path(path)
        folder = os.path.dirname(base)
        family = graph_model.image_family(folder, old) or [path]
        renames = [(item, os.path.join(os.path.dirname(item), new)) for item in family]
        if any(os.path.exists(after) for _before, after in renames):
            window.show_error(title, u"같은 이름의 파일이 이미 있습니다: %s" % new)
            return False
        users = self.users(path)
        current = window.document.path
        involved = bool(current) and any(_same(current, p) for p, _slot in users)
        if users and not window.ask_yes_no(
                title, u"이 이미지를 참조하는 곳이 %d곳 있습니다.\n"
                       u"이름을 바꾸면 그 참조도 함께 고칩니다. 계속할까요?" % len(users)):
            return False
        # 참조는 디스크의 파일에 고친다. 열린 매크로가 그중 하나면 메모리의 옛
        # 내용이 나중에 저장되면서 덮어쓰므로, 먼저 정리하고 끝난 뒤 다시 읽는다.
        if involved and not window.confirm_discard():
            return False
        try:
            for before, after in renames:
                os.rename(before, after)
        except OSError as exc:
            window.show_error(title, u"이름을 바꾸지 못했습니다.\n\n%s" % exc)
            return False
        changed = self._rewrite(old, new, folder)
        if involved:
            window.document.macro.dirty = False
            window._load(current)
        window.project.refresh(os.path.join(os.path.dirname(path), new))
        window.log_line(u"이미지 이름 변경: %s -> %s (매크로 %d개 갱신)"
                        % (old, new, changed), "ok")
        return True

    # ------------------------------------------------------------------ 삭제

    def delete(self, path):
        window = self.window
        title = u"이미지 삭제"
        name = os.path.basename(path)
        users = self.users(path)
        message = u"'%s' 파일을 삭제합니다." % name
        if users:
            message += (u"\n\n이 이미지를 참조하는 곳이 %d곳 있습니다. "
                        u"삭제하면 그 단계가 실패합니다." % len(users))
        message += u"\n\n휴지통으로 가지 않으며 되돌릴 수 없습니다. 계속할까요?"
        if not window.ask_yes_no(title, message):
            return False
        try:
            os.remove(path)
        except OSError as exc:
            window.show_error(title, u"삭제하지 못했습니다.\n\n%s" % exc)
            return False
        window.project.refresh()
        self.redraw_nodes()
        window.log_line(u"이미지 삭제: %s" % name, "err")
        return True

    def redraw_nodes(self):
        """이미지 파일이 바뀌었다. 노드에 그려 둔 썸네일을 다시 맞춘다."""
        from graph import items
        items.forget_pixmaps()
        scene = self.window.scene
        if scene is None:
            return
        for item in scene.node_items():
            item.relayout()
            item.update()
