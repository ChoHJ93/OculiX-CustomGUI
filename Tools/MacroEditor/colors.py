# -*- coding: utf-8 -*-
"""편집기의 색. 화면 도구(tkinter, Qt)와 무관하다.

두 편집기가 같은 색을 쓴다. tkinter 쪽은 `theme.py` 가, Qt 쪽은 `theme_qt.py` 가
이 값을 가져다 스타일을 만든다.
"""

# ------------------------------------------------------------------ 팔레트

BG_DARKEST = "#151519"     # 캔버스, 로그 등 가장 어두운 바닥
BG_DARK = "#1c1c21"        # 패널 바닥
BG = "#232329"             # 기본 창 배경
BG_LIGHT = "#2b2b33"       # 입력 위젯, 카드
BG_LIGHTER = "#35353f"     # hover
BORDER = "#3a3a45"

FG = "#e6e6ec"             # 기본 글자
FG_DIM = "#9a9aa8"         # 보조 글자
FG_FAINT = "#6e6e7c"       # 더 흐린 글자

ACCENT = "#4c9aff"         # 선택/포커스
ACCENT_DARK = "#2f6dbf"
OK = "#5fd18c"
WARN = "#ffcc55"
ERR = "#ff7b72"

SELECT_BG = "#2f4a6d"
SELECT_FG = "#ffffff"
