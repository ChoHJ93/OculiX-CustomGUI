# -*- coding: utf-8 -*-
"""Win32 창 조회: 창 안쪽 크기, 그 자리의 창, 창을 만든 프로세스.

**좌표는 부르는 프로세스의 DPI 인식을 따른다.** 편집기(Qt)는 모니터별 DPI 를
인식하는 프로세스라서 여기서 오가는 좌표는 **물리 좌표** 다. 매크로 좌표로는
`coords.py` 가 바꾼다 (`picking\\screen.py`, `scaling_qt.py` 가 그렇게 쓴다).

예전 tkinter 편집기는 DPI 비인식이라 Windows 가 논리 좌표로 바꿔 줬다. 그 전제의
함수(`logical_screen_size`, `read_pixel`, `fit_geometry` 등)는 Qt 프로세스에서 틀린
값을 내므로 tkinter 편집기와 함께 지웠다. 화면 크기와 픽셀은 `coords` 와
`picking\\screen.py` 를 쓴다.
"""

import ctypes
from ctypes import wintypes

_user32 = ctypes.windll.user32

# 64비트에서 창 핸들이 잘리지 않게 형을 정해 둔다.
_user32.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
_user32.FindWindowW.restype = wintypes.HWND
_user32.WindowFromPoint.argtypes = (wintypes.POINT,)
_user32.WindowFromPoint.restype = wintypes.HWND
_user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
_user32.GetAncestor.restype = wintypes.HWND
_user32.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
_user32.ClientToScreen.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.POINT))
_user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
_user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)

GA_ROOT = 2


def client_rect(handle):
    """창 안쪽 [x, y, w, h]. 창이 없거나 최소화면 None.

    부르는 프로세스의 DPI 인식에 따라 값이 다르다 (머리말). Qt 편집기에서는
    물리 좌표이므로 `coords.rect_to_logical` 로 바꿔 쓴다.
    """
    if not handle:
        return None
    rect = wintypes.RECT()
    if not _user32.GetClientRect(handle, ctypes.byref(rect)):
        return None
    if rect.right <= 0 or rect.bottom <= 0:
        return None
    origin = wintypes.POINT(0, 0)
    if not _user32.ClientToScreen(handle, ctypes.byref(origin)):
        return None
    return [origin.x, origin.y, rect.right, rect.bottom]


def game_client(window):
    """`settings.scaling.window` 가 가리키는 창의 안쪽. 없으면 None."""
    if not window:
        return None
    return client_rect(_user32.FindWindowW(window.get("class"),
                                           window.get("title")))


def window_at(x, y):
    """이 지점(부르는 프로세스의 좌표)의 최상위 창.

    {"class", "title", "client", "process"} 또는 None. client 는 `client_rect` 와 같은 좌표다.
    """
    handle = _user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    if not handle:
        return None
    handle = _user32.GetAncestor(handle, GA_ROOT) or handle
    client = client_rect(handle)
    if client is None:
        return None
    kind = ctypes.create_unicode_buffer(256)
    _user32.GetClassNameW(handle, kind, 256)
    title = ctypes.create_unicode_buffer(512)
    _user32.GetWindowTextW(handle, title, 512)
    return {"class": kind.value, "title": title.value, "client": client,
            "process": window_process(handle)}


_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND,
                                             ctypes.POINTER(wintypes.DWORD))
_kernel32 = ctypes.windll.kernel32
_kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.QueryFullProcessImageNameW.argtypes = (
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD))
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


def window_process(handle):
    """창을 만든 프로세스의 실행 파일 이름 (예: notepad.exe). 모르면 None.

    엔진의 window_util.window_process 와 같은 값을 내야 한다 - 편집기에서
    찍은 이름으로 엔진이 창을 찾는다.
    """
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    process = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION,
                                    False, pid.value)
    if not process:
        return None
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        if not _kernel32.QueryFullProcessImageNameW(process, 0, buf,
                                                    ctypes.byref(size)):
            return None
        return buf.value.replace("/", "\\").split("\\")[-1]
    finally:
        _kernel32.CloseHandle(process)
