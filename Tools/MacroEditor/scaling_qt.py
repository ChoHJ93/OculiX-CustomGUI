# -*- coding: utf-8 -*-
"""해상도 대응 설정의 지금 상태를 읽는다 (기준 창이 지금 어디에 얼마나 큰가).

창의 크기는 Win32 로 읽는다. Qt 편집기는 DPI 를 인식하는 프로세스라 Win32 가
물리 좌표를 주므로 `coords` 로 매크로 좌표로 바꾼다 (`coords.py` 머리말).
"""

import shared_path  # noqa: F401

from PySide6.QtWidgets import QApplication

import graph_model
import screenutil

import coords


def screens():
    return coords.screens_from_qt(QApplication.instance())


def primary_size():
    """주 모니터의 크기 (매크로 좌표). OculiX 의 Screen(0) 과 같다."""
    for screen in screens():
        if screen.primary:
            return screen.width, screen.height
    return 0, 0


def client_now(window_spec):
    """`settings.scaling.window` 가 가리키는 창의 안쪽 [x, y, w, h]. 없으면 None."""
    rect = screenutil.game_client(window_spec)
    if rect is None:
        return None
    return coords.rect_to_logical(screens(), *rect)


def describe(spec):
    """이 해상도 대응 설정의 지금 상태를 설명하는 글."""
    if not spec:
        return u"꺼짐 - 좌표와 이미지를 저장된 값 그대로 씁니다."
    window = spec["window"]
    lines = [u"기준 창: %s" % (window.get("title") or window.get("class")),
             u"기준 화면 %d x %d, 창 안쪽 %d x %d"
             % (spec["screen"][0], spec["screen"][1],
                spec["client"][2], spec["client"][3])]
    client = client_now(window)
    if client is None:
        lines.append(u"지금 기준 창을 찾을 수 없습니다.")
    else:
        view = graph_model.Transform(spec["client"], client)
        lines.append(u"지금: 기준과 같은 크기" if view.identity
                     else u"지금: %s" % view.describe())
    return u"\n".join(lines)


def warnings(macro):
    """매크로 검사에 보탤 경고. 기준 창이 없으면 알 수 없으므로 빈 목록."""
    spec = macro.scaling
    client = client_now(spec["window"]) if spec else None
    if client is None:
        return []
    view = graph_model.Transform(spec["client"], client)
    if view.aspect_drift() <= graph_model.ASPECT_WARN:
        return []
    return [u"게임 창의 가로세로비가 기준과 %.1f%% 다릅니다. 게임 UI 배치가 "
            u"비례를 벗어나 좌표가 어긋날 수 있습니다"
            % (view.aspect_drift() * 100)]
