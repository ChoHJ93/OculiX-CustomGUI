# -*- coding: utf-8 -*-
"""매크로 파일을 옮기고 지우는 동작: 이름 변경, 복제, 삭제, 폴더로 정리, 새 하위 매크로.

참조 이름은 세 가지다.
    "Daily"        폴더형 매크로      Macros\\Daily\\macro.json
    "Old.json"     파일 하나짜리      Macros\\Old.json
    "./Helper"     하위 매크로        <지금 가족 폴더>\\Helper\\macro.json

이름을 바꾸면 그 매크로를 부르는 곳(호출 노드, 감시 목록)의 참조도 함께 고친다.
참조는 디스크의 파일에 적으므로, 지금 열린 매크로가 그중 하나면 메모리의 옛
내용이 나중에 저장되면서 고친 것을 덮어쓴다. 그래서 먼저 저장할지 묻고, 끝난 뒤
디스크에서 다시 읽는다.

`Macros\\` 는 버전 관리 밖이다. 지우는 동작은 무엇이 딸려 가는지 알리고 묻는다.
"""

import json
import os
import shutil

import shared_path  # noqa: F401

import graph_model

import workspace

BAD_NAME_CHARS = '\\/:*?"<>|'
HANDLER_SLOT = u"감시목록[%d]"


def _same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _inside(path, folder):
    """path 가 folder 안(또는 그 자체)인가."""
    path = os.path.normcase(os.path.abspath(path))
    folder = os.path.normcase(os.path.abspath(folder))
    return path == folder or path.startswith(folder + os.sep)


def _read(path):
    with open(path, "rb") as handle:
        return json.loads(handle.read().decode("utf-8"))


def _write(path, data):
    with open(path, "wb") as handle:
        handle.write(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
                     + b"\n")


class MacroFiles(object):

    def __init__(self, window):
        self.window = window

    @property
    def document(self):
        return self.window.document

    # ------------------------------------------------------------------ 위치

    def location(self, ref):
        """참조가 가리키는 것. (종류, 옮길 대상 경로, macro json 경로).

        종류는 "sub" | "file" | "folder". 옮길 대상은 파일형이면 그 파일,
        나머지는 매크로 폴더다.
        """
        json_path = self.document.macro_path(ref)
        if ref.startswith("./"):
            return "sub", os.path.dirname(json_path), json_path
        if graph_model.is_standalone_ref(ref):
            return "file", json_path, json_path
        return "folder", os.path.dirname(json_path), json_path

    def _holds_current(self, kind, target):
        """지금 열린 매크로가 이 대상(또는 그 안의 하위 매크로)인가."""
        current = self.document.path
        if not current:
            return False
        return _same(current, target) if kind == "file" else _inside(current, target)

    def callers(self, ref):
        """이 매크로를 부르는 곳 [(매크로 참조, 노드 id 또는 감시 자리, 파일 경로)]."""
        # 폴더가 아니라 파일 경로로 비교한다. 파일 하나짜리 매크로는 여럿이
        # 같은 폴더(Macros 루트)에 있어서 폴더로 비교하면 서로 오인된다.
        target = self.document.macro_path(ref)
        found = []
        try:
            # 하위 매크로도 부르는 쪽이 될 수 있으므로 모든 매크로 파일을 훑는다.
            entries = graph_model.list_macros(workspace.MACROS_DIR, include_subs=True)
        except Exception:
            entries = []
        for other_ref, _name, path in entries:
            try:
                data = _read(path)
            except Exception:
                continue
            folder = os.path.dirname(path)
            for node in data.get("nodes") or []:
                if node.get("type") != "call":
                    continue
                resolved = graph_model.resolve_macro_ref(node.get("macro"), folder)
                if resolved and _same(resolved, target):
                    found.append((other_ref, node.get("id"), path))
            # 감시 목록도 참조다. 빠뜨리면 이름을 바꾼 감시 매크로가 걸려 있던
            # 매크로들이 실행 전 검사에서 전부 막힌다.
            for index, handler in enumerate(graph_model.handler_refs(data)):
                resolved = graph_model.resolve_macro_ref(handler, folder)
                if resolved and _same(resolved, target):
                    found.append((other_ref, HANDLER_SLOT % index, path))
        return found

    def _rewrite(self, callers, new_ref, moved=None):
        """부르는 곳의 참조를 새 이름으로 고친다. 고친 개수.

        `moved` 는 (옛 폴더, 새 폴더). 부르는 파일 자체가 함께 옮겨졌으면
        (이름을 바꾼 매크로의 하위 매크로가 부모를 부르는 경우) 새 위치에서 고친다.
        """
        by_path = {}
        for _ref, slot, path in callers:
            if moved and _inside(path, moved[0]):
                path = os.path.join(moved[1], os.path.relpath(path, moved[0]))
            by_path.setdefault(path, []).append(slot)
        updated = 0
        for path, slots in by_path.items():
            try:
                data = _read(path)
                for node in data.get("nodes") or []:
                    if node.get("id") in slots and node.get("type") == "call":
                        node["macro"] = new_ref
                        updated += 1
                handlers = data.get("handlers")
                if isinstance(handlers, list):
                    for index in range(len(handlers)):
                        if (HANDLER_SLOT % index) in slots:
                            handlers[index] = new_ref
                            updated += 1
                _write(path, data)
            except Exception as exc:
                self.window.log_line(u"참조를 고치지 못했습니다 (%s): %s" % (path, exc),
                                     "err")
        return updated

    def _refresh(self):
        window = self.window
        window.library.refresh()
        window.submacros.refresh()
        window.project.refresh()

    def _name_ok(self, title, name):
        if not name or set(BAD_NAME_CHARS) & set(name):
            self.window.show_error(
                title, u"이름이 비었거나 쓸 수 없는 문자가 있습니다: %s"
                % u" ".join(BAD_NAME_CHARS))
            return False
        return True

    # ------------------------------------------------------------- 이름 변경

    def rename(self, ref):
        window = self.window
        kind, old_target, _old_json = self.location(ref)
        title = u"하위 매크로 이름 변경" if kind == "sub" else u"매크로 이름 변경"
        old_name = os.path.basename(old_target)
        if kind == "file":
            old_name = os.path.splitext(old_name)[0]
        asked = window.ask_text(
            title, u"새 파일 이름" if kind == "file" else u"새 이름", old_name)
        new_name = (asked or u"").strip()
        if not asked or new_name == old_name:
            return False
        if not self._name_ok(title, new_name):
            return False

        parent = os.path.dirname(old_target)
        if kind == "sub":
            new_target, new_ref = os.path.join(parent, new_name), "./" + new_name
        else:
            prefix = ref.rsplit("/", 1)[0] + "/" if "/" in ref else ""
            tail = new_name + ".json" if kind == "file" else new_name
            new_target, new_ref = os.path.join(parent, tail), prefix + tail
        if os.path.exists(new_target):
            window.show_error(title, u"같은 이름이 이미 있습니다: %s" % new_name)
            return False

        callers = self.callers(ref)
        message = u"'%s' 을 '%s' 로 바꿉니다." % (ref, new_ref)
        if callers:
            message += (u"\n\n이 매크로를 호출하는 곳이 %d군데 있습니다. "
                        u"그 참조도 함께 고칩니다." % len(callers))
        if not window.ask_yes_no(title, message):
            return False

        current = self.document.path
        holds = self._holds_current(kind, old_target)
        involved = holds or (current and any(_same(current, p)
                                             for _r, _s, p in callers))
        if involved and not window.confirm_discard():
            return False
        try:
            os.rename(old_target, new_target)
        except OSError as exc:
            window.show_error(title, u"이름을 바꾸지 못했습니다.\n\n%s\n\n"
                              u"그 폴더의 파일이 다른 프로그램에서 열려 있지 않은지 "
                              u"확인하세요." % exc)
            return False

        moved = None if kind == "file" else (old_target, new_target)
        updated = self._rewrite(callers, new_ref, moved)
        self._refresh()
        if involved:
            if not holds:
                reopen = current
            elif kind == "file":
                reopen = new_target
            else:
                reopen = os.path.join(new_target,
                                      os.path.relpath(current, old_target))
            # 수정 여부는 위에서 정리했다. 다시 묻지 않고 디스크에서 읽는다.
            self.document.macro.dirty = False
            if not window._load(reopen):
                window.log_line(u"이름을 바꾼 뒤 다시 열지 못했습니다: %s" % reopen,
                                "err")
        window.log_line(u"매크로 이름 변경: %s -> %s (참조 %d곳 갱신)"
                        % (ref, new_ref, updated), "ok")
        return True

    # ------------------------------------------------------------------ 복제

    def duplicate(self, ref):
        window = self.window
        kind, source, _json = self.location(ref)
        stem, ext = os.path.splitext(source) if kind == "file" else (source, "")
        target = source
        index = 2
        while os.path.exists(target):
            target = "%s_%d%s" % (stem, index, ext)
            index += 1
        try:
            if kind == "file":
                shutil.copyfile(source, target)
            else:
                shutil.copytree(source, target)
        except Exception as exc:
            window.show_error(u"매크로 복제", u"복제하지 못했습니다.\n\n%s" % exc)
            return None
        self._refresh()
        window.log_line(u"매크로 복제: %s" % os.path.basename(target), "ok")
        return target

    # ------------------------------------------------------------------ 삭제

    def delete(self, ref):
        window = self.window
        kind, target, _json = self.location(ref)
        title = u"하위 매크로 삭제" if kind == "sub" else u"매크로 삭제"
        if self._holds_current(kind, target):
            window.show_info(title, u"지금 편집 중인 매크로(또는 그 하위 매크로)입니다. "
                                    u"다른 매크로를 연 뒤 삭제하세요.")
            return False
        if kind == "file":
            message = u"'%s' 파일을 삭제합니다.\n%s" % (ref, target)
        else:
            message = u"'%s' 폴더를 통째로 삭제합니다 (이미지 포함).\n%s" % (ref, target)
            # 부모를 지우면 그 안의 하위 매크로도 함께 사라진다. 폴더 하나로
            # 보여서 놓치기 쉬우므로 몇 개가 딸려 가는지 먼저 알린다.
            subs = graph_model.list_sub_macros(target) if kind == "folder" else []
            if subs:
                message += u"\n\n하위 매크로 %d개도 함께 지워집니다: %s" % (
                    len(subs), u", ".join(r[2:] for r, _n, _p in subs))
        callers = self.callers(ref)
        if callers:
            message += (u"\n\n이 매크로를 호출하는 곳이 %d군데 있습니다. "
                        u"삭제하면 그 호출이 실패합니다." % len(callers))
        message += u"\n\n휴지통으로 가지 않으며 되돌릴 수 없습니다. 계속할까요?"
        if not window.ask_yes_no(title, message):
            return False
        try:
            if kind == "file":
                os.remove(target)
            else:
                shutil.rmtree(target)
        except Exception as exc:
            window.show_error(title, u"삭제하지 못했습니다.\n\n%s" % exc)
            return False
        self._refresh()
        window.log_line(u"매크로 삭제: %s" % ref, "err")
        return True

    # ------------------------------------------------------------ 폴더로 정리

    def foldarize(self, ref):
        """Macros 루트에 놓인 파일 하나짜리 매크로를 자기 폴더로 옮긴다.

        이미지를 매크로 옆에 두려면 폴더형이어야 한다.
        """
        window = self.window
        if not graph_model.is_standalone_ref(ref):
            return False
        title = u"폴더로 정리"
        source = self.document.macro_path(ref)
        folder_name = os.path.splitext(os.path.basename(ref))[0]
        target_dir = os.path.join(os.path.dirname(source), folder_name)
        target = os.path.join(target_dir, "macro.json")
        if os.path.exists(target_dir):
            window.show_error(title, u"'%s' 폴더가 이미 있습니다. 그 폴더의 이름을 "
                                     u"바꾸거나, 이 매크로의 이름을 먼저 바꾸세요."
                              % folder_name)
            return False

        callers = self.callers(ref)
        new_ref = os.path.relpath(target_dir, workspace.MACROS_DIR).replace("\\", "/")
        message = (u"'%s' 를 폴더로 옮깁니다.\n\n  %s\n     ↓\n  %s\\macro.json\n\n"
                   u"이러면 이 매크로가 쓰는 이미지를 같은 폴더에 둘 수 있습니다."
                   % (ref, ref, new_ref))
        if callers:
            message += u"\n\n호출하는 곳 %d군데의 참조도 함께 고칩니다." % len(callers)
        if not window.ask_yes_no(title, message):
            return False

        current = self.document.path
        holds = bool(current) and _same(current, source)
        involved = holds or (current and any(_same(current, p)
                                             for _r, _s, p in callers))
        if involved and not window.confirm_discard():
            return False
        try:
            os.makedirs(target_dir)
            shutil.move(source, target)
        except Exception as exc:
            window.show_error(title, u"옮기지 못했습니다.\n\n%s" % exc)
            return False

        updated = self._rewrite(callers, new_ref)
        self._refresh()
        if involved:
            self.document.macro.dirty = False
            if not window._load(target if holds else current):
                window.log_line(u"정리한 뒤 다시 열지 못했습니다.", "err")
        window.log_line(u"폴더로 정리: %s -> %s (참조 %d곳 갱신)"
                        % (ref, new_ref, updated), "ok")
        return True

    # --------------------------------------------------------- 새 하위 매크로

    def new_submacro(self):
        window = self.window
        title = u"새 하위 매크로"
        if not self.document.path:
            window.show_info(u"먼저 저장", u"하위 매크로를 둘 폴더가 필요합니다.\n"
                                         u"매크로를 먼저 저장해 주세요.")
            return None
        root, _editing_sub = self.document.family_state()
        if root is None:
            window.show_info(title, u"폴더형 매크로(Macros\\이름\\macro.json)에서만\n"
                                    u"하위 매크로를 만들 수 있습니다.\n"
                                    u"라이브러리 우클릭 [폴더로 정리]를 먼저 하세요.")
            return None
        name = window.ask_text(
            title, u"하위 매크로 이름을 입력하세요.\n"
                   u"%s\\<이름>\\macro.json 으로 만들어지고,\n"
                   u"이미지는 부모 폴더의 것을 함께 씁니다." % os.path.basename(root))
        if not name:
            return None
        name = name.strip()
        if not self._name_ok(title, name):
            return None
        target_dir = os.path.join(root, name)
        if os.path.exists(target_dir):
            window.show_error(title, u"같은 이름이 이미 있습니다: %s" % name)
            return None
        data = graph_model.blank(name)
        # 하위 매크로는 부모 설정을 상속한다. 자기 settings 를 남겨 두면
        # 편집기에서 값을 고쳐도 실행에 반영되지 않아 헷갈리므로 아예 뺀다.
        data.pop("settings", None)
        path = os.path.join(target_dir, "macro.json")
        try:
            os.makedirs(target_dir)
            _write(path, data)
        except Exception as exc:
            window.show_error(title, u"만들지 못했습니다.\n\n%s" % exc)
            return None
        self._refresh()
        window.log_line(u"하위 매크로 생성: %s" % name, "ok")
        if window.ask_yes_no(title, u"'%s' 를 만들었습니다. 지금 열어서 편집할까요?"
                             % name):
            window.open_macro_path(path)
        return path
