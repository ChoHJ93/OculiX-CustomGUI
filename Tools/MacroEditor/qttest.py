# -*- coding: utf-8 -*-
"""편집기의 화면 코드 검증. 화면과 무관한 모듈은 `selftest.py` 가 본다.

창을 화면에 띄우지 않고 구성 함수와 동작을 직접 부른다. 대화상자는 `Answers` 가
바꿔 끼운 답으로 지나가고, 화면 집기·실행 프로세스·알림도 가짜로 바꾼다.

실행: .venv\\Scripts\\python.exe Tools\\MacroEditor\\qttest.py

* 화면에 창이 뜨지 않는다 (`QT_QPA_PLATFORM=offscreen`).
* 사용자의 설정 파일, 실행 로그, `Macros\\` 를 읽거나 쓰지 않는다 (임시 폴더로 격리).
* 마우스·키보드 입력을 보내지 않는다.
"""

import json
import os
import shutil
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
_tmp = tempfile.mkdtemp(prefix="qttest_")
_real_settings_env = os.environ.get("OCULIX_EDITOR_SETTINGS")
os.environ["OCULIX_EDITOR_SETTINGS"] = os.path.join(_tmp, "layout.json")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import shared_path  # noqa: E402

import PySide6  # noqa: E402
from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtGui import QColor, QPalette  # noqa: E402

import app as qt_app  # noqa: E402
import coords  # noqa: E402
import graph_model  # noqa: E402
import main_window  # noqa: E402
import runlog as editor_runlog  # noqa: E402
import settings as editor_settings  # noqa: E402
import colors as theme  # noqa: E402
import theme_qt  # noqa: E402
import workspace  # noqa: E402
from graph.items import NodeItem, WireItem  # noqa: E402,F401
from graph.view import MACRO_REF_MIME  # noqa: E402

editor_runlog.LOG_DIR = os.path.join(_tmp, "Runs")
editor_runlog.LATEST = os.path.join(editor_runlog.LOG_DIR, "latest.log")
# [이어서 실행] 기록과 일시정지 신호도 사용자의 Logs\ 가 아니라 임시 폴더에 둔다.
# 실행을 시작하면 기록을 지우므로, 돌려놓지 않으면 사용자의 실패 기록이 사라진다.
import runner as editor_runner  # noqa: E402
editor_runner.RESUME_FILE = os.path.join(_tmp, "resume.json")
editor_runner.PAUSE_FILE = os.path.join(_tmp, "pause.flag")

# 테스트가 보는 매크로 폴더. 저장소에 든 testdata 로 임시 폴더를 채워서 쓴다.
# 사용자의 Macros\ 에 무엇이 있든 결과가 같고, 그 폴더를 건드릴 일도 없다.
TESTDATA = os.path.join(shared_path.EDITOR, "testdata")
MACROS_TEST = os.path.join(_tmp, "Macros")
_real_macros = workspace.MACROS_DIR
shutil.copytree(os.path.join(TESTDATA, "Example"),
                os.path.join(MACROS_TEST, "Example"))
workspace.MACROS_DIR = MACROS_TEST


def _write(path, data):
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    with open(path, "wb") as handle:
        handle.write(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))


def _graph(name, count=3):
    """log 노드가 한 줄로 이어진 그래프."""
    data = graph_model.blank(name)
    for index in range(1, count + 1):
        data["nodes"].append({"type": "log", "label": u"노드 %d" % index,
                              "message": u"%d" % index, "id": "n%d" % index,
                              "ui": {"x": 60 + 300 * (index - 1), "y": 80}})
    for index in range(1, count):
        data["links"].append({"from": "n%d" % index, "pin": "next",
                              "to": "n%d" % (index + 1)})
    data["entry"] = "n1" if count else None
    return data


_write(os.path.join(MACROS_TEST, "GraphDemo", "macro.json"), _graph(u"그래프 예시"))
_write(os.path.join(MACROS_TEST, "Family", "macro.json"), _graph(u"가족", 2))
_write(os.path.join(MACROS_TEST, "Family", "Helper", "macro.json"),
       _graph(u"도우미", 1))
_write(os.path.join(MACROS_TEST, "Loose.json"), _graph(u"루트에 놓인 것", 1))
os.makedirs(os.path.join(MACROS_TEST, "GraphDemo", graph_model.SCALED_FOLDER))
shutil.copy(os.path.join(TESTDATA, "Example", "never_matches.png"),
            os.path.join(MACROS_TEST, "GraphDemo", "sample.png"))

PASS = []
FAIL = []
SKIP = []


def skip(name, reason=""):
    """검증하지 않고 넘어간 항목. 통과가 아니다 - 끝에 개수를 따로 적는다."""
    SKIP.append(name)
    print("  [SKIP] %-46s %s" % (name, reason))


def check(name, condition, detail=""):
    (PASS if condition else FAIL).append(name)
    print("  [%s] %-46s %s" % ("PASS" if condition else "FAIL", name, detail))
    return condition


def section(title):
    print("")
    print("=== %s ===" % title)


try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def macro_file(*parts):
    return os.path.join(MACROS_TEST, *(parts + ("macro.json",)))


def read_json(path):
    with open(path, "rb") as handle:
        return json.loads(handle.read().decode("utf-8"))


class FakeJob(object):
    """실행 프로세스 대신. 테스트가 줄과 종료를 직접 보낸다."""

    def __init__(self, macro_path, on_line, on_done, start_node, resume):
        self.macro_path = macro_path
        self.on_line, self.on_done = on_line, on_done
        self.start_node, self.resume = start_node, resume
        self.running = True
        self.cancelled = False
        self.pause_ok = True
        self.calls = []

    def is_running(self):
        return self.running

    def stop(self):
        self.cancelled = True
        self.calls.append("stop")

    def pause(self):
        self.calls.append("pause")
        return self.pause_ok

    def unpause(self):
        self.calls.append("unpause")

    def finish(self, code):
        self.running = False
        self.on_done(code)


class FakeHotkey(object):

    def __init__(self, owner, on_press):
        self.owner, self.on_press = owner, on_press
        self.active = False
        self.error = None

    def start(self):
        self.active = self.owner.hotkey_ok
        self.error = None if self.active else u"다른 프로그램이 이미 이 키를 쓰고 있습니다"
        return self.active

    def stop(self):
        self.active = False


class Answers(object):
    """대화상자 대신 미리 정한 답을 준다. 무엇을 물었는지 적어 둔다."""

    def __init__(self, window):
        self.asked = []
        self.text = None
        self.yes = True
        self.save = "discard"
        self.file = None
        self.choice = None              # ask_choice 의 답 (위치)
        self.any_file = None            # ask_file 의 답
        self.dialog = None              # run_dialog 대신 부를 함수(dialog) -> bool
        # 화면에서 집기. 실제 화면을 건드리는 부분을 정해 둔 값으로 바꾼다.
        self.point = None               # ask_point 의 답 (x, y)
        self.region = None              # ask_region 의 답 (x, y, w, h)
        self.color = None               # ask_color 의 답 {"point", "rgb"}
        self.found_window = None        # window_at 의 답
        self.capture_ok = True          # capture_file 이 성공하는가
        self.oculix_rgb = None          # read_pixel_oculix 의 답
        self.picks = []                 # 무엇을 집으려 했나
        # 실행. 프로세스, 전역 단축키, Windows 알림, 소리를 실제로 쓰지 않는다.
        self.jobs = []
        self.hotkey_ok = True
        self.notes = []
        self.beeps = []
        runs = window.runs
        runs.start_job = self._start_job
        runs.make_hotkey = lambda on_press: FakeHotkey(self, on_press)
        runs.notify = lambda title, message, on_error=None: \
            self.notes.append((title, message))
        runs.beep = self.beeps.append
        picking = window.picking
        picking.settle = lambda _msec: None
        picking.ask_point = lambda: self._pick("point", self.point)
        picking.ask_region = lambda: self._pick("region", self.region)
        picking.ask_color = lambda: self._pick("color", self.color)
        picking.window_at = lambda x, y: self.found_window
        # 창 이동 좌표는 실제 커서를 다시 읽는다. 테스트에서는 정해 둔 변환을 쓴다.
        self.window_space = None        # None 이면 찍은 값 그대로
        picking.window_space = lambda point: (
            self.window_space(point) if self.window_space else tuple(point))
        picking.capture_file = self._capture
        picking.read_pixel_oculix = lambda x, y: self.oculix_rgb
        window.ask_text = self._text
        window.ask_yes_no = self._yes_no
        window.ask_save_changes = self._save
        window.ask_open_file = self._file
        window.ask_choice = self._choice
        window.ask_file = self._any_file
        window.run_dialog = self._dialog
        window.show_error = lambda title, text: self.asked.append(("error", title, text))
        window.show_info = lambda title, text: self.asked.append(("info", title, text))

    def _text(self, title, label, initial=u""):
        self.asked.append(("text", title, initial))
        value = self.text
        if isinstance(value, list):
            return value.pop(0) if value else None
        return value

    def _yes_no(self, title, text):
        self.asked.append(("yes_no", title, text))
        if isinstance(self.yes, list):
            return self.yes.pop(0) if self.yes else False
        return self.yes

    def _start_job(self, macro_path, on_line, on_done, start_node=None,
                   resume=False):
        job = FakeJob(macro_path, on_line, on_done, start_node, resume)
        self.jobs.append(job)
        return job

    def _pick(self, kind, value):
        self.picks.append(kind)
        if isinstance(value, list) and kind != "color":
            return value.pop(0) if value else None
        return value

    def _capture(self, region, dest):
        self.picks.append(("capture", tuple(region), dest))
        if not self.capture_ok:
            return False, u"OculiX 가 응답하지 않았습니다"
        if not os.path.isdir(os.path.dirname(dest)):
            os.makedirs(os.path.dirname(dest))
        shutil.copy(os.path.join(TESTDATA, "Example", "never_matches.png"), dest)
        return True, dest

    def _choice(self, title, label, labels):
        self.asked.append(("choice", title, list(labels)))
        return self.choice

    def _any_file(self, title, file_filter):
        self.asked.append(("any_file", title, file_filter))
        return self.any_file

    def _dialog(self, dialog):
        """창을 띄우지 않는다. 정해 둔 함수가 창을 조작하고 결과를 돌려준다."""
        self.asked.append(("dialog", type(dialog).__name__))
        self.last_dialog = dialog
        return bool(self.dialog(dialog)) if self.dialog else False

    def _save(self):
        self.asked.append(("save",))
        return self.save

    def _file(self, title, folder):
        self.asked.append(("file", title, folder))
        return self.file

    def kinds(self):
        return [entry[0] for entry in self.asked]


# ---------------------------------------------------------------------------
section(u"환경")

_pinned = None
with open(os.path.join(HERE, "requirements.txt")) as _handle:
    for _line in _handle:
        if _line.startswith("PySide6-Essentials=="):
            _pinned = _line.strip().split("==", 1)[1]
check(u"설치된 PySide6 가 고정 버전과 같음", PySide6.__version__ == _pinned,
      u"%s / %s" % (PySide6.__version__, _pinned))
check(u"테스트가 실제 설정 파일을 건드리지 않음",
      editor_settings.PATH == os.environ["OCULIX_EDITOR_SETTINGS"]
      and editor_settings.PATH.startswith(_tmp), editor_settings.PATH)
check(u"테스트가 실제 매크로 폴더를 보지 않음",
      workspace.MACROS_DIR.startswith(_tmp) and workspace.MACROS_DIR != _real_macros)
check(u"엔진의 graph_model 은 복사본이 아니라 Scripts\\Common 의 것을 쓴다",
      os.path.normcase(os.path.dirname(os.path.abspath(graph_model.__file__)))
      == os.path.normcase(shared_path.COMMON))
check(u"편집기 폴더에 graph_model 사본이 없다",
      not os.path.exists(os.path.join(shared_path.EDITOR, "graph_model.py")))


# ---------------------------------------------------------------------------
section(u"앱 구성")

# tkinter 편집기가 저장해 둔 설정이 있는 상태에서 시작한다
_tk_layout = {"areas": {"left": ["library"]}, "sashes": {"outer": [700]}}
editor_settings.save({"geometry": "1400x900+10+10", "layout": _tk_layout,
                      "recent": [macro_file("GraphDemo"),
                                 os.path.join(_tmp, "gone", "macro.json")]})

app = qt_app.create_app(["qttest"])
check(u"앱 생성", app is not None)
check(u"같은 앱을 다시 돌려줌", qt_app.create_app() is app)

window = main_window.MainWindow()
answers = Answers(window)
window.show()
app.processEvents()
check(u"창 생성", window.windowTitle().startswith(main_window.TITLE),
      window.windowTitle())
check(u"메뉴 여섯 개",
      window.menu_titles() == [u"파일", u"편집", u"실행", u"도구", u"보기", u"도움말"],
      u"%r" % (window.menu_titles(),))
check(u"파일 메뉴 항목",
      window.menu_labels(u"파일") == [
          u"새 매크로", u"열기...", u"최근 매크로", u"예제 매크로 열기", None,
          u"저장", u"다른 이름으로 저장...", None, u"끝내기"],
      u"%r" % (window.menu_labels(u"파일"),))
check(u"실행 메뉴 항목",
      window.menu_labels(u"실행") == [
          u"실행", u"선택한 노드부터 실행", u"이어서 실행 (실패한 노드부터)", None,
          u"일시정지 / 재개", u"중지", None, u"매크로 검사"])
check(u"보기 메뉴에 패널 다섯 개가 있음",
      [t for _k, t in main_window.PANELS] == window.menu_labels(u"보기")[:5],
      u"%r" % (window.menu_labels(u"보기")[:5],))
check(u"패널이 모두 만들어짐",
      sorted(window.docks) == sorted(k for k, _t in main_window.PANELS)
      and all(d.widget() is not None for d in window.docks.values()))
check(u"패널마다 고유 이름 (배치 저장에 쓰인다)",
      sorted(d.objectName() for d in window.docks.values()) == sorted(window.docks))
check(u"툴바 버튼",
      sorted(window.tool_buttons) == sorted(
          ["run", "stop", "pause", "resume", "undo", "redo", "check", "find", "entry"]))
check(u"툴바 버튼마다 설명이 있음",
      all(a.toolTip() and a.toolTip() != a.text()
          for a in window.tool_buttons.values()))
check(u"단계 추가 메뉴가 스키마의 묶음을 따른다",
      [a.text() for a in window.add_step_menu.actions() if a.menu()]
      == list(main_window.schema.grouped_types().keys()))
check(u"처음에는 되돌릴 것이 없음",
      not window.undo_action.isEnabled() and not window.redo_action.isEnabled())
check(u"시작할 때 환경 점검 결과를 로그에 남김", len(window.log.texts()) >= 2,
      u"%d줄" % len(window.log.texts()))
check(u"화면 정보 줄", any(t.startswith(u"화면: ") for t in window.log.texts()))

window.env_results = []             # 이 PC 에 Java 가 있든 없든 결과가 같게
answers.text = None
answers.asked = []
window.actions_by_name[u"실행"].trigger()
check(u"저장하지 않은 매크로는 실행 전에 저장하라고 알리고 돌리지 않음",
      answers.kinds()[:1] == ["info"] and answers.jobs == [])
check(u"미뤄 둔 동작이 없음", main_window.PENDING == {})
check(u"2단계까지의 동작은 모두 옮겨졌다",
      not [n for n, p in main_window.PENDING.items() if p <= 2],
      u"%r" % ([n for n, p in main_window.PENDING.items() if p <= 2],))
if main_window.PENDING:
  skip(u"아직 옮기지 않은 동작 %d개" % len(main_window.PENDING),
     u"단계별: %s" % u", ".join(
         u"%d단계 %d" % (p, sum(1 for v in main_window.PENDING.values() if v == p))
         for p in sorted(set(main_window.PENDING.values()))))


# ---------------------------------------------------------------------------
section(u"다크 테마")

check(u"창 배경", app.palette().color(QPalette.Window) == QColor(theme.BG),
      app.palette().color(QPalette.Window).name())
check(u"글자색", app.palette().color(QPalette.WindowText) == QColor(theme.FG))
check(u"글꼴 크기", app.font().pixelSize() == theme_qt.FONT_PIXELS,
      u"%r" % (app.font().pixelSize(),))
_shot = os.path.join(_tmp, "shot.png")
check(u"창을 그림으로 저장", qt_app.save_shot(window, _shot)
      and os.path.getsize(_shot) > 0)


# ---------------------------------------------------------------------------
section(u"노드 그래프 보기")

check(u"매크로 열기", window.open_macro_path(macro_file("GraphDemo")))
document = window.document
scene = window.scene
check(u"그래프 형식으로 열림", document.mode == "graph" and scene is not None)
check(u"노드 항목 수", len(scene.node_items()) == 3, u"%d" % len(scene.node_items()))
check(u"연결선 수",
      len([i for i in scene.items() if isinstance(i, WireItem)]) == 2)
check(u"노드 위치는 매크로의 ui 좌표",
      scene.items_by_id["n2"].pos() == QPointF(360, 80))
check(u"여는 것만으로는 수정되지 않음", not document.dirty)
check(u"창 제목에 매크로 이름", u"그래프 예시" in window.windowTitle()
      and not window.windowTitle().endswith(u"*"), window.windowTitle())
check(u"가운데 제목줄", window.view_header.text() == u"노드 그래프 — 그래프 예시",
      window.view_header.text())
check(u"상태줄 정보",
      u"노드 3개" in window.status_info.text()
      and u"macro.json" in window.status_info.text(), window.status_info.text())
_centre = window.view.visible_scene_rect().center()
_entry_centre = scene.items_by_id["n1"].body_rect().center()
check(u"연 직후 시작 노드가 가운데 (지난 선택이 없을 때)",
      abs(_centre.x() - _entry_centre.x()) < 3
      and abs(_centre.y() - _entry_centre.y()) < 3,
      u"%r / %r" % (_centre, _entry_centre))
check(u"연 직후 배율은 100%%", abs(window.view.zoom() - 1.0) < 1e-6,
      u"%.2f" % window.view.zoom())
check(u"시작 노드로 이동", window.goto_entry_node()
      and scene.selected_ids() == ["n1"])
check(u"고른 노드가 속성 패널에 보임",
      window.properties.node is document.graph.node("n1")
      and window.properties.widget_for("message") is not None)
check(u"고른 노드를 기억하되 수정으로 치지 않음",
      document.graph.last_selected == "n1" and not document.dirty)
_zoom = window.view.zoom()
window.view.zoom_by(0.5)
check(u"확대율이 상태줄에 반영", (u"%d%%" % int(round(window.view.zoom() * 100)))
      in window.status_info.text(), window.status_info.text())
window.view.zoom_by(0.0001)
check(u"축소 한계", abs(window.view.zoom() - 0.15) < 1e-6,
      u"%.3f" % window.view.zoom())
_visible = None
check(u"노드 보기 초기화 - 전체가 보이게", window.reset_view()
      and all(window.view.visible_scene_rect().contains(i.body_rect())
              for i in scene.node_items())
      and window.view.zoom() <= 1.0 + 1e-6, u"%.2f" % window.view.zoom())


# ---------------------------------------------------------------------------
section(u"실행 취소 / 다시 실행")

_item = scene.items_by_id["n3"]
_item.setPos(700, 300)
check(u"노드를 옮기면 데이터에 반영",
      document.graph.node("n3")["ui"] == {"x": 700.0, "y": 300.0},
      u"%r" % (document.graph.node("n3")["ui"],))
check(u"옮기면 수정 표시", document.dirty and window.windowTitle().endswith(u"*"))
check(u"기록 전이어도 되돌릴 수 있다고 보인다", window.undo_action.isEnabled())
_item.setPos(720, 320)
document.flush_history()
check(u"연달아 옮긴 것은 한 단계", len(document.history._undo) == 1,
      u"%d" % len(document.history._undo))
window.scene.select_ids(["n3"])
_view_before = window.view.visible_scene_rect().center()
check(u"실행 취소", window.undo() and window.status_text == u"실행 취소")
check(u"되돌린 위치", window.document.graph.node("n3")["ui"] == {"x": 660, "y": 80},
      u"%r" % (window.document.graph.node("n3")["ui"],))
check(u"장면을 다시 지어 화면도 되돌아감",
      window.scene is not scene
      and window.scene.items_by_id["n3"].pos() == QPointF(660, 80))
check(u"되돌려도 고른 노드가 유지됨", window.scene.selected_ids() == ["n3"])
_view_after = window.view.visible_scene_rect().center()
check(u"되돌려도 보던 자리가 유지됨",
      abs(_view_before.x() - _view_after.x()) < 2
      and abs(_view_before.y() - _view_after.y()) < 2,
      u"%r -> %r" % (_view_before, _view_after))
check(u"다시 실행", window.redo()
      and window.document.graph.node("n3")["ui"] == {"x": 720.0, "y": 320.0})
check(u"더 없으면 그렇다고 알린다",
      not window.redo() and window.status_text == u"다시 실행할 것이 없습니다")

scene = window.scene
check(u"연결을 바꾸면 수정으로 기록", scene.set_link("n1", "next", "n3")
      and document.graph.target("n1", "next") == "n3")
check(u"같은 연결을 다시 걸면 아무 일도 없음", not scene.set_link("n1", "next", "n3"))
document.flush_history()          # 여기까지가 한 단계
check(u"연결을 끊음", scene.set_link("n1", "next", None)
      and document.graph.target("n1", "next") is None
      and ("n1", "next") not in scene.wire_items)
document.flush_history()
window.undo()
check(u"끊은 연결을 되돌림", window.document.graph.target("n1", "next") == "n3")

_busy = {"value": True}
document.is_busy = lambda: _busy["value"]
window.scene.items_by_id["n2"].setPos(400, 400)
_undo_count = len(document.history._undo)
document._commit_history()
check(u"끄는 도중에는 기록을 끊지 않음",
      len(document.history._undo) == _undo_count and document._timer.isActive())
_busy["value"] = False
document._commit_history()
check(u"놓은 뒤에 기록", len(document.history._undo) == _undo_count + 1)
document.is_busy = window.view.dragging


# ---------------------------------------------------------------------------
section(u"저장 -> 재로드")

answers.asked = []
answers.save = "cancel"
check(u"수정이 있으면 떠나기 전에 묻는다",
      not window.open_macro_path(macro_file("Family"))
      and answers.kinds() == ["save"] and document.name == u"그래프 예시")
answers.asked = []
answers.save = "save"
check(u"저장을 고르면 저장하고 넘어간다",
      window.open_macro_path(macro_file("Family")) and document.name == u"가족")
_saved = read_json(macro_file("GraphDemo"))
check(u"저장된 내용",
      [n["ui"] for n in _saved["nodes"] if n["id"] == "n2"] == [{"x": 400.0, "y": 400.0}]
      and {"from": "n1", "pin": "next", "to": "n3"} in _saved["links"],
      u"%r" % (_saved["links"],))
check(u"저장 뒤에는 수정 표시가 없음", not document.dirty)
check(u"새로 연 매크로는 되돌릴 것이 없음", not window.undo_action.isEnabled())

window.open_macro_path(macro_file("GraphDemo"))
check(u"다시 열면 저장한 그대로",
      window.scene.items_by_id["n2"].pos() == QPointF(400, 400)
      and ("n1", "next") in window.scene.wire_items
      and window.scene.wire_items[("n1", "next")].target.node_id == "n3")
check(u"지난번에 고른 노드를 다시 고른다", window.scene.selected_ids() != [],
      u"%r" % (window.scene.selected_ids(),))

answers.asked = []
answers.text = u"새로 만든 것"
check(u"새 매크로", window.new_macro() and document.name == u"새로 만든 것"
      and document.mode == "graph" and document.path is None)
check(u"저장 전에는 상태줄에 '저장 안 됨'", u"저장 안 됨" in window.status_info.text())
check(u"빈 그래프에서도 보기가 죽지 않음", window.reset_view())
answers.asked = []
answers.text = [u"나쁜/이름", u"NewOne"]
check(u"이름으로 저장", window.save_macro()
      and os.path.isfile(macro_file("NewOne")))
check(u"쓸 수 없는 문자가 있으면 알리고 다시 묻는다",
      answers.kinds() == ["text", "error", "text"], u"%r" % (answers.kinds(),))
check(u"저장한 파일은 tkinter 편집기와 같은 형식",
      read_json(macro_file("NewOne")) == dict(graph_model.blank(u"새로 만든 것")))
answers.yes = False
answers.asked = []
answers.text = [u"Family", None]
_family_before = read_json(macro_file("Family"))
check(u"덮어쓰기를 거절하면 원래 파일이 그대로",
      not window.save_macro_as() and "yes_no" in answers.kinds()
      and read_json(macro_file("Family")) == _family_before)
answers.yes = True
window.save_macro()

answers.file = macro_file("Example")
answers.asked = []
check(u"파일을 골라 열기", window.open_macro() and document.mode == "tree")
check(u"트리 형식이면 단계 트리를 보인다",
      window.stack.currentWidget() is window.tree and window.scene is None
      and any(u"트리 형식" in t for t in window.log.texts()))
check(u"트리 형식의 제목줄과 상태줄",
      window.view_header.text().startswith(u"단계 트리")
      and u"단계 " in window.status_info.text(), window.status_info.text())
answers.file = None
check(u"열기를 취소하면 그대로", not window.open_macro() and document.mode == "tree")
_broken = os.path.join(_tmp, "broken.json")
with open(_broken, "wb") as _handle:
    _handle.write(b"{ not json")
answers.asked = []
check(u"못 읽는 파일은 이유를 알리고 지금 매크로를 유지",
      not window.open_macro_path(_broken) and answers.kinds() == ["error"]
      and document.mode == "tree")
check(u"없는 파일", not window.open_macro_path(os.path.join(_tmp, "none.json"))
      and u"파일이 없습니다" in window.log.texts()[-1])


# ---------------------------------------------------------------------------
section(u"라이브러리 인식 규칙")

window.open_macro_path(macro_file("GraphDemo"))
_labels = window.library.labels()
check(u"폴더형과 파일형을 모두 보임",
      any(u"GraphDemo" in t for t in _labels)
      and any(u"Loose.json" in t for t in _labels), u"%r" % (_labels,))
check(u"하위 매크로는 라이브러리에 뜨지 않음",
      not any(u"Helper" in t for t in _labels))
check(u"지금 연 매크로에 표시",
      [t for t in _labels if t.startswith(u"● ")]
      == [u"● GraphDemo  —  그래프 예시"],
      u"%r" % ([t for t in _labels if t.startswith(u"● ")],))
check(u"Macros 루트에 놓인 파일만 경고",
      [t for t in _labels if u"⚠" in t]
      == [u"   Loose.json  —  루트에 놓인 것   ⚠ Macros 루트"],
      u"%r" % ([t for t in _labels if u"⚠" in t],))
check(u"라이브러리에서 고른 것을 연다",
      window.library.select_ref("Family") and window.library.selected_ref() == "Family")
window.library.open_selected()
check(u"더블클릭으로 열림", document.name == u"가족")
_menu = [e[0] for e in window.library.context_actions("Loose.json") if e]
check(u"우클릭 메뉴 - 루트의 파일에는 [폴더로 정리]",
      u"폴더로 정리 (권장)" in _menu and u"편집 (열기)" in _menu, u"%r" % (_menu,))
check(u"우클릭 메뉴 - 폴더형에는 없음",
      u"폴더로 정리 (권장)" not in [
          e[0] for e in window.library.context_actions("Family") if e])

_empty_root = os.path.join(_tmp, "EmptyMacros")
os.makedirs(_empty_root)
workspace.MACROS_DIR = _empty_root
window.library.refresh()
check(u"매크로가 없으면 안내 한 줄",
      window.library.labels() == [u"   (Macros 폴더가 비어 있습니다)"]
      and window.library.selected_ref() is None)
workspace.MACROS_DIR = MACROS_TEST
window.library.refresh()


# ---------------------------------------------------------------------------
section(u"하위 매크로")

check(u"부모를 열면 하위 매크로 목록이 보임",
      window.submacros.labels() == [u"   Helper  —  도우미"],
      u"%r" % (window.submacros.labels(),))
check(u"머리말", u"'Family' 의 하위 매크로" in window.submacros.header.text(),
      window.submacros.header.text())
check(u"부모에서는 [부모 매크로 열기] 가 꺼져 있음",
      not window.submacros.parent_button.isEnabled())
window.submacros.list.setCurrentRow(0)
window.submacros.open_selected()
check(u"하위 매크로를 연다", document.name == u"도우미")
check(u"하위 매크로에 표시", window.submacros.labels() == [u"● Helper  —  도우미"])
check(u"가운데 제목줄에 부모 이름",
      window.view_header.text() == u"노드 그래프 — Family › 도우미",
      window.view_header.text())
check(u"이미지 폴더는 부모 폴더",
      os.path.normcase(document.resource_dir)
      == os.path.normcase(os.path.join(MACROS_TEST, "Family")))
check(u"부모 매크로로 돌아감", window.submacros.parent_button.isEnabled()
      and window.open_parent_macro() and document.name == u"가족")
window.open_macro_path(os.path.join(MACROS_TEST, "Loose.json"))
check(u"파일 하나짜리 매크로는 하위 매크로를 쓸 수 없다고 알린다",
      u"폴더형 매크로에서만" in window.submacros.header.text()
      and window.submacros.labels() == [])
answers.text = u"아직 저장 안 함"
window.new_macro()
check(u"저장 전에는 저장하라고 알린다",
      u"저장하면" in window.submacros.header.text())


# ---------------------------------------------------------------------------
section(u"프로젝트 패널")

project = window.project
project.refresh()
_shown = [os.path.relpath(p, MACROS_TEST).replace("\\", "/") for p in project.paths()]
check(u"폴더와 파일이 보임",
      "GraphDemo" in _shown and "GraphDemo/macro.json" in _shown
      and "Family/Helper/macro.json" in _shown and "Loose.json" in _shown,
      u"%r" % (sorted(_shown),))
check(u"엔진이 만든 축소본 폴더는 숨김",
      not any(graph_model.SCALED_FOLDER in p for p in _shown))
project.set_expanded(["Family"])
check(u"펼침 상태 지정", project.get_expanded() == ["Family"],
      u"%r" % (project.get_expanded(),))
project.refresh()
check(u"새로고침해도 펼침 상태 유지", project.get_expanded() == ["Family"])
project.set_expanded([])
project.refresh()
check(u"빈 목록은 전부 접기", project.get_expanded() == [])
_image = os.path.join(MACROS_TEST, "GraphDemo", "sample.png")
check(u"경로로 고르기", project.select_path(_image)
      and project.selected_path() == _image)
check(u"고르면 부모 폴더가 펼쳐짐", "GraphDemo" in project.get_expanded())
check(u"이미지 정보에 크기가 보임",
      u"sample.png" in project.info.text() and u" x " in project.info.text()
      and not project.preview.pixmap().isNull(), project.info.text())
project.select_path(os.path.join(MACROS_TEST, "GraphDemo"))
check(u"폴더 정보", project.info.text().startswith(u"폴더 · 항목"),
      project.info.text())
project.activate(macro_file("GraphDemo"))
check(u"매크로 파일을 더블클릭하면 열림", document.name == u"그래프 예시")
check(u"우클릭 메뉴 - 이미지",
      [e[0] for e in project.context_actions(_image) if e]
      == [u"선택한 노드의 이미지로 지정", u"이름 변경...", u"삭제", u"탐색기에서 열기"])
check(u"우클릭 메뉴 - 매크로",
      [e[0] for e in project.context_actions(macro_file("GraphDemo"))]
      == [u"매크로 열기", u"탐색기에서 열기"])
check(u"없는 경로는 고르지 못함",
      not project.select_path(os.path.join(MACROS_TEST, "nope")))


# ---------------------------------------------------------------------------
section(u"최근 매크로와 예제")

_recent = window.recent_macros()
check(u"최근 목록 맨 앞이 방금 연 것",
      _recent and _recent[0] == (u"GraphDemo", macro_file("GraphDemo")),
      u"%r" % (_recent[:1],))
check(u"없어진 파일은 목록에서 뺀다",
      all(os.path.isfile(p) for _s, p in _recent)
      and not any(u"gone" in p for _s, p in _recent))
check(u"같은 파일이 두 번 들어가지 않음",
      len(_recent) == len(set(os.path.normcase(p) for _s, p in _recent)))
check(u"하위 매크로는 부모 › 이름으로 보임",
      (u"Family › Helper", macro_file("Family", "Helper")) in _recent,
      u"%r" % ([s for s, _p in _recent],))
for _index in range(15):
    window._note_recent(os.path.join(_tmp, "r%d" % _index, "macro.json"))
check(u"최근 목록은 10개까지", len(window.config["recent"]) == 10)
window._fill_recent_menu()
check(u"최근 메뉴 채우기",
      [a.text() for a in window.recent_menu.actions()] == [s for s, _p in window.recent_macros()]
      or [a.text() for a in window.recent_menu.actions()] == [u"(없음)"],
      u"%r" % ([a.text() for a in window.recent_menu.actions()],))
window._note_recent(macro_file("GraphDemo"))

window._fill_example_menu()
_examples = workspace.example_macros()
check(u"예제 메뉴는 Examples 폴더를 읽는다",
      [a.text() for a in window.example_menu.actions()] == [n for _r, n in _examples]
      and len(_examples) >= 1, u"%r" % (_examples,))
_first = _examples[0][0]
check(u"예제를 내 매크로 폴더로 복사해 연다",
      window.open_example(_first) and os.path.isfile(macro_file(_first))
      and os.path.normcase(document.path) == os.path.normcase(macro_file(_first)))
check(u"예제 원본은 그대로",
      read_json(os.path.join(workspace.EXAMPLES_DIR, _first, "macro.json"))
      == read_json(macro_file(_first)))
check(u"복사한 예제가 프로젝트 패널에 보임",
      any(os.path.normcase(p) == os.path.normcase(macro_file(_first))
          for p in project.paths()))
_copy = read_json(macro_file(_first))
_copy["name"] = u"내가 고친 예제"
_write(macro_file(_first), _copy)
check(u"이미 있으면 덮어쓰지 않고 있는 것을 연다",
      window.open_example(_first) and document.name == u"내가 고친 예제")
os.makedirs(os.path.join(MACROS_TEST, "NotMacro"))
_examples_real = workspace.EXAMPLES_DIR
workspace.EXAMPLES_DIR = os.path.join(_tmp, "Examples")
_write(os.path.join(workspace.EXAMPLES_DIR, "NotMacro", "macro.json"), _graph(u"x", 1))
check(u"같은 이름의 폴더가 매크로가 아니면 이유를 알린다",
      not window.open_example("NotMacro")
      and u"매크로가 아닙니다" in window.log.texts()[-1])
check(u"없는 예제", not window.open_example("Nope")
      and u"예제를 찾을 수 없습니다" in window.log.texts()[-1])
workspace.EXAMPLES_DIR = _examples_real


# ---------------------------------------------------------------------------
section(u"노드 추가 / 삭제")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

_write(macro_file("Edit"), _graph(u"편집 연습", 4))
window.open_macro_path(macro_file("Edit"))
editing = window.editing
graph = lambda: window.document.graph        # noqa: E731
check(u"열기", document.name == u"편집 연습" and len(graph().nodes) == 4)

_added = window.add_step("wait")
check(u"툴바에서 단계 추가", _added is not None and _added["type"] == "wait"
      and _added["id"] == "n5" and graph().node("n5") is _added)
check(u"추가한 노드가 화면에 생기고 골라짐",
      "n5" in window.scene.items_by_id and window.picked_ids() == ["n5"]
      and window.active_id() == "n5")
check(u"추가하면 수정 표시", document.dirty)
check(u"트리 전용 필드는 넣지 않음",
      not any(k in _added for k in ("then", "else", "steps")))
_spot = window.view.mapToScene(80, 80)
check(u"보이는 화면의 왼쪽 위 근처에 놓임",
      abs(_added["ui"]["x"] - _spot.x()) <= 1 and abs(_added["ui"]["y"] - _spot.y()) <= 1,
      u"%r" % (_added["ui"],))
_placed = editing.add_node("log", 900, 500)
check(u"좌표를 주면 그 자리에", _placed["ui"] == {"x": 900, "y": 500})
document.flush_history()
window.undo()
check(u"추가를 되돌림", graph().node(_placed["id"]) is None
      and _placed["id"] not in window.scene.items_by_id)
window.redo()
check(u"다시 실행하면 돌아옴", graph().node(_placed["id"]) is not None)

window.scene.select_ids(["n2", "n3"])
check(u"고른 노드 삭제", editing.delete_selection()
      and graph().node("n2") is None and graph().node("n3") is None)
check(u"지운 노드에 걸린 연결도 사라짐",
      not [l for l in graph().links
           if l["from"] in ("n2", "n3") or l["to"] in ("n2", "n3")],
      u"%r" % (graph().links,))
check(u"화면에서도 사라짐", "n2" not in window.scene.items_by_id
      and window.picked_ids() == [])
document.flush_history()
window.undo()
check(u"삭제를 되돌리면 연결까지 돌아옴",
      graph().node("n2") is not None and graph().target("n1", "next") == "n2"
      and graph().target("n2", "next") == "n3")
window.scene.clearSelection()
window.scene.wire_items[("n1", "next")].setSelected(True)
check(u"연결선을 골라 삭제", editing.delete_selection()
      and graph().target("n1", "next") is None and graph().node("n1") is not None)
check(u"고른 것이 없으면 아무 일도 없음", not editing.delete_selection())
window.scene.select_ids(["n1"])
editing.delete_selection()
check(u"시작 노드를 지우면 다음 노드가 시작이 됨", graph().entry == "n2",
      u"%r" % (graph().entry,))
check(u"시작 노드 지정", editing.set_entry("n4") and graph().entry == "n4"
      and not editing.set_entry("없는노드"))
window.scene.select_ids(["n3"])
check(u"사용 해제", editing.toggle_enabled() and graph().node("n3")["enabled"] is False)
check(u"다시 사용하면 키를 남기지 않음",
      editing.toggle_enabled("n3") and "enabled" not in graph().node("n3"))
window.scene.clearSelection()
check(u"고른 노드가 없으면 알린다", not editing.toggle_enabled()
      and window.status_text == u"노드를 먼저 고르세요")


# ---------------------------------------------------------------------------
section(u"노드에 이미지 매개변수 표시")

# 이미지를 쓰는 노드인지는 노드 종류가 아니라 image 값이 있는지로 정해진다
# (schema.image_params).
_image_type = "click" if "click" in main_window.schema.STEP_TYPES else None
if _image_type is None:
    skip(u"이미지 접기", u"image 필드를 가진 노드 종류를 찾지 못함")
else:
    shutil.copy(os.path.join(MACROS_TEST, "GraphDemo", "sample.png"),
                os.path.join(MACROS_TEST, "Edit", "sample.png"))
    _plain_height = window.scene.items_by_id["n4"].height
    _img = editing.add_node(_image_type, 60, 400)
    _img["image"] = "sample.png"
    window.rebuild_scene()
    _item = window.scene.items_by_id[_img["id"]]
    check(u"이미지가 있는 노드에 미리보기",
          _item.image_count == 1 and len(_item.thumbs) == 1
          and _item.thumbs[0][1] is not None, u"%s" % _image_type)
    check(u"접기 줄이 있다", _item.collapse_rect() is not None
          and window.scene.items_by_id["n4"].collapse_rect() is None)
    _open_height = _item.height
    _strip = _item.mapToScene(_item.collapse_rect().center())
    QTest.mouseClick(window.view.viewport(), Qt.LeftButton, Qt.NoModifier,
                     window.view.mapFromScene(_strip))
    _item = window.scene.items_by_id[_img["id"]]
    check(u"접기 줄을 누르면 접힌다",
          graph().node(_img["id"])["ui"].get("imagesCollapsed") is True
          and _item.collapsed and not _item.thumbs and _item.height < _open_height,
          u"%r -> %r" % (_open_height, _item.height))
    check(u"접어도 접기 줄은 남는다", _item.collapse_rect() is not None)
    editing.toggle_images(_img["id"])
    check(u"펴면 키를 남기지 않음",
          "imagesCollapsed" not in graph().node(_img["id"])["ui"]
          and window.scene.items_by_id[_img["id"]].height == _open_height)
    _img["image"] = "no_such.png"
    window.rebuild_scene()
    check(u"파일이 없으면 미리보기 없이 그린다",
          window.scene.items_by_id[_img["id"]].image_count == 0)
    editing.delete_nodes([_img["id"]])


# ---------------------------------------------------------------------------
section(u"노드 복사 / 붙여넣기")

window.scene.clearSelection()
_log_mark = len(window.log.texts())
check(u"고른 것 없이 복사하면 알린다", editing.copy_selection() == 0
      and u"먼저 고르세요" in window.log.texts()[-1])
_write(macro_file("Edit"), _graph(u"편집 연습", 4))
window.document.macro.dirty = False
window.open_macro_path(macro_file("Edit"))
window.scene.select_ids(["n1", "n2", "n3"])
check(u"노드 3개 복사", editing.copy_selection() == 3
      and u"노드 3개 복사 (연결 2개)" in window.log.texts()[-1], window.log.texts()[-1])
check(u"클립보드에는 JSON 글자", "oculix.nodes" in QApplication.clipboard().text())
_new = editing.paste_clipboard(at=(1000, 600))
check(u"붙여넣기 - 새 id 발급", _new == ["n5", "n6", "n7"], u"%r" % (_new,))
check(u"붙여넣은 묶음의 왼쪽 위가 가리킨 자리",
      graph().node("n5")["ui"] == {"x": 1000, "y": 600}
      and graph().node("n6")["ui"]["x"] == 1300)
check(u"묶음 안의 연결은 살리고 밖으로 나가던 연결은 뺀다",
      graph().target("n5", "next") == "n6" and graph().target("n6", "next") == "n7"
      and graph().target("n7", "next") is None)
check(u"붙여넣은 노드가 골라짐", sorted(window.picked_ids()) == ["n5", "n6", "n7"]
      and window.active_id() == "n5")
_again = editing.paste_clipboard()
check(u"자리를 안 주면 원래 자리에서 조금 밀어 놓는다",
      graph().node(_again[0])["ui"] == {"x": 90, "y": 110},
      u"%r" % (graph().node(_again[0])["ui"],))
QApplication.clipboard().setText(u"그냥 글자")
check(u"우리 것이 아닌 클립보드는 거절", editing.paste_clipboard() == []
      and u"붙여넣을 노드가 없습니다" in window.log.texts()[-1])
window.scene.select_ids(["n4"])
_dup = editing.duplicate_selection()
check(u"하나 복제", len(_dup) == 1
      and graph().node(_dup[0])["ui"] == {"x": 990, "y": 110}
      and graph().node(_dup[0])["label"] == u"노드 4"
      and window.picked_ids() == _dup)
window.scene.select_ids(["n1", "n2"])
_dup = editing.duplicate_selection()
check(u"여럿 복제 - 사이의 연결까지",
      len(_dup) == 2 and graph().target(_dup[0], "next") == _dup[1])
window.scene.clearSelection()
check(u"고른 것 없이 복제하면 알린다", editing.duplicate_selection() == [])

# 다른 매크로에 붙이면 하위 매크로 참조가 깨진다 - 몰래 고치지 않고 알린다
window.document.macro.dirty = False
window.open_macro_path(macro_file("Family"))
_call = editing.add_call_node("./Helper")
check(u"하위 매크로 호출 노드", _call is not None and _call["macro"] == "./Helper"
      and _call["label"] == "Helper" and _call["type"] == "call")
check(u"가족 안에서는 문제 없음", editing.check_call_targets() == [],
      u"%r" % (editing.check_call_targets(),))
window.scene.select_ids([_call["id"]])
editing.copy_selection()
window.document.macro.dirty = False
window.open_macro_path(macro_file("Edit"))
_pasted = editing.paste_clipboard()
check(u"다른 매크로에 붙인 하위 매크로 호출은 깨졌다고 알린다",
      len(_pasted) == 1 and window.log.texts()[-1].startswith(u"주의: 노드 ")
      and u"찾을 수 없습니다" in window.log.texts()[-1], window.log.texts()[-1])
_empty_call = editing.add_node("call")
check(u"대상이 없는 호출 노드",
      any(u"지정되지 않았습니다" in t
          for t in editing.check_call_targets(only={_empty_call["id"]})))


# ---------------------------------------------------------------------------
section(u"노드 검색 팔레트와 찾기")

_items = editing.palette_items()
_titles = [t for t, _e, _v in _items]
check(u"팔레트에 노드 종류 전부",
      all(label in _titles for _g, entries in main_window.schema.grouped_types().items()
          for _t, label in entries))
check(u"팔레트에 다른 매크로 호출", u"호출: GraphDemo" in _titles
      and (u"호출: GraphDemo", u"매크로 — 그래프 예시", ("call", "GraphDemo")) in _items)
check(u"자기 자신은 팔레트에 없음", u"호출: Edit" not in _titles)
window.document.macro.dirty = False
window.open_macro_path(macro_file("Family"))
check(u"팔레트에 하위 매크로",
      (u"호출: Helper", u"하위 매크로", ("call", "./Helper")) in editing.palette_items())
_count = len(graph().nodes)
_node = editing.add_from_palette(("node", "wait"), (500, 500))
check(u"팔레트에서 고른 노드를 그 자리에",
      _node["type"] == "wait" and _node["ui"] == {"x": 500, "y": 500})
_node = editing.add_from_palette(("call", "GraphDemo"))
check(u"팔레트에서 고른 매크로는 호출 노드로",
      _node["type"] == "call" and _node["macro"] == "GraphDemo"
      and len(graph().nodes) == _count + 2)

palette = window.open_node_palette((700, 300))
app.processEvents()               # 속성 패널이 치운 위젯들이 이때 삭제된다
check(u"팔레트 창이 열림 (속성 패널이 다시 지어져도 닫히지 않는다)",
      palette is not None and palette.isVisible()
      and len(palette.rows()) == len(editing.palette_items()))
palette.entry.setText(u"대기")
check(u"글자를 치면 걸러진다",
      0 < len(palette.rows()) < len(editing.palette_items())
      and all(u"대기" in r for r in palette.rows()), u"%r" % (palette.rows()[:3],))
palette.entry.setText(u"호출 graph")
check(u"띄어 쓴 낱말은 모두 들어 있어야 한다",
      [r.strip().split(u"    ")[0] for r in palette.rows()] == [u"호출: GraphDemo"],
      u"%r" % (palette.rows(),))
palette.entry.setText(u"없는이름없는이름")
check(u"맞는 것이 없으면 고를 수 없다", palette.rows() == [] and not palette.confirm())
palette.entry.setText(u"대기")
_first_row = palette.shown[0][2]
QTest.keyClick(palette.entry, Qt.Key_Down)
QTest.keyClick(palette.entry, Qt.Key_Up)
_count = len(graph().nodes)
QTest.keyClick(palette.entry, Qt.Key_Return)
check(u"Enter 로 고르면 추가하고 닫힌다",
      len(graph().nodes) == _count + 1 and not palette.isVisible()
      and graph().nodes[-1]["type"] == _first_row[1]
      and graph().nodes[-1]["ui"] == {"x": 700, "y": 300},
      u"%r" % (graph().nodes[-1]["ui"],))
palette = window.open_node_palette()
QTest.keyClick(palette.entry, Qt.Key_Escape)
check(u"Esc 로 닫으면 아무것도 추가하지 않음",
      not palette.isVisible() and len(graph().nodes) == _count + 1)

_finder = editing.finder_items()
check(u"찾기 목록은 노드마다 id 와 이름",
      len(_finder) == len(graph().nodes) and _finder[0][0] == u"n1  노드 1"
      and _finder[0][2] == "n1", u"%r" % (_finder[0],))
window.scene.clearSelection()
check(u"찾은 노드를 고르고 가운데로", editing.reveal_node("n2")
      and window.picked_ids() == ["n2"])
_centre = window.view.visible_scene_rect().center()
_node_centre = window.scene.items_by_id["n2"].body_rect().center()
check(u"가운데에 옴", abs(_centre.x() - _node_centre.x()) < 3
      and abs(_centre.y() - _node_centre.y()) < 3)
check(u"없는 노드", not editing.reveal_node("n999")
      and u"없는 노드" in window.status_text)
finder = window.open_node_finder()
finder.entry.setText(u"n1")
QTest.keyClick(finder.entry, Qt.Key_Return)
check(u"찾기 창에서 Enter 로 이동", window.picked_ids() == ["n1"])


# ---------------------------------------------------------------------------
section(u"매크로 호출 (라이브러리)")

check(u"목록에서 고르지 않고 누르면 알린다", window.insert_call_node(None) is None
      and u"먼저 고르세요" in window.status_text)
_node = window.insert_call_node("GraphDemo")
check(u"호출 노드 추가", _node is not None and _node["macro"] == "GraphDemo"
      and window.status_text == u"호출 노드 추가: GraphDemo")
answers.asked = []
answers.yes = False
check(u"자기 자신을 부르려 하면 묻고, 아니라고 하면 추가하지 않음",
      window.insert_call_node("Family") is None and answers.kinds() == ["yes_no"])
answers.yes = True
check(u"그래도 추가하겠다고 하면 추가", window.insert_call_node("Family") is not None)
window.save_macro()               # 순환은 저장된 파일들을 따라가며 찾는다
check(u"순환 호출을 검사가 잡는다",
      any(u"순환 호출" in t for t in editing.check_call_targets()),
      u"%r" % (editing.check_call_targets(),))

window.library.refresh()
window.library.select_ref("GraphDemo")
_mime = window.library.list.mimeData([window.library.list.currentItem()])
check(u"라이브러리 항목을 끌면 매크로 참조가 실린다",
      bytes(_mime.data(MACRO_REF_MIME)).decode("utf-8") == "GraphDemo")
_count = len(graph().nodes)
_dropped = editing.drop_call_node("GraphDemo", QPointF(2000, 1000))
check(u"놓은 자리가 노드 머리의 가운데",
      _dropped["ui"] == {"x": 2000 - 104, "y": 1000 - 14}
      and len(graph().nodes) == _count + 1, u"%r" % (_dropped["ui"],))
check(u"안내 줄에서는 끌 것이 없다",
      not window.submacros.list.mimeData([]).formats())


# ---------------------------------------------------------------------------
section(u"노드 다중 선택 / 그룹 이동")

window.document.macro.dirty = False
_write(macro_file("Edit"), _graph(u"편집 연습", 4))
window.open_macro_path(macro_file("Edit"))
window.reset_view()
app.processEvents()
view = window.view


def _at(node_id, dx=60, dy=40):
    item = window.scene.items_by_id[node_id]
    return view.mapFromScene(item.mapToScene(QPointF(dx, dy)))


check(u"범위 선택은 완전히 들어온 것만", view.rubberBandSelectionMode()
      == Qt.ContainsItemShape)
check(u"Tab 을 다음 위젯으로 넘기지 않음", view.focusNextPrevChild(True) is False)
QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, _at("n2"))
check(u"노드를 누르면 그 노드만", window.picked_ids() == ["n2"]
      and window.active_id() == "n2")
QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.ControlModifier, _at("n3"))
check(u"Ctrl + 클릭으로 추가", sorted(window.picked_ids()) == ["n2", "n3"]
      and window.active_id() == "n3")
check(u"속성 패널은 마지막에 누른 노드",
      window.properties.node is graph().node("n3"))
check(u"여럿 고르면 상태줄에 개수", u"선택 2개" in window.status_info.text())
QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.AltModifier, _at("n2"))
check(u"Alt + 클릭으로 제외", window.picked_ids() == ["n3"])
window.scene.select_ids(["n1", "n2"])
_before = dict((i, dict(graph().node(i)["ui"])) for i in ("n1", "n2", "n3"))
_start = _at("n1")
QTest.mousePress(view.viewport(), Qt.LeftButton, Qt.NoModifier, _start)
QTest.mouseMove(view.viewport(), _start + QPoint(15, 10))
QTest.mouseMove(view.viewport(), _start + QPoint(40, 30))
QTest.mouseRelease(view.viewport(), Qt.LeftButton, Qt.NoModifier,
                   _start + QPoint(40, 30))
_moved = [(graph().node(i)["ui"]["x"] - _before[i]["x"],
           graph().node(i)["ui"]["y"] - _before[i]["y"]) for i in ("n1", "n2", "n3")]
check(u"고른 노드가 함께 움직이고 나머지는 그대로",
      _moved[0] == _moved[1] and _moved[0][0] > 0 and _moved[2] == (0, 0),
      u"%r" % (_moved,))
check(u"옮긴 좌표는 정수로 적힌다",
      all(isinstance(graph().node(i)["ui"][k], int)
          for i in ("n1", "n2") for k in ("x", "y")))
check(u"끈 뒤에도 묶음 선택이 유지됨", sorted(window.picked_ids()) == ["n1", "n2"])
QTest.mouseClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, _at("n1"))
check(u"묶음 중 하나를 그냥 누르면 그 하나만", window.picked_ids() == ["n1"])
window.scene.select_ids(["n1", "n2", "n3"])
view.setFocus()
QTest.keyClick(view, Qt.Key_Delete)
check(u"Delete 로 고른 노드 삭제",
      [n["id"] for n in graph().nodes] == ["n4"], u"%r" % ([n["id"] for n in graph().nodes],))
document.flush_history()
window.undo()

_menu = [e[0] if e else None for e in editing.node_menu("n2", (0, 0))]
window.scene.select_ids(["n2"])
_menu = [e[0] if e else None for e in editing.node_menu("n2", (0, 0))]
check(u"노드 우클릭 메뉴 (하나)",
      _menu == [u"이 노드부터 실행 (Shift+F5)", None, u"시작 노드로 지정",
                u"사용 안 함으로", u"복제 (Ctrl+D)", None, u"복사 (Ctrl+C)",
                u"붙여넣기 (Ctrl+V)", None, u"삭제"], u"%r" % (_menu,))
window.scene.select_ids(["n2", "n3"])
_menu = [e[0] if e else None for e in editing.node_menu("n2", (0, 0))]
check(u"노드 우클릭 메뉴 (여럿)",
      u"이 노드부터 실행 (Shift+F5)" not in _menu
      and u"선택한 노드 2개 복제 (Ctrl+D)" in _menu
      and u"선택한 노드 2개 삭제" in _menu, u"%r" % (_menu,))
_empty = editing.empty_menu((10, 20))
check(u"빈 곳 우클릭 메뉴",
      [e[0] if e else None for e in _empty]
      == [u"노드 검색해서 추가...  (Tab)", u"노드 추가", u"붙여넣기 (Ctrl+V)", None,
          u"보기 초기화", u"자동 정렬"]
      and [g for g, _entries in _empty[1][1]]
      == list(main_window.schema.grouped_types().keys()))
_count = len(graph().nodes)
_empty[1][1][0][1][0][1]()
check(u"빈 곳 메뉴로 추가하면 누른 자리에",
      len(graph().nodes) == _count + 1 and graph().nodes[-1]["ui"] == {"x": 10, "y": 20})

_call = editing.add_call_node("GraphDemo", 60, 500)
window.document.macro.dirty = False
check(u"호출 노드의 우클릭 메뉴에 [호출 대상 열기]",
      u"호출 대상 열기" in [e[0] for e in editing.node_menu(_call["id"], (0, 0)) if e])
window.reset_view()
app.processEvents()
QTest.mouseDClick(view.viewport(), Qt.LeftButton, Qt.NoModifier, _at(_call["id"]))
check(u"호출 노드를 더블클릭하면 대상 매크로가 열림", document.name == u"그래프 예시",
      u"%s / %s / %r" % (document.name, window.status_text, answers.kinds()))


# ---------------------------------------------------------------------------
section(u"자동 정렬 / 매크로를 열 때 보는 위치")

_write(macro_file("Layout"), _graph(u"정렬", 3))
_data = read_json(macro_file("Layout"))
_data["nodes"].append({"type": "log", "id": "n9", "ui": {"x": 5, "y": 5}})
_data["lastSelected"] = "n3"
_write(macro_file("Layout"), _data)
window.open_macro_path(macro_file("Layout"))
_centre = window.view.visible_scene_rect().center()
_last = window.scene.items_by_id["n3"].body_rect().center()
check(u"지난번에 고른 노드가 가운데에 오고 다시 골라진다",
      abs(_centre.x() - _last.x()) < 3 and abs(_centre.y() - _last.y()) < 3
      and window.picked_ids() == ["n3"] and not document.dirty)
check(u"자동 정렬", editing.auto_layout()
      and [graph().node(i)["ui"] for i in ("n1", "n2", "n3")]
      == [{"x": 60, "y": 60}, {"x": 340, "y": 60}, {"x": 620, "y": 60}])
check(u"이어지지 않은 노드는 아래 줄에",
      graph().node("n9")["ui"] == {"x": 60, "y": 60 + 3 * 190},
      u"%r" % (graph().node("n9")["ui"],))
check(u"정렬 뒤 전체가 보임",
      all(window.view.visible_scene_rect().contains(i.body_rect())
          for i in window.scene.node_items()))
document.flush_history()
check(u"정렬을 되돌림", window.undo() and graph().node("n9")["ui"] == {"x": 5, "y": 5})
window.document.macro.dirty = False

answers.file = macro_file("Example")
window.open_macro()
check(u"트리 형식에서는 그래프 전용 동작이 안 된다고 알린다",
      window.open_node_palette() is None and window.status_text == u"노드 모드에서만 됩니다"
      and window.open_node_finder() is None and not editing.auto_layout())
answers.asked = []
check(u"트리 형식에서 호출 노드 추가는 이유를 알린다",
      window.insert_call_node("GraphDemo") is None and answers.kinds() == ["info"])


# ---------------------------------------------------------------------------
section(u"모든 단계 종류: 추가 + 속성 폼 생성")

from PySide6.QtCore import QTimer  # noqa: E402
from properties import values as prop_values  # noqa: E402
from properties.condition import ConditionEditor, edit_condition_dialog  # noqa: E402
from panels.log import link_spans  # noqa: E402

schema = main_window.schema
_params_macro = _graph(u"매개변수 있음", 1)
_params_macro["params"] = [{"name": "count", "type": "int", "default": 1},
                           {"name": "who", "type": "string"}]
_write(macro_file("WithParams"), _params_macro)
_write(macro_file("Props"), _graph(u"속성 연습", 2))
window.open_macro_path(macro_file("Props"))
panel = window.properties
GROUPED = ("condition", "target")


def pick(node_id):
    window.scene.active_id = node_id
    window.scene.select_ids([node_id])
    app.processEvents()
    return graph().node(node_id)


check(u"아무것도 고르지 않으면 조작 안내", panel.node is None
      and panel.fields == [] and panel.box.count() == 2)
_bad = []
for _type in schema.STEP_TYPES:
    try:
        _node = editing.add_node(_type, 0, 0)
        pick(_node["id"])
        for _field in schema.fields_for(_type):
            if _field["type"] in GROUPED or not panel.field_visible(_field):
                continue
            if panel.widget_for(_field["name"], _node) is None:
                _bad.append(u"%s.%s" % (_type, _field["name"]))
        for _field in schema.COMMON_FIELDS:
            if panel.widget_for(_field["name"], _node) is None:
                _bad.append(u"%s.%s" % (_type, _field["name"]))
        if panel.node is not _node:
            _bad.append(u"%s (패널이 다른 노드)" % _type)
    except Exception as _exc:                       # noqa: BLE001
        _bad.append(u"%s: %r" % (_type, _exc))
check(u"노드 종류 %d개 모두 폼이 만들어짐" % len(schema.STEP_TYPES), not _bad,
      u"%r" % (_bad,))
_types_seen = set(f["type"] for spec in schema.STEP_TYPES.values()
                  for f in spec["fields"]) | set(
    f["type"] for spec in schema.CONDITION_TYPES.values() for f in spec["fields"])
check(u"스키마의 필드 타입을 모두 안다",
      _types_seen <= {"str", "text", "int", "float", "bool", "choice", "image",
                      "point", "screenpoint", "rgb", "region", "tolerance",
                      "condition", "condition_list", "target", "points", "window",
                      "args", "keycombo", "macro_ref", "param_name", "foreach",
                      "call_args"}, u"%r" % (sorted(_types_seen),))
check(u"좌표 기준 칸은 해상도 대응을 쓰지 않으면 숨김",
      panel.widget_for("space") is None)
_drag = next(n for n in graph().nodes if n["type"] == "drag")
pick(_drag["id"])
check(u"드래그의 시작/끝은 안쪽 칸으로",
      panel.widget_for("image", _drag["from"]) is not None
      and panel.widget_for("point", _drag["to"]) is not None
      and panel.widget_for("targetOffset", _drag["from"]) is not None)
_key = next(n for n in graph().nodes if n["type"] == "key")
_key["key"], _key["modifiers"] = "s", ["CTRL", "SHIFT"]
pick("n1")
pick(_key["id"])
check(u"키 조합은 읽을 수 있는 글로", panel.widget_for("key").text() == u"Ctrl + Shift + s",
      panel.widget_for("key").text())


# ---------------------------------------------------------------------------
section(u"모든 조건 종류: 조건 편집기 생성")

_if = next(n for n in graph().nodes if n["type"] == "if")
pick(_if["id"])
editor = panel.widget_for("condition", _if)
check(u"조건 분기에 조건 편집기", isinstance(editor, ConditionEditor)
      and _if["condition"]["type"] == "imageExists")
_bad = []
for _ctype, _spec in schema.CONDITION_TYPES.items():
    try:
        editor.set_type(_ctype)
        _cond = _if["condition"]
        if _cond.get("type") != _ctype:
            _bad.append(u"%s (종류가 안 바뀜)" % _ctype)
        for _field in _spec["fields"]:
            if _field["type"] in ("condition", "condition_list") \
                    or not panel.field_visible(_field):
                continue
            if panel.widget_for(_field["name"], _cond) is None:
                _bad.append(u"%s.%s" % (_ctype, _field["name"]))
    except Exception as _exc:                       # noqa: BLE001
        _bad.append(u"%s: %r" % (_ctype, _exc))
check(u"조건 종류 %d개 모두 폼이 만들어짐" % len(schema.CONDITION_TYPES), not _bad,
      u"%r" % (_bad,))
check(u"같은 종류를 다시 고르면 아무 일도 없음", not editor.set_type(_if["condition"]["type"]))
editor.set_type("not")
check(u"NOT 안에 조건이 하나 더", _if["condition"]["condition"]["type"] == "imageExists"
      and len(editor.findChildren(ConditionEditor)) == 1)
editor.findChildren(ConditionEditor)[0].set_type("colorMatches")
check(u"안쪽 조건을 바꾸면 데이터에 반영",
      _if["condition"] == {"type": "not",
                           "condition": schema.new_condition("colorMatches")},
      u"%r" % (_if["condition"],))


# ---------------------------------------------------------------------------
section(u"AND/OR 조건 목록에 조건 추가")

editor.set_type("all")
_answers = {"ok": True, "seen": []}


def _fake_condition(cond):
    _answers["seen"].append(dict(cond))
    if _answers["ok"]:
        cond["image"] = "sample.png"
    return _answers["ok"]


window.ask_condition = _fake_condition
check(u"조건 추가", editor.add_item()
      and _if["condition"]["conditions"] == [
          dict(schema.new_condition("imageExists"), image="sample.png")],
      u"%r" % (_if["condition"]["conditions"],))
check(u"목록에 조건이 글로 보임", editor.list.count() == 1
      and editor.list.item(0).text() == schema.describe_condition(
          _if["condition"]["conditions"][0]), editor.list.item(0).text())
_answers["ok"] = False
check(u"추가 창을 취소하면 늘지 않음", not editor.add_item()
      and len(_if["condition"]["conditions"]) == 1)
check(u"고르지 않고 편집/삭제하면 아무 일도 없음",
      not editor.edit_item() and not editor.remove_item())
editor.list.setCurrentRow(0)
_answers["ok"] = True
check(u"편집", editor.edit_item() and _answers["seen"][-1].get("image") == "sample.png")
editor.list.setCurrentRow(0)
check(u"삭제", editor.remove_item() and _if["condition"]["conditions"] == [])
del window.ask_condition

# 실제 창: [확인] 은 종류를 바꾸지 않아도 조건이 비지 않아야 한다.
# tkinter 편집기에서 빈 조건 {} 이 들어가 실행이 죽던 버그의 재현이다.
_fresh = schema.new_condition("imageExists")
QTimer.singleShot(0, lambda: app.activeModalWidget().accept())
check(u"조건 창에서 그대로 [확인] 해도 조건이 비지 않음",
      edit_condition_dialog(window, _fresh) and _fresh.get("type") == "imageExists",
      u"%r" % (_fresh,))
_kept = dict(_fresh)
QTimer.singleShot(0, lambda: app.activeModalWidget().reject())
check(u"조건 창을 취소하면 원본이 그대로",
      not edit_condition_dialog(window, _fresh) and _fresh == _kept)


# ---------------------------------------------------------------------------
section(u"값 편집 -> 데이터 반영")

check(u"글자 -> 값",
      prop_values.text_to_value("int", "3") == 3
      and prop_values.text_to_value("float", "0.5") == 0.5
      and prop_values.text_to_value("point", "10, 20") == [10, 20]
      and prop_values.text_to_value("region", "1 2 3 4") == [1, 2, 3, 4]
      and prop_values.text_to_value("rgb", "255,0,10") == [255, 0, 10]
      and prop_values.text_to_value("tolerance", "10") == 10
      and prop_values.text_to_value("tolerance", "10,5,20") == [10, 5, 20]
      and prop_values.text_to_value("points", "300,400 ; 500,200") == [[300, 400], [500, 200]]
      and prop_values.text_to_value("str", u"그대로") == u"그대로")
check(u"값 -> 글자",
      prop_values.value_to_text([10, 20]) == "10, 20"
      and prop_values.value_to_text([[1, 2], [3, 4]]) == "1, 2 ; 3, 4"
      and prop_values.value_to_text(None) == ""
      and prop_values.value_to_text(0.5) == "0.5"
      and prop_values.value_to_text(graph_model.param_ref("ch")) == "$ch")


def _refused(ftype, text):
    try:
        prop_values.text_to_value(ftype, text)
    except ValueError as exc:
        return u"%s" % exc
    return None


check(u"틀린 값은 이유를 한국어로",
      _refused("int", "abc") == u"숫자가 아닙니다: abc"
      and _refused("point", "1") == u"숫자 2개가 필요합니다"
      and _refused("tolerance", "1 2") == u"숫자 1개 또는 3개"
      and u"세미콜론" in _refused("points", "1,2,3"),
      u"%r" % (_refused("int", "abc"),))

_wait = next(n for n in graph().nodes if n["type"] == "wait")
pick(_wait["id"])
window.document.flush_history()
entry = panel.widget_for("seconds")
check(u"칸에 지금 값이 보임", entry.text() == "1.0", entry.text())
entry.setText("2.5")
entry.commit()
check(u"고친 값이 데이터에 들어감", _wait["seconds"] == 2.5 and document.dirty)
document.flush_history()          # 여기까지가 한 단계
check(u"노드의 요약 글도 바뀜",
      u"2.5" in window.scene.items_by_id[_wait["id"]].detail,
      window.scene.items_by_id[_wait["id"]].detail)
entry.setText("abc")
entry.commit()
check(u"틀린 값은 넣지 않고 알린다", _wait["seconds"] == 2.5
      and window.status_text == u"초: 숫자가 아닙니다: abc", window.status_text)
entry.setText("")
entry.commit()
check(u"비우면 키를 지운다", "seconds" not in _wait)
document.flush_history()
window.undo()
check(u"값 편집을 되돌림", graph().node(_wait["id"])["seconds"] == 2.5)
_wait = pick(_wait["id"])
check(u"되돌린 뒤 패널이 새 값을 보임",
      panel.node is _wait and panel.widget_for("seconds").text() == "2.5")

label = panel.widget_for("label")
label.setText(u"잠깐 쉬기")
label.commit()
check(u"이름을 바꾸면 노드 머리에 반영", _wait["label"] == u"잠깐 쉬기")
box = panel.widget_for("enabled")
check(u"사용 칸의 기본은 켜짐", box.isChecked() and "enabled" not in _wait)
box.click()
check(u"끄면 enabled: false", _wait.get("enabled") is False)
box.click()
check(u"다시 켜면 키를 남기지 않음", "enabled" not in _wait)
combo = panel.widget_for("onFail")
combo.setCurrentIndex(1)
combo.activated.emit(1)
check(u"고르는 칸", _wait.get("onFail") == "continue")
combo.setCurrentIndex(0)
combo.activated.emit(0)
check(u"기본값을 고르면 키를 지운다", "onFail" not in _wait)

_color = next(n for n in graph().nodes if n["type"] == "waitColor")
pick(_color["id"])
entry = panel.widget_for("rgb")
entry.setText("200, 30, 30")
entry.commit()
check(u"색 칸 옆에 그 색이 보임", _color["rgb"] == [200, 30, 30]
      and entry.swatch.colour == "#c81e1e", entry.swatch.colour)
entry = panel.widget_for("tolerance")
check(u"기본값이 칸에 보임", entry.text() == "10")
_typed = next(n for n in graph().nodes if n["type"] == "type")
pick(_typed["id"])
panel.widget_for("text").setPlainText(u"여러 줄\n글자")
check(u"여러 줄 글자 칸은 치는 대로 들어감", _typed["text"] == u"여러 줄\n글자")
_click = next(n for n in graph().nodes if n["type"] == "click")
pick(_click["id"])
answers.point = (321, 123)
panel.widget_for("point").buttons[u"찍기"].click()
check(u"[찍기] 는 화면에서 집은 좌표를 칸에 넣는다", _click.get("point") == [321, 123],
      u"%r" % (_click.get("point"),))


# ---------------------------------------------------------------------------
section(u"속성칸을 Enter 없이 빠져나가도 값이 남는가")

_a = pick("n1")
panel.widget_for("message").setText(u"치다 만 글")
pick("n2")
check(u"다른 노드를 고르면 먼저 들어간다", _a["message"] == u"치다 만 글")
panel.widget_for("message").setText(u"저장 직전")
window.save_macro()
check(u"저장하면 방금 친 값까지 저장",
      [n["message"] for n in read_json(macro_file("Props"))["nodes"]
       if n["id"] == "n2"] == [u"저장 직전"])
document.flush_history()
panel.widget_for("message").setText(u"되돌리기 직전")
window.undo()
check(u"실행 취소는 치던 값을 한 단계로 넣은 뒤 되돌린다",
      graph().node("n2")["message"] == u"저장 직전")
window.redo()
check(u"다시 실행하면 치던 값이 돌아옴",
      graph().node("n2")["message"] == u"되돌리기 직전")
pick("n1")
panel.widget_for("message").setText(u"열기 직전")
answers.asked = []
answers.save = "cancel"
window.open_macro_path(macro_file("GraphDemo"))
check(u"떠나려 할 때 치던 값이 있으면 저장할지 묻는다",
      answers.kinds() == ["save"] and graph().node("n1")["message"] == u"열기 직전")
_count = len(panel._commits)
panel.flush()
panel.flush()
check(u"건드리지 않은 칸은 다시 넣지 않음", len(panel._commits) == _count)


# ---------------------------------------------------------------------------
section(u"반복 - 횟수와 조건은 한쪽만")

answers.save = "discard"
_repeat = next(n for n in graph().nodes if n["type"] == "repeat")
pick(_repeat["id"])
check(u"새 반복은 횟수 1", _repeat.get("times") == 1 and "while" not in _repeat)
panel.widget_for("while", _repeat).set_type("imageExists")
app.processEvents()
check(u"조건을 고르면 횟수를 치우고 최대 반복을 넣는다",
      "times" not in _repeat and _repeat["while"]["type"] == "imageExists"
      and _repeat.get("maxIterations") == 100
      and u"조건 반복으로 바꿨습니다" in window.status_text, window.status_text)
check(u"다시 지은 패널에 최대 반복이 보임",
      panel.widget_for("maxIterations").text() == "100"
      and panel.widget_for("times").text() == "")
entry = panel.widget_for("times")
entry.setText("3")
entry.commit()
app.processEvents()
check(u"횟수를 넣으면 조건을 치운다",
      _repeat.get("times") == 3 and "while" not in _repeat
      and "maxIterations" not in _repeat
      and u"횟수 반복으로 바꿨습니다" in window.status_text, window.status_text)
_repeat["while"] = schema.new_condition("imageExists")
_repeat.pop("times")
panel.rebuild()
entry = panel.widget_for("maxIterations")
entry.setText("50")
entry.commit()
check(u"다른 칸을 고쳐도 조건은 그대로", "while" in _repeat
      and _repeat["maxIterations"] == 50)


# ---------------------------------------------------------------------------
section(u"값 목록 반복 (forEach)")

each = panel.widget_for("forEach")
each.name_edit.setText("ch")
each.values_edit.setText("2, 3, 4")
each.commit()
app.processEvents()
check(u"값 목록 반복으로 바꾸면 횟수/조건을 치운다",
      _repeat.get("forEach") == {"param": "ch", "type": "int", "values": [2, 3, 4]}
      and "while" not in _repeat and "maxIterations" not in _repeat,
      u"%r" % (_repeat,))
each = panel.widget_for("forEach")
check(u"다시 지은 패널에 값이 보이고 쓰는 법을 알려 준다",
      each.name_edit.text() == "ch" and each.values_edit.text() == "2, 3, 4"
      and any(u"$ch" in w.text() for w in each.findChildren(main_window.QLabel)))
each.values_edit.setText("2, x")
each.commit()
check(u"타입에 안 맞는 값은 넣지 않고 알린다",
      _repeat["forEach"]["values"] == [2, 3, 4] and u"2번째 값" in window.status_text,
      window.status_text)
each.values_edit.setText("")
each.commit()
check(u"값이 없으면 알린다", u"하나 이상" in window.status_text
      and _repeat["forEach"]["values"] == [2, 3, 4])
each.values_edit.setText("2, 3, 4")
each.name_edit.setText("")
each.commit()
check(u"이름을 비우면 값 목록 반복을 지운다", "forEach" not in _repeat)


# ---------------------------------------------------------------------------
section(u"매크로 매개변수")

_call = next(n for n in graph().nodes if n["type"] == "call")
pick(_call["id"])
# 반복 패널을 떠난 뒤에 넣는다 (떠날 때 그 패널의 빈 이름 칸이 반영된다)
_repeat["forEach"] = {"param": "ch", "type": "int", "values": [2, 3]}
check(u"대상을 고르기 전에는 안내만",
      panel.widget_for("args").entries == {})
combo = panel.widget_for("macro")
check(u"매크로 칸에 라이브러리 목록",
      any(combo.itemText(i).startswith(u"WithParams") for i in range(combo.count())))
combo.setCurrentText(u"WithParams  —  매개변수 있음")
combo.lineEdit().editingFinished.emit()
app.processEvents()
check(u"목록에서 고르면 참조 이름만 저장", _call.get("macro") == "WithParams")
args = panel.widget_for("args")
check(u"넘길 값 칸은 대상의 선언에서 만든다", sorted(args.entries) == ["count", "who"])
args.entries["count"].setText("5")
args.entries["count"].commit()
check(u"선언 타입으로 바꿔 저장", _call["args"] == {"count": 5}, u"%r" % (_call.get("args"),))
args.entries["count"].setText("many")
args.entries["count"].commit()
check(u"타입에 안 맞으면 넣지 않고 알린다",
      _call["args"] == {"count": 5} and u"count" in window.status_text,
      window.status_text)
args.entries["count"].setText("$ch")
args.entries["count"].commit()
check(u"$이름 으로 반복 변수를 넘긴다",
      _call["args"]["count"] == graph_model.param_ref("ch"),
      u"%r / %s / %r" % (_call["args"], window.status_text,
                         graph_model.scope_param_names(window.document.macro.data)))
args.entries["count"].setText("$nope")
args.entries["count"].commit()
check(u"없는 이름은 알린다", u"없는 이름" in window.status_text
      and _call["args"]["count"] == graph_model.param_ref("ch"))
args.entries["count"].setText("")
args.entries["count"].commit()
check(u"비우면 지운다", "count" not in _call["args"])
_call["args"]["old"] = 7
panel.rebuild()
args = panel.widget_for("args")
check(u"대상에 없는 값은 지우지 않고 따로 보인다",
      [k for k, _b in args.stale] == ["old"] and _call["args"]["old"] == 7)
args.stale[0][1].remove()
app.processEvents()
check(u"[지우기] 로 지운다", "old" not in _call["args"]
      and panel.widget_for("args").stale == [])
combo = panel.widget_for("macro")
combo.setCurrentText(u"NoSuchMacro")
combo.lineEdit().editingFinished.emit()
app.processEvents()
check(u"없는 매크로를 적으면 알린다", _call["macro"] == "NoSuchMacro"
      and u"호출 대상을 찾을 수 없습니다" in window.log.texts()[-1])
check(u"[열기] 는 대상이 없으면 그대로",
      not window.open_macro_ref("NoSuchMacro"))

window.document.macro.data["params"] = [{"name": "level", "type": "int"}]
# 실행 취소를 거치면 노드 dict 가 새로 만들어진다. 앞에서 잡아 둔 것은 낡았다.
_if = next(n for n in graph().nodes if n["type"] == "if")
pick("n1")
pick(_if["id"])
panel.widget_for("condition", _if).set_type("paramCompare")
combo = panel.widget_for("param", _if["condition"])
check(u"매개변수 조건은 선언된 이름과 반복 변수에서 고른다",
      [combo.itemText(i) for i in range(combo.count())] == ["level", "ch"],
      u"%r" % ([combo.itemText(i) for i in range(combo.count())],))
combo.setCurrentIndex(0)
combo.activated.emit(0)
check(u"고른 이름이 저장", _if["condition"]["param"] == "level")
_if["condition"]["param"] = "gone"
panel.rebuild()
combo = panel.widget_for("param", _if["condition"])
check(u"선언에서 사라진 이름은 지우지 않고 보여 준다", combo.currentText() == "gone")


# ---------------------------------------------------------------------------
section(u"검사 기능 / 검사 결과를 노드에 표시")

window.document.macro.dirty = False
_write(macro_file("Check"), _graph(u"검사 연습", 3))
window.open_macro_path(macro_file("Check"))
_mark = len(window.log.texts())
check(u"문제 없는 매크로는 통과", window.validate_macro()
      and window.status_text.startswith(u"검사 통과")
      and any(u"검사 통과 - 3노드" in t for t in window.log.texts()[_mark:]),
      u"%r" % (window.log.texts()[_mark:],))
check(u"통과하면 표식이 없음", window.problems == {})
_broken = editing.add_node("call", 60, 400)
graph().connect("n3", "next", _broken["id"])
window.rebuild_scene()
_mark = len(window.log.texts())
check(u"대상 없는 호출 노드는 걸린다", not window.validate_macro()
      and window.status_text.startswith(u"문제 "))
_lines = window.log.texts()[_mark:]
check(u"로그에 '정의 오류' 줄",
      any(t.startswith(u"정의 오류: ") and _broken["id"] in t for t in _lines),
      u"%r" % (_lines,))
check(u"그 노드에 오류 표식", window.problems.get(_broken["id"]) == "err"
      and window.scene.problems is window.problems, u"%r" % (window.problems,))
_line = next(t for t in _lines if t.startswith(u"정의 오류: ") and _broken["id"] in t)
check(u"검사 줄의 노드 id 는 바로가기", [s[2] for s in link_spans(_line)].count(_broken["id"]) >= 1)
check(u"실행 로그 줄의 노드 id 는 바로가기가 아니다",
      link_spans(u"[12:00:01] 클릭 (n3) 완료") == [])
window.scene.clearSelection()
window.log.node_clicked.emit(_broken["id"])
check(u"바로가기를 누르면 그 노드로", window.picked_ids() == [_broken["id"]])
window.undo() if False else None
_broken["macro"] = "GraphDemo"
check(u"고치고 다시 검사하면 표식이 사라짐",
      window.validate_macro() and window.problems == {})
_img_node = editing.add_node("waitImage", 60, 600)
_img_node["image"] = "no_such.png"
graph().connect(_broken["id"], "next", _img_node["id"])
window.save_macro()
_mark = len(window.log.texts())
check(u"없는 이미지는 '이미지 없음' 으로", not window.validate_macro()
      and any(t.startswith(u"이미지 없음: no_such.png") for t in window.log.texts()[_mark:]),
      u"%r" % (window.log.texts()[_mark:],))
window.open_macro_path(macro_file("GraphDemo"))
check(u"다른 매크로를 열면 표식을 끌고 오지 않음", window.problems == {})
window.reset_view()
app.processEvents()
window.docks["properties"].hide()
QTest.mouseDClick(window.view.viewport(), Qt.LeftButton, Qt.NoModifier,
                  window.view.mapFromScene(
                      window.scene.items_by_id["n2"].mapToScene(QPointF(60, 40))))
check(u"노드를 더블클릭하면 속성 패널이 보임", window.docks["properties"].isVisible())
answers.file = macro_file("Example")
window.open_macro()
_mark = len(window.log.texts())
window.validate_macro()
check(u"트리 형식도 검사한다", len(window.log.texts()) > _mark
      and panel.node is None)
check(u"3단계까지의 동작은 모두 옮겨졌다",
      not [n for n, p in main_window.PENDING.items() if p <= 3])


# ---------------------------------------------------------------------------
section(u"트리 형식: 중첩 구조 표시")

import model as editor_model  # noqa: E402
import schema as editor_schema  # noqa: E402
import tree_view  # noqa: E402

tree = window.tree


def tree_macro(folder, steps, **extra):
    """트리 형식 매크로를 파일로 만들고 연다."""
    data = editor_model.Macro.blank(folder)
    data["steps"] = steps
    data.update(extra)
    _write(macro_file(folder), data)
    answers.save = "discard"
    window.open_macro_path(macro_file(folder))
    app.processEvents()
    return window.document.macro


def step_types():
    return [s["type"] for s in window.document.macro.steps]


_nested = [{"type": "repeat", "times": 2, "steps": [
    {"type": "if", "condition": {"type": "imageExists", "image": "a.png"},
     "then": [{"type": "click", "point": [1, 2]}], "else": [{"type": "break"}]}]},
    {"type": "log", "message": u"끝", "enabled": False}]
_macro = tree_macro("TreeNested", _nested)
_shown = tree.labels()
check(u"트리 형식이면 단계 트리가 가운데에 보임",
      document.mode == "tree" and window.stack.currentWidget() is tree
      and window.view_header.text().startswith(u"단계 트리"))
check(u"최상위 항목 2개", tree.tree.topLevelItemCount() == 2)
check(u"단계 5개", sum(1 for p, _t in _shown if tree_view.is_step_path(p)) == 5,
      u"%r" % (_shown,))
check(u"묶음 표시줄 3개 (반복 본문 / 참일 때 / 거짓일 때)",
      [t for p, t in _shown if not tree_view.is_step_path(p)]
      == [u"[반복 본문]", u"[참일 때]", u"[거짓일 때]"],
      u"%r" % ([t for p, t in _shown if not tree_view.is_step_path(p)],))
check(u"깊이 3단계 경로", (0, "steps", 0, "then", 0) in tree.items)
check(u"글은 단계 요약과 같음",
      tree.items[(1,)].text(0) == editor_schema.summarize(_macro.get((1,))))
check(u"쓰지 않는 단계는 사용 칸에 표시",
      tree.items[(1,)].text(1) == u"—" and tree.items[(0,)].text(1) == u"O")
check(u"모두 펼쳐서 보임", all(i.isExpanded() for p, i in tree.items.items()
                          if i.childCount()))
check(u"고른 것이 없으면 속성 패널이 안내를 보임",
      window.properties.node is None
      and window.properties.note == tree_view.PICK_STEP)
check(u"상태줄에 단계 수", u"단계 5개" in window.status_info.text(),
      window.status_info.text())
check(u"단계를 고르면 그 단계의 폼", tree.select((0,))
      and window.properties.node is _macro.get((0,))
      and window.properties.widget_for("times") is not None)
check(u"표시줄을 고르면 무엇을 할지 알림", tree.select((0, "steps"))
      and window.properties.node is None
      and u"반복 본문" in (window.properties.note or u""))
QTest.mouseClick(tree.tree.viewport(), Qt.LeftButton, Qt.NoModifier,
                 tree.tree.visualItemRect(tree.items[(1,)]).center())
check(u"마우스로 눌러 고름", tree.current_path == (1,)
      and window.properties.node is _macro.get((1,)))
check(u"보기만 해서는 수정으로 치지 않음", not document.dirty)


# ---------------------------------------------------------------------------
section(u"트리 형식: 단계 조작")

_macro = tree_macro("TreeOps", [{"type": "log", "message": "a"},
                                {"type": "wait", "seconds": 1},
                                {"type": "click", "point": [5, 6]}])
tree.select((0,))
check(u"아래로 옮김", tree.move_step(1) and step_types() == ["wait", "log", "click"]
      and tree.current_path == (1,) and document.dirty, u"%r" % (step_types(),))
document.flush_history()
check(u"옮긴 것을 되돌림", window.undo() and step_types() == ["log", "wait", "click"]
      and document.mode == "tree" and window.stack.currentWidget() is tree)
check(u"되돌린 뒤 속성 패널은 새 단계를 가리킴",
      window.properties.node is None
      or window.properties.node is tree.selected_step())
check(u"다시 실행", window.redo() and step_types() == ["wait", "log", "click"])
tree.select((0,))
document.macro.dirty = False
check(u"맨 위에서 위로는 그대로", not tree.move_step(-1) and not document.dirty
      and step_types() == ["wait", "log", "click"])
tree.select((2,))
check(u"맨 아래에서 아래로는 그대로", not tree.move_step(1))

tree.select((1,))
check(u"사용 해제", window.toggle_enabled()
      and document.macro.get((1,)).get("enabled") is False
      and tree.items[(1,)].text(1) == u"—" and tree.current_path == (1,))
check(u"다시 사용 (키를 지움)", window.toggle_enabled()
      and "enabled" not in document.macro.get((1,))
      and tree.items[(1,)].text(1) == u"O")

window.actions_by_name[u"복제"].trigger()
check(u"편집 > 복제 (Ctrl+D)", step_types() == ["wait", "log", "log", "click"]
      and tree.current_path == (2,), u"%r" % (step_types(),))
tree.tree.setFocus()
QTest.keyClick(tree.tree, Qt.Key_Delete)
check(u"Delete 키로 삭제", step_types() == ["wait", "log", "click"]
      and tree.current_path is None, u"%r" % (step_types(),))
check(u"고른 것이 없으면 조작이 아무 일도 하지 않음",
      not tree.delete_step() and not tree.duplicate_step()
      and not tree.toggle_step() and not tree.move_step(1)
      and step_types() == ["wait", "log", "click"])

tree.select((1,))
_entries = tree.menu_entries()
check(u"단계의 우클릭 메뉴",
      [e[0] if e else None for e in _entries]
      == [u"위로", u"아래로", u"복제 (Ctrl+D)", u"사용/해제", None, u"삭제 (Delete)"])
_entries[0][1]()
check(u"메뉴의 [위로]", step_types() == ["log", "wait", "click"])


# ---------------------------------------------------------------------------
section(u"트리 형식: 단계 추가")

_macro = tree_macro("TreeAdd", [{"type": "log", "message": "a"},
                                {"type": "log", "message": "b"}])
window.add_step("wait")
check(u"고른 것이 없으면 맨 끝에", step_types() == ["log", "log", "wait"]
      and tree.current_path == (2,) and window.properties.node is _macro.get((2,)))
tree.select((0,))
window.add_step("click")
check(u"단계를 골랐으면 바로 아래에", step_types() == ["log", "click", "log", "wait"]
      and tree.current_path == (1,), u"%r" % (step_types(),))
tree.select((3,))
window.add_step("if")
tree.select((4,))
window.add_step("log")
check(u"조건 분기를 골랐으면 [참일 때] 안으로",
      len(_macro.get((4,))["then"]) == 1 and not _macro.get((4,))["else"]
      and tree.current_path == (4, "then", 0))
tree.select((4, "else"))
check(u"표시줄의 우클릭 메뉴는 안내만",
      tree.menu_entries() == [(tree_view.BUCKET_HINT, None)])
window.add_step("wait")
check(u"[거짓일 때] 표시줄을 골랐으면 그 안으로",
      [s["type"] for s in _macro.get((4,))["else"]] == ["wait"]
      and tree.current_path == (4, "else", 0))
check(u"표시줄에서는 복제·삭제가 안 됨", tree.select((4, "then"))
      and not tree.duplicate_step() and not tree.delete_step())
_added = []
for _stype in editor_schema.STEP_TYPES:
    tree.select(None)
    try:
        window.add_step(_stype)
        app.processEvents()
        if window.properties.node is None or window.properties.node["type"] != _stype:
            _added.append(_stype)
    except Exception as exc:
        _added.append(u"%s: %s" % (_stype, exc))
check(u"모든 단계 종류를 트리에 추가하고 폼을 만든다", not _added, u"%r" % (_added,))

tree.select((4,))
answers.yes = False
answers.asked = []
check(u"자식이 있는 단계는 지우기 전에 묻는다",
      not tree.delete_step() and answers.kinds() == ["yes_no"]
      and _macro.get((4,))["type"] == "if")
answers.yes = True
_before = _macro.count()
check(u"승낙하면 자식까지 지움", tree.delete_step() and _macro.count() == _before - 3)


# ---------------------------------------------------------------------------
section(u"트리 형식: 값 편집, 검사, 저장")

_macro = tree_macro("TreeEdit", [{"type": "log", "message": "a"},
                                 {"type": "log", "message": "b"}])
tree.select((0,))
_field = window.properties.widget_for("message")
_field.setText(u"고친 글")
_field.editingFinished.emit()
check(u"값을 고치면 데이터와 트리의 글이 바뀜",
      _macro.get((0,))["message"] == u"고친 글"
      and u"고친 글" in tree.items[(0,)].text(0) and document.dirty,
      tree.items[(0,)].text(0))
window.properties.widget_for("message").setText(u"치다 만 글")
tree.select((1,))
check(u"다른 단계를 고르면 치던 값이 먼저 들어감",
      _macro.get((0,))["message"] == u"치다 만 글"
      and window.properties.node is _macro.get((1,)))
window.properties.widget_for("message").setText(u"저장 직전")
check(u"저장하면 치던 값까지 저장", window.save_macro()
      and [s["message"] for s in read_json(macro_file("TreeEdit"))["steps"]]
      == [u"치다 만 글", u"저장 직전"] and not document.dirty)
check(u"저장한 파일은 트리 형식 그대로",
      "nodes" not in read_json(macro_file("TreeEdit")))
document.flush_history()
tree.select((1,))
window.properties.widget_for("message").setText(u"되돌릴 글")
window.undo()
check(u"실행 취소는 치던 값을 넣은 뒤 되돌린다",
      document.macro.get((1,))["message"] == u"저장 직전"
      and tree.current_path == (1,)
      and window.properties.node is document.macro.get((1,)))
check(u"정상인 트리는 검사 통과", window.validate_macro())
_macro = tree_macro("TreeBad", [{"type": "repeat", "steps": [],
                                 "while": {"type": "imageExists", "image": "a.png"}}])
check(u"최대 반복이 빠진 조건 반복을 검사가 잡음",
      not window.validate_macro()
      and any(u"maxIterations" in t for t in window.log.texts()[-4:]))
tree.select((0,))
_check = window.properties.widget_for("enabled")
check(u"속성 패널에서 사용을 끄면 트리에도 보임",
      _check is not None and (_check.click() or True)
      and document.macro.get((0,)).get("enabled") is False
      and tree.items[(0,)].text(1) == u"—")


# ---------------------------------------------------------------------------
section(u"트리 → 그래프 변환")

_macro = tree_macro("TreeConvert", _nested,
                    params=[{"name": "who", "type": "string"}])
_steps_before = read_json(macro_file("TreeConvert"))["steps"]
answers.yes = False
answers.asked = []
check(u"변환 전에 묻고, 거절하면 그대로",
      not window.convert_to_graph() and answers.kinds() == ["yes_no"]
      and document.mode == "tree" and not document.dirty)
answers.yes = True
check(u"변환하면 노드 그래프가 보임",
      window.convert_to_graph() and document.mode == "graph"
      and window.stack.currentWidget() is window.view and window.scene is not None
      and window.view_header.text().startswith(u"노드 그래프"))
_g = document.graph
check(u"단계가 모두 노드가 됨", len(_g.nodes) == 5
      and len(window.scene.node_items()) == 5 and _g.entry == "n1",
      u"%d" % len(_g.nodes))
check(u"중첩이 연결로 펼쳐짐",
      sorted((l["from"], l["pin"], l["to"]) for l in _g.links)
      == [("n1", "body", "n2"), ("n1", "completed", "n5"),
          ("n2", "false", "n4"), ("n2", "true", "n3")],
      u"%r" % (sorted((l["from"], l["pin"], l["to"]) for l in _g.links),))
check(u"트리 전용 항목은 남지 않음",
      "steps" not in document.macro.data
      and not any(k in n for n in _g.nodes for k in ("then", "else", "steps")))
check(u"매개변수 같은 최상위 항목은 그대로 넘어감",
      document.macro.data.get("params") == [{"name": "who", "type": "string"}])
check(u"변환 뒤 노드가 겹치지 않게 정렬됨",
      len(set((n["ui"]["x"], n["ui"]["y"]) for n in _g.nodes)) == 5)
check(u"변환은 수정으로 치고 파일은 아직 그대로",
      document.dirty and "steps" in read_json(macro_file("TreeConvert")))
check(u"변환한 그래프에 정의 오류가 없음", document.graph.validate()[0] == [])
answers.asked = []
check(u"이미 그래프면 알리고 끝", not window.convert_to_graph()
      and answers.kinds() == ["info"])
document.flush_history()
check(u"변환을 되돌리면 트리로 돌아옴",
      window.undo() and document.mode == "tree"
      and window.stack.currentWidget() is tree and window.scene is None
      and document.macro.data.get("steps") == _steps_before
      and "nodes" not in document.macro.data)
check(u"되돌린 트리가 다시 그려짐", tree.tree.topLevelItemCount() == 2
      and (0, "steps", 0, "else", 0) in tree.items)
check(u"다시 실행하면 그래프로", window.redo() and document.mode == "graph"
      and window.scene is not None and len(window.scene.node_items()) == 5)
check(u"저장하면 그래프 형식으로 남음", window.save_macro()
      and "steps" not in read_json(macro_file("TreeConvert"))
      and len(read_json(macro_file("TreeConvert"))["nodes"]) == 5)
check(u"4단계까지의 동작은 모두 옮겨졌다",
      not [n for n, p in main_window.PENDING.items() if p <= 4])


# ---------------------------------------------------------------------------
section(u"매크로 설정 대화상자")

import copy  # noqa: E402

import paths as editor_paths  # noqa: E402
import scaling_qt  # noqa: E402
from dialogs import watch as watch_dialog  # noqa: E402


def with_dialog(action, steps):
    """대화상자를 띄우는 동작을 돌린다. `steps(dialog)` 가 창을 조작한다."""
    answers.dialog = steps
    answers.asked = []
    try:
        return action()
    finally:
        answers.dialog = None


def reopen(*parts):
    answers.save = "discard"
    document.macro.dirty = False
    window.open_macro_path(macro_file(*parts))
    app.processEvents()
    return document.macro.data


_write(macro_file("SetDemo"), _graph(u"설정 예시", 2))
_data = reopen("SetDemo")
_settings_before = copy.deepcopy(_data["settings"])


def _edit_basic(dialog):
    dialog.name.setText(u"바꾼 이름")
    dialog.entries["defaultTimeout"].setText("7.5")
    dialog.entries["ocrLanguage"].setCurrentText("kor")
    dialog.region.setText("1, 2, 300, 400")
    return dialog.try_accept()


check(u"이름·설정을 고치고 확인", with_dialog(window.edit_settings, _edit_basic)
      and _data["name"] == u"바꾼 이름" and _data["settings"]["defaultTimeout"] == 7.5
      and _data["settings"]["ocrLanguage"] == "kor"
      and _data["settings"]["searchRegion"] == [1, 2, 300, 400])
check(u"수정으로 기록되고 제목이 바뀜", document.dirty
      and u"바꾼 이름" in window.windowTitle()
      and u"바꾼 이름" in window.view_header.text(), window.windowTitle())
document.flush_history()
check(u"설정 변경을 되돌림", window.undo()
      and document.macro.data["name"] == u"설정 예시"
      and document.macro.data["settings"] == _settings_before)
_data = reopen("SetDemo")
check(u"고치다가 취소하면 그대로",
      not with_dialog(window.edit_settings,
                      lambda d: d.name.setText(u"취소할 이름") and False)
      and _data["name"] == u"설정 예시" and not document.dirty)
_before = copy.deepcopy(_data)
check(u"아무것도 안 바꾸고 확인하면 수정으로 치지 않음",
      not with_dialog(window.edit_settings, lambda d: d.try_accept())
      and _data == _before and not document.dirty)


def _edit_bad(dialog):
    dialog.name.setText(u"반쯤 바뀌면 안 됨")
    dialog.entries["defaultSimilarity"].setText("abc")
    return dialog.try_accept()


check(u"틀린 값은 이유를 알리고 매크로를 그대로 둠",
      not with_dialog(window.edit_settings, _edit_bad)
      and ("error", u"입력 오류") in [e[:2] for e in answers.asked]
      and u"기본 정확도" in [e for e in answers.asked if e[0] == "error"][0][2]
      and _data == _before)
check(u"틀린 영역도 거절",
      not with_dialog(window.edit_settings,
                      lambda d: d.region.setText("1,2,3") or d.try_accept())
      and _data == _before)
check(u"칸을 비우면 그 설정을 지움",
      with_dialog(window.edit_settings,
                  lambda d: d.entries["screen"].setText("") or d.try_accept())
      and "screen" not in _data["settings"] and "stepDelay" in _data["settings"])
answers.region = (10, 20, 300, 200)
seen = []
with_dialog(window.edit_settings,
            lambda d: seen.append((d.pick_region(), d.region.text())) and False)
check(u"검색 영역 [드래그] 는 화면에서 끈 영역을 칸에 넣는다",
      seen == [(True, u"10, 20, 300, 200")] and _data == _before or
      seen == [(True, u"10, 20, 300, 200")], u"%r" % (seen,))


# ---------------------------------------------------------------------------
section(u"매크로 매개변수 편집")

_data = reopen("SetDemo")


def _add_param(dialog):
    row = dialog.params.add()
    ok = row["name"].text() == "param1"
    row["name"].setText("count")
    row["type"].setCurrentIndex(dialog.params.type_keys.index("int"))
    row["default"].setText("5")
    row = dialog.params.add()
    row["name"].setText("who")
    return ok and dialog.try_accept()


check(u"매개변수를 선언", with_dialog(window.edit_settings, _add_param)
      and _data.get("params") == [{"name": "count", "type": "int", "default": 5},
                                  {"name": "who", "type": "string"}],
      u"%r" % (_data.get("params"),))
check(u"선언한 이름을 속성 패널이 안다",
      list(graph_model.param_names(_data)) == ["count", "who"])
_params_before = copy.deepcopy(_data["params"])


def _dup_param(dialog):
    dialog.params.rows[1]["name"].setText("count")
    return dialog.try_accept()


check(u"같은 이름 둘은 거절",
      not with_dialog(window.edit_settings, _dup_param)
      and ("error", u"매개변수") in [e[:2] for e in answers.asked]
      and _data["params"] == _params_before)
check(u"타입에 안 맞는 기본값은 거절",
      not with_dialog(window.edit_settings,
                      lambda d: d.params.rows[0]["default"].setText("abc")
                      or d.try_accept())
      and _data["params"] == _params_before)
check(u"기본값을 비우면 필수가 됨",
      with_dialog(window.edit_settings,
                  lambda d: d.params.rows[0]["default"].setText("")
                  or d.try_accept())
      and "default" not in _data["params"][0])
_data["params"][1]["note"] = u"편집기가 모르는 항목"
check(u"모르는 항목은 지우지 않음",
      with_dialog(window.edit_settings,
                  lambda d: d.params.rows[1]["name"].setText("name") or d.try_accept())
      and _data["params"][1] == {"name": "name", "type": "string",
                                 "note": u"편집기가 모르는 항목"})


def _drop_params(dialog):
    dialog.params.remove(0)
    dialog.params.remove(0)
    return len(dialog.params.rows) == 0 and dialog.try_accept()


check(u"모두 지우면 선언이 사라짐", with_dialog(window.edit_settings, _drop_params)
      and "params" not in _data)


# ---------------------------------------------------------------------------
section(u"해상도 대응 설정")

_spec = {"window": {"class": "QtTestNoSuchClass", "title": u"없는 창 qttest"},
         "client": [1, 30, 1364, 1072], "screen": [2048, 1152]}
_scaled = _graph(u"배율 예시", 2)
_scaled["settings"]["scaling"] = copy.deepcopy(_spec)
_write(macro_file("ScaleDemo"), _scaled)
_data = reopen("ScaleDemo")
check(u"설정을 읽음", document.macro.scaling == _spec)
check(u"기준 창이 없으면 그렇다고 알림",
      u"없는 창 qttest" in scaling_qt.describe(_spec)
      and u"찾을 수 없습니다" in scaling_qt.describe(_spec))
check(u"꺼져 있으면 꺼짐", scaling_qt.describe(None).startswith(u"꺼짐"))
check(u"건드리지 않으면 기준이 그대로",
      not with_dialog(window.edit_settings, lambda d: d.try_accept())
      and _data["settings"]["scaling"] == _spec and not document.dirty)
check(u"좌표 기준을 화면으로",
      with_dialog(window.edit_settings,
                  lambda d: d.scaling.space.setCurrentIndex(1) or d.try_accept())
      and _data.get("space") == graph_model.SPACE_SCREEN
      and _data["settings"]["scaling"] == _spec)
check(u"좌표 기준을 게임 창으로 되돌리면 항목을 지움",
      with_dialog(window.edit_settings,
                  lambda d: d.scaling.space.setCurrentIndex(0) or d.try_accept())
      and "space" not in _data)
_real_client = scaling_qt.client_now
scaling_qt.client_now = lambda _window: [10, 40, 1364, 1072]
check(u"창이 기준과 같은 크기면 그렇다고 보임",
      u"창 위치만" in scaling_qt.describe(_spec)
      or u"같은 크기" in scaling_qt.describe(_spec), scaling_qt.describe(_spec))
check(u"비율이 같으면 검사 경고 없음", scaling_qt.warnings(document.macro) == [])
scaling_qt.client_now = lambda _window: [0, 0, 1920, 1080]
_mark = len(window.log.texts())
window.validate_macro()
check(u"가로세로비가 다르면 검사가 경고",
      any(u"가로세로비" in t for t in window.log.texts()[_mark:]))
scaling_qt.client_now = _real_client


def _clear_scaling(dialog):
    shown = u"없는 창 qttest" in dialog.scaling.state.text()
    dialog.scaling.clear_button.click()
    return shown and dialog.scaling.state.text().startswith(u"꺼짐") \
        and dialog.try_accept()


check(u"해제하면 설정에서 빠짐", with_dialog(window.edit_settings, _clear_scaling)
      and "scaling" not in _data["settings"] and document.macro.scaling is None)
check(u"대화상자가 받은 기준을 넣음 (6단계의 창 찍기가 쓸 길)",
      with_dialog(window.edit_settings,
                  lambda d: d.scaling.set_spec(copy.deepcopy(_spec)) or d.try_accept())
      and document.macro.scaling == _spec)

reopen("Family", "Helper")


def _sub_state(dialog):
    seen.append((dialog.editing_sub,
                 dialog.scaling.register_button.isEnabled(),
                 dialog.scaling.clear_button.isEnabled()))
    dialog.scaling.set_spec(None)
    dialog.name.setText(u"도우미 2")
    return dialog.try_accept()


seen = []
_sub_settings = copy.deepcopy(document.macro.data.get("settings"))
check(u"하위 매크로는 해상도 대응을 못 고침 (부모 것을 씀)",
      with_dialog(window.edit_settings, _sub_state) and seen == [(True, False, False)]
      and document.macro.data.get("settings") == _sub_settings
      and document.macro.data["name"] == u"도우미 2", u"%r" % (seen,))


# ---------------------------------------------------------------------------
section(u"감시 설정")


def _watcher(name):
    data = _graph(name, 1)
    data["watch"] = {"type": "imageExists", "image": "popup.png"}
    return data


_write(macro_file("WatchA"), _watcher(u"팝업 닫기"))
_write(macro_file("WatchB"), _watcher(u"오류 창 닫기"))
_write(macro_file("WatchHost"), _graph(u"감시를 거는 쪽", 2))
_data = reopen("WatchHost")
panel = window.properties
check(u"감시 조건이 있는 매크로만 후보",
      sorted(r for r, _n in document.watch_candidates()) == ["WatchA", "WatchB"],
      u"%r" % (document.watch_candidates(),))


def _add_watch(dialog):
    answers.choice = 1
    return dialog.add() and dialog.refs == ["WatchB"] and dialog.try_accept()


check(u"감시를 추가", with_dialog(window.edit_watch, _add_watch)
      and _data.get("handlers") == ["WatchB"] and document.dirty)
check(u"고를 때 후보 목록을 보임",
      [e[2] for e in answers.asked if e[0] == "choice"]
      == [[workspace.ref_label("WatchA", u"팝업 닫기"),
           workspace.ref_label("WatchB", u"오류 창 닫기")]])


def _reorder(dialog):
    answers.choice = 0
    ok = dialog.add() and dialog.refs == ["WatchB", "WatchA"]
    dialog.list.setCurrentRow(1)
    ok = ok and dialog.move(-1) and dialog.refs == ["WatchA", "WatchB"]
    ok = ok and dialog.list.currentRow() == 0 and not dialog.move(-1)
    ok = ok and not dialog.add() and answers.asked[-1][0] == "info"
    return ok and dialog.try_accept()


check(u"순서를 바꾸고, 더 걸 것이 없으면 알림",
      with_dialog(window.edit_watch, _reorder)
      and _data["handlers"] == ["WatchA", "WatchB"])
check(u"고르다 취소하면 그대로",
      not with_dialog(window.edit_watch, lambda d: d.remove() and False)
      and _data["handlers"] == ["WatchA", "WatchB"])


def _interval(text):
    def steps(dialog):
        dialog.interval.setText(text)
        return dialog.try_accept()
    return steps


check(u"확인 간격", with_dialog(window.edit_watch, _interval("0.5"))
      and _data["settings"]["handlerInterval"] == 0.5)
check(u"음수 간격은 거절", not with_dialog(window.edit_watch, _interval("-1"))
      and answers.asked[-1][0] == "error"
      and _data["settings"]["handlerInterval"] == 0.5)
check(u"간격을 비우면 기본값으로", with_dialog(window.edit_watch, _interval(""))
      and "handlerInterval" not in _data["settings"])
window.save_macro()
check(u"걸어 둔 감시가 정상이면 검사 통과", window.validate_macro())
_data["handlers"] = ["WatchA", "GoneWatch"]


def _missing(dialog):
    seen.append(dialog.labels())
    dialog.list.setCurrentRow(1)
    return dialog.remove() and dialog.try_accept()


seen = []
_mark = len(window.log.texts())
check(u"없는 감시 매크로를 검사가 잡음", not window.validate_macro()
      and any(u"GoneWatch" in t for t in window.log.texts()[_mark:]))
check(u"없는 감시는 목록에 표시하고 뺄 수 있음",
      with_dialog(window.edit_watch, _missing)
      and seen[0][1].endswith(watch_dialog.MISSING_MARK)
      and _data["handlers"] == ["WatchA"], u"%r" % (seen,))

_commits = len(panel._commits)
document.macro.dirty = False


def _enable_then_cancel(dialog):
    dialog.enabled.click()
    field = panel.widget_for("image", dialog.watch)
    field.setText("typed.png")
    field.editingFinished.emit()
    seen.append((dialog.watch is not None, dialog.editor is not None,
                 dialog.watch.get("image")))
    return False


seen = []
check(u"감시 매크로로 켜면 조건 칸이 나옴",
      not with_dialog(window.edit_watch, _enable_then_cancel)
      and seen == [(True, True, "typed.png")], u"%r" % (seen,))
check(u"취소하면 조건도, 수정 표시도 남지 않음",
      "watch" not in _data and not document.dirty)
check(u"빌려 쓴 속성 패널을 돌려놓음",
      panel.quiet == 0 and len(panel._commits) == _commits)


def _enable(dialog):
    dialog.set_watch_enabled(True)
    panel.widget_for("image", dialog.watch).setText("close_button.png")
    return dialog.try_accept()          # Enter 를 치지 않은 채 확인


check(u"감시 조건을 정함 (치던 값까지 들어감)",
      with_dialog(window.edit_watch, _enable)
      and _data.get("watch", {}).get("image") == "close_button.png"
      and graph_model.is_watch_macro(_data) and document.dirty
      and panel.quiet == 0)


def _change_type(dialog):
    dialog.editor.set_type("colorMatches")
    return dialog.watch.get("type") == "colorMatches" and dialog.try_accept()


check(u"조건 종류를 바꿈", with_dialog(window.edit_watch, _change_type)
      and _data["watch"]["type"] == "colorMatches")
check(u"끄면 감시 조건이 사라짐",
      with_dialog(window.edit_watch,
                  lambda d: d.set_watch_enabled(False) or d.try_accept())
      and "watch" not in _data)
reopen("WatchA")
check(u"자기 자신은 후보에서 빠짐",
      [r for r, _n in document.watch_candidates()] == ["WatchB"])
reopen("Family", "Helper")
seen = []
with_dialog(window.edit_watch,
            lambda d: seen.append((d.editing_sub, d.interval.isEnabled())) or False)
check(u"하위 매크로는 간격을 못 고침", seen == [(True, False)])


# ---------------------------------------------------------------------------
section(u"환경 점검 창, 화면 정보")

reopen("GraphDemo")
_env = window.show_environment()
app.processEvents()
check(u"점검 항목을 모두 보임",
      set(_env.statuses()) >= {"python", "java", "jar", "project", "macros",
                               "screensaver", "admin"}, u"%r" % (_env.statuses(),))
check(u"다시 누르면 같은 창", window.show_environment() is _env)
_fake_jar = os.path.join(_tmp, "oculixide-0.0.0-test.jar")
with open(_fake_jar, "wb") as _handle:
    _handle.write(b"")
_jar_before = window.config.get(editor_paths.JAR_KEY)
answers.any_file = None
check(u"찾아보기를 취소하면 그대로", not _env.choose("jar")
      and window.config.get(editor_paths.JAR_KEY) == _jar_before)
answers.any_file = _fake_jar
_mark = len(window.log.texts())
check(u"OculiX 위치를 고르면 설정에 기억",
      _env.choose("jar")
      and window.config.get(editor_paths.JAR_KEY) == os.path.normpath(_fake_jar)
      and editor_settings.load().get(editor_paths.JAR_KEY)
      == os.path.normpath(_fake_jar))
check(u"고른 뒤 다시 점검하고 로그에 알림",
      any(os.path.normpath(_fake_jar) in r["detail"] for r in _env.results
          if r["key"] == "jar")
      and len(window.log.texts()) > _mark)
editor_paths.remember(jar_path=_jar_before or "")
window._on_environment_changed()
check(u"설정을 지우면 원래대로",
      window.config.get(editor_paths.JAR_KEY) == _jar_before)
_env.close()
app.processEvents()
_info = window.screen_info_text()
answers.asked = []
window.show_screen_info()
check(u"화면 정보", u"주 모니터" in _info and u"매크로 좌표" in _info
      and u"해상도 대응" in _info and answers.kinds() == ["info"], _info)


# ---------------------------------------------------------------------------
section(u"매크로 이름 변경")

files = window.files


def _caller(name, target):
    data = _graph(name, 2)
    data["nodes"].append({"type": "call", "macro": target, "id": "n9",
                          "ui": {"x": 60, "y": 300}})
    data["handlers"] = [target]
    return data


def call_target(*parts):
    data = read_json(macro_file(*parts))
    return ([n["macro"] for n in data["nodes"] if n["type"] == "call"],
            data.get("handlers"))


_write(macro_file("Callee"), _graph(u"불리는 쪽", 1))
_write(macro_file("CallerA"), _caller(u"부르는 쪽", "Callee"))
reopen("GraphDemo")
window.library.refresh()
check(u"부르는 곳을 찾음 (호출 노드와 감시 목록)",
      sorted(slot for _r, slot, _p in files.callers("Callee"))
      == sorted(["n9", u"감시목록[0]"]), u"%r" % (files.callers("Callee"),))
answers.yes = True
answers.text = u"Call/ee"
answers.asked = []
check(u"쓸 수 없는 문자는 거절", not window.rename_macro("Callee")
      and "error" in answers.kinds() and os.path.isfile(macro_file("Callee")))
answers.text = u"CallerA"
check(u"이미 있는 이름은 거절", not window.rename_macro("Callee")
      and os.path.isfile(macro_file("Callee")))
answers.text = u"Callee"
check(u"같은 이름이면 아무 일도 없음", not window.rename_macro("Callee"))
answers.text = None
check(u"취소", not window.rename_macro("Callee"))
answers.text = u"Callee2"
answers.yes = False
answers.asked = []
check(u"바꾸기 전에 부르는 곳 수를 알리고 묻는다",
      not window.rename_macro("Callee") and os.path.isfile(macro_file("Callee"))
      and u"2군데" in [e for e in answers.asked if e[0] == "yes_no"][0][2])
answers.yes = True
check(u"이름을 바꾸면 폴더가 바뀜", window.rename_macro("Callee")
      and os.path.isfile(macro_file("Callee2"))
      and not os.path.exists(os.path.dirname(macro_file("Callee"))))
check(u"부르는 곳의 참조도 고침",
      call_target("CallerA") == (["Callee2"], ["Callee2"]),
      u"%r" % (call_target("CallerA"),))
check(u"목록 패널이 새 이름을 보임",
      any(u"Callee2" in t for t in window.library.labels())
      and u"참조 2곳" in window.log.texts()[-1], window.log.texts()[-1])

reopen("Callee2")
answers.text = u"Callee3"
check(u"편집 중인 매크로의 이름을 바꾸면 새 자리에서 다시 연다",
      window.rename_macro("Callee2") and document.path == macro_file("Callee3")
      and not document.dirty and document.name == u"불리는 쪽", u"%s" % document.path)

reopen("CallerA")
document.graph.node("n1")["message"] = u"저장 안 한 수정"
document.mark_dirty()
answers.save = "save"
answers.text = u"Callee4"
answers.asked = []
check(u"열린 매크로가 부르는 쪽이면 먼저 저장할지 묻는다",
      window.rename_macro("Callee3") and "save" in answers.kinds())
check(u"저장한 수정과 고친 참조가 둘 다 남는다",
      call_target("CallerA") == (["Callee4"], ["Callee4"])
      and read_json(macro_file("CallerA"))["nodes"][0]["message"] == u"저장 안 한 수정"
      and document.graph.node("n9")["macro"] == "Callee4" and not document.dirty)
document.mark_dirty()
answers.save = "cancel"
answers.text = u"Callee5"
check(u"저장 여부에서 취소하면 이름도 그대로",
      not window.rename_macro("Callee4") and os.path.isfile(macro_file("Callee4")))
answers.save = "discard"

_write(macro_file("Clan"), _caller(u"부모", "./Kid"))
_write(macro_file("Clan", "Kid"), _caller(u"아이", "Clan"))
reopen("Clan", "Kid")
answers.text = u"Clan2"
check(u"하위 매크로를 편집하는 중에 부모 이름을 바꿈",
      window.rename_macro("Clan")
      and document.path == macro_file("Clan2", "Kid"), u"%s" % document.path)
check(u"함께 옮겨진 하위 매크로 안의 참조도 고침",
      call_target("Clan2", "Kid") == (["Clan2"], ["Clan2"])
      and document.graph.node("n9")["macro"] == "Clan2",
      u"%r" % (call_target("Clan2", "Kid"),))
reopen("Clan2")
check(u"하위 매크로 패널의 우클릭 메뉴",
      [e[0] if e else None for e in window.submacros.context_actions("./Kid")]
      == [u"편집 (열기)", u"호출 노드로 추가", None, u"이름 변경...", u"복제",
          u"삭제", None, u"탐색기에서 열기"])
answers.text = u"Child"
check(u"하위 매크로 이름 변경", window.rename_macro("./Kid")
      and os.path.isfile(macro_file("Clan2", "Child"))
      and call_target("Clan2") == (["./Child"], ["./Child"])
      and document.graph.node("n9")["macro"] == "./Child"
      and any(u"Child" in t for t in window.submacros.labels()),
      u"%r" % (call_target("Clan2"),))


# ---------------------------------------------------------------------------
section(u"매크로 복제, 삭제, 폴더로 정리, 새 하위 매크로")

reopen("GraphDemo")
check(u"폴더형 복제 (이미지까지)",
      window.duplicate_macro("Clan2") == os.path.dirname(macro_file("Clan2_2"))
      and os.path.isfile(macro_file("Clan2_2", "Child")))
check(u"한 번 더 복제하면 번호가 올라감",
      window.duplicate_macro("Clan2") == os.path.dirname(macro_file("Clan2_3")))
check(u"파일 하나짜리 복제",
      os.path.basename(window.duplicate_macro("Loose.json") or "") == "Loose_2.json"
      and os.path.isfile(os.path.join(MACROS_TEST, "Loose_2.json"))
      and os.path.isfile(os.path.join(MACROS_TEST, "Loose.json")))
check(u"원본은 그대로", os.path.isfile(macro_file("Clan2", "Child")))

answers.yes = False
answers.asked = []
check(u"삭제 전에 무엇이 딸려 가는지 알리고 묻는다",
      not window.delete_macro("Clan2_2") and os.path.isfile(macro_file("Clan2_2"))
      and u"하위 매크로 1개" in answers.asked[-1][2]
      and u"되돌릴 수 없습니다" in answers.asked[-1][2], answers.asked[-1][2])
answers.asked = []
window.delete_macro("Callee4")
check(u"부르는 곳이 있으면 그것도 알림",
      u"2군데" in answers.asked[-1][2] and os.path.isfile(macro_file("Callee4")))
answers.yes = True
check(u"승낙하면 폴더째 삭제", window.delete_macro("Clan2_2")
      and not os.path.exists(os.path.dirname(macro_file("Clan2_2")))
      and window.delete_macro("Clan2_3"))
check(u"파일 하나짜리 삭제", window.delete_macro("Loose_2.json")
      and not os.path.exists(os.path.join(MACROS_TEST, "Loose_2.json"))
      and os.path.isfile(os.path.join(MACROS_TEST, "Loose.json")))
reopen("Clan2", "Child")
answers.asked = []
check(u"편집 중인 매크로와 그 부모는 지우지 않음",
      not window.delete_macro("Clan2") and answers.kinds() == ["info"]
      and not window.delete_macro("./Child") and os.path.isfile(macro_file("Clan2")))
reopen("Clan2")
check(u"하위 매크로 삭제", window.delete_macro("./Child")
      and not os.path.exists(os.path.dirname(macro_file("Clan2", "Child")))
      and window.submacros.refs == [])

_write(os.path.join(MACROS_TEST, "Solo.json"), _graph(u"혼자", 1))
_write(macro_file("SoloUser"), _caller(u"혼자를 부름", "Solo.json"))
reopen("GraphDemo")
window.library.refresh()
check(u"루트에 놓인 매크로에만 [폴더로 정리] 가 뜸",
      u"폴더로 정리 (권장)" in [e[0] for e in window.library.context_actions("Solo.json")
                             if e]
      and u"폴더로 정리 (권장)" not in [e[0] for e in
                                   window.library.context_actions("GraphDemo") if e])
os.makedirs(os.path.join(MACROS_TEST, "Solo"))
answers.asked = []
check(u"같은 이름의 폴더가 있으면 이유를 알림",
      not window.foldarize_macro("Solo.json") and answers.kinds() == ["error"])
os.rmdir(os.path.join(MACROS_TEST, "Solo"))
answers.save = "discard"
window.open_macro_path(os.path.join(MACROS_TEST, "Solo.json"))
check(u"폴더로 정리: 자기 폴더로 옮기고 다시 연다",
      window.foldarize_macro("Solo.json") and os.path.isfile(macro_file("Solo"))
      and not os.path.exists(os.path.join(MACROS_TEST, "Solo.json"))
      and document.path == macro_file("Solo"), u"%s" % document.path)
check(u"정리한 매크로를 부르던 참조도 고침",
      call_target("SoloUser") == (["Solo"], ["Solo"]),
      u"%r" % (call_target("SoloUser"),))
check(u"폴더형에는 하지 않음", not window.foldarize_macro("Solo"))

answers.text = [u"빈 것"]
window.new_macro()
answers.asked = []
check(u"저장 전에는 하위 매크로를 못 만들고 이유를 알림",
      window.new_submacro() is None and answers.kinds() == ["info"])
window.open_macro_path(os.path.join(MACROS_TEST, "Loose.json"))
answers.asked = []
check(u"파일 하나짜리에서도 이유를 알림",
      window.new_submacro() is None and answers.kinds() == ["info"]
      and u"폴더로 정리" in answers.asked[0][2])
reopen("Solo")
answers.text = u"Bad:Name"
answers.asked = []
check(u"쓸 수 없는 이름", window.new_submacro() is None and "error" in answers.kinds())
answers.text = u"Part"
answers.yes = False
_made = window.new_submacro()
check(u"새 하위 매크로를 만듦", _made == macro_file("Solo", "Part")
      and os.path.isfile(_made) and document.path == macro_file("Solo"))
check(u"하위 매크로는 자기 설정 없이 만들어짐 (부모 것을 상속)",
      "settings" not in read_json(_made) and read_json(_made)["name"] == u"Part"
      and read_json(_made)["nodes"] == [])
check(u"하위 매크로 패널에 보임",
      [r for r, _n, _p in window.submacros.refs] == ["./Part"])
answers.asked = []
check(u"같은 이름은 거절", window.new_submacro() is None and "error" in answers.kinds())
answers.text = u"Part2"
answers.yes = True
check(u"만든 뒤 바로 열기", window.new_submacro() == macro_file("Solo", "Part2")
      and document.path == macro_file("Solo", "Part2")
      and window.submacros.parent_button.isEnabled())
check(u"5단계까지의 동작은 모두 옮겨졌다",
      not [n for n, p in main_window.PENDING.items() if p <= 5],
      u"%r" % ([n for n, p in main_window.PENDING.items() if p <= 5],))
reopen("GraphDemo")
for _name in ("Solo", "SoloUser", "Clan2", "Callee4", "CallerA", "WatchA", "WatchB",
              "WatchHost", "ScaleDemo", "SetDemo"):
    shutil.rmtree(os.path.join(MACROS_TEST, _name), ignore_errors=True)
window.library.refresh()
window.project.refresh()


# ---------------------------------------------------------------------------
section(u"화면 집기 오버레이")

from PySide6.QtCore import QTimer as _QTimer  # noqa: E402
from PySide6.QtWidgets import QDialog as _QDialog  # noqa: E402

import keynames  # noqa: E402
import dialogs as dialogs_pkg  # noqa: E402
from picking import images as pick_images  # noqa: E402
from picking import keys as pick_keys  # noqa: E402
from picking import overlay as pick_overlay  # noqa: E402

_session = pick_overlay.PickSession("point")
_overlays = _session.open()
app.processEvents()
_origin = _overlays[0].geometry().topLeft()
check(u"모니터마다 덮는 창을 띄움",
      len(_overlays) == len(app.screens()) and _overlays[0].isVisible()
      and _overlays[0].geometry() == app.screens()[0].geometry())
QTest.mouseClick(_overlays[0], Qt.LeftButton, Qt.NoModifier, QPoint(30, 40))
check(u"클릭한 자리의 화면 좌표를 돌려줌",
      _session.result == (_origin.x() + 30, _origin.y() + 40), u"%r" % (_session.result,))
_session.close()

_session = pick_overlay.PickSession("region")
_overlays = _session.open()
QTest.mousePress(_overlays[0], Qt.LeftButton, Qt.NoModifier, QPoint(10, 10))
QTest.mouseMove(_overlays[0], QPoint(12, 11))
QTest.mouseRelease(_overlays[0], Qt.LeftButton, Qt.NoModifier, QPoint(12, 11))
check(u"너무 작은 드래그는 다시 하라고 알림",
      _session.result is None and _session.readout == pick_overlay.TOO_SMALL
      and _overlays[0].isVisible())
QTest.mousePress(_overlays[0], Qt.LeftButton, Qt.NoModifier, QPoint(110, 60))
QTest.mouseMove(_overlays[0], QPoint(60, 40))
check(u"끄는 동안 크기를 보임", _session.readout.startswith(u"50 x 20"),
      _session.readout)
QTest.mouseRelease(_overlays[0], Qt.LeftButton, Qt.NoModifier, QPoint(10, 10))
check(u"거꾸로 끌어도 왼쪽 위와 크기로 돌려줌",
      _session.result == (_origin.x() + 10, _origin.y() + 10, 100, 50),
      u"%r" % (_session.result,))
_session.close()

_session = pick_overlay.PickSession("point")
_QTimer.singleShot(0, lambda: QTest.keyClick(_session.overlays[0], Qt.Key_Escape))
check(u"ESC 로 취소하면 None 이고 창이 걷힘",
      _session.run() is None and _session.overlays == [])

_d = _QDialog(window)
_QTimer.singleShot(0, lambda: (_d.hide(), _d.show(),
                               _QTimer.singleShot(0, _d.accept)))
check(u"대화상자는 잠깐 숨겨도 끝나지 않는다 (안에서 화면을 집을 수 있게)",
      dialogs_pkg.exec_dialog(_d) is True)
window.showMaximized()
app.processEvents()
seen = []
_ret = window.picking.hidden(lambda: seen.append(window.isVisible()) or "ok")
app.processEvents()
check(u"집는 동안 편집기 창을 숨기고, 끝나면 최대화 상태 그대로 되살림",
      seen == [False] and _ret == "ok" and window.isVisible()
      and window.isMaximized())
try:
    window.picking.hidden(lambda: 1 / 0)
except ZeroDivisionError:
    pass
check(u"도중에 오류가 나도 창은 돌아옴", window.isVisible())
window.showNormal()
app.processEvents()


# ---------------------------------------------------------------------------
section(u"좌표·영역·색·창 집기")


def add_typed(stype):
    node = window.add_step(stype)
    app.processEvents()
    window.scene.active_id = node["id"]
    window.scene.select_ids([node["id"]])
    app.processEvents()
    return document.graph.node(node["id"])


def field(name, target=None):
    return window.properties.widget_for(name, target)


_write(macro_file("PickDemo"), _graph(u"집기 예시", 1))
_data = reopen("PickDemo")
picking = window.picking
_click = add_typed("click")
answers.point = (100, 200)
field("point").buttons[u"찍기"].click()
check(u"좌표 찍기", _click["point"] == [100, 200] and field("point").text() == u"100, 200"
      and document.dirty)
document.flush_history()
answers.point = None
field("point").buttons[u"찍기"].click()
check(u"취소하면 그대로", _click["point"] == [100, 200])
answers.point = (-50, 10)
_mark = len(window.log.texts())
field("point").buttons[u"찍기"].click()
check(u"주 모니터 밖을 찍으면 경고",
      _click["point"] == [-50, 10]
      and any(u"주 모니터" in t for t in window.log.texts()[_mark:]))
document.flush_history()
window.undo()
_click = document.graph.node(_click["id"])
check(u"찍은 값도 되돌릴 수 있음", _click["point"] == [100, 200])
answers.region = (1, 2, 30, 40)
field("region").buttons[u"드래그"].click()
check(u"영역 드래그", _click["region"] == [1, 2, 30, 40])

_drag = add_typed("drag")
answers.point = [(1, 2), (3, 4)]
field("waypoints").buttons[u"추가"].click()
field("waypoints").buttons[u"추가"].click()
check(u"경유지는 찍을 때마다 뒤에 붙음", _drag["waypoints"] == [[1, 2], [3, 4]],
      u"%r" % (_drag.get("waypoints"),))
answers.point = (7, 8)
field("point", _drag["from"]).buttons[u"찍기"].click()
check(u"드래그 시작점 찍기", _drag["from"]["point"] == [7, 8])

_colour = add_typed("waitColor")
answers.color = {"point": [70, 80], "rgb": [10, 20, 30]}
field("rgb").buttons[u"찍기"].click()
app.processEvents()
check(u"색을 찍으면 그 자리의 좌표도 함께 채움",
      _colour["rgb"] == [10, 20, 30] and _colour["point"] == [70, 80]
      and field("point").text() == u"70, 80"
      and field("rgb").swatch.colour == "#0a141e", u"%r" % (_colour,))

_move = add_typed("moveWindow")
answers.found_window = {"class": "TestClass", "title": u"시험 창",
                        "process": "test.exe", "client": [5, 6, 700, 500]}
answers.point = (50, 60)
field("title").buttons[u"찍기"].click()
check(u"창을 찍으면 제목·클래스·프로세스를 채움",
      _move.get("title") == u"시험 창" and _move.get("windowClass") == "TestClass"
      and _move.get("process") == "test.exe" and field("title").text() == u"시험 창",
      u"%r" % (_move,))
answers.found_window = None
field("title").buttons[u"찍기"].click()
check(u"그 자리에 창이 없으면 알리고 그대로",
      _move.get("title") == u"시험 창" and u"창을 찾지 못했습니다" in window.status_text)

# 해상도 대응: 게임 창이 기준의 절반 크기로, (100, 50) 에 놓여 있다고 친다
_size = list(scaling_qt.primary_size())
_data["settings"]["scaling"] = {"window": {"class": "C", "title": "T"},
                                "client": [0, 0, 1000, 500], "screen": _size}
_real_client = scaling_qt.client_now
scaling_qt.client_now = lambda _spec: [100, 50, 500, 250]
window.scene.select_ids([_click["id"]])
app.processEvents()
answers.point = (350, 175)
_mark = len(window.log.texts())
field("point").buttons[u"찍기"].click()
check(u"찍은 좌표를 기준 좌표로 되돌려 저장",
      _click["point"] == [500, 250]
      and any(u"기준 좌표" in t for t in window.log.texts()[_mark:]),
      u"%r" % (_click["point"],))
answers.region = (100, 50, 250, 125)
field("region").buttons[u"드래그"].click()
check(u"영역도 기준 좌표로", _click["region"] == [0, 0, 500, 250],
      u"%r" % (_click["region"],))
window.scene.select_ids([_move["id"]])
app.processEvents()
answers.point = (350, 175)
field("point").buttons[u"찍기"].click()
check(u"창 이동 좌표는 해상도 변환을 하지 않는다", _move["point"] == [350, 175])
answers.window_space = lambda point: (point[0] - 39, point[1] - 288)
answers.point = (339, 1588)
field("point").buttons[u"찍기"].click()
check(u"창 이동 좌표는 엔진의 창 노드 좌표계로 넣는다 (보조 모니터 실측 값)",
      _move["point"] == [300, 1300], u"%r" % (_move["point"],))
answers.window_space = None
scaling_qt.client_now = lambda _spec: None
_data["settings"]["scaling"]["screen"] = [9999, 9999]
window.scene.select_ids([_click["id"]])
app.processEvents()
answers.point = (1, 1)
field("point").buttons[u"찍기"].click()
check(u"게임 창을 못 찾으면 넣지 않고 이유를 알림",
      _click["point"] == [500, 250] and u"게임 창을 찾지 못해" in window.status_text)
_data["settings"]["scaling"]["screen"] = _size
field("point").buttons[u"찍기"].click()
check(u"기준 화면이면 게임 없이도 그대로 저장", _click["point"] == [1, 1])
_data["settings"].pop("scaling")


# ---------------------------------------------------------------------------
section(u"화면 캡처")

answers.text = [u"안 저장한 것"]
answers.save = "discard"
document.macro.dirty = False
window.new_macro()
_new_click = add_typed("click")
answers.text = [None]
answers.asked = []
answers.picks = []
check(u"저장하지 않은 매크로는 먼저 저장하라고 알림",
      not field("image").buttons[u"캡처"].click()
      and answers.kinds()[0] == "info" and answers.picks == [])
_data = reopen("PickDemo")
_click = add_typed("click")
_folder = os.path.dirname(macro_file("PickDemo"))
answers.text = u"button"
answers.region = (5, 6, 50, 20)
answers.picks = []
field("image").buttons[u"캡처"].click()
check(u"캡처: 영역을 고르고 매크로 폴더에 저장",
      os.path.isfile(os.path.join(_folder, "button.png"))
      and answers.picks == ["region", ("capture", (5, 6, 50, 20),
                                       os.path.join(_folder, "button.png"))],
      u"%r" % (answers.picks,))
check(u"캡처한 이름이 노드에 들어가고 썸네일이 보임",
      _click.get("image") == "button.png"
      and window.scene.items_by_id[_click["id"]].thumbs
      and any(p.endswith("button.png") for p in window.project.paths()))
answers.yes = False
answers.asked = []
answers.picks = []
field("image").buttons[u"캡처"].click()
check(u"같은 이름이 있으면 덮어쓸지 묻는다",
      "yes_no" in answers.kinds() and answers.picks == [])
answers.yes = True
answers.text = u"bad:name"
answers.asked = []
field("image").buttons[u"캡처"].click()
check(u"쓸 수 없는 이름은 거절", "error" in answers.kinds())
answers.text = u"other"
answers.region = None
field("image").buttons[u"캡처"].click()
check(u"영역 선택을 취소하면 아무것도 저장하지 않음",
      window.status_text == u"캡처 취소" and _click["image"] == "button.png"
      and not os.path.exists(os.path.join(_folder, "other.png")))
answers.region = (5, 6, 50, 20)
answers.capture_ok = False
_mark = len(window.log.texts())
field("image").buttons[u"캡처"].click()
check(u"캡처가 실패하면 이유와 다음 행동을 알림",
      _click["image"] == "button.png"
      and any(u"캡처 실패" in t and u"환경 점검" in t for t in window.log.texts()[_mark:]))
answers.capture_ok = True
_data["settings"]["scaling"] = {"window": {"class": "C", "title": "T"},
                                "client": [0, 0, 1000, 500], "screen": [9999, 9999]}
answers.text = u"button"
field("image").buttons[u"캡처"].click()
_alt = os.path.join(_folder, graph_model.capture_folder_name(_size))
check(u"기준과 다른 화면에서는 @가로x세로 폴더에 따로 저장 (기준 이미지를 지킴)",
      os.path.isfile(os.path.join(_alt, "button.png"))
      and os.path.isfile(os.path.join(_alt, graph_model.CAPTURE_INFO))
      and _click["image"] == "button.png", u"%s" % _alt)
_data["settings"].pop("scaling")
scaling_qt.client_now = _real_client


# ---------------------------------------------------------------------------
section(u"이미지 선택")

_found = pick_images.scan_images(_folder, MACROS_TEST)
check(u"이 매크로의 이미지가 먼저, 다른 매크로의 것이 뒤에",
      _found[0][:2] == ("here", "button.png")
      and ("other", "GraphDemo/sample.png") in [e[:2] for e in _found]
      and not any(graph_model.CAPTURE_PREFIX in e[1] for e in _found),
      u"%r" % ([e[:2] for e in _found],))
shutil.copy(os.path.join(_alt, "button.png"), os.path.join(_alt, "only_here.png"))
check(u"@폴더에만 있는 이미지도 이 매크로의 것",
      ("here", "only_here.png") in [e[:2] for e in
                                    pick_images.scan_images(_folder, MACROS_TEST)])
check(u"이미지 판정", pick_images.is_image("a.PNG") and not pick_images.is_image("a.txt"))


def _pick_other(dialog):
    seen.append((dialog.selected()[1], dialog.entries()[0]))
    return dialog.select("GraphDemo/sample.png") and dialog.try_accept()


seen = []
check(u"다른 매크로의 이미지를 고르면 복사해 온다",
      with_dialog(lambda: picking.browse_image(field("image")), _pick_other)
      and _click["image"] == "sample.png"
      and os.path.isfile(os.path.join(_folder, "sample.png"))
      and seen == [("button.png", ("here", "button.png"))], u"%r" % (seen,))
check(u"고르다 취소하면 그대로",
      not with_dialog(lambda: picking.browse_image(field("image")),
                      lambda d: d.select("button.png") and False)
      and _click["image"] == "sample.png")
check(u"이 매크로의 이미지는 이름만 넣는다",
      with_dialog(lambda: picking.browse_image(field("image")),
                  lambda d: d.select("button.png") and d.try_accept())
      and _click["image"] == "button.png")
answers.choice = None
check(u"같은 이름이 있으면 묻고, 취소하면 복사하지 않음",
      pick_images.copy_into_folder(window, _folder,
                                   macro_file("GraphDemo").replace(
                                       "macro.json", "sample.png")) is None)
answers.choice = 0
answers.text = u"sample_copy"
check(u"다른 이름으로 복사 (확장자를 붙여 줌)",
      pick_images.copy_into_folder(window, _folder,
                                   macro_file("GraphDemo").replace(
                                       "macro.json", "sample.png")) == "sample_copy.png"
      and os.path.isfile(os.path.join(_folder, "sample_copy.png")))
check(u"이미 이 폴더의 파일이면 묻지 않음",
      pick_images.copy_into_folder(window, _folder,
                                   os.path.join(_folder, "button.png")) == "button.png")
_outside = os.path.join(_tmp, "outside.png")
shutil.copy(os.path.join(_folder, "button.png"), _outside)
answers.any_file = _outside


def _import(dialog):
    return dialog.import_file() == "outside.png" \
        and dialog.selected()[1] == "outside.png" and dialog.try_accept()


check(u"파일에서 가져오기",
      with_dialog(lambda: picking.browse_image(field("image")), _import)
      and _click["image"] == "outside.png"
      and os.path.isfile(os.path.join(_folder, "outside.png")))
answers.text = u"from_dialog"
answers.picks = []
check(u"선택 창의 [화면 캡처] 는 캡처로 이어짐",
      with_dialog(lambda: picking.browse_image(field("image")),
                  lambda d: d.capture() and False)
      and _click["image"] == "from_dialog.png" and "region" in answers.picks)


# ---------------------------------------------------------------------------
section(u"특수키 선택")

check(u"키 목록이 60개이고 겹치지 않음",
      len(keynames.ALL_KEYS) == 60 and len(set(keynames.ALL_KEYS)) == 60)
check(u"키 이름: Enter, Page Up, F7",
      pick_keys.qt_key_name(Qt.Key_Return) == "ENTER"
      and pick_keys.qt_key_name(Qt.Key_PageUp) == "PAGE_UP"
      and pick_keys.qt_key_name(Qt.Key_F7) == "F7")
check(u"키 이름: 숫자패드는 따로",
      pick_keys.qt_key_name(Qt.Key_3, "3", keypad=True) == "NUM3"
      and pick_keys.qt_key_name(Qt.Key_3, "3") == "3"
      and pick_keys.qt_key_name(Qt.Key_Plus, "+", keypad=True) == "ADD")
check(u"키 이름: 글자는 소문자로, Ctrl 과 함께여도",
      pick_keys.qt_key_name(Qt.Key_S, "S") == "s"
      and pick_keys.qt_key_name(Qt.Key_S, "\x13") == "s")
check(u"캡처가 주는 이름은 모두 목록에 있는 것",
      set(pick_keys.QT_KEYS.values()) | set(pick_keys.KEYPAD_KEYS.values())
      <= set(keynames.ALL_KEYS))
_key = add_typed("key")
_shown = field("key")


def _capture_combo(dialog):
    waiting = not dialog.capture(Qt.Key_Control, "", Qt.ControlModifier)
    took = dialog.capture(Qt.Key_S, "\x13", Qt.ControlModifier | Qt.ShiftModifier)
    seen.append((waiting, took, dialog.preview.text(),
                 dialog.checks["CTRL"].isChecked(), dialog.checks["ALT"].isChecked()))
    return dialog.try_accept()


seen = []
check(u"키를 눌러 조합을 잡음",
      with_dialog(lambda: picking.choose_key(_key), _capture_combo)
      and _key.get("key") == "s" and _key.get("modifiers") == ["CTRL", "SHIFT"]
      and seen == [(True, True, u"Ctrl + Shift + s", True, False)], u"%r" % (seen,))
check(u"속성 패널에 고른 조합이 보임",
      field("key").text() == u"Ctrl + Shift + s", field("key").text())


def _from_list(dialog):
    seen.append(dialog.preview.text())
    dialog.clear()
    empty = not dialog.try_accept()
    ok = dialog.pick_from_list("PRINTSCREEN")
    return empty and ok and dialog.preview.text() == u"Print Screen" \
        and dialog.try_accept()


seen = []
check(u"목록에서 고름 (조합키 없이)",
      with_dialog(lambda: picking.choose_key(_key), _from_list)
      and _key.get("key") == "PRINTSCREEN" and "modifiers" not in _key
      and seen == [u"Ctrl + Shift + s"], u"%r" % (seen,))
check(u"취소하면 그대로",
      not with_dialog(lambda: picking.choose_key(_key),
                      lambda d: d.pick_from_list("F5") and False)
      and _key["key"] == "PRINTSCREEN")
seen = []
with_dialog(lambda: field("key").choose.click(),
            lambda d: seen.append(type(d).__name__) and False)
check(u"[선택...] 버튼이 키 선택 창을 연다", seen == ["KeyPickerDialog"])


# ---------------------------------------------------------------------------
section(u"이미지 참조 추적, 이름 변경, 삭제, 지정")

images = window.images
_user = _graph(u"이미지를 쓰는 쪽", 1)
_user["nodes"] += [
    {"type": "click", "image": "target.png", "id": "c1", "ui": {"x": 0, "y": 200}},
    {"type": "drag", "id": "d1", "ui": {"x": 0, "y": 400},
     "from": {"image": "target.png"}, "to": {"point": [1, 2]}},
    {"type": "if", "id": "i1", "ui": {"x": 0, "y": 600},
     "condition": {"type": "all", "conditions": [
         {"type": "imageExists", "image": "target.png"}]}},
    {"type": "click", "image": "other.png", "id": "c2", "ui": {"x": 0, "y": 800}}]
_user["watch"] = {"type": "imageExists", "image": "target.png"}
_write(macro_file("ImgUser"), _user)
_sub = _graph(u"아이", 1)
_sub["nodes"].append({"type": "waitImage", "image": "target.png", "id": "w1",
                      "ui": {"x": 0, "y": 200}})
_write(macro_file("ImgUser", "Kid"), _sub)
_img_dir = os.path.dirname(macro_file("ImgUser"))
_target = os.path.join(_img_dir, "target.png")
shutil.copy(os.path.join(_folder, "button.png"), _target)
shutil.copy(_target, os.path.join(_img_dir, "other.png"))
os.makedirs(os.path.join(_img_dir, "@800x600"))
shutil.copy(_target, os.path.join(_img_dir, "@800x600", "target.png"))
_data = reopen("ImgUser")
window.project.refresh()
_users = images.users(_target)
check(u"사용처: 이미지 칸, 드래그의 시작점, 조건 안, 감시 조건, 하위 매크로",
      sorted(u"%s" % slot for _p, slot in _users)
      == sorted(["c1", "d1", "i1", "w1", u"감시 조건"]), u"%r" % (_users,))
check(u"@폴더의 변종도 같은 이미지로 센다",
      len(images.users(os.path.join(_img_dir, "@800x600", "target.png"))) == 5)
shutil.copy(_target, os.path.join(_folder, "target.png"))
check(u"다른 매크로 폴더의 같은 이름은 세지 않는다",
      images.users(os.path.join(_folder, "target.png")) == [])

answers.yes = False
answers.text = u"goal"
answers.asked = []
check(u"이름을 바꾸기 전에 사용처 수를 알리고 묻는다",
      not window.rename_image(_target) and os.path.isfile(_target)
      and u"5곳" in [e for e in answers.asked if e[0] == "yes_no"][0][2])
answers.text = u"other.png"
answers.asked = []
check(u"이미 있는 이름은 거절", not window.rename_image(_target)
      and "error" in answers.kinds())
answers.yes = True
answers.text = u"goal"
document.graph.node("n1")["message"] = u"저장 안 한 수정"
document.mark_dirty()
answers.save = "save"
check(u"이름 변경 (확장자를 붙여 줌, @폴더의 변종도 함께)",
      window.rename_image(_target)
      and os.path.isfile(os.path.join(_img_dir, "goal.png"))
      and os.path.isfile(os.path.join(_img_dir, "@800x600", "goal.png"))
      and not os.path.exists(_target))
_saved = read_json(macro_file("ImgUser"))
_by_id = dict((n["id"], n) for n in _saved["nodes"])
check(u"참조를 모두 고침 (조건·드래그·감시 포함), 다른 이미지는 그대로",
      _by_id["c1"]["image"] == "goal.png" and _by_id["d1"]["from"]["image"] == "goal.png"
      and _by_id["i1"]["condition"]["conditions"][0]["image"] == "goal.png"
      and _saved["watch"]["image"] == "goal.png" and _by_id["c2"]["image"] == "other.png"
      and read_json(macro_file("ImgUser", "Kid"))["nodes"][-1]["image"] == "goal.png")
check(u"열려 있던 매크로는 저장한 수정을 지킨 채 다시 읽는다",
      _by_id["n1"]["message"] == u"저장 안 한 수정"
      and document.graph.node("c1")["image"] == "goal.png" and not document.dirty
      and images.users(os.path.join(_img_dir, "goal.png")).__len__() == 5)
answers.save = "discard"

_goal = os.path.join(_img_dir, "goal.png")
answers.yes = False
answers.asked = []
check(u"삭제 전에 사용처를 알리고 묻는다",
      not window.delete_image(_goal) and os.path.isfile(_goal)
      and u"5곳" in answers.asked[-1][2] and u"되돌릴 수 없습니다" in answers.asked[-1][2])
answers.yes = True
check(u"승낙하면 그 파일만 삭제", window.delete_image(os.path.join(_img_dir, "other.png"))
      and not os.path.exists(os.path.join(_img_dir, "other.png")) and os.path.isfile(_goal)
      and not any(p.endswith("other.png") for p in window.project.paths()))
check(u"프로젝트 패널의 이미지 메뉴가 실제 동작에 이어짐",
      [e[0] if e else None for e in window.project.context_actions(_goal)]
      == [u"선택한 노드의 이미지로 지정", None, u"이름 변경...", u"삭제", None,
          u"탐색기에서 열기"])

window.scene.select_ids([])
app.processEvents()
check(u"지정: 고른 노드가 없으면 알림",
      not window.assign_image_to_selected(_goal) and u"먼저 선택" in window.status_text)
window.scene.select_ids(["n1"])
app.processEvents()
check(u"지정: 이미지 칸이 없는 노드면 알림",
      not window.assign_image_to_selected(_goal)
      and u"이미지 매개변수가 없습니다" in window.status_text)
window.scene.active_id = "c2"
window.scene.select_ids(["c2"])
app.processEvents()
window.project.activate(_goal)
check(u"지정: 더블클릭하면 고른 노드의 이미지가 됨",
      document.graph.node("c2")["image"] == "goal.png" and document.dirty
      and field("image").text() == "goal.png")
check(u"지정: @폴더의 변종을 골라도 이름은 같다",
      window.assign_image_to_selected(os.path.join(_img_dir, "@800x600", "goal.png"))
      and document.graph.node("c2")["image"] == "goal.png")
answers.yes = False
check(u"지정: 다른 폴더의 이미지는 복사할지 묻는다",
      not window.assign_image_to_selected(os.path.join(_folder, "button.png"))
      and document.graph.node("c2")["image"] == "goal.png")
answers.yes = True
check(u"지정: 승낙하면 복사해서 이름만 넣는다",
      window.assign_image_to_selected(os.path.join(_folder, "button.png"))
      and document.graph.node("c2")["image"] == "button.png"
      and os.path.isfile(os.path.join(_img_dir, "button.png")))


# ---------------------------------------------------------------------------
section(u"좌표계 대조, 기준 창 등록")

answers.color = {"point": [10, 20], "rgb": [100, 110, 120]}
answers.oculix_rgb = (102, 110, 119)
check(u"색이 같으면 좌표계 일치", picking.verify_coordinates() is True
      and u"좌표계 일치" in window.log.texts()[-1])
answers.oculix_rgb = (10, 200, 30)
check(u"색이 다르면 불일치를 알림", picking.verify_coordinates() is False
      and u"불일치" in window.log.texts()[-1])
answers.oculix_rgb = None
check(u"OculiX 가 못 읽으면 확인할 곳을 알림", picking.verify_coordinates() is None
      and u"환경 점검" in window.log.texts()[-1])
answers.color = None
check(u"찍기를 취소하면 끝", picking.verify_coordinates() is None)
check(u"메뉴에 이어져 있음",
      u"좌표계 대조 (OculiX와 비교)" in window.menu_labels(u"도구"))

answers.save = "discard"
_data = reopen("PickDemo")
answers.found_window = {"class": "GameClass", "title": u"게임", "process": "g.exe",
                        "client": [1, 30, 1364, 1072]}
answers.point = (500, 500)


def _register(dialog):
    ok = dialog.scaling.register()
    seen.append(dialog.scaling.state.text())
    return ok and dialog.try_accept()


seen = []
check(u"기준 창 등록: 찍은 창의 지금 크기가 기준이 됨",
      with_dialog(window.edit_settings, _register)
      and _data["settings"]["scaling"] == {
          "window": {"class": "GameClass", "title": u"게임"},
          "client": [1, 30, 1364, 1072], "screen": _size}
      and u"게임" in seen[0], u"%r" % (_data["settings"].get("scaling"),))
answers.found_window = None
answers.asked = []
check(u"기준 창 등록: 창이 없으면 이유를 알리고 그대로",
      not with_dialog(window.edit_settings, lambda d: d.scaling.register())
      and "error" in answers.kinds())
check(u"좌표 기준 칸이 속성 패널에 나타남 (해상도 대응을 쓸 때만)",
      add_typed("click") is not None and field("space") is not None)
check(u"6단계까지의 동작은 모두 옮겨졌다",
      not [n for n, p in main_window.PENDING.items() if p <= 6],
      u"%r" % ([n for n, p in main_window.PENDING.items() if p <= 6],))
answers.save = "discard"
document.macro.dirty = False
reopen("GraphDemo")
for _name in ("PickDemo", "ImgUser"):
    shutil.rmtree(os.path.join(MACROS_TEST, _name), ignore_errors=True)
window.library.refresh()
window.project.refresh()


# ---------------------------------------------------------------------------
section(u"실행")

import run_control  # noqa: E402

runs = window.runs
buttons = window.tool_buttons


def states():
    return tuple(buttons[k].isEnabled() for k in ("run", "stop", "pause", "resume"))


def write_resume(macro_path, name=u"나침반 대기"):
    _write(editor_runner.RESUME_FILE, {
        "macro": macro_path, "failedName": name, "savedAt": "2026-11-11 10:00:00",
        "reason": u"이미지를 찾지 못함",
        "failedAt": [{"enter": "loop", "macro": "RunDemo", "node": "n2", "done": 1},
                     {"node": "n3"}]})


_write(macro_file("RunDemo"), _graph(u"실행 예시", 3))
_data = reopen("RunDemo")
window.env_results = []
answers.yes = True
answers.jobs = []
check(u"실행 전: 실행만 켜져 있음", states() == (True, False, False, False),
      u"%r" % (states(),))
check(u"실행 중이 아니면 중지·일시정지는 아무 일도 하지 않음",
      not runs.stop() and not runs.toggle_pause())

document.graph.node("n1")["message"] = u"치던 값 대신"
window.scene.select_ids(["n2"])
app.processEvents()
window.properties.widget_for("message").setText(u"Enter 안 친 값")
_mark = len(window.log.texts())
check(u"실행 (F5)", window.actions_by_name[u"실행"].trigger() is None
      and len(answers.jobs) == 1 and runs.is_running())
_job = answers.jobs[0]
check(u"실행 전에 칸에 치던 값까지 저장한다",
      [n["message"] for n in read_json(macro_file("RunDemo"))["nodes"]][1]
      == u"Enter 안 친 값" and not document.dirty)
check(u"저장한 그 파일을 처음부터 돌린다",
      _job.macro_path == macro_file("RunDemo") and _job.start_node is None
      and not _job.resume)
check(u"실행 중: 중지·일시정지만 켜짐", states() == (False, True, True, False),
      u"%r" % (states(),))
check(u"실행 중에는 전역 F6 을 등록", runs.hotkey is not None and runs.hotkey.active)
check(u"검사 결과와 실행 머리말이 로그에 남음",
      any(u"검사 통과" in t for t in window.log.texts()[_mark:])
      and any(t.startswith(u"===== 실행: ") for t in window.log.texts()[_mark:]))
check(u"실행 중에 또 누르면 겹쳐 돌지 않음", not runs.run() and len(answers.jobs) == 1)
_log_path = runs.runlog.path
check(u"실행 로그 파일을 임시 폴더에 엶",
      _log_path.startswith(_tmp) and os.path.isfile(_log_path))

_job.on_line(u"[1] 로그 출력 (n1)")
_job.on_line(u"[error] 이미지를 찾지 못했습니다 (n2)")
app.processEvents()
check(u"실행기의 출력이 로그 패널에 오고 오류 줄은 빨갛게",
      window.log.lines[-2] == (u"[1] 로그 출력 (n1)", None)
      and window.log.lines[-1][1] == "err", u"%r" % (window.log.lines[-2:],))
check(u"실행 로그의 노드 id 는 바로가기가 아님 (호출된 매크로의 노드일 수 있다)",
      main_window.LogPanel is not None
      and __import__("panels.log", fromlist=["x"]).link_spans(
          u"[1] 로그 출력 (n1)") == [])

check(u"일시정지 요청", runs.toggle_pause() and runs.paused
      and _job.calls[-1] == "pause"
      and buttons["pause"].text() == run_control.UNPAUSE_LABEL
      and u"요청" in window.status_text)
_job.on_line(u"%s 노드 n2 앞에서 멈췄습니다" % graph_model.PAUSED_MARK)
app.processEvents()
check(u"엔진이 실제로 멈추면 상태줄과 소리로 알림",
      u"일시정지됨" in window.status_text and answers.beeps == [880])
runs.hotkey.on_press()
app.processEvents()
check(u"전역 F6 으로 재개", not runs.paused and _job.calls[-1] == "unpause"
      and buttons["pause"].text() == run_control.PAUSE_LABEL)
_job.on_line(u"%s 이어서 진행합니다" % graph_model.RESUMED_MARK)
app.processEvents()
check(u"재개를 소리로 알림", answers.beeps == [880, 660]
      and window.status_text == u"실행 중...")
_job.pause_ok = False
check(u"일시정지를 요청하지 못하면 알리고 상태를 바꾸지 않음",
      not runs.toggle_pause() and not runs.paused
      and u"요청하지 못했습니다" in window.status_text)

answers.notes = []
_job.finish(0)
app.processEvents()
check(u"정상 종료: 버튼이 돌아오고 F6 을 놓아 줌",
      states()[:3] == (True, False, False) and not runs.is_running()
      and not runs.hotkey.active and window.status_text == u"정상 종료")
check(u"끝나면 로그 파일을 닫고 위치를 알림",
      runs.runlog is None
      and any(_log_path in t for t in window.log.texts()[-3:]))
with open(_log_path, encoding="utf-8") as _handle:
    _logged = _handle.read()
check(u"로그 파일에 실행기의 출력과 결과가 남음",
      u"이미지를 찾지 못했습니다 (n2)" in _logged and u"exit 0" in _logged)
check(u"끝났다고 Windows 알림",
      answers.notes == [(u"OculiX 매크로 — 실행 예시", u"정상 종료")],
      u"%r" % (answers.notes,))

window.scene.select_ids(["n3"])
app.processEvents()
check(u"고른 노드부터 실행 (Shift+F5)",
      runs.run_from_selected() and answers.jobs[-1].start_node == "n3"
      and any(u"시작 노드: n3" in t for t in window.log.texts()[-4:])
      and u"선택 노드부터" in window.status_text)
write_resume(macro_file("RunDemo"))
answers.notes = []
answers.jobs[-1].finish(1)
app.processEvents()
check(u"실패로 끝나면 이유를 알리고 [이어서 실행] 이 켜짐",
      states() == (True, False, False, True)
      and u"실패로 중단" in window.status_text
      and buttons["resume"].text() == u"⏭ 이어서: 나침반 대기"
      and answers.notes[-1][1] == u"단계 실패로 중단", buttons["resume"].text())
window.scene.select_ids(["n1", "n2"])
app.processEvents()
check(u"노드를 여럿 고르면 어디서 시작할지 모르므로 돌리지 않음",
      not runs.run_from_selected() and u"하나만" in window.status_text)
window.scene.select_ids(["n2"])
app.processEvents()
_entries = editing.node_menu("n2", (0, 0))
[e for e in _entries if e and e[0].startswith(u"이 노드부터 실행")][0][1]()
check(u"노드 우클릭 [이 노드부터 실행]", answers.jobs[-1].start_node == "n2")
answers.jobs[-1].finish(1)
app.processEvents()

# 방금 처음부터 돌린 실행이 낡은 기록을 지웠다. 이번 실패의 기록을 다시 둔다.
write_resume(macro_file("RunDemo"))
runs.refresh_resume_button()
answers.yes = False
answers.asked = []
_count = len(answers.jobs)
check(u"이어서 실행은 어디서부터인지 보여 주고 묻는다",
      not runs.resume() and len(answers.jobs) == _count
      and u"RunDemo 반복(n2) 2회째" in answers.asked[-1][2]
      and u"나침반 대기" in answers.asked[-1][2], answers.asked[-1][2])
answers.yes = True
check(u"이어서 실행 (Ctrl+F5)", runs.resume() and answers.jobs[-1].resume
      and os.path.isfile(editor_runner.RESUME_FILE)
      and u"이어서" in window.status_text)
check(u"중지", runs.stop() and answers.jobs[-1].calls[-1] == "stop")
answers.notes = []
answers.jobs[-1].finish(1)
app.processEvents()
check(u"중지한 실행은 실패가 아니라 중지로 알림",
      window.status_text == u"중지했습니다" and answers.notes[-1][1] == u"중지했습니다")
check(u"처음부터 다시 돌리면 낡은 실패 기록을 지움",
      runs.run() and not os.path.exists(editor_runner.RESUME_FILE))
answers.jobs[-1].finish(0)
app.processEvents()
check(u"성공하면 [이어서 실행] 이 꺼짐", states() == (True, False, False, False)
      and buttons["resume"].text() == run_control.RESUME_LABEL)
check(u"이어서 실행할 기록이 없으면 알림",
      not runs.resume() and u"위치가 없습니다" in window.status_text)

write_resume(macro_file("GraphDemo"))
runs.refresh_resume_button()
check(u"다른 매크로의 실패 기록으로는 켜지지 않음", not buttons["resume"].isEnabled())
reopen("GraphDemo")
check(u"그 매크로를 열면 켜짐", buttons["resume"].isEnabled())
_data = reopen("RunDemo")
os.remove(editor_runner.RESUME_FILE)

window.env_results = [{"key": "java", "label": "Java", "status": "err",
                       "detail": u"찾지 못했습니다", "hint": u""}]
_count = len(answers.jobs)
check(u"환경이 안 되면 돌리지 않고 환경 점검 창을 띄움",
      not runs.run() and len(answers.jobs) == _count
      and u"환경 점검" in window.status_text
      and window.env_dialog is not None and window.env_dialog.isVisible())
window.env_dialog.close()
window.env_results = []

document.graph.node("n1").pop("message", None)
document.graph.links[:] = []
document.graph.nodes.append({"type": "waitImage", "id": "bad", "ui": {"x": 0, "y": 300}})
document.mark_dirty()
answers.yes = False
answers.asked = []
check(u"검사에서 문제가 나오면 그래도 돌릴지 묻는다",
      not runs.run() and len(answers.jobs) == _count
      and (u"문제 발견" in [e[1] for e in answers.asked if e[0] == "yes_no"]))
answers.yes = True
check(u"승낙하면 돌린다", runs.run() and len(answers.jobs) == _count + 1)
answers.hotkey_ok = False
answers.jobs[-1].finish(2)
app.processEvents()
check(u"그 밖의 종료 코드는 숫자로 알림", u"exit 2" in window.status_text)
window.config["notify_on_done"] = False
answers.notes = []
_mark = len(window.log.texts())
runs.run()
check(u"전역 F6 을 못 쓰면 대신 쓸 방법을 알림",
      any(u"전역 단축키 F6" in t and u"툴바 버튼" in t
          for t in window.log.texts()[_mark:]))
answers.jobs[-1].finish(0)
app.processEvents()
check(u"알림을 꺼 두면 띄우지 않음", answers.notes == [])
window.config["notify_on_done"] = True
answers.hotkey_ok = True

runs.run()
_job = answers.jobs[-1]
_open_log = runs.runlog.path
answers.yes = False
answers.asked = []
window.close()
check(u"실행 중에 닫으려 하면 묻고, 거절하면 계속 돈다",
      window.isVisible() and _job.calls == [] and runs.is_running()
      and answers.asked[-1][1] == u"실행 중")
_job.finish(0)
app.processEvents()
check(u"실행 메뉴가 실제 동작에 이어짐",
      all(window.actions_by_name[k].isEnabled()
          for k in (u"실행", u"선택한 노드부터 실행", u"일시정지 / 재개", u"중지")))
check(u"7단계까지의 동작은 모두 옮겨졌다", main_window.PENDING == {})
answers.yes = True
answers.save = "discard"
document.macro.dirty = False
reopen("GraphDemo")
shutil.rmtree(os.path.join(MACROS_TEST, "RunDemo"), ignore_errors=True)
window.library.refresh()
window.project.refresh()


# ---------------------------------------------------------------------------
section(u"배포본 (실행 파일)")

import colors as shared_colors  # noqa: E402
import textsearch  # noqa: E402

check(u"편집기는 tkinter 를 불러오지 않는다 (배포본에 Tcl/Tk 를 넣지 않는다)",
      "tkinter" not in sys.modules and "_tkinter" not in sys.modules)
check(u"색은 화면 도구와 무관한 모듈에서 온다",
      main_window.theme is shared_colors and theme_qt.theme is shared_colors
      and os.path.dirname(os.path.abspath(shared_colors.__file__))
      == shared_path.EDITOR)
check(u"검색 규칙도 화면 도구와 무관한 모듈에서 온다",
      textsearch.filter_items([(u"이미지 클릭", u"마우스", 1), (u"대기", u"", 2)],
                              u"클릭") == [(u"이미지 클릭", u"마우스", 1)])
check(u"소스로 띄울 때는 관리자 권한을 다시 묻지 않는다",
      not qt_app.needs_elevation([], frozen=False, is_admin=False))
check(u"실행 파일은 일반 권한이면 관리자 권한으로 다시 띄운다",
      qt_app.needs_elevation([], frozen=True, is_admin=False)
      and not qt_app.needs_elevation([], frozen=True, is_admin=True))
check(u"--noadmin 이면 묻지 않는다",
      not qt_app.needs_elevation([qt_app.NOADMIN_ARG], frozen=True, is_admin=False))
check(u"다시 띄운 쪽은 또 묻지 않는다 (--elevated)",
      not qt_app.needs_elevation([qt_app.ELEVATED_ARG], frozen=True, is_admin=False))
check(u"Qt 가 그리는 글(예/아니요 등)을 한국어로",
      qt_app.install_korean(app) and app._korean is not None
      and app.translate("QPlatformTheme", "Cancel") == u"취소",
      app.translate("QPlatformTheme", "Cancel"))
_build = os.path.join(workspace.PROJECT, "Tools", "Build", "build-release.ps1")
with open(_build, "rb") as _handle:
    _script = _handle.read()
check(u"빌드 스크립트는 ASCII (PowerShell 5.1 이 BOM 없는 파일을 ANSI 로 읽는다)",
      all(byte < 128 for byte in _script))
check(u"빌드 스크립트가 편집기(app.py)를 묶고 tkinter 를 뺀다",
      b"MacroEditor\\app.py" in _script and b"MacroEditorQt" not in _script and b"--exclude-module tkinter" in _script
      and b"THIRD-PARTY-NOTICES.txt" in _script)
check(u"고정한 PySide6 버전이 고지 파일의 버전과 같다",
      _pinned is not None and (u"PySide6-Essentials %s" % _pinned) in open(
          os.path.join(os.path.dirname(_build), "release-files",
                       "THIRD-PARTY-NOTICES.txt"), encoding="utf-8").read())


# ---------------------------------------------------------------------------
section(u"편집기가 갑자기 끝날 때의 기록")

import subprocess  # noqa: E402

import diagnostics  # noqa: E402

_diag_log = os.path.join(_tmp, "diag", "editor-crash.log")
_rec = diagnostics.Recorder(_diag_log)
_rec.qt_message(1, u"평범한 경고")
check(u"경고는 파일에 바로 쓰지 않는다 (평소에도 많다)", not os.path.exists(_diag_log))
_rec.qt_message(2, u"심각한 오류 하나")
check(u"심각한 오류는 바로 쓴다 (폴더도 만든다)",
      u"심각한 오류 하나" in open(_diag_log, encoding="utf-8").read())
try:
    raise ValueError(u"슬롯 안의 오류")
except ValueError:
    _rec.exception(*sys.exc_info())
check(u"처리되지 않은 예외를 적는다",
      u"ValueError: 슬롯 안의 오류" in open(_diag_log, encoding="utf-8").read())
for _i in range(diagnostics.KEEP_MESSAGES + 10):
    _rec.qt_message(1, u"경고 %d" % _i)
check(u"최근 메시지만 모아 둔다", len(_rec.recent) == diagnostics.KEEP_MESSAGES)
_probe = os.path.join(TESTDATA, "fatal_probe.py")
for _mode in ("fatal", "exception"):
    _plog = os.path.join(_tmp, "diag", "probe-%s.log" % _mode)
    _proc = subprocess.run([sys.executable, _probe, HERE, _plog, _mode],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
    _text = open(_plog, encoding="utf-8").read() if os.path.exists(_plog) else u""
    if _mode == "fatal":
        check(u"Qt 치명 오류로 끝나도 이유와 Python 호출 위치가 남는다 (콘솔 없이)",
              _proc.returncode != 0 and u"Qt 치명 오류로 끝남" in _text
              and u"in_slot" in _text and u"probe warning before" in _text
              and u"on_message" not in _text, _text[-300:])
    else:
        check(u"슬롯 안의 예외는 기록하고 편집기는 계속 돈다",
              _proc.returncode == 7 and b"STILL_RUNNING" in _proc.stdout
              and u"probe exception in a slot" in _text, u"%r" % (_proc.stdout[-80:],))
check(u"편집기 기록 파일은 Logs\editor-crash.log",
      qt_app.crash_log_path().endswith(os.path.join("Logs", "editor-crash.log")))


# ---------------------------------------------------------------------------
section(u"설정 저장")

window.open_macro_path(macro_file("GraphDemo"))
project.set_expanded(["Family"])
window.docks["log"].hide()
check(u"설정 저장", window.save_settings())
_stored = editor_settings.load()
check(u"Qt 창 상태를 저장",
      bool(_stored.get(main_window.QT_GEOMETRY)) and bool(_stored.get(main_window.QT_STATE)))
check(u"tkinter 편집기의 설정은 건드리지 않음",
      _stored.get("layout") == _tk_layout and _stored.get("geometry") == "1400x900+10+10",
      u"%r" % (_stored.get("geometry"),))
check(u"마지막 매크로와 펼침 상태",
      _stored.get("last_macro") == macro_file("GraphDemo")
      and _stored.get("expanded") == ["Family"])
check(u"최근 목록 저장", _stored.get("recent")
      and _stored["recent"][0] == macro_file("GraphDemo"))

second = main_window.MainWindow()
Answers(second)
second.show()
app.processEvents()
check(u"다음 실행에서 패널 배치를 되살림",
      second._restored_layout and not second.docks["log"].isVisible()
      and second.docks["library"].isVisible())
check(u"다음 실행에서 펼침 상태를 되살림", second.project.get_expanded() == ["Family"])
check(u"지난번 매크로를 다시 연다",
      second.open_last_macro() and second.document.name == window.document.name)
second.config["last_macro"] = os.path.join(_tmp, "gone", "macro.json")
check(u"지난번 매크로가 없어졌으면 조용히 넘어감", not second.open_last_macro())
Answers(second).yes = True
check(u"레이아웃 초기화", second.reset_layout() and second.docks["log"].isVisible())
second.document.macro.dirty = False
second.close()

answers.asked = []
answers.save = "cancel"
window.document.mark_dirty()
window.close()
check(u"수정이 있을 때 닫기를 취소할 수 있다",
      window.isVisible() and answers.kinds() == ["save"])
answers.save = "discard"
window.close()
check(u"저장 안 함을 고르면 닫힌다", not window.isVisible())


# ---------------------------------------------------------------------------
section(u"좌표 변환 (DPI)")

# 2026-11-10 이 PC 에서 잰 값이다. 같은 창을 DPI 비인식 프로세스, Qt 프로세스,
# OculiX(Java) 에서 각각 쟀다. Qt 와 Java 의 화면 배치는 세 모니터 모두 같았다.
_screens = [coords.ScreenInfo(0, 0, 2048, 1152, 1.25, primary=True),
            coords.ScreenInfo(2560, -262, 1152, 2048, 1.25),
            coords.ScreenInfo(195, 1440, 1280, 720, 1.5)]

check(u"주 모니터: 물리 사각형 -> 매크로 좌표 (tkinter 편집기와 같은 값)",
      coords.rect_to_logical(_screens, 500, 375, 250, 187) == [400, 300, 200, 150],
      u"%r" % (coords.rect_to_logical(_screens, 500, 375, 250, 187),))
check(u"주 모니터: 매크로 좌표 -> 물리 (픽셀 읽기용)",
      coords.to_physical(_screens, 400, 300) == (500, 375))
check(u"150% 보조 모니터: 그 모니터의 배율로 바꾼다",
      coords.rect_to_logical(_screens, 411, 1662, 300, 225) == [339, 1588, 200, 150],
      u"%r" % (coords.rect_to_logical(_screens, 411, 1662, 300, 225),))
check(u"음수 원점 보조 모니터",
      coords.rect_to_logical(_screens, 2875, 501, 250, 187) == [2812, 348, 200, 150],
      u"%r" % (coords.rect_to_logical(_screens, 2875, 501, 250, 187),))
_round_trip = [(0, 0), (1023, 575), (2047, 1151), (2560, -262), (3000, 900),
               (195, 1440), (800, 1800), (1474, 2159)]
_back = [coords.to_logical(_screens, *coords.to_physical(_screens, x, y))
         for x, y in _round_trip]
check(u"매크로 -> 물리 -> 매크로 가 제자리", _back == _round_trip, u"%r" % (_back,))
check(u"모니터 원점은 변환해도 그대로",
      all(coords.to_physical(_screens, s.x, s.y) == (s.x, s.y) for s in _screens))
check(u"어느 모니터에도 없는 점은 주 모니터 배율로",
      coords.to_logical(_screens, -5000, 100) == (-4000, 80),
      u"%r" % (coords.to_logical(_screens, -5000, 100),))
check(u"화면 목록이 비어도 죽지 않음",
      coords.to_logical([], 10, 20) == (10, 20)
      and coords.rect_to_logical([], 1, 2, 3, 4) == [1, 2, 3, 4])
_live = coords.screens_from_qt(app)
check(u"Qt 화면 목록을 읽는다", len(_live) >= 1
      and sum(1 for s in _live if s.primary) == 1,
      u"%d개" % len(_live))


# ---------------------------------------------------------------------------
print("")
shutil.rmtree(_tmp, ignore_errors=True)
if _real_settings_env is None:
    os.environ.pop("OCULIX_EDITOR_SETTINGS", None)
for _name in FAIL:
    print("FAIL: %s" % _name)
if SKIP:
    print(u"건너뜀 %d: %s" % (len(SKIP), ", ".join(SKIP)))
print("passed %d / %d" % (len(PASS), len(PASS) + len(FAIL)))
if FAIL:
    sys.exit(1)
print("QTTEST_OK")
