# -*- coding: utf-8 -*-
"""화면 좌표 변환: Win32 물리 좌표 <-> 매크로가 쓰는 좌표.

매크로에 저장되는 좌표는 OculiX(Java) 좌표다. 이 뜻은 바꾸지 않는다.

Qt 편집기는 모니터별 DPI 를 인식하는 프로세스라서, Win32 를 직접 부르면
(`GetClientRect`, `GetCursorPos`, `GetPixel`) **물리 좌표** 가 오간다. tkinter
편집기는 DPI 비인식이라 Windows 가 알아서 바꿔 줬다. 그래서 여기서 직접 바꾼다.

실측 (2026-11-10, `Docs\\Qt-Migration.md` 8절):

* Qt 의 화면 배치(`QScreen.geometry()`, `devicePixelRatio()`)는 Java 가 보는
  배치와 **모든 모니터에서 같다.** 각 모니터의 원점은 물리 좌표 그대로이고
  크기만 배율로 나눈 값이다.
      Qt / Java   (0,0) 2048x1152 @1.25 | (2560,-262) 1152x2048 @1.25 | (195,1440) 1280x720 @1.5
* 따라서 Qt 가 주는 좌표(`QCursor.pos()`, 마우스 이벤트의 `globalPosition()`)는
  변환 없이 매크로에 넣는다.
* tkinter 편집기의 논리 좌표는 주 모니터에서만 이것과 같았다. 보조 모니터에서는
  달랐다 (같은 창이 tkinter 로는 (300,1300), Java 기준으로는 (339,1588)).

이 모듈은 Qt 를 import 하지 않는다. 화면 목록은 `screens_from_qt` 로 만든다.
"""


class ScreenInfo(object):
    """모니터 하나. origin 은 물리 좌표이자 매크로 좌표다 (둘이 같다)."""

    def __init__(self, x, y, width, height, ratio, primary=False):
        self.x, self.y = int(x), int(y)
        self.width, self.height = int(width), int(height)     # 매크로 좌표 크기
        self.ratio = float(ratio) or 1.0
        self.primary = bool(primary)

    def holds_physical(self, px, py):
        return (self.x <= px < self.x + self.width * self.ratio and
                self.y <= py < self.y + self.height * self.ratio)

    def holds_logical(self, lx, ly):
        return (self.x <= lx < self.x + self.width and
                self.y <= ly < self.y + self.height)


def screens_from_qt(app):
    primary = app.primaryScreen()
    found = []
    for screen in app.screens():
        geo = screen.geometry()
        found.append(ScreenInfo(geo.x(), geo.y(), geo.width(), geo.height(),
                                screen.devicePixelRatio(), screen is primary))
    return found


def _pick(screens, holds, x, y):
    for screen in screens:
        if holds(screen, x, y):
            return screen
    # 어느 모니터에도 없는 점 (창이 화면 밖으로 걸친 경우). 주 모니터 기준으로 한다.
    for screen in screens:
        if screen.primary:
            return screen
    return screens[0] if screens else None


def to_logical(screens, px, py):
    """Win32 물리 좌표 -> 매크로 좌표."""
    screen = _pick(screens, ScreenInfo.holds_physical, px, py)
    if screen is None:
        return int(px), int(py)
    return (int(round(screen.x + (px - screen.x) / screen.ratio)),
            int(round(screen.y + (py - screen.y) / screen.ratio)))


def to_physical(screens, lx, ly):
    """매크로 좌표 -> Win32 물리 좌표 (GetPixel, WindowFromPoint 에 넣을 값)."""
    screen = _pick(screens, ScreenInfo.holds_logical, lx, ly)
    if screen is None:
        return int(lx), int(ly)
    return (int(round(screen.x + (lx - screen.x) * screen.ratio)),
            int(round(screen.y + (ly - screen.y) * screen.ratio)))


def rect_to_logical(screens, x, y, width, height):
    """Win32 물리 사각형 [x, y, w, h] -> 매크로 좌표. 왼쪽 위가 놓인 모니터 기준."""
    screen = _pick(screens, ScreenInfo.holds_physical, x, y)
    if screen is None:
        return [int(x), int(y), int(width), int(height)]
    left, top = to_logical(screens, x, y)
    return [left, top, int(round(width / screen.ratio)),
            int(round(height / screen.ratio))]
