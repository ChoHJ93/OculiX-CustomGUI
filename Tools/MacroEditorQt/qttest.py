# -*- coding: utf-8 -*-
"""Qt 편집기의 화면 코드 검증.

`guitest.py` 와 같은 방식이다: 창을 화면에 띄우지 않고 구성 함수를 직접 부른다.
단계가 끝날 때마다 그 단계의 절을 여기에 옮긴다 (`Docs\\Qt-Migration.md` 7절).

실행: .venv\\Scripts\\python.exe Tools\\MacroEditorQt\\qttest.py

* 화면에 창이 뜨지 않는다 (`QT_QPA_PLATFORM=offscreen`).
* 사용자의 설정 파일, 실행 로그, `Macros\\` 를 읽거나 쓰지 않는다 (임시 폴더로 격리).
"""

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
from PySide6.QtGui import QColor, QPalette  # noqa: E402

import app as qt_app  # noqa: E402
import coords  # noqa: E402
import runlog as editor_runlog  # noqa: E402
import settings as editor_settings  # noqa: E402
import theme  # noqa: E402
import theme_qt  # noqa: E402

editor_runlog.LOG_DIR = os.path.join(_tmp, "Runs")
editor_runlog.LATEST = os.path.join(editor_runlog.LOG_DIR, "latest.log")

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

app = qt_app.create_app(["qttest"])
check(u"앱 생성", app is not None)
check(u"같은 앱을 다시 돌려줌", qt_app.create_app() is app)
check(u"다크 테마 - 창 배경",
      app.palette().color(QPalette.Window) == QColor(theme.BG),
      app.palette().color(QPalette.Window).name())
check(u"다크 테마 - 글자색",
      app.palette().color(QPalette.WindowText) == QColor(theme.FG))
check(u"글꼴 크기", app.font().pixelSize() == theme_qt.FONT_PIXELS,
      u"%r" % (app.font().pixelSize(),))

window = qt_app.MainWindow()
window.show()
app.processEvents()
check(u"창 생성", window.windowTitle().startswith(qt_app.TITLE),
      window.windowTitle())
_shot = os.path.join(_tmp, "shot.png")
check(u"창을 그림으로 저장", qt_app.save_shot(window, _shot)
      and os.path.getsize(_shot) > 0)
window.close()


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
