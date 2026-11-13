# -*- coding: utf-8 -*-
"""화면에서 집는 동작. 속성 패널의 [찍기] [드래그] [캡처] [선택] 버튼이 부른다.

흐름은 늘 같다: 편집기 창을 숨긴다 → 화면에서 집는다 → 창을 되돌린다 → 찍은
값을 **저장 값(기준 좌표)** 으로 바꾼다 → 칸에 넣는다.

해상도 대응을 쓰는 매크로는 지금 게임 창이 기준 크기와 다를 수 있다. 매크로에는
기준 좌표만 저장하므로 찍은 값을 되돌려야 한다 (`coordinate_view`). 되돌릴 수
없으면 (게임 창을 못 찾음) 넣지 않고 이유를 알린다 - 변환 없이 넣으면 틀린 값이
조용히 기준 좌표로 들어간다.

`ask_point` / `ask_region` / `ask_color` / `capture_file` / `settle` 은 실제
화면을 건드리는 부분이다. `qttest` 가 이것들을 바꿔 끼운다.
"""

import os

import shared_path  # noqa: F401

from PySide6.QtWidgets import QApplication

import graph_model
import runner

import scaling_qt
import workspace
from picking import overlay, screen
from picking.images import ImagePickerDialog
from picking.keys import KeyPickerDialog
from properties.values import text_to_value, value_to_text

HIDE_SETTLE_MS = 80             # 창을 숨긴 뒤 화면이 다시 그려질 시간
COLOR_SETTLE_MS = 180           # 오버레이를 걷은 뒤 색을 읽기까지
CAPTURE_SETTLE_MS = 350         # 오버레이를 걷은 뒤 캡처하기까지
MATCH_SLACK = 8                 # 좌표계 대조에서 같은 색으로 보는 채널 차이


class PickActions(object):

    def __init__(self, window):
        self.window = window
        self.settle = screen.settle

    # ------------------------------------------------------- 화면을 건드리는 부분

    def ask_point(self):
        return overlay.pick_point()

    def ask_region(self):
        return overlay.pick_region()

    def ask_color(self):
        """{"point": [x, y], "rgb": [r, g, b]} 또는 None."""
        point = overlay.pick_point()
        if not point:
            return None
        # 오버레이가 덮고 있으면 오버레이 색이 읽힌다. 걷힌 화면이 다시 그려질
        # 때까지 기다린 뒤 읽는다.
        self.settle(COLOR_SETTLE_MS)
        rgb = screen.read_pixel(*point)
        if rgb is None:
            return None
        return {"point": list(point), "rgb": list(rgb)}

    def capture_file(self, region, dest):
        """OculiX 에게 영역 캡처를 시킨다. (성공?, 실패 이유)."""
        return runner.capture_region(
            *region, dest_png=dest,
            on_line=lambda text: self.window.log_line(text))

    def read_pixel_oculix(self, x, y):
        return runner.read_pixel_via_oculix(x, y)

    def hidden(self, func):
        """편집기의 창을 모두 숨긴 채 `func` 를 돌리고 되돌린다.

        숨기지 않으면 편집기가 대상을 가리고, 캡처에는 편집기가 찍힌다.
        창 크기·위치·최대화 상태는 Qt 가 그대로 되살린다.
        """
        shown = [w for w in QApplication.topLevelWidgets()
                 if w.isVisible() and not isinstance(w, overlay.Overlay)]
        for widget in shown:
            widget.hide()
        self.settle(HIDE_SETTLE_MS)
        try:
            return func()
        finally:
            for widget in shown:
                widget.show()
            self.window.activateWindow()

    # ------------------------------------------------------------ 해상도 대응

    def coordinate_view(self, target=None):
        """찍은 값을 저장 값(기준 좌표)으로 되돌릴 변환. (변환, 문제).

        변환이 None 이면 찍은 값을 그대로 저장한다. 문제가 있으면 저장하면 안 된다.
        노드의 조각(드래그의 시작/끝)은 `space` 를 노드에 두므로 고른 노드도 본다.
        """
        macro = self.window.document.macro
        spec = macro.scaling
        if not spec:
            return None, None
        selected = self.window.properties.node or {}
        space = ((target or {}).get("space") or selected.get("space")
                 or macro.data.get("space") or graph_model.SPACE_WINDOW)
        size = scaling_qt.primary_size()
        if space == graph_model.SPACE_SCREEN:
            return graph_model.screen_view(spec, size), None
        client = scaling_qt.client_now(spec["window"])
        if client is not None:
            return graph_model.Transform(spec["client"], client), None
        if graph_model.same_size(size, spec["screen"]):
            return None, None           # 기준 환경. 게임을 안 띄운 채 고치는 경우다
        return None, (u"게임 창을 찾지 못해 찍은 값을 기준 좌표로 바꿀 수 "
                      u"없습니다. 게임을 띄운 뒤 다시 찍어 주세요")

    def _refuse(self, problem):
        self.window.log_line(problem, "err")
        self.window.set_status(problem)

    def stored_point(self, point, target=None):
        """찍은 좌표를 저장할 값으로. 저장하면 안 되면 None."""
        view, problem = self.coordinate_view(target)
        if problem:
            self._refuse(problem)
            return None
        if view is None or view.identity:
            return tuple(point)
        stored = tuple(view.inverse_point(point))
        self.window.log_line(u"찍은 좌표 %s -> 저장 값 %s (기준 좌표)"
                             % (tuple(point), stored), "info")
        return stored

    def stored_region(self, region, target=None):
        """찍은 영역을 저장할 값으로. 저장하면 안 되면 None."""
        view, problem = self.coordinate_view(target)
        if problem:
            self._refuse(problem)
            return None
        if view is None or view.identity:
            return tuple(region)
        stored = tuple(view.inverse_region(region))
        self.window.log_line(u"찍은 영역 %s -> 저장 값 %s (기준 좌표)"
                             % (tuple(region), stored), "info")
        return stored

    def warn_if_offscreen(self, point):
        width, height = scaling_qt.primary_size()
        x, y = point[0], point[1]
        if not (0 <= x < width and 0 <= y < height):
            self.window.log_line(
                u"주의: (%d, %d)는 주 모니터(0,0 %dx%d) 밖입니다. 매크로는 주 "
                u"모니터에서만 동작하므로 매칭이 어긋날 수 있습니다."
                % (x, y, width, height), "err")

    # ------------------------------------------------------------ 칸에 넣기

    @staticmethod
    def _put(entry, text):
        """글자 칸에 값을 넣고 반영한다 (Enter 를 친 것과 같다)."""
        entry.setText(text)
        entry.commit()

    def pick_into(self, ftype, entry, target):
        """필드 타입에 맞는 집기를 하고 그 칸에 넣는다. 넣었으면 True."""
        if ftype == "point":
            return self.pick_point(entry, target)
        if ftype == "screenpoint":
            return self.pick_screen_point(entry)
        if ftype == "region":
            return self.pick_region(entry, target)
        if ftype == "points":
            return self.add_waypoint(entry, target)
        if ftype == "rgb":
            return self.pick_color(entry, target)
        if ftype == "window":
            return self.pick_window(target)
        return False

    def pick_point(self, entry, target=None):
        point = self.hidden(self.ask_point)
        if not point:
            return False
        stored = self.stored_point(point, target)
        if stored is None:
            return False
        self._put(entry, u"%d, %d" % tuple(stored))
        self.warn_if_offscreen(point)
        return True

    def window_space(self, point):
        """찍은 점을 창 노드의 좌표계로. 커서가 아직 그 점에 있을 때 부른다.

        못 읽으면 찍은 값을 그대로 쓴다 (주 모니터에서는 둘이 같다).
        """
        found = screen.window_space_cursor()
        return found if found is not None else tuple(point)

    def pick_screen_point(self, entry):
        """창 이동 좌표를 찍는다 (`screenpoint`).

        해상도 대응 변환을 하지 않는다. 창을 어느 모니터 어디에 둘지는 게임 창
        크기와 무관하다. 보조 모니터도 정당한 대상이라 화면 밖 경고도 없다.

        다른 좌표와 달리 **엔진의 창 노드 좌표계** 로 넣는다 (`window_space`).
        찍기와 읽기를 한 번의 숨김 안에서 끝내야 커서가 그 자리에 있다.
        """
        def pick():
            point = self.ask_point()
            return self.window_space(point) if point else None
        point = self.hidden(pick)
        if not point:
            return False
        self._put(entry, u"%d, %d" % tuple(point))
        return True

    def pick_region(self, entry, target=None):
        region = self.hidden(self.ask_region)
        if not region:
            return False
        stored = self.stored_region(region, target)
        if stored is None:
            return False
        self._put(entry, u"%d, %d, %d, %d" % tuple(stored))
        self.warn_if_offscreen(region[:2])
        return True

    def add_waypoint(self, entry, target=None):
        """찍을 때마다 뒤에 이어 붙인다. 경유지는 순서가 의미를 갖는다."""
        point = self.hidden(self.ask_point)
        if not point:
            return False
        stored = self.stored_point(point, target)
        if stored is None:
            return False
        try:
            current = text_to_value("points", entry.text() or u"")
        except ValueError:
            current = []                # 손으로 잘못 적어 뒀으면 새로 시작한다
        current.append([stored[0], stored[1]])
        self._put(entry, value_to_text(current))
        self.warn_if_offscreen(point)
        return True

    def pick_color(self, entry, target):
        """색을 찍는다. 그 자리의 좌표도 함께 채운다."""
        result = self.hidden(self.ask_color)
        if not result:
            return False
        stored = self.stored_point(result["point"], target)
        if stored is None:
            return False
        self._put(entry, value_to_text(result["rgb"]))
        target["point"] = list(stored)
        panel = self.window.properties
        panel.changed()
        panel.rebuild_later()           # 좌표 칸에 새 값을 보인다
        return True

    def pick_window(self, target):
        """창을 눌러서 그 창의 제목/클래스/프로세스로 대상 조건을 채운다."""
        window = self.window
        point = self.hidden(self.ask_point)
        if not point:
            return False
        found = self.window_at(*point)
        if found is None:
            window.set_status(u"그 자리에서 창을 찾지 못했습니다")
            return False
        window.properties.flush()
        for key, value in (("title", found["title"]),
                           ("windowClass", found["class"]),
                           ("process", found.get("process"))):
            if value:
                target[key] = value
            else:
                target.pop(key, None)
        window.log_line(u"창 지정: \"%s\" [%s, %s]. 제목이 바뀌는 앱이면 제목을 "
                        u"비우거나 줄이세요"
                        % (found["title"], found["class"],
                           found.get("process") or u"프로세스 모름"), "info")
        window.properties.changed()
        window.properties.rebuild()
        return True

    def window_at(self, x, y):
        return screen.window_at(x, y)

    # ------------------------------------------------------ 설정 대화상자용

    def pick_plain_region(self):
        """찍은 영역을 저장 값으로 돌려준다 (매크로 설정의 기본 검색 영역)."""
        region = self.hidden(self.ask_region)
        if not region:
            return None
        return self.stored_region(region)

    def pick_scaling_spec(self):
        """게임 창을 눌러 그 창의 지금 크기를 기준으로 삼는다. 설정 dict 또는 None."""
        window = self.window
        point = self.hidden(self.ask_point)
        if not point:
            return None
        found = self.window_at(*point)
        if found is None:
            window.show_error(u"기준 창 등록", u"그 자리에서 창을 찾지 못했습니다.")
            return None
        width, height = scaling_qt.primary_size()
        return {"window": {"class": found["class"], "title": found["title"]},
                "client": list(found["client"]), "screen": [width, height]}

    # ------------------------------------------------------------ 이미지

    def _need_folder(self, why):
        """이미지를 둘 폴더가 있어야 한다. 없으면 저장을 권한다."""
        window = self.window
        if window.document.path:
            return True
        window.show_info(u"먼저 저장", u"%s\n매크로를 먼저 저장해 주세요." % why)
        window.save_macro()
        return bool(window.document.path)

    def capture_destination(self, filename):
        """캡처를 저장할 경로.

        기준 화면에서는 매크로 폴더에 바로 둔다. 다른 화면에서는 `@가로x세로`
        폴더에 둔다 - 같은 이름의 기준 이미지를 덮어쓰면 기준 환경이 망가진다.
        """
        macro = self.window.document.macro
        folder = macro.resource_folder
        spec = macro.scaling
        if not spec:
            return os.path.join(folder, filename)
        size = scaling_qt.primary_size()
        client = scaling_qt.client_now(spec["window"])
        if graph_model.same_size(size, spec["screen"]):
            if client is not None and not graph_model.Transform(
                    spec["client"], client).identity:
                self.window.log_line(
                    u"주의: 게임 창이 기준 크기가 아닙니다. 이 캡처는 기준 "
                    u"이미지로 저장되므로 배율이 어긋납니다", "err")
            return os.path.join(folder, filename)
        target = os.path.join(folder, graph_model.capture_folder_name(size))
        graph_model.write_capture_info(target, size, client)
        return os.path.join(target, filename)

    def capture_image(self, entry):
        """화면에서 영역을 끌어 이미지로 저장하고 그 이름을 칸에 넣는다."""
        window = self.window
        if not self._need_folder(u"이미지를 저장할 위치가 필요합니다."):
            return False
        default = entry.text().strip() or (
            u"image_%d.png" % (window.document.macro.count() + 1))
        filename = window.ask_text(u"이미지 이름", u"저장할 파일 이름", default)
        filename = (filename or u"").strip()
        if not filename:
            return False
        if set('\\/:*?"<>|') & set(filename):
            window.show_error(u"이미지 이름", u"이름에 쓸 수 없는 문자가 있습니다.")
            return False
        if not filename.lower().endswith(".png"):
            filename += ".png"
        # 하위 매크로의 이미지는 부모 폴더에 저장한다 - 가족이 함께 쓴다
        dest = self.capture_destination(filename)
        if os.path.exists(dest) and not window.ask_yes_no(
                u"이미지 이름", u"'%s' 이 이미 있습니다. 덮어쓸까요?\n\n"
                              u"이 이미지를 쓰는 다른 노드도 새 그림을 보게 됩니다."
                % filename):
            return False

        def pick_then_capture():
            """영역 선택과 캡처를 **한 번의 숨김 안에서** 끝낸다.

            둘을 나누면 캡처하는 순간 편집기 창이 이미 화면에 돌아와 있다.
            """
            region = self.ask_region()
            if not region:
                return None, False, u""
            # 오버레이를 걷은 화면이 실제로 다시 그려질 때까지 기다린다.
            # 기다리지 않으면 오버레이가 남은 화면이 찍힌다.
            self.settle(CAPTURE_SETTLE_MS)
            ok, detail = self.capture_file(region, dest)
            return region, ok, detail

        window.set_status(u"OculiX 로 캡처 중... (준비에 몇 초 걸립니다)")
        region, ok, detail = self.hidden(pick_then_capture)
        if region is None:
            window.set_status(u"캡처 취소")
            return False
        if not ok:
            window.log_line(
                u"캡처 실패: %s\n[도구 > 환경 점검] 에서 Java 와 OculiX 를 "
                u"확인하세요." % detail, "err")
            window.set_status(u"캡처 실패")
            return False
        window.images.redraw_nodes()    # 같은 이름을 덮어썼을 수 있다
        self._put(entry, filename)
        window.project.refresh()
        window.log_line(
            u"캡처 저장: %s  영역 %s"
            % (os.path.relpath(dest, window.document.resource_dir), tuple(region)),
            "ok")
        window.set_status(u"캡처 완료: %s" % filename)
        self.warn_if_offscreen(region[:2])
        return True

    def browse_image(self, entry):
        """이미 있는 이미지에서 고른다. 바깥 파일은 매크로 폴더로 복사한다."""
        window = self.window
        if not self._need_folder(u"이미지를 둘 폴더가 필요합니다."):
            return False
        dialog = ImagePickerDialog(window, window.document.resource_dir,
                                   workspace.MACROS_DIR,
                                   current=entry.text().strip() or None)
        accepted = window.run_dialog(dialog)
        if dialog.wants_capture:
            return self.capture_image(entry)
        if not accepted or not dialog.result_name:
            return False
        self._put(entry, dialog.result_name)
        window.project.refresh()
        window.log_line(u"이미지 지정: %s" % dialog.result_name, "ok")
        return True

    # ------------------------------------------------------------------ 키

    def choose_key(self, target):
        """키 선택 창을 띄워 key / modifiers 를 채운다. 바꿨으면 True."""
        window = self.window
        dialog = KeyPickerDialog(window, target.get("key"), target.get("modifiers"))
        if not window.run_dialog(dialog) or not dialog.result_value:
            return False
        picked = dialog.result_value
        target["key"] = picked["key"]
        if picked["modifiers"]:
            target["modifiers"] = picked["modifiers"]
        else:
            target.pop("modifiers", None)
        window.properties.changed()
        window.properties.rebuild()
        return True

    # ------------------------------------------------------------ 좌표계 대조

    def verify_coordinates(self):
        """편집기와 OculiX 가 같은 지점을 가리키는지 실제로 대조한다. 일치하면 True."""
        window = self.window
        window.log_line(u"좌표계 대조: 화면에서 한 점을 찍어 주세요.", "info")
        result = self.hidden(self.ask_color)
        if not result:
            return None
        x, y = result["point"]
        editor_rgb = tuple(result["rgb"])
        window.log_line(u"편집기 (%d, %d) -> %s" % (x, y, editor_rgb), "info")
        window.set_status(u"OculiX 로 같은 좌표 읽는 중...")
        QApplication.processEvents()
        oculix_rgb = self.read_pixel_oculix(x, y)
        if oculix_rgb is None:
            window.log_line(u"OculiX 로 읽지 못했습니다. [도구 > 환경 점검] 에서 "
                            u"Java 와 OculiX 를 확인하세요.", "err")
            window.set_status(u"좌표계 대조 실패")
            return None
        window.log_line(u"OculiX  (%d, %d) -> %s" % (x, y, tuple(oculix_rgb)), "info")
        diff = max(abs(a - b) for a, b in zip(editor_rgb, oculix_rgb))
        if diff <= MATCH_SLACK:
            window.log_line(u"좌표계 일치 (최대 채널 차이 %d)" % diff, "ok")
            window.set_status(u"좌표계 일치")
            return True
        window.log_line(
            u"좌표계 불일치 (최대 채널 차이 %d). 화면이 바뀐 것이 아니라면 편집기가 "
            u"찍은 좌표를 OculiX 가 다르게 해석하는 것입니다." % diff, "err")
        window.set_status(u"좌표계 불일치")
        return False
