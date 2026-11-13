# -*- coding: utf-8 -*-
"""편집기 설정 저장 - 레이아웃, 창 크기, 프로젝트 트리 펼침 상태.

`Tools\\MacroEditor\\layout.json` 에 저장한다. 매크로 데이터와 무관한
편집기 개인 설정이므로 Macros 폴더에는 넣지 않는다.
지우면 기본 레이아웃으로 돌아간다.
"""

import json
import os
import sys

# 실행 파일 배포본에서는 이 파일이 exe 안쪽 폴더(_internal)에 들어 있다. 거기에
# 쓰면 새 버전으로 덮을 때 설정이 사라지므로 exe 옆에 둔다.
if getattr(sys, "frozen", False):
    _HOME = os.path.dirname(os.path.abspath(sys.executable))
else:
    _HOME = os.path.dirname(os.path.abspath(__file__))

# 환경 변수 OCULIX_EDITOR_SETTINGS 로 다른 파일을 가리킬 수 있다. 화면 확인용으로
# 편집기를 잠깐 띄울 때 쓴다 - 그러지 않으면 닫을 때 사용자의 창 크기와 패널
# 배치를 덮어쓴다 (실제로 그런 사고가 있었다).
PATH = os.environ.get("OCULIX_EDITOR_SETTINGS") or os.path.join(
    _HOME, "layout.json")

DEFAULTS = {
    # 예전 tkinter 편집기가 쓰던 창 크기와 패널 배치. 지금 편집기는 qt_geometry /
    # qt_state 를 쓴다. 남은 값은 읽지 않되 지우지도 않는다 (사용자 파일이다).
    "geometry": "1320x860",
    "layout": None,
    "expanded": [],          # 프로젝트 트리에서 펼쳐 둔 폴더 경로
    "last_macro": None,
    "notify_on_done": True,  # 실행이 끝나면 Windows 알림
    "recent": [],            # 최근 연 매크로 경로 (앞이 최신)
    # "java" / "oculix_jar" 는 환경 점검에서 직접 골랐을 때만 생긴다 (paths 모듈)
}


def load():
    """설정을 읽는다. 읽지 못하면 조용히 기본값을 쓴다.

    utf-8-sig 로 디코딩하는 이유: 이 파일을 메모장이나 PowerShell
    `Out-File -Encoding utf8` 로 손대면 BOM 이 붙어 json 파싱이 깨진다.
    그러면 레이아웃이 말없이 초기화되므로 BOM 을 허용한다.
    """
    data = dict(DEFAULTS)
    try:
        handle = open(PATH, "rb")
        try:
            raw = handle.read()
        finally:
            handle.close()
        stored = json.loads(raw.decode("utf-8-sig"))
        if isinstance(stored, dict):
            data.update(stored)
    except Exception:
        pass
    return data


def save(data):
    try:
        handle = open(PATH, "wb")
        try:
            handle.write(json.dumps(data, ensure_ascii=False,
                                    indent=2).encode("utf-8"))
        finally:
            handle.close()
        return True
    except Exception:
        return False
