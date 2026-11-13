# -*- coding: utf-8 -*-
"""GUI 없이 데이터 모델과 스키마를 검증한다.

편집기는 손으로 클릭해봐야 알 수 있는 부분이 많지만, 데이터 조작이 틀리면
매크로가 조용히 망가진다. 그 부분만이라도 자동으로 확인한다.

실행: python selftest.py
"""

import os
import re
import sys
import json
import shutil
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# model 이 graph_model 을 쓴다 (하위 매크로의 이미지 폴더 판정). 편집기와 같은
# 경로 설정을 여기서도 해 둬야 단독 실행이 된다.
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..",
    "Scripts", "Common"))

import graph_model
import model
import schema


PASS = []
FAIL = []


def check(name, condition, detail=""):
    if condition:
        PASS.append(name)
        print("  [PASS] %-44s %s" % (name, detail))
    else:
        FAIL.append(name)
        print("  [FAIL] %-44s %s" % (name, detail))
    return condition


def section(title):
    print("")
    print("=== %s ===" % title)


# --------------------------------------------------------------- 스키마

section("스키마 정의")

engine_steps = {
    "log", "wait", "waitImage", "waitVanish", "click", "doubleClick",
    "rightClick", "hover", "mouseDown", "mouseUp", "drag", "wheel",
    "type", "key", "waitColor", "waitText", "if", "repeat", "break",
    "call", "run", "focusWindow", "moveWindow",
}
declared = set(schema.STEP_TYPES.keys())
check("엔진 지원 단계가 모두 등록됨", engine_steps <= declared,
      "누락: %s" % sorted(engine_steps - declared))
check("엔진에 없는 단계가 없음", declared <= engine_steps,
      "초과: %s" % sorted(declared - engine_steps))

# 목록을 여기 또 적지 않는다. 두 벌이 되면 한쪽만 갱신돼서 (paramCompare 가
# 그랬다) 멀쩡한 조건을 테스트가 실패로 잡는다.
engine_conditions = set(graph_model.CONDITION_TYPES)
check("조건 종류 일치", set(schema.CONDITION_TYPES.keys()) == engine_conditions,
      "schema 만: %s / graph_model 만: %s"
      % (sorted(set(schema.CONDITION_TYPES.keys()) - engine_conditions),
         sorted(engine_conditions - set(schema.CONDITION_TYPES.keys()))))

ok = True
for stype in schema.STEP_TYPES:
    for field in schema.fields_for(stype):
        if "name" not in field or "type" not in field or "label" not in field:
            ok = False
            print("      필드 정의 불완전: %s / %r" % (stype, field))
check("모든 필드 정의에 name/type/label 있음", ok)

for stype in schema.STEP_TYPES:
    step = schema.new_step(stype)
    if step.get("type") != stype:
        check("new_step(%s)" % stype, False)
        break
else:
    check("new_step()이 모든 종류 생성 가능", True,
          "%d종" % len(schema.STEP_TYPES))

check("if는 then/else 컨테이너를 가짐",
      schema.containers_for("if") == ["then", "else"])
check("repeat는 steps 컨테이너를 가짐",
      schema.containers_for("repeat") == ["steps"])
check("model과 schema의 컨테이너 정의 일치",
      all(model.CONTAINER_KEYS.get(t, []) == schema.containers_for(t)
          for t in schema.STEP_TYPES))


# --------------------------------------------------------------- 경로 조작

section("단계 트리 조작")

m = model.Macro()
m.append(None, None, schema.new_step("log"))
m.append(None, None, schema.new_step("if"))
m.append(None, None, schema.new_step("repeat"))
check("최상위 3개 추가", len(m.steps) == 3)

if_path = (1,)
p1 = m.append(if_path, "then", schema.new_step("click"))
p2 = m.append(if_path, "then", schema.new_step("wait"))
p3 = m.append(if_path, "else", schema.new_step("log"))
check("if의 then에 2개, else에 1개",
      len(m.get(if_path)["then"]) == 2 and len(m.get(if_path)["else"]) == 1,
      "%s %s %s" % (p1, p2, p3))

rep_path = (2,)
m.append(rep_path, "steps", schema.new_step("log"))
nested = m.append(rep_path, "steps", schema.new_step("if"))
m.append(nested, "then", schema.new_step("break"))
check("중첩 컨테이너 (repeat > if > then)",
      m.get(nested + ("then", 0))["type"] == "break", "%s" % (nested,))

check("get(path) 정확", m.get(p1)["type"] == "click")

moved = m.move(p1, 1)
check("move 아래로", m.get(moved)["type"] == "click" and moved == (1, "then", 1))
moved = m.move(moved, -1)
check("move 위로 (원위치)", moved == (1, "then", 0))
check("경계에서 move는 무시", m.move((0,), -1) == (0,))

dup = m.duplicate(p1)
check("duplicate", len(m.get(if_path)["then"]) == 3 and dup == (1, "then", 1))
# 깊은 복사인지: 원본을 바꿔도 복제본이 안 따라와야 한다
m.get(p1)["label"] = u"원본만"
check("duplicate는 깊은 복사", m.get(dup).get("label") != u"원본만")
m.remove(dup)

removed = m.remove((0,))
check("remove", removed["type"] == "log" and len(m.steps) == 2)

before = m.count()
inserted = m.insert((0,), schema.new_step("log"))
check("insert가 앞으로 밀어냄",
      m.get((0,))["type"] == "log" and m.count() == before + 1,
      "%s" % (inserted,))

paths = [p for p, _s, _d in m.walk()]
check("walk가 중첩까지 순회", len(paths) == m.count(), "%d개" % len(paths))
check("walk 경로가 전부 유효", all(m.get(p) is not None for p in paths))

depths = dict((p, d) for p, _s, d in m.walk())
check("중첩 깊이 계산", depths[nested + ("then", 0)] == 2)

try:
    m.get((99,))
    check("범위 밖 접근은 예외", False)
except model.MacroError:
    check("범위 밖 접근은 예외", True)

try:
    m.append((0,), "then", schema.new_step("log"))
    check("log에 자식 추가는 거부", False)
except model.MacroError:
    check("log에 자식 추가는 거부", True)


# --------------------------------------------------------------- 저장/불러오기

section("저장 / 불러오기 왕복")

tmp = tempfile.mkdtemp(prefix="macroeditor_")
try:
    m.data["name"] = u"한글 이름 테스트"
    m.append(None, None, dict(schema.new_step("log"), message=u"한글 메시지 ✓"))
    target = os.path.join(tmp, "Sample", "macro.json")
    m.save(target)
    check("저장 (폴더 자동 생성)", os.path.exists(target))

    raw = open(target, "rb").read().decode("utf-8")
    check("UTF-8로 저장되고 한글이 이스케이프되지 않음",
          u"한글 메시지" in raw)
    check("JSON으로 다시 파싱 가능", json.loads(raw) is not None)

    m2 = model.Macro.load(target)
    check("불러온 매크로가 동일", m2.data == m.data)
    check("folder 속성", m2.folder == os.path.dirname(target))
    check("불러온 직후 dirty 아님", m2.dirty is False)

    m2.append(None, None, schema.new_step("log"))
    check("수정하면 dirty", m2.dirty is True)
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------- 검증 규칙

section("정의 검증 (엔진이 거부할 것을 미리 잡기)")

v = model.Macro()
v.append(None, None, {"type": "repeat", "while": {"type": "imageExists",
                                                  "image": "a.png"}, "steps": []})
problems = v.validate()
check("while에 maxIterations 없으면 잡아냄",
      any("maxIterations" in p for p in problems),
      "%d건" % len(problems))

v2 = model.Macro()
v2.append(None, None, {"type": "repeat", "times": 3, "maxIterations": 5,
                       "while": {"type": "imageExists"}, "steps": []})
check("times와 while 동시 사용을 잡아냄",
      any(u"함께" in p for p in v2.validate()))

# 대상 없는 클릭은 '지금 커서 자리에서 실행' 이라 오류가 아니다.
# 의도한 경우가 드무니 경고로만 알린다 (그래프 형식과 같은 규칙).
v3 = model.Macro()
v3.append(None, None, {"type": "click", "steps": []})
_v3_cautions = []
_v3_problems = v3.validate(_v3_cautions)
check("대상 없는 클릭은 오류가 아니다",
      not any("image" in p for p in _v3_problems), "%r" % (_v3_problems,))
check("대상 없는 클릭은 경고로 알린다",
      any(u"현재 커서 위치" in c for c in _v3_cautions), "%r" % (_v3_cautions,))

v4 = model.Macro()
v4.append(None, None, {"type": "if", "then": [], "else": []})
check("if에 condition 없으면 잡아냄",
      any("condition" in p for p in v4.validate()))

v5 = model.Macro()
v5.append(None, None, {"type": "waitColor", "point": [1, 2]})
check("waitColor에 rgb 없으면 잡아냄",
      any("rgb" in p for p in v5.validate()))

good = model.Macro()
good.append(None, None, {"type": "repeat", "while": {"type": "imageExists",
                                                     "image": "a.png"},
                         "maxIterations": 10, "steps": []})
good.append(None, None, {"type": "click", "image": "b.png"})
check("올바른 정의는 문제 없음", good.validate() == [],
      "%r" % (good.validate(),))


# --------------------------------------------------------------- 요약 표시

section("트리 요약 문자열")

check("log 요약", u"안녕" in schema.summarize({"type": "log", "message": u"안녕"}))
check("click 이미지 요약",
      u"ok.png" in schema.summarize({"type": "click", "image": "ok.png"}))
check("click 좌표 요약",
      u"(10, 20)" in schema.summarize({"type": "click", "point": [10, 20]}))
check("repeat 횟수 요약",
      u"5회" in schema.summarize({"type": "repeat", "times": 5}))
check("repeat while 요약",
      u"while" in schema.summarize({"type": "repeat",
                                    "while": {"type": "imageExists", "image": "x.png"},
                                    "maxIterations": 9}))
check("if 조건 요약",
      u"x.png" in schema.summarize({"type": "if",
                                    "condition": {"type": "imageExists",
                                                  "image": "x.png"}}))
check("중첩 조건 요약",
      u"AND" in schema.describe_condition(
          {"type": "all", "conditions": [{"type": "imageExists", "image": "a.png"},
                                         {"type": "imageMissing", "image": "b.png"}]}))
check("label이 있으면 우선 표시",
      schema.summarize({"type": "log", "label": u"내 이름", "message": "x"}).startswith(u"내 이름"))


# --------------------------------------------------------------- 예제 매크로

section("기존 예제 매크로 호환성")

example = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "testdata", "Example", "macro.json")
example = os.path.normpath(example)
if os.path.exists(example):
    ex = model.Macro.load(example)
    check("Example 매크로 로드", ex.count() > 0, "%d단계" % ex.count())
    check("Example 매크로 검증 통과", ex.validate() == [], "%r" % (ex.validate(),))
    unknown = [s.get("type") for _p, s, _d in ex.walk()
               if s.get("type") not in schema.STEP_TYPES]
    check("Example에 미지원 단계 없음", not unknown, "%r" % (unknown,))
    missing = ex.missing_images()
    check("Example의 이미지 파일 존재", not missing, "%r" % (missing,))
else:
    check("Example 매크로 존재", False, example)


# --------------------------------------------------------------- 투명 템플릿

section("투명 템플릿 + DPI 불일치 (OculiX matchTemplateMask 버그)")

import pnginfo
import struct
import zlib


def _png(path, color, rows, dpi=None, filters=(0,)):
    """테스트용 PNG 를 표준 라이브러리만으로 쓴다.

    rows 는 픽셀 튜플의 줄 목록. filters 의 필터를 줄마다 돌아가며 써서
    PNG 필터 풀기(_unfilter)까지 지나가게 한다.
    """
    channels = {2: 3, 6: 4}[color]
    width, height = len(rows[0]), len(rows)

    def chunk(kind, body):
        return (struct.pack(">I", len(body)) + kind + body
                + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF))

    def paeth(a, b, c):
        p = a + b - c
        pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
        return a if pa <= pb and pa <= pc else (b if pb <= pc else c)

    raw = bytearray()
    prev = bytearray(width * channels)
    for y, row in enumerate(rows):
        line = bytearray(v for px in row for v in px)
        kind = filters[y % len(filters)]
        out = bytearray()
        for i, v in enumerate(line):
            left = line[i - channels] if i >= channels else 0
            up_left = prev[i - channels] if i >= channels else 0
            pred = {0: 0, 1: left, 2: prev[i], 3: (left + prev[i]) >> 1,
                    4: paeth(left, prev[i], up_left)}[kind]
            out.append((v - pred) & 0xFF)
        raw.append(kind)
        raw.extend(out)
        prev = line
    data = b"\x89PNG\r\n\x1a\n" + chunk(
        b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color, 0, 0, 0))
    if dpi is not None:
        ppm = int(round(dpi / 0.0254))
        data += chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1))
    data += chunk(b"IDAT", zlib.compress(bytes(raw)))
    data += chunk(b"IEND", b"")
    with open(path, "wb") as handle:
        handle.write(data)
    return path


_pt = tempfile.mkdtemp(prefix="pnginfo_")
try:
    _opaque = [[(10 * x, 20 * y, 30, 255) for x in range(6)] for y in range(5)]
    _holed = [list(r) for r in _opaque]
    _holed[3][4] = (0, 0, 0, 0)                 # 투명 픽셀 하나 (필터 4 줄)
    _all_filters = (0, 1, 2, 3, 4)

    p1 = _png(os.path.join(_pt, "holed_nodpi.png"), 6, _holed,
              filters=_all_filters)
    info = pnginfo.read(p1)
    check("필터 0~4 를 풀어 투명 픽셀 하나를 찾는다",
          info is not None and info.transparent and info.dpi is None,
          "%r" % (info and (info.transparent, info.dpi),))
    check("투명 + DPI 기록 없음 -> 위험", pnginfo.mask_dpi_risk(p1, 120.0))

    p2 = _png(os.path.join(_pt, "holed_120.png"), 6, _holed, dpi=119.9896,
              filters=_all_filters)
    check("DPI 를 읽는다 (편집기 캡처와 같은 119.99)",
          abs(pnginfo.read(p2).dpi - 119.9896) < 0.05,
          "%r" % (pnginfo.read(p2).dpi,))
    check("투명 + DPI 120 (시스템과 같음) -> 안전",
          pnginfo.mask_dpi_risk(p2, 120.0) is None)

    p3 = _png(os.path.join(_pt, "holed_96.png"), 6, _holed, dpi=96)
    check("투명 + DPI 96 -> 위험 (125% PC 에서 실측으로 터진 값)",
          pnginfo.mask_dpi_risk(p3, 120.0))

    # 알파 채널만 있고 전부 불투명이면 OculiX 가 마스크를 쓰지 않는다.
    # 이 프로젝트에 그런 파일이 여럿 있어 헛경고를 내면 안 된다.
    p4 = _png(os.path.join(_pt, "opaque_nodpi.png"), 6, _opaque,
              filters=_all_filters)
    check("알파가 있어도 전부 불투명이면 안전",
          not pnginfo.read(p4).transparent
          and pnginfo.mask_dpi_risk(p4, 120.0) is None)

    p5 = _png(os.path.join(_pt, "rgb_nodpi.png"), 2,
              [[px[:3] for px in r] for r in _opaque])
    check("투명 없는 RGB 는 DPI 와 무관하게 안전",
          pnginfo.mask_dpi_risk(p5, 120.0) is None)

    p6 = os.path.join(_pt, "not_png.png")
    with open(p6, "wb") as handle:
        handle.write(b"GIF89a....")
    check("PNG 가 아니면 판정하지 않는다", pnginfo.read(p6) is None
          and pnginfo.mask_dpi_risk(p6, 120.0) is None)

    # 매크로 검사에 연결돼 있는가 - 노드 위치와 함께 한 번만 보고한다
    mdir = os.path.join(_pt, "Masked")
    os.makedirs(mdir)
    _png(os.path.join(mdir, "house.png"), 6, _holed)
    _png(os.path.join(mdir, "ok.png"), 6, _holed, dpi=119.9896)
    mm = model.Macro(graph_model.blank(u"투명"))
    mm.data["nodes"] = [
        {"id": "n1", "type": "waitImage", "image": "house.png"},
        {"id": "n2", "type": "click", "image": "house.png"},
        {"id": "n3", "type": "waitImage", "image": "ok.png"},
        {"id": "n4", "type": "waitImage", "image": "missing.png"},
    ]
    mm.save(os.path.join(mdir, "macro.json"))
    risky = mm.risky_images(120.0)
    check("검사가 위험한 템플릿을 쓰는 노드를 모두 짚는다",
          sorted((w, n) for w, n, _r in risky)
          == [("n1", "house.png"), ("n2", "house.png")], "%r" % (risky,))
    check("이유에 오류 이름과 고치는 법이 들어 있다",
          risky and u"matchTemplateMask" in risky[0][2]
          and u"[캡처]" in risky[0][2], risky and risky[0][2])
finally:
    shutil.rmtree(_pt, ignore_errors=True)


# --------------------------------------------------------------- 해상도 대응

section("해상도 대응")

_ref = [1, 30, 1364, 1072]
_t = graph_model.Transform(_ref, [1, 31, 1278, 1000])
check("배율은 창 안쪽 기준", abs(_t.sx - 0.9370) < 0.0001
      and abs(_t.sy - 0.9328) < 0.0001 and abs(_t.scale - 0.9349) < 0.0001,
      "%.4f %.4f %.4f" % (_t.sx, _t.sy, _t.scale))
check("크기가 다르면 변환한다", not _t.identity)
check("좌표 변환", _t.point((88, 73)) == [83, 71], "%r" % (_t.point((88, 73)),))

_worst = 0
for _x in range(1, 1365, 37):
    for _y in range(30, 1102, 41):
        _back = _t.inverse_point(_t.point((_x, _y)))
        _worst = max(_worst, abs(_back[0] - _x), abs(_back[1] - _y))
check("왕복 오차 2px 이내", _worst <= 2, "최대 %d" % _worst)

check("영역은 바깥으로 넓어진다",
      _t.region([934, 898, 429, 206]) == [871, 836, 411, 201],
      "%r" % (_t.region([934, 898, 429, 206]),))
check("영역을 화면 안으로 자른다",
      _t.region([278, 57, 1171, 1106], [0, 0, 1920, 1080])
      == [256, 52, 1106, 1028])
check("화면을 벗어난 영역도 크기가 0 이 되지 않는다",
      _t.region([3000, 3000, 10, 10], [0, 0, 1920, 1080])[2:] == [1, 1])
check("영역 역변환", _t.inverse_region(_t.region([500, 500, 100, 100]))
      [2] > 100, "%r" % (_t.inverse_region(_t.region([500, 500, 100, 100])),))
check("오프셋도 함께 줄어든다", _t.offset((-96, 158)) == [-90, 147],
      "%r" % (_t.offset((-96, 158)),))

# 폭을 소수 버림하면 실제 렌더링에서 점수가 0.05 떨어진다 (Pattern.resize 의 문제)
check("템플릿 크기는 반올림 (1278x1000)", _t.image_size(341, 61) == (319, 57),
      "%r" % (_t.image_size(341, 61),))
_t2 = graph_model.Transform(_ref, [1, 38, 1279, 1006])
check("템플릿 크기는 반올림 (1279x1006)", _t2.image_size(341, 61) == (320, 57),
      "%r" % (_t2.image_size(341, 61),))
check("아주 작아도 1px 은 남는다",
      graph_model.Transform(_ref, [0, 0, 10, 10]).image_size(1, 1) == (1, 1))
check("가로세로비 차이", abs(_t.aspect_drift() - 0.0044) < 0.0002,
      "%.4f" % _t.aspect_drift())
check("축소본 폴더 이름", _t.size_key() == "1278x1000")

_same = graph_model.Transform(_ref, [0.8, 30.4, 1364.0, 1072.8])
check("물리값을 나눈 소수값도 기준으로 본다", _same.identity)
check("기준이면 좌표를 건드리지 않는다", _same.point((88, 73)) == [88, 73]
      and _same.region([1, 2, 3, 4]) == [1, 2, 3, 4]
      and _same.offset((5, 6)) == [5, 6])
check("9px 다르면 기준이 아니다",
      not graph_model.Transform(_ref, [1, 30, 1373, 1072]).identity)

# 배율을 바꾼 뒤 다시 띄우지 않은 게임. 제목 표시줄 두께만큼 다르다 (실측 값)
for _name, _client in (("두꺼운 제목 표시줄", [1.6, 36.0, 1362.4, 1066.4]),
                       ("얇은 제목 표시줄", [0.8, 24.8, 1364.0, 1078.4])):
    _near = graph_model.Transform(_ref, _client)
    check(_name + ": 기준으로 본다", _near.identity and not _near.resized)
    check(_name + ": 좌표와 오프셋을 그대로 쓴다",
          _near.point((186, 139)) == [186, 139]
          and _near.offset((5, 6)) == [5, 6])
    check(_name + ": 이미지 크기를 그대로 쓴다",
          _near.image_size(204, 35) == (204, 35))
    check(_name + ": 찍은 좌표도 그대로 저장한다",
          _near.inverse_point((186, 139)) == [186, 139])
_near = graph_model.Transform(_ref, [1.6, 36.0, 1362.4, 1066.4])
check("오차만큼 검색 영역을 넓힌다",
      _near.region([6, 49, 299, 136]) == [0, 43, 311, 148],
      "%r" % (_near.region([6, 49, 299, 136]),))
check("넓힌 영역도 화면 안으로 자른다",
      _near.region([0, 1100, 100, 50], [0, 0, 2048, 1152])
      == [0, 1094, 106, 58],
      "%r" % (_near.region([0, 1100, 100, 50], [0, 0, 2048, 1152]),))
# 1362x1066 에서 실제로 영역 밖으로 4.1px 밀리는 노드
_area = _near.region([602, 72, 364, 132])
check("밀린 대상이 넓힌 영역 안에 든다",
      _area[1] + _area[3] >= 72 + 132 + 4.1, "%r" % (_area,))

# 스냅으로 옮겨 가는 창. 크기는 같고 위치만 다르다 (실제 실행에서 나온 값)
_moved = graph_model.Transform(_ref, [100, 200, 1364.0, 1072.8])
check("창 위치만 다르면 기준이 아니다", not _moved.identity)
check("창 위치만 다르면 크기가 바뀐 것이 아니다", not _moved.resized)
check("크기가 같으면 배율은 정확히 1", _moved.sx == 1.0 and _moved.sy == 1.0
      and _moved.scale == 1.0, "%r %r" % (_moved.sx, _moved.sy))
check("창 위치만 다르면 좌표만 옮긴다", _moved.point((88, 73)) == [187, 243],
      "%r" % (_moved.point((88, 73)),))
check("창 위치만 다르면 오프셋은 그대로다", _moved.offset((-96, 158)) == [-96, 158])
check("창 위치만 다르면 템플릿 크기도 그대로다",
      _moved.image_size(637, 483) == (637, 483))
check("창 위치만 다르면 그렇게 설명한다", u"창 위치만" in _moved.describe())
check("크기가 다르면 크기가 바뀐 것이다", _t.resized)

_spec = {"window": {"title": "x"}, "client": _ref, "screen": [2048, 1152]}
_s = graph_model.screen_view(_spec, (1920, 1080))
check("화면 공간은 화면 크기에 비례한다", _s.point((1000, 500)) == [938, 469],
      "%r" % (_s.point((1000, 500)),))
check("화면 공간의 오프셋은 그대로다", _s.offset((-96, 158)) == [-96, 158])
check("화면 공간은 내용물을 줄이지 않는다", not _s.scales_content)
check("작업 표시줄 영역이 1080p 화면 안에 들어온다",
      _s.region([145, 1104, 1607, 48], [0, 0, 1920, 1080])
      == [131, 1031, 1516, 49])

check("같은 크기 판정", graph_model.same_size((2048, 1152), (2049, 1151))
      and not graph_model.same_size((1920, 1080), (2048, 1152)))

_macro = {"settings": {"scaling": _spec}}
check("올바른 설정은 통과", graph_model.validate_scaling(_macro) == [])
check("설정이 없으면 통과", graph_model.validate_scaling({"settings": {}}) == [])
check("없으면 scaling_of 는 None",
      graph_model.scaling_of({"settings": {}}) is None)
for _bad, _why in (({"client": _ref, "screen": [1, 1]}, "창 지정 없음"),
                   ({"window": {"title": "x"}, "client": [1, 2, 3],
                     "screen": [1, 1]}, "client 개수"),
                   ({"window": {"title": "x"}, "client": [1, 2, 0, 3],
                     "screen": [1, 1]}, "client 크기 0"),
                   ({"window": {"title": "x"}, "client": _ref,
                     "screen": [0, 1]}, "screen 크기 0")):
    check("잘못된 설정을 잡는다: %s" % _why, len(graph_model.validate_scaling(
        {"settings": {"scaling": _bad}})) == 1)
check("잘못된 좌표 기준을 잡는다",
      len(graph_model.validate_scaling({"space": "moon"})) == 1)
check("노드의 잘못된 좌표 기준을 잡는다", len(graph_model.validate_node_params(
    [{"id": "n1", "type": "click", "point": [1, 2], "space": "moon"}])) == 1)
check("조건의 잘못된 좌표 기준을 잡는다", len(graph_model.validate_node_params(
    [{"id": "n1", "type": "if", "condition": {
        "type": "imageExists", "image": "a.png", "space": "moon"}}])) == 1)
check("올바른 좌표 기준은 통과", graph_model.validate_node_params(
    [{"id": "n1", "type": "click", "point": [1, 2], "space": "screen"}]) == [])

_it = tempfile.mkdtemp(prefix="scaling_")
try:
    def _touch(*parts):
        path = os.path.join(_it, *parts)
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        with open(path, "wb") as out:
            out.write(b"x")
        return path

    _base = _touch("a.png")
    _mine = _touch("@1920x1080", "a.png")
    _other = _touch("@1536x864", "b.png")
    graph_model.write_capture_info(os.path.join(_it, "@1920x1080"),
                                   (1920, 1080), [1, 31, 1278, 1000])

    _found = graph_model.locate_image(_it, "a.png", (1920, 1080))
    check("이 화면의 @폴더를 먼저 쓴다", _found["path"] == _mine
          and _found["capture"]
          and _found["client"] == [1.0, 31.0, 1278.0, 1000.0], "%r" % (_found,))
    _found = graph_model.locate_image(_it, "a.png", (2048, 1152))
    check("다른 화면은 기준 이미지를 쓴다", _found["path"] == _base
          and not _found["capture"])
    _found = graph_model.locate_image(_it, "a.png")
    check("화면을 모르면 기준 이미지를 쓴다", _found["path"] == _base)
    _found = graph_model.locate_image(_it, "b.png", (1920, 1080))
    check("기준 이미지가 없으면 다른 @폴더를 쓴다", _found["path"] == _other
          and _found["client"] is None)
    check("어디에도 없으면 None",
          graph_model.locate_image(_it, "c.png", (1920, 1080)) is None)
    check("절대 경로는 그대로", graph_model.locate_image(
        _it, _base)["path"] == _base)

    check("같은 이름 전부 모은다",
          graph_model.image_family(_it, "a.png") == [_base, _mine],
          "%r" % (graph_model.image_family(_it, "a.png"),))
    check("@폴더 경로를 기준 경로로", graph_model.base_image_path(_mine) == _base)
    check("기준 경로는 그대로", graph_model.base_image_path(_base) == _base)
    check("캡처 폴더 판별", graph_model.is_image_folder("@1920x1080")
          and graph_model.is_image_folder(".scaled")
          and not graph_model.is_image_folder("Sub"))

    graph_model.write_capture_info(os.path.join(_it, "@1920x1080"),
                                   (1920, 1080))
    check("창을 못 쟀으면 아는 값을 지우지 않는다",
          graph_model.read_capture_client(os.path.join(_it, "@1920x1080"))
          == [1.0, 31.0, 1278.0, 1000.0])
    check("축소본 경로", graph_model.scaled_image_path(_it, "a.png", _t)
          == os.path.join(_it, ".scaled", "1278x1000", "a.png"))
finally:
    shutil.rmtree(_it, ignore_errors=True)

_plain_macro = {"name": "t", "steps": [{"type": "log", "message": "x"}]}
_plain_model = model.Macro()
_plain_model.data = dict(_plain_macro, settings={"scaling": {"client": [1]}})
check("트리 형식도 잘못된 설정을 잡는다", len(_plain_model.validate()) >= 1)


# --------------------------------------------------- 실행 취소 기록 (history)

print("")
print("=== 실행 취소 기록 ===")
import history

_h = history.History(limit=3)
_hd = {"name": "h", "nodes": [], "links": []}
_h.reset(_hd)
check("처음에는 되돌릴 것이 없다", not _h.can_undo() and _h.undo(_hd) is None)
check("바뀌지 않았으면 기록하지 않는다", _h.commit(_hd) is False)
_hd["nodes"].append({"id": "n1", "type": "log"})
check("바뀌면 기록한다", _h.commit(_hd) is True and _h.can_undo())
_hd["lastSelected"] = "n1"
check("선택만 바뀐 것은 기록하지 않는다", _h.commit(_hd) is False)
_hd["nodes"].append({"id": "n2", "type": "log"})
_back = _h.undo(_hd)
check("기록하지 않은 변경도 되돌린다 (n2 만 사라진다)",
      _back is not None and [n["id"] for n in _back["nodes"]] == ["n1"])
_again = _h.redo(_back)
check("다시 실행하면 돌아온다",
      _again is not None and [n["id"] for n in _again["nodes"]] == ["n1", "n2"])
_first = _h.undo(_h.undo(_again))
check("끝까지 되돌리면 처음 상태", _first is not None and _first["nodes"] == [])
_first["nodes"].append({"id": "n9", "type": "log"})
_h.commit(_first)
check("되돌린 뒤 고치면 다시 실행 목록이 비워진다", not _h.can_redo())
for _i in range(10):
    _first["nodes"].append({"id": "x%d" % _i, "type": "log"})
    _h.commit(_first)
check("기록은 상한을 넘지 않는다", len(_h._undo) == 3)
check("키 순서를 바꾸지 않는다",
      list(json.loads(history.snapshot({"b": 1, "a": 2})).keys()) == ["b", "a"])


# ------------------------------------------------- 경로 찾기와 환경 점검

print("")
print("=== 경로 찾기와 환경 점검 ===")
import envcheck
import paths

check("프로젝트 루트는 이 파일 위치에서 계산한다",
      os.path.isfile(os.path.join(paths.PROJECT, "Tools", "MacroEditor",
                                  "paths.py")))
check("실행기 위치가 프로젝트 안이다",
      paths.RUN_MACRO.startswith(paths.PROJECT))
_fake = os.path.abspath(__file__)          # 실제로 있는 아무 파일
check("설정에 적은 Java 가 가장 먼저다",
      paths.java({paths.JAVA_KEY: _fake}) == _fake)
check("설정에 적은 JAR 이 가장 먼저다",
      paths.ide_jar({paths.JAR_KEY: _fake}) == _fake)
check("없는 파일을 적어 두면 건너뛴다",
      paths.java({paths.JAVA_KEY: _fake + ".none"}) != _fake + ".none")

_real_java, _real_jar = paths.java_candidates, paths.jar_candidates
try:
    paths.java_candidates = lambda config=None: []
    paths.jar_candidates = lambda config=None: []
    _res = envcheck.run_checks({}, probe_java=False)
    _bad = [r["key"] for r in envcheck.problems(_res)]
    check("Java 와 OculiX 가 없으면 실행 불가로 본다",
          "java" in _bad and "jar" in _bad, "%r" % (_bad,))
    check("없을 때 무엇을 할지 알려 준다",
          all(r["hint"] for r in envcheck.problems(_res)))
    check("요약이 오류로 표시된다", envcheck.summary(_res)[1] == "err")
finally:
    paths.java_candidates, paths.jar_candidates = _real_java, _real_jar
_res = envcheck.run_checks({paths.JAVA_KEY: _fake, paths.JAR_KEY: _fake},
                           probe_java=False)
check("둘 다 있으면 실행을 막지 않는다",
      not [r for r in envcheck.problems(_res) if r["key"] in ("java", "jar")])
check("점검 항목마다 상태가 있다",
      all(r["status"] in (envcheck.OK, envcheck.WARN, envcheck.ERR,
                          envcheck.INFO) for r in _res))


# ------------------------------------------------ 편집기 공용 모듈 (화면 없음)
# 예전 guitest 에 있던 것 가운데 화면과 무관한 검사. tkinter 편집기와 guitest 를
# 지울 때 옮겼다 (2026-11-12). 화면 쪽은 MacroEditor\qttest.py 가 본다.

section(u"입력 노드의 대상 검사")

# 대상을 하나도 주지 않은 클릭/휠은 '현재 커서 위치에서 실행'이라 오류가
# 아니다. 다만 의도한 경우가 드무니 경고로 알린다. 드래그는 그런 기본값이
# 없으므로 오류다 - 오류는 실행 자체를 막는다.
_cases = [
    {"id": "c1", "type": "click"},
    {"id": "c2", "type": "click", "point": [10, 20]},
    {"id": "w1", "type": "wheel"},
    {"id": "w2", "type": "wheel", "image": "a.png"},
    {"id": "d1", "type": "drag"},
    {"id": "d2", "type": "drag", "from": {"point": [1, 2]}},
    {"id": "d3", "type": "drag", "from": {"point": [1, 2]}, "to": {"image": "b.png"}},
    {"id": "m1", "type": "mouseDown"},
    {"id": "k1", "type": "key", "key": "ENTER"},
]
_cautions = []
_errors = graph_model.validate_node_params(_cases, _cautions)
_err_text = u" | ".join(_errors)
_note_text = u" | ".join(_cautions)
check(u"대상 없는 클릭은 오류가 아니다", u"c1(click)" not in _err_text, _err_text)
check(u"대상 없는 클릭은 경고로 알린다", u"c1(click)" in _note_text, _note_text)
check(u"대상 없는 휠도 경고로 알린다", u"w1(wheel)" in _note_text, _note_text)
check(u"대상을 준 클릭은 조용하다",
      u"c2(click)" not in _note_text and u"c2(click)" not in _err_text)
check(u"대상을 준 휠도 조용하다",
      u"w2(wheel)" not in _note_text and u"w2(wheel)" not in _err_text)
check(u"드래그는 두 지점이 없으면 오류", _err_text.count(u"d1(drag)") == 2, _err_text)
check(u"드래그 한쪽만 있어도 오류", u"d2(drag)" in _err_text, _err_text)
check(u"양쪽을 준 드래그는 통과",
      u"d3(drag)" not in _err_text and u"d3(drag)" not in _note_text)
check(u"mouseDown/key 는 원래 대상이 없어 조용하다",
      u"m1(" not in _err_text + _note_text and u"k1(" not in _err_text + _note_text)
_g = graph_model.Graph(graph_model.blank(u"대상 검사"))
_only_click = _g.add_node({"type": "click"}, 0, 0)
_g.entry = _only_click["id"]
_e, _w = _g.validate()
check(u"대상 없는 클릭만으로도 실행 가능한 그래프", not _e, u"%r" % (_e,))
check(u"그 경고가 warnings 로 올라온다",
      any(u"현재 커서 위치" in x for x in _w), u"%r" % (_w,))
# 트리 형식에도 같은 규칙이 따로 적혀 있다. 둘이 어긋나면 형식을 바꿨을 때
# 검사 결과가 달라진다.
_tree = model.Macro()
for _s in ({"type": "click"}, {"type": "wheel"}, {"type": "drag"},
           {"type": "click", "point": [1, 2]}, {"type": "mouseDown"}):
    _tree.append(None, None, dict(_s))
_tree_notes = []
_tree_errors = _tree.validate(_tree_notes)
check(u"트리 형식도 대상 없는 클릭을 오류로 보지 않는다",
      not any(u"click" in e for e in _tree_errors), u"%r" % (_tree_errors,))
check(u"트리 형식도 같은 경고를 낸다",
      sum(1 for x in _tree_notes if u"현재 커서 위치" in x) == 2, u"%r" % (_tree_notes,))
check(u"트리 형식도 드래그는 오류",
      sum(1 for e in _tree_errors if u"drag" in e) == 2, u"%r" % (_tree_errors,))
check(u"cautions 를 안 넘겨도 터지지 않는다", _tree.validate() is not None)


section(u"핀 타입, 시작 노드 오지정")

check(u"출력 핀 타입 조회", graph_model.pin_type("if", "true") == "exec")
check(u"입력 핀 타입 조회", graph_model.input_pin_type("log") == "exec")
check(u"타입 표시 이름", graph_model.pin_type_label("exec") == u"Exec")
check(u"타입 색 정의됨", graph_model.pin_type_color("exec").startswith("#"))
_g = graph_model.Graph(graph_model.blank(u"시작 잘못"))
_a = _g.add_node({"type": "log", "message": "a"}, 0, 0)      # 첫 노드라 entry 가 됨
_b = _g.add_node({"type": "log", "message": "b"}, 200, 0)
_c = _g.add_node({"type": "log", "message": "c"}, 400, 0)
_g.connect(_c["id"], "next", _b["id"])
_g.connect(_b["id"], "next", _a["id"])                        # 흐름은 c -> b -> a
_errors, _warnings = _g.validate()
check(u"시작 노드가 연결을 받으면 경고",
      any(u"실제 시작은" in w for w in _warnings), u"%r" % (_warnings,))
check(u"올바른 시작 후보를 짚어줌",
      any(_c["id"] in w for w in _warnings if u"실제 시작은" in w))
_g.entry = _c["id"]
_errors, _warnings = _g.validate()
check(u"시작 노드를 고치면 경고 사라짐",
      not any(u"실제 시작은" in w for w in _warnings), u"%r" % (_warnings,))
check(u"정상 그래프에 오류 없음", _errors == [], u"%r" % (_errors,))


section(u"조건 목록과 멈춤 확인")

_st_names = [f["name"] for f in schema.fields_for("click")]
check(u"클릭 계열에 '멈춤 확인' 칸이 있다",
      all("settleFor" in [f["name"] for f in schema.fields_for(_t)]
          for _t in ("click", "doubleClick", "rightClick", "hover")),
      u"%r" % (_st_names,))
_g = graph_model.Graph(graph_model.blank(u"조건 목록"))
_n_all = _g.add_node({"type": "if", "condition": {"type": "all", "conditions": [
    {"type": "imageExists", "image": "a.png"},
    {"type": "imageMissing", "image": "b.png"},
    {"type": "textExists", "text": u"확인"}]}}, 40, 40)
check(u"AND 요약이 세 조건을 모두 보여 준다",
      schema.describe_condition(_n_all["condition"])
      == u"(a.png 있으면 AND b.png 없으면 AND 글자 \"확인\" 보이면)",
      schema.describe_condition(_n_all["condition"]))
# 실제로 났던 사고: 종류 없는 조건이 목록에 들어가 'unknown condition type: None'
# 으로 실행 중에 죽었다. 검사가 실행 전에 잡아야 한다.
_n_all["condition"]["conditions"].append({"image": "c.png"})
_errs, _warns = _g.validate()
check(u"종류 없는 조건을 검사가 잡는다",
      any(u"조건의 종류가 잘못됐습니다" in e for e in _errs), u"%r" % (_errs,))
_n_all["condition"]["conditions"].pop()
_errs, _warns = _g.validate()
check(u"멀쩡한 조건은 잡지 않는다",
      not any(u"조건의 종류" in e for e in _errs), u"%r" % (_errs,))
check(u"엔진과 편집기의 조건 종류가 일치한다",
      set(schema.CONDITION_TYPES.keys()) == set(graph_model.CONDITION_TYPES),
      u"%r" % (sorted(set(schema.CONDITION_TYPES.keys())
                      ^ set(graph_model.CONDITION_TYPES)),))


section(u"키 이름 (keynames)")

import keynames  # noqa: E402

check(u"키 목록이 60개이고 겹치지 않음",
      len(keynames.ALL_KEYS) == 60 and len(set(keynames.ALL_KEYS)) == 60)
check(u"내부값이 섞이지 않음",
      not ({"cMax", "cMin", "keyboardUS"} & set(keynames.ALL_KEYS)))
# OculiX 4.0.0 에서 실제로 뽑은 60개 (Scripts\Tests\KeyProbe.sikuli)
_verified = set("""ADD ALT ALTGR BACKSPACE CAPS_LOCK CMD CONTEXT CTRL DECIMAL
DELETE DIVIDE DOWN END ENTER ESC F1 F10 F11 F12 F13 F14 F15 F2 F3 F4 F5 F6 F7
F8 F9 HOME INSERT LEFT META MINUS MULTIPLY NEXT NUM0 NUM1 NUM2 NUM3 NUM4 NUM5
NUM6 NUM7 NUM8 NUM9 NUM_LOCK PAGE_DOWN PAGE_UP PAUSE PRINTSCREEN RIGHT
SCROLL_LOCK SEPARATOR SHIFT SPACE TAB UP WIN""".split())
check(u"OculiX 실측 상수와 일치", set(keynames.ALL_KEYS) == _verified,
      u"차이: %r" % (set(keynames.ALL_KEYS) ^ _verified,))
check(u"조합 표시", keynames.describe("ENTER", ["CTRL", "SHIFT"])
      == u"Ctrl + Shift + Enter", keynames.describe("ENTER", ["CTRL", "SHIFT"]))
check(u"키만 있을 때 / 비었을 때",
      keynames.describe("F5", []) == u"F5"
      and keynames.describe("", []) == u"(지정 안 됨)")
check(u"수정키는 Win 하나만 노출 (CMD/META 동일값)",
      [m for m, _l in keynames.MODIFIERS] == ["CTRL", "SHIFT", "ALT", "META"])
check(u"key 필드 타입이 keycombo",
      [f["type"] for f in schema.fields_for("key")] == ["keycombo"])
check(u"요약에 조합이 보임",
      u"CTRL + ENTER" in schema.summarize(
          {"type": "key", "key": "ENTER", "modifiers": ["CTRL"]}))


section(u"노드 꾸러미 (복사/붙여넣기)")

import nodeclip  # noqa: E402

check(u"아무 글자나 꾸러미로 읽지 않는다", nodeclip.loads(u"그냥 글자") is None)
check(u"다른 JSON 도 거른다",
      nodeclip.loads(json.dumps({"nodes": [{"type": "log"}]})) is None)


section(u"편집기 설정 파일")

# 사용자의 layout.json 을 읽지도 쓰지도 않는다. 경로를 임시 파일로 돌린 뒤 쓴다.
import settings as editor_settings  # noqa: E402

_cfg_tmp = tempfile.mkdtemp(prefix="cfg_")
_saved_path = editor_settings.PATH
editor_settings.PATH = os.path.join(_cfg_tmp, "layout.json")
try:
    _sample = {"qt_geometry": "AAAA", "expanded": [u"Common"], "last_macro": None}
    check(u"저장 성공", editor_settings.save(_sample) is True)
    _loaded = editor_settings.load()
    check(u"저장 -> 로드 왕복", _loaded.get("qt_geometry") == "AAAA"
          and _loaded["expanded"] == [u"Common"], u"%r" % (_loaded,))
    with open(editor_settings.PATH, "wb") as _f:
        _f.write(b"{ broken")
    check(u"깨진 설정 파일은 기본값으로", isinstance(editor_settings.load(), dict))
    # 메모장이나 PowerShell Out-File 로 손대면 BOM 이 붙는다.
    # 그걸 못 읽으면 설정이 말없이 초기화된다.
    with open(editor_settings.PATH, "wb") as _f:
        _f.write(b"\xef\xbb\xbf" + json.dumps(
            {"qt_geometry": "BBBB"}, ensure_ascii=False).encode("utf-8"))
    check(u"BOM 이 붙은 설정도 읽음",
          editor_settings.load().get("qt_geometry") == "BBBB")
finally:
    editor_settings.PATH = _saved_path
    shutil.rmtree(_cfg_tmp, ignore_errors=True)
check(u"설정 파일은 layout.json", _saved_path.endswith("layout.json"))


section(u"이어서 실행 기록 (runner)")

import runner  # noqa: E402

_rs_tmp = tempfile.mkdtemp(prefix="resume_")
_saved_resume = runner.RESUME_FILE
runner.RESUME_FILE = os.path.join(_rs_tmp, "resume.json")   # 사용자의 기록을 지키려고
_rs_json = os.path.join(_rs_tmp, "Macros", "Resume", "macro.json")
_other_json = os.path.join(_rs_tmp, "Macros", "Other", "macro.json")
# 부모 반복 > 하위 호출 > 하위 안의 반복 > 실패 노드. 실제 기록과 같은 모양.
_NESTED = [
    {"macro": u"MBM_Daily", "node": "L", "enter": "loop", "mode": "forEach", "done": 1},
    {"macro": u"MBM_Daily", "node": "n5", "enter": "call", "ref": "./Core_Daily_HomeWork"},
    {"macro": u"Core_Daily_HomeWork", "node": "n7", "enter": "loop", "mode": "times",
     "done": 2},
    {"macro": u"Core_Daily_HomeWork", "node": "n3", "enter": "call", "ref": "./NPC_Rona"},
    {"macro": u"NPC_Rona", "node": "n12", "enter": None},
]


def _write_resume(macro_path, failed=True):
    with open(runner.RESUME_FILE, "w", encoding="utf-8") as _f:
        _f.write(json.dumps({"macro": macro_path, "savedAt": "2026-10-06 09:51:52",
                             "reason": u"단계 실패", "failedName": u"나침반 대기",
                             "failedAt": _NESTED if failed else None},
                            ensure_ascii=False))


try:
    check(u"기록이 없으면 None", runner.read_resume(_rs_json) is None)
    _write_resume(_rs_json)
    _where = runner.describe_resume(runner.read_resume(_rs_json))
    check(u"여러 겹 반복의 회차가 모두 보인다",
          u"MBM_Daily 반복(L) 2회째" in _where
          and u"Core_Daily_HomeWork 반복(n7) 3회째" in _where, _where)
    check(u"호출 사슬과 실패 노드가 순서대로 보인다",
          _where.index(u"./Core_Daily_HomeWork") < _where.index(u"./NPC_Rona")
          < _where.index(u"나침반 대기 (n12)"), _where)
    check(u"다른 매크로의 기록은 돌려주지 않는다", runner.read_resume(_other_json) is None)
    _write_resume(_rs_json, failed=False)
    check(u"실패 위치가 없는 기록은 쓸 수 없다", runner.read_resume(_rs_json) is None)
    _write_resume(_rs_json)
    runner.clear_resume()
    check(u"지우면 사라진다", not os.path.exists(runner.RESUME_FILE))
    check(u"체크포인트 속성은 더 이상 없다 (실패한 노드 기준으로 바뀜)",
          not any(f["name"] == "checkpoint" for f in schema.COMMON_FIELDS))
finally:
    runner.RESUME_FILE = _saved_resume
    shutil.rmtree(_rs_tmp, ignore_errors=True)


section(u"실행 로그 파일 (runlog)")

import runlog  # noqa: E402

_lg_tmp = tempfile.mkdtemp(prefix="runlog_")
_saved_log = (runlog.LOG_DIR, runlog.LATEST)
runlog.LOG_DIR = os.path.join(_lg_tmp, "Runs")
runlog.LATEST = os.path.join(runlog.LOG_DIR, "latest.log")
try:
    _log = runlog.start(os.path.join(_lg_tmp, "M", "macro.json"), u"아침/퀘스트:1",
                        start_node="n3", start_label=u"세 번째")
    _log.line(u"[1] 로그 출력 (n1)")
    _log.finish(1)
    _log.line(u"닫힌 뒤에는 적지 않는다")
    with open(_log.path, encoding="utf-8") as _f:
        _text = _f.read()
    check(u"머리말·출력·결과가 파일에 남는다",
          u"n3" in _text and u"[1] 로그 출력 (n1)" in _text and u"exit 1" in _text
          and u"닫힌 뒤" not in _text, _text[-200:])
    check(u"파일 이름에 쓸 수 없는 글자를 바꾼다",
          u"아침_퀘스트_1" in os.path.basename(_log.path), _log.path)
    with open(runlog.LATEST, encoding="utf-8") as _f:
        check(u"latest.log 는 마지막 실행의 사본", _f.read() == _text)
    for _i in range(runlog.KEEP + 5):
        with open(os.path.join(runlog.LOG_DIR, "20200101-%06d_old.log" % _i), "w") as _f:
            _f.write("x")
    runlog.prune()
    _left = [n for n in os.listdir(runlog.LOG_DIR) if runlog._STAMPED.match(n)]
    check(u"오래된 로그는 정리된다", len(_left) == runlog.KEEP, u"%d개" % len(_left))
    check(u"latest.log 는 정리 대상이 아니다", os.path.exists(runlog.LATEST))
finally:
    runlog.LOG_DIR, runlog.LATEST = _saved_log
    shutil.rmtree(_lg_tmp, ignore_errors=True)


section(u"실행 종료 알림 (notify)")

import notify  # noqa: E402

check(u"이 환경에서 알림을 띄울 수 있다", notify.available())
check(u"XML 특수문자를 막는다",
      notify._escape(u"a'b<c&d") == u"a&apos;b&lt;c&amp;d", notify._escape(u"a'b<c&d"))
check(u"줄바꿈을 한 줄로 줄인다", notify._escape(u"위\n아래") == u"위 아래")


section(u"전역 단축키 (hotkey)")

# 실제로 등록한다. F24(0x87) 는 키보드에 거의 없는 키라 다른 프로그램과 겹치지
# 않는다. 진짜 키를 누르는 대신 WM_HOTKEY 를 그 스레드로 보낸다.
import ctypes  # noqa: E402
import time  # noqa: E402

import hotkey  # noqa: E402

_pressed = []
_hk = hotkey.GlobalHotkey(0x87, lambda: _pressed.append(1), hotkey_id=74)
try:
    check(u"RegisterHotKey 로 등록된다", _hk.start(), u"%r" % (_hk.error,))
    check(u"두 번 시작해도 괜찮다", _hk.start())
    _other = hotkey.GlobalHotkey(0x87, lambda: None, hotkey_id=75)
    check(u"같은 키를 또 등록하면 실패로 돌려준다", _other.start() is False,
          u"%r" % (_other.error,))
    check(u"실패 이유가 사람이 읽을 문장이다",
          u"다른 프로그램" in (_other.error or u""), u"%r" % (_other.error,))
    _other.stop()
    ctypes.windll.user32.PostThreadMessageW(_hk._thread_id, 0x0312, 74, 0)
    for _i in range(40):
        if _pressed:
            break
        time.sleep(0.05)
    check(u"WM_HOTKEY 를 받으면 콜백이 불린다", _pressed == [1], u"%r" % (_pressed,))
finally:
    _hk.stop()
check(u"해제하면 등록 상태가 풀린다", not _hk.active)
_again = hotkey.GlobalHotkey(0x87, lambda: None, hotkey_id=76)
check(u"해제한 키는 다시 등록할 수 있다", _again.start(), u"%r" % (_again.error,))
_again.stop()
_again.stop()
check(u"해제를 두 번 불러도 괜찮다", not _again.active)


section(u"함께 배포하는 예제 (Examples)")

# 처음 받은 사람이 F5 를 눌러 보는 매크로다. 입력을 보내면 그 사람의 화면을 누른다.
_ex_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..",
                        "Examples")
_ex_found = 0
for _ex_name in sorted(os.listdir(_ex_root)):
    _ex_path = os.path.join(_ex_root, _ex_name, "macro.json")
    if not os.path.isfile(_ex_path):
        continue
    _ex_found += 1
    with open(_ex_path, encoding="utf-8") as _f:
        _ex_graph = graph_model.Graph(json.load(_f))
    check(u"%s: 검사를 통과한다" % _ex_name, _ex_graph.validate() == ([], []),
          u"%r" % (_ex_graph.validate(),))
    _ex_inputs = [n["type"] for n in _ex_graph.nodes
                  if n["type"] not in ("log", "wait", "if", "repeat", "break")]
    check(u"%s: 마우스·키보드 입력을 보내지 않는다" % _ex_name, not _ex_inputs,
          u"%r" % (_ex_inputs,))
check(u"예제가 하나 이상 있다", _ex_found >= 1)


# --------------------------------------------------------------- 결과

print("")
print("=" * 60)
print("passed %d / %d" % (len(PASS), len(PASS) + len(FAIL)))
if FAIL:
    print("실패:")
    for name in FAIL:
        print("  - %s" % name)
    sys.exit(1)
print("SELFTEST_OK")
sys.exit(0)
