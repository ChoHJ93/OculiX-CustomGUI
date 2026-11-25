# -*- coding: utf-8 -*-
"""마우스 옆 버튼(뒤로 / 앞으로)과 매크로 이동 기록.

편집기가 쓰는 Tk 8.6 은 마우스 옆 버튼을 이벤트로 주지 않는다
(`bind("<Button-8>")` 은 `bad button number "8"` 로 거부된다. 2026-11-25 확인).
그래서 버튼 상태를 Windows 에서 직접 읽는다 (`GetAsyncKeyState`). 입력을
가로채는 훅이 아니라 상태를 묻는 것뿐이라 다른 프로그램의 동작은 바뀌지 않는다.

* `SideButtons` - 버튼이 **새로 눌린 순간**을 알려 준다. 편집기 창이 앞에 있을
  때만 센다. 브라우저에서 뒤로 가기를 눌렀는데 편집기의 매크로가 바뀌면 안 된다.
* `Trail` - 열었던 매크로의 순서. 브라우저의 뒤로 / 앞으로와 같다. tkinter 비의존.
"""

import os

VK_XBUTTON1 = 0x05      # 뒤로
VK_XBUTTON2 = 0x06      # 앞으로
_GA_ROOT = 2

BACK = "back"
FORWARD = "forward"

TRAIL_LIMIT = 50


def _user32():
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.GetAsyncKeyState.restype = ctypes.c_short
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        user32.GetAncestor.restype = ctypes.c_void_p
        user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        return user32
    except Exception:
        return None


class SideButtons(object):
    """옆 버튼이 새로 눌렸는지 본다. poll() 을 짧은 간격으로 부른다.

    `read(vk)` 는 (지금 눌려 있는가, 지난번 확인 뒤로 눌린 적이 있는가) 를,
    `in_front()` 는 편집기 창이 지금 입력을 받고 있는가를 돌려준다. 둘 다
    테스트에서 바꿔 끼울 수 있다.
    """

    def __init__(self, window_id=None, read=None, in_front=None):
        self._user32 = _user32() if (read is None or in_front is None) else None
        self._window_id = window_id
        self._read = read or self._read_win32
        self._in_front = in_front or self._in_front_win32
        self._down = {VK_XBUTTON1: False, VK_XBUTTON2: False}
        self.available = read is not None or self._user32 is not None

    def _read_win32(self, vk):
        state = self._user32.GetAsyncKeyState(vk)
        return bool(state & 0x8000), bool(state & 0x0001)

    def _in_front_win32(self):
        user32 = self._user32
        front = user32.GetForegroundWindow()
        if not front or self._window_id is None:
            return False
        own = user32.GetAncestor(self._window_id, _GA_ROOT)
        return bool(own) and front == own

    def poll(self):
        """새로 눌린 버튼 목록 (BACK / FORWARD). 없으면 빈 목록."""
        if not self.available:
            return []
        pressed = []
        for vk, name in ((VK_XBUTTON1, BACK), (VK_XBUTTON2, FORWARD)):
            try:
                down, since = self._read(vk)
            except Exception:
                return []
            was = self._down[vk]
            self._down[vk] = down
            # 확인 간격보다 짧게 눌렀다 뗀 것은 "눌린 적 있음" 으로만 보인다
            if (down or since) and not was:
                pressed.append(name)
        if not pressed:
            return []
        # 상태는 창이 뒤에 있어도 계속 읽는다. 그래야 다른 창에서 누른 채로
        # 편집기로 넘어왔을 때 새로 눌린 것으로 세지 않는다.
        try:
            if not self._in_front():
                return []
        except Exception:
            return []
        return pressed


def _same(a, b):
    return os.path.normcase(os.path.abspath(a)) == \
        os.path.normcase(os.path.abspath(b))


class Trail(object):
    """열었던 매크로 파일의 순서와 지금 위치."""

    def __init__(self, limit=TRAIL_LIMIT):
        self.paths = []
        self.index = -1
        self.limit = limit

    def visit(self, path):
        """새로 연 매크로를 적는다. 지금 위치 뒤(앞으로 갈 곳)는 버린다."""
        if not path:
            return
        path = os.path.abspath(path)
        if 0 <= self.index < len(self.paths) \
                and _same(self.paths[self.index], path):
            return
        del self.paths[self.index + 1:]
        self.paths.append(path)
        overflow = len(self.paths) - self.limit
        if overflow > 0:
            del self.paths[:overflow]
        self.index = len(self.paths) - 1

    def peek(self, step, current=None, exists=os.path.isfile):
        """step(-1 뒤로, +1 앞으로) 쪽으로 갈 곳의 (위치, 경로). 없으면 None.

        지워졌거나 이름이 바뀌어 없어진 파일, 지금 열려 있는 매크로는 건너뛴다.
        `current` 는 지금 열린 매크로의 경로다 (저장 안 한 새 매크로면 None).
        저장 안 한 새 매크로에서 뒤로 가면 방금까지 보던 매크로가 나와야 하므로
        뒤로 갈 때는 지금 위치부터 살핀다.
        """
        position = self.index + (step if step > 0 else 0)
        while 0 <= position < len(self.paths):
            path = self.paths[position]
            if exists(path) and not (current and _same(path, current)):
                return position, path
            position += step
        return None

    def moved(self, position):
        """peek 가 알려 준 곳으로 실제로 옮겼다."""
        self.index = position
