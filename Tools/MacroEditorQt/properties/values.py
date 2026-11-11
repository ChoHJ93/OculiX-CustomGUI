# -*- coding: utf-8 -*-
"""속성 칸의 글자와 매크로에 저장되는 값 사이의 변환. 화면 코드가 아니다."""

import shared_path  # noqa: F401

import graph_model

COUNTS = {"point": 2, "screenpoint": 2, "rgb": 3, "region": 4}


def value_to_text(value):
    if value is None:
        return u""
    if graph_model.is_param_ref(value):
        return u"$%s" % value.get(graph_model.PARAM_REF)
    if isinstance(value, (list, tuple)):
        if value and all(isinstance(v, (list, tuple)) for v in value):
            # 좌표가 여러 개다. 점 안은 쉼표, 점끼리는 세미콜론으로 끊는다.
            return u" ; ".join(u", ".join(u"%s" % n for n in v) for v in value)
        return u", ".join(u"%s" % v for v in value)
    if isinstance(value, bool):
        return u"true" if value else u"false"
    return u"%s" % (value,)


def text_to_value(ftype, text):
    """칸에 적은 글자를 저장할 값으로. 형식이 틀리면 ValueError (이유를 담는다)."""
    try:
        if ftype == "int":
            return int(text)
        if ftype == "float":
            return float(text)
        if ftype in COUNTS:
            parts = text.replace(",", " ").split()
            if len(parts) != COUNTS[ftype]:
                raise ValueError(u"숫자 %d개가 필요합니다" % COUNTS[ftype])
            return [int(float(p)) for p in parts]
        if ftype == "points":
            out = []
            for chunk in text.split(";"):
                chunk = chunk.strip()
                if not chunk:
                    continue
                parts = chunk.replace(",", " ").split()
                if len(parts) != 2:
                    raise ValueError(
                        u"경유지는 'x,y' 형식이고 세미콜론으로 구분합니다")
                out.append([int(float(p)) for p in parts])
            return out
        if ftype == "tolerance":
            parts = text.replace(",", " ").split()
            if len(parts) == 1:
                return int(float(parts[0]))
            if len(parts) == 3:
                return [int(float(p)) for p in parts]
            raise ValueError(u"숫자 1개 또는 3개")
    except ValueError as exc:
        message = u"%s" % exc
        if message.startswith(("invalid literal", "could not convert")):
            # 파이썬의 영문 오류 대신 받는 사람이 아는 말로
            raise ValueError(u"숫자가 아닙니다: %s" % text)
        raise
    return text
