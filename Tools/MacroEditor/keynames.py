# -*- coding: utf-8 -*-
"""OculiX 키 이름 목록. 화면 코드(tkinter, Qt)와 무관하다.

두 편집기의 키 선택 창이 함께 쓴다 (`keypicker.py`, `MacroEditorQt\\picking\\keys.py`).

키 목록은 추측이 아니라 `Scripts\\Tests\\KeyProbe.sikuli` 로 OculiX 4.0.0에서
직접 뽑은 것이다. `C_` 접두가 붙은 56개는 같은 값의 별칭이라 제외했다.
"""

# OculiX 4.0.0에서 확인한 실제 키 상수 60개.
# cMax / cMin / keyboardUS 는 키가 아니라 내부값이라 뺐다.
KEY_GROUPS = [
    (u"자주 쓰는 키", [
        ("ENTER", u"Enter"), ("TAB", u"Tab"), ("SPACE", u"Space"),
        ("BACKSPACE", u"Backspace"), ("DELETE", u"Delete"),
        ("INSERT", u"Insert"), ("ESC", u"Esc"),
    ]),
    (u"이동", [
        ("UP", u"↑"), ("DOWN", u"↓"), ("LEFT", u"←"), ("RIGHT", u"→"),
        ("HOME", u"Home"), ("END", u"End"),
        ("PAGE_UP", u"Page Up"), ("PAGE_DOWN", u"Page Down"),
        ("NEXT", u"Next"),
    ]),
    (u"기능키", [("F%d" % i, u"F%d" % i) for i in range(1, 16)]),
    (u"숫자패드", [
        ("NUM0", u"숫자패드 0"), ("NUM1", u"숫자패드 1"), ("NUM2", u"숫자패드 2"),
        ("NUM3", u"숫자패드 3"), ("NUM4", u"숫자패드 4"), ("NUM5", u"숫자패드 5"),
        ("NUM6", u"숫자패드 6"), ("NUM7", u"숫자패드 7"), ("NUM8", u"숫자패드 8"),
        ("NUM9", u"숫자패드 9"),
        ("ADD", u"+"), ("MINUS", u"-"), ("MULTIPLY", u"*"), ("DIVIDE", u"/"),
        ("DECIMAL", u"."), ("SEPARATOR", u"구분자"), ("NUM_LOCK", u"Num Lock"),
    ]),
    (u"수정키 단독", [
        ("SHIFT", u"Shift"), ("CTRL", u"Ctrl"), ("ALT", u"Alt"),
        ("ALTGR", u"AltGr"), ("WIN", u"Win"), ("CMD", u"Cmd"), ("META", u"Meta"),
    ]),
    (u"시스템", [
        ("PRINTSCREEN", u"Print Screen"), ("SCROLL_LOCK", u"Scroll Lock"),
        ("PAUSE", u"Pause"), ("CAPS_LOCK", u"Caps Lock"),
        ("CONTEXT", u"메뉴(컨텍스트)"),
    ]),
]

ALL_KEYS = [name for _group, entries in KEY_GROUPS for name, _label in entries]

# 조합키. WIN / CMD / META 는 OculiX에서 값이 모두 4로 같다 - 하나만 노출한다.
MODIFIERS = [
    ("CTRL", u"Ctrl"),
    ("SHIFT", u"Shift"),
    ("ALT", u"Alt"),
    ("META", u"Win"),
]


def describe(key, modifiers):
    """'Ctrl + Shift + S' 처럼 사람이 읽을 문자열."""
    labels = dict(MODIFIERS)
    parts = [labels.get(m, m) for m in (modifiers or [])]
    if key:
        pretty = None
        for _group, entries in KEY_GROUPS:
            for name, label in entries:
                if name == key:
                    pretty = label
                    break
            if pretty:
                break
        parts.append(pretty or key)
    if not parts:
        return u"(지정 안 됨)"
    return u" + ".join(parts)
