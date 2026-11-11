# -*- coding: utf-8 -*-
"""Qt 편집기의 화면 코드 검증.

`guitest.py` 와 같은 방식이다: 창을 화면에 띄우지 않고 구성 함수를 직접 부른다.
단계가 끝날 때마다 그 단계의 절을 여기에 옮긴다 (`Docs\\Qt-Migration.md` 7절).

실행: .venv\\Scripts\\python.exe Tools\\MacroEditorQt\\qttest.py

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
import theme  # noqa: E402
import theme_qt  # noqa: E402
import workspace  # noqa: E402
from graph.items import NodeItem, WireItem  # noqa: E402

editor_runlog.LOG_DIR = os.path.join(_tmp, "Runs")
editor_runlog.LATEST = os.path.join(editor_runlog.LOG_DIR, "latest.log")

# 테스트가 보는 매크로 폴더. 저장소에 든 testdata 로 임시 폴더를 채워서 쓴다.
# 사용자의 Macros\ 에 무엇이 있든 결과가 같고, 그 폴더를 건드릴 일도 없다.
TESTDATA = os.path.join(shared_path.EDITOR_TK, "testdata")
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


class Answers(object):
    """대화상자 대신 미리 정한 답을 준다. 무엇을 물었는지 적어 둔다."""

    def __init__(self, window):
        self.asked = []
        self.text = None
        self.yes = True
        self.save = "discard"
        self.file = None
        window.ask_text = self._text
        window.ask_yes_no = self._yes_no
        window.ask_save_changes = self._save
        window.ask_open_file = self._file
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
        return self.yes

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
check(u"화면과 무관한 모듈은 tkinter 편집기 것을 쓴다",
      os.path.dirname(os.path.abspath(editor_settings.__file__))
      == shared_path.EDITOR_TK)
_shadowed = sorted(
    set(os.path.splitext(n)[0] for n in os.listdir(HERE)
        if n.endswith(".py") or os.path.isdir(os.path.join(HERE, n)))
    & set(os.path.splitext(n)[0] for n in os.listdir(shared_path.EDITOR_TK)
          if n.endswith(".py")))
check(u"두 편집기의 모듈 이름이 겹치지 않음", not _shadowed, u"%r" % (_shadowed,))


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

_pending_before = len(window.log.texts())
window.actions_by_name[u"실행"].trigger()
check(u"아직 옮기지 않은 동작은 그렇다고 알린다",
      u"아직" in window.status_text
      and len(window.log.texts()) == _pending_before + 1
      and u"7단계" in window.log.texts()[-1], window.status_text)
_known = set(main_window.PENDING)
check(u"PENDING 표에 없는 이름으로 미루지 않음",
      all(name in _known for name in (
          u"단계 추가", u"호출 노드 추가", u"새 하위 매크로", u"이미지 지정")))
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
_visible = window.view.visible_scene_rect()
check(u"연 직후 노드가 모두 보임",
      all(_visible.contains(i.body_rect()) for i in scene.node_items()),
      u"%r" % (_visible,))
check(u"100%% 를 넘겨 확대하지 않음", window.view.zoom() <= 1.0 + 1e-6,
      u"%.2f" % window.view.zoom())
check(u"시작 노드로 이동", window.goto_entry_node()
      and scene.selected_ids() == ["n1"])
check(u"고른 노드의 정보가 속성 패널에 보임",
      window.properties.topLevelItemCount() >= 2)
check(u"고른 노드를 기억하되 수정으로 치지 않음",
      document.graph.last_selected == "n1" and not document.dirty)
_zoom = window.view.zoom()
window.view.zoom_by(0.5)
check(u"확대율이 상태줄에 반영", (u"%d%%" % int(round(window.view.zoom() * 100)))
      in window.status_info.text(), window.status_info.text())
window.view.zoom_by(0.0001)
check(u"축소 한계", abs(window.view.zoom() - 0.15) < 1e-6,
      u"%.3f" % window.view.zoom())
check(u"노드 보기 초기화", window.reset_view()
      and abs(window.view.zoom() - _zoom) < 1e-6)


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
check(u"트리 형식이면 안내를 보인다",
      window.stack.currentWidget() is window.tree_note and window.scene is None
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
