# -*- coding: utf-8 -*-
"""화면 읽기: 픽셀 색, 그 자리의 창.

Win32 를 직접 부른다. Qt 편집기는 DPI 를 인식하는 프로세스라 Win32 좌표는 물리
좌표다. 받는 값과 돌려주는 값은 매크로 좌표로 맞추고 변환은 여기서 끝낸다.
"""

import ctypes
from ctypes import wintypes

import shared_path  # noqa: F401

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

import screenutil

import coords

_user32 = ctypes.windll.user32
_gdi32 = ctypes.windll.gdi32
_user32.GetDC.restype = wintypes.HDC
_user32.GetDC.argtypes = (wintypes.HWND,)
_user32.ReleaseDC.argtypes = (wintypes.HWND, wintypes.HDC)
_gdi32.GetPixel.restype = wintypes.DWORD
_gdi32.GetPixel.argtypes = (wintypes.HDC, ctypes.c_int, ctypes.c_int)
CLR_INVALID = 0xFFFFFFFF


def screens():
    return coords.screens_from_qt(QApplication.instance())


def settle(msec):
    """화면이 다시 그려질 시간을 준다. 기다리는 동안 이벤트는 돈다."""
    loop = QEventLoop()
    QTimer.singleShot(int(msec), loop.quit)
    loop.exec()


def read_pixel(x, y):
    """매크로 좌표의 픽셀 색 (r, g, b). 읽지 못하면 None."""
    px, py = coords.to_physical(screens(), x, y)
    dc = _user32.GetDC(None)
    try:
        value = _gdi32.GetPixel(dc, px, py)
    finally:
        _user32.ReleaseDC(None, dc)
    if value == CLR_INVALID:
        return None
    return (value & 0xFF, (value >> 8) & 0xFF, (value >> 16) & 0xFF)


def window_at(x, y):
    """매크로 좌표 (x, y) 에 있는 최상위 창.

    {"class", "title", "process", "client": [x, y, w, h] (매크로 좌표)} 또는 None.
    """
    found = screenutil.window_at(*coords.to_physical(screens(), x, y))
    if found is None:
        return None
    found = dict(found)
    found["client"] = coords.rect_to_logical(screens(), *found["client"])
    return found
