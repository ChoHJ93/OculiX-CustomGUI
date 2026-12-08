# -*- coding: utf-8 -*-
"""실행 중 변수의 지금 값.

엔진은 변수가 바뀔 때마다 로그에 한 줄을 남긴다. 편집기는 그 줄을 읽어
실행 로그 옆의 값 목록을 고친다. 엔진과 따로 통신하지 않는다 - 로그가 유일한
통로라서, 로그 파일만 있어도 같은 결과가 나온다.

읽는 줄 (macro_engine.py 가 찍는다):

    "    이름: 예전 값 -> 새 값"                    값 넣기 노드
    "    이름 = 값"                                 호출의 출력을 받았을 때
    "이어서 실행 - 변수 값을 되살립니다: a=1, b=2"   이어서 실행

줄 앞의 시각 "[15:15:12] " 은 떼고 본다. 선언된 이름만 받는다. 로그 노드가 찍은 글이 우연히 같은 모양이어도, 선언에
없는 이름이면 지나친다.
"""
import re

import graph_model

HIDDEN = u"(숨김)"
RESTORED = u"이어서 실행 - 변수 값을 되살립니다: "
_STAMP = re.compile(r"^\[[0-9]{2}:[0-9]{2}:[0-9]{2}\] ")     # 엔진이 줄마다 붙이는 시각
_SET = re.compile(u"^    ([^\\s:=]+): (.*) -> (.*)$")
_GOT = re.compile(u"^    ([^\\s:=]+) = (.*)$")

KIND_LABELS = {graph_model.VARIABLES: u"변수", graph_model.LOCALS: u"지역 변수"}


def value_text(value):
    """엔진이 로그에 찍는 것과 같은 모양으로."""
    if isinstance(value, bool):
        return u"true" if value else u"false"
    if isinstance(value, str):
        return u'"%s"' % value
    return u"%s" % (value,)


class Tracker(object):
    """이름 -> 지금 값. `feed` 에 로그 줄을 넣으면 바뀐 이름들을 돌려준다."""

    def __init__(self):
        self.order = []          # 보여 줄 순서
        self.kinds = {}          # 이름 -> VARIABLES / LOCALS
        self.values = {}         # 이름 -> 보일 글자
        self.changes = {}        # 이름 -> 이번 실행에서 바뀐 횟수

    def declare(self, macro, key):
        """`macro` 의 선언(변수 / 지역 변수)을 목록에 올린다. 처음 값은 기본값."""
        for decl in graph_model.declared(macro, key):
            name = decl.get("name")
            if not name or name in self.kinds:
                continue
            ptype = decl.get("type") or "string"
            default = decl.get("default")
            if default is None:
                default = graph_model.TYPE_ZERO.get(ptype, u"")
            try:                 # 실수 변수의 기본값 2 는 엔진에서 2.0 이다
                default = graph_model.coerce_param(default, ptype)
            except graph_model.ParamError:
                pass
            self.order.append(name)
            self.kinds[name] = key
            self.values[name] = HIDDEN if decl.get("secret") \
                else value_text(default)
            self.changes[name] = 0

    def _set(self, name, text):
        self.values[name] = text
        self.changes[name] += 1
        return name

    def feed(self, line):
        """로그 한 줄. 값이 바뀐 이름의 목록 (없으면 빈 목록)."""
        if not self.kinds or not line:
            return []
        line = _STAMP.sub(u"", line, count=1)
        if line.startswith(RESTORED):
            return self._restored(line[len(RESTORED):])
        if not line.startswith(u"    "):
            return []
        found = _SET.match(line)
        if found and found.group(1) in self.kinds:
            name = found.group(1)
            text = found.group(3)
            before = found.group(2)
            # 값 안에 " -> " 가 들어 있으면 가르는 자리가 여럿이다. 예전 값이
            # 지금 알고 있는 값과 같아지는 자리를 고른다.
            body = line[4 + len(name) + 2:]
            known = self.values.get(name)
            if before != known:
                spot = body.find(u" -> ")
                while spot >= 0:
                    if body[:spot] == known:
                        text = body[spot + 4:]
                        break
                    spot = body.find(u" -> ", spot + 1)
            return [self._set(name, text)]
        found = _GOT.match(line)
        if found and found.group(1) in self.kinds:
            return [self._set(found.group(1), found.group(2))]
        return []

    def _restored(self, body):
        # "a=1, b="x, y"" - 값에 쉼표가 있을 수 있어 선언된 이름의 자리로 가른다
        spots = []
        for name in self.kinds:
            for found in re.finditer(u"(?:^|, )%s=" % re.escape(name), body):
                spots.append((found.start(), found.end(), name))
        spots.sort()
        changed = []
        for index, (_start, end, name) in enumerate(spots):
            stop = spots[index + 1][0] if index + 1 < len(spots) else len(body)
            changed.append(self._set(name, body[end:stop]))
        return changed

    def rows(self):
        """[(이름, 종류 글자, 지금 값, 바뀐 횟수)]"""
        return [(name, KIND_LABELS.get(self.kinds[name], u""),
                 self.values[name], self.changes[name]) for name in self.order]
