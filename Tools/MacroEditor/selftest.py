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
    "call", "run", "focusWindow", "moveWindow", "setVar", "return",
    "getVar",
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

section("저장된 창 위치 (모니터 구성이 바뀌었을 때)")

import screenutil

# 실제로 겪은 값. 왼쪽 모니터에 있던 창을 1920x1080 단일 모니터에서 열었다.
_one = [(0, 0, 1920, 1040)]
_text, _moved = screenutil.fit_geometry("1924x1041+-2065+-24", _one)
check("없는 모니터의 위치는 옮긴다", _moved, _text)
_m = re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)$", _text)
_w, _h, _x, _y = [int(v) for v in _m.groups()]
check("옮긴 창이 작업 영역 안에 들어온다",
      _x >= 0 and _y >= 0 and _x + _w <= 1920 and _y + _h + 32 <= 1040, _text)
check("크기는 화면에 맞게 줄인다", _w == 1920 and _h == 1008, _text)

_text, _moved = screenutil.fit_geometry("800x600+100+50", _one)
check("보이는 창은 그대로 둔다",
      _text == "800x600+100+50" and not _moved, _text)
_text, _moved = screenutil.fit_geometry("800x600+-300+50", _one)
check("일부가 밖이어도 제목 표시줄을 잡을 수 있으면 둔다", not _moved, _text)
_text, _moved = screenutil.fit_geometry("800x600+-750+50", _one)
check("제목 표시줄이 거의 안 보이면 옮긴다", _moved, _text)
_text, _moved = screenutil.fit_geometry("800x600+100+2000", _one)
check("세로로 벗어나도 옮긴다", _moved, _text)
_text, _moved = screenutil.fit_geometry("800x600+-20+-8", _one)
check("최대화에 가까운 음수 좌표는 옮기지 않는다", not _moved, _text)

_two = [(0, 0, 1920, 1040), (-2560, 0, 0, 1400)]
_text, _moved = screenutil.fit_geometry("1924x1041+-2065+-24", _two)
check("모니터가 그대로 있으면 왼쪽 음수 좌표도 그대로 둔다", not _moved, _text)
_off = [(0, 0, 1366, 728), (1366, 0, 3286, 1040)]
_text, _moved = screenutil.fit_geometry("900x700+-1500+10", _off)
check("주 모니터 기준으로 가운데에 놓는다",
      _text == "900x696+233+0", _text)

check("위치가 없는 값은 건드리지 않는다",
      screenutil.fit_geometry("1320x860", _one) == ("1320x860", False))
check("읽을 수 없는 값은 건드리지 않는다",
      screenutil.fit_geometry("망가진 값", _one) == (u"망가진 값", False))
check("모니터 정보를 못 얻으면 건드리지 않는다",
      screenutil.fit_geometry("800x600+-5000+0", [])
      == ("800x600+-5000+0", False))
_real = screenutil.work_areas()
check("실제 모니터의 작업 영역을 읽는다",
      len(_real) >= 1 and _real[0][2] > _real[0][0], "%r" % (_real,))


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


# --------------------------------------------------------------- 변수·출력·값 선

section("변수·출력·값 선 (graph_model)")

import copy as _copy


def _g(nodes, links=(), **extra):
    data = graph_model.blank(u"t")
    data["nodes"] = [dict(n) for n in nodes]
    data["links"] = [{"from": a, "pin": p, "to": b} for a, p, b in links]
    data["entry"] = nodes[0]["id"] if nodes else None
    data.update(extra)
    return data


def _errs(data, family=None, resolver=None):
    return graph_model.Graph(data).validate(family, resolver)


_VARS = [{"name": "count", "type": "int", "default": 2},
         {"name": "word", "type": "string"}]

_e, _w = _errs(_g([{"id": "n1", "type": "log", "message": "x"}]))
check("새 필드가 없는 매크로는 오류도 경고도 늘지 않는다", not _e and not _w,
      "%s %s" % (_e, _w))
check("기본값이 없으면 타입의 빈 값에서 시작한다",
      graph_model.initial_values({"variables": _VARS}, "variables")
      == {"count": 2, "word": u""})
check("읽을 수 있는 이름: 변수·입력·지역 변수·반복 변수",
      set(graph_model.readable_types(
          _g([{"id": "n1", "type": "repeat",
               "forEach": {"param": "i", "type": "int", "values": [1]}}],
             params=[{"name": "p", "type": "bool"}],
             locals=[{"name": "t", "type": "float"}]),
          {"variables": _VARS}).keys()) == {"count", "word", "p", "t", "i"})
check("값을 넣을 수 있는 이름: 변수와 지역 변수뿐",
      set(graph_model.writable_types(
          _g([], params=[{"name": "p", "type": "bool"}],
             locals=[{"name": "t", "type": "float"}]),
          {"variables": _VARS}).keys()) == {"count", "word", "t"})
check("정수 -> 실수만 자동으로 잇는다",
      graph_model.pin_compatible("int", "float")
      and not graph_model.pin_compatible("float", "int")
      and not graph_model.pin_compatible("string", "int"))
check("타입 색이 네 타입 모두에 있고 서로 다르다",
      len(set(graph_model.data_type_color(t)
              for t in graph_model.PARAM_TYPES)) == 4)

_e, _ = _errs(_g([{"id": "n1", "type": "setVar", "name": "count", "value": 1}],
                 variables=[{"name": "mine", "type": "int"}]),
              family={"variables": _VARS})
check("하위 매크로 파일의 변수 선언은 오류다",
      any(u"하위 매크로에는 변수를 선언할 수 없습니다" in m for m in _e), "%s" % _e)
_e, _ = _errs(_g([{"id": "n1", "type": "setVar", "name": "count", "value": 1}]),
              family={"variables": _VARS})
check("하위 매크로는 부모(family)의 변수에 값을 넣을 수 있다", not _e, "%s" % _e)
_e, _ = _errs(_g([{"id": "n1", "type": "log", "message": "x"}],
                 params=[{"name": "count", "type": "int", "default": 0}]),
              family={"variables": _VARS})
check("부모 변수와 하위 입력의 이름이 겹치면 오류다",
      any(u"함께 씁니다" in m for m in _e), "%s" % _e)
_e, _ = _errs(_g([{"id": "n1", "type": "setVar", "name": "word", "op": "add",
                   "value": "a"}], variables=_VARS))
check("문자열 변수에 더하기는 오류다",
      any(u"더하기는 숫자 변수에만" in m for m in _e), "%s" % _e)
_e, _ = _errs(_g([{"id": "n1", "type": "setVar", "name": "count",
                   "value": {"$param": "word"}}], variables=_VARS))
check("$이름 의 타입이 다르면 오류다",
      any(u"자리에 넣을 수 없습니다" in m for m in _e), "%s" % _e)
_e, _ = _errs(_g([{"id": "n1", "type": "return", "values": {"nope": 1}}],
                 outputs=[{"name": "found", "type": "bool"}]))
check("선언에 없는 출력을 돌려주면 오류다",
      any(u"이 매크로의 출력이 아닙니다" in m for m in _e), "%s" % _e)

_target = {"params": [{"name": "slot", "type": "int"}],
           "outputs": [{"name": "found", "type": "bool"}]}
_resolve = lambda ref: _target if ref == "T" else None
_e, _ = _errs(_g([{"id": "n1", "type": "call", "macro": "T",
                   "into": {"found": "count"}}], variables=_VARS),
              resolver=_resolve)
check("출력과 받을 변수의 타입이 다르면 오류다",
      any(u"타입이 다릅니다" in m for m in _e), "%s" % _e)
_e, _ = _errs(_g([{"id": "n1", "type": "call", "macro": "T",
                   "into": {"gone": "count"}}], variables=_VARS),
              resolver=_resolve)
check("대상에 없는 출력을 받으려 하면 오류다",
      any(u"출력이 없습니다" in m for m in _e), "%s" % _e)

_wired = _g([{"id": "n1", "type": "if",
              "condition": {"type": "paramCompare", "param": "count",
                            "op": "==", "value": 1}},
             {"id": "n2", "type": "call", "macro": "T"},
             {"id": "n3", "type": "setVar", "name": "count", "value": 0}],
            links=[("n1", "true", "n2"), ("n1", "false", "n3"),
                   ("n2", "next", "n3")],
            variables=_VARS + [{"name": "flag", "type": "bool"}],
            dataLinks=[{"from": "n2", "out": "found", "to": "n3",
                        "in": "value"}])
_e, _w = _errs(_wired, resolver=_resolve)
check("값 선의 타입이 다르면 오류다 (참/거짓 -> 정수)",
      any(u"타입이 다릅니다" in m for m in _e), "%s" % _e)
check("호출을 거치지 않고 닿는 값 선을 경고한다",
      any(u"그 호출을 거치지 않고도" in m for m in _w), "%s" % _w)
_straight = _copy.deepcopy(_wired)
_straight["links"] = [{"from": "n1", "pin": "true", "to": "n2"},
                      {"from": "n2", "pin": "next", "to": "n3"}]
check("호출을 반드시 거치면 경고하지 않는다",
      not graph_model.stale_reads(_straight))
check("고른 노드부터 실행: 그 노드가 호출 뒤면 값을 못 읽는다",
      len(graph_model.stale_reads(_straight, "n3")) == 1)

_off = _copy.deepcopy(_straight)
check("테스트 전제: 켜져 있으면 꺼 둔 노드 경고가 없다",
      not any(u"꺼 둔" in m for m in graph_model.validate_data(_off)[1]))
[n for n in _off["nodes"] if n["type"] == "call"][0]["enabled"] = False
check("꺼 둔 호출의 출력을 읽는 값 선을 경고한다",
      len([m for m in graph_model.validate_data(_off)[1] if u"꺼 둔" in m]) == 1,
      "%s" % (graph_model.validate_data(_off)[1],))
check("노드가 쓰는 값 이름을 모은다 (값 넣기, 호출, 조건, 돌려주기)",
      graph_model.node_value_names(
          {"type": "setVar", "name": "a", "value": {"$param": "b"}}) == ["a", "b"]
      and graph_model.node_value_names(
          {"type": "call", "args": {"x": {"$param": "c"}, "y": 1},
           "into": {"out": "d"}}) == ["c", "d"]
      and graph_model.node_value_names(
          {"type": "if", "condition": {"type": "not", "condition": {
              "type": "paramCompare", "param": "e", "op": "==", "value": 1}}})
      == ["e"]
      and graph_model.node_value_names(
          {"type": "return", "values": {"o": {"$param": "f"}, "p": 2}}) == ["f"]
      and graph_model.node_value_names({"type": "log", "message": "x"}) == [])

_g1 = graph_model.Graph(_g([{"id": "n1", "type": "log", "message": "x"},
                           {"id": "n2", "type": "log", "message": "y"}]))
_g1.connect_data("n1", "a", "n2", "b")
_g1.connect_data("n1", "c", "n2", "b")
check("입력 하나에는 값 선 하나 (새로 이으면 갈린다)",
      _g1.data.get("dataLinks") == [{"from": "n1", "out": "c", "to": "n2",
                                     "in": "b"}])
_g1.disconnect_data("n2", "b")
check("값 선을 다 지우면 빈 목록을 남기지 않는다",
      "dataLinks" not in _g1.data)
_g1.connect_data("n1", "a", "n2", "b")
_g1.remove_node("n1")
check("노드를 지우면 그 값 선도 지워진다", "dataLinks" not in _g1.data)
_g2 = graph_model.Graph(graph_model.blank(u"t"))
_g2.add_node({"id": "g1", "type": "getVar", "name": "count"}, 0, 0)
check("값 읽기 노드는 시작 노드가 되지 않는다", not _g2.entry)

_outs = [{"name": "found", "type": "bool"}]
check("출력이 있는데 돌려주기 없이 끝나는 길을 찾는다",
      graph_model.ends_without_return(
          _g([{"id": "n1", "type": "if", "condition": {}},
              {"id": "n2", "type": "return"},
              {"id": "n3", "type": "log", "message": "x"}],
             links=[("n1", "true", "n2"), ("n1", "false", "n3")],
             outputs=_outs)) == ["n3"])
check("모든 길이 돌려주기로 끝나면 없다",
      graph_model.ends_without_return(
          _g([{"id": "n1", "type": "log", "message": "x"},
              {"id": "n2", "type": "return"}],
             links=[("n1", "next", "n2")], outputs=_outs)) == [])
check("출력을 선언하지 않았으면 따지지 않는다",
      graph_model.ends_without_return(
          _g([{"id": "n1", "type": "log", "message": "x"}])) == [])
check("반복 본문 안에서 끊긴 자리는 끝이 아니다",
      graph_model.ends_without_return(
          _g([{"id": "n1", "type": "repeat", "times": 2},
              {"id": "n2", "type": "log", "message": "x"},
              {"id": "n3", "type": "return"}],
             links=[("n1", "body", "n2"), ("n1", "completed", "n3")],
             outputs=_outs)) == [])

check("꺼낼 수 있는 칸: 대기 시간, 글자, 로그, 반복 횟수, 제한시간",
      set(graph_model.pinnable("wait")) == {"seconds"}
      and set(graph_model.pinnable("type")) == {"text"}
      and set(graph_model.pinnable("log")) == {"message"}
      and set(graph_model.pinnable("repeat")) == {"times"}
      and set(graph_model.pinnable("waitImage")) == {"timeout"}
      and not graph_model.pinnable("call") and not graph_model.pinnable("click"))
check("꺼낼 수 있는 칸은 그 노드 스키마에 실제로 있는 칸이다",
      all(name in [f["name"] for f in schema.STEP_TYPES[ntype]["fields"]]
          for ntype in graph_model.PINNABLE
          for name in graph_model.PINNABLE[ntype]))
check("목록 밖의 칸을 값 핀으로 꺼내면 오류다",
      graph_model.validate_pins(_g([{"id": "n1", "type": "call",
                                     "pins": {"macro": "string"}}])) != [])
check("값 핀의 타입이 표와 다르면 오류다",
      graph_model.validate_pins(_g([{"id": "n1", "type": "wait",
                                     "pins": {"seconds": "string"}}])) != [])
check("범위를 벗어난 값을 알린다",
      graph_model.pin_range_problem("wait", "seconds", -1)
      and not graph_model.pin_range_problem("wait", "seconds", 0)
      and not graph_model.pin_range_problem("log", "message", u"x"))

check("트리 형식: 변수 선언과 값 노드를 막는다",
      len(graph_model.tree_data_problems(
          {"variables": _VARS, "steps": [{"type": "setVar"}]})) == 2)
check("트리 형식 하위 매크로가 부모 변수를 읽으면 막는다",
      len(graph_model.tree_data_problems(
          {"steps": [{"type": "if", "condition": {
              "type": "not", "condition": {"type": "paramCompare",
                                           "param": "count"}}}]},
          {"variables": _VARS})) == 1)
check("트리 형식: 자기 입력을 읽는 것은 그대로 된다",
      graph_model.tree_data_problems(
          {"params": [{"name": "count", "type": "int"}],
           "steps": [{"type": "if", "condition": {"type": "paramCompare",
                                                  "param": "count"}}]},
          {"variables": _VARS}) == [])

_plain = _g([{"id": "n1", "type": "call", "macro": "T", "args": {"slot": 1}}],
            params=[{"name": "p", "type": "int"}])
check("입력만 쓰는 매크로에는 requires 를 적지 않는다",
      "requires" not in graph_model.stamp_requires(_copy.deepcopy(_plain)))
for _label, _extra in (("변수 선언", {"variables": _VARS}),
                       ("출력 선언", {"outputs": _outs}),
                       ("값 선", {"dataLinks": [{"from": "a", "to": "b"}]})):
    _m = _copy.deepcopy(_plain)
    _m.update(_extra)
    check("requires 를 적는다: %s" % _label,
          graph_model.stamp_requires(_m).get("requires") == "variables")
_m = _copy.deepcopy(_plain)
_m["nodes"][0]["into"] = {"found": "x"}
check("requires 를 적는다: 출력 받기",
      graph_model.stamp_requires(_m).get("requires") == "variables")
_m["nodes"][0].pop("into")
check("쓰지 않게 되면 requires 를 지운다",
      "requires" not in graph_model.stamp_requires(_m))
check("모르는 requires 값은 검사 오류다",
      any(u"모르는 기능(warp)" in m
          for m in _errs(_g([{"id": "n1", "type": "log", "message": "x"}],
                            requires=["variables", "warp"]))[0]))

check("값 숨기기: secret 이 붙은 이름만",
      graph_model.secret_names(
          {"params": [{"name": "pw", "type": "string", "secret": True},
                      {"name": "id", "type": "string"}]},
          {"variables": [{"name": "token", "type": "string",
                          "secret": True}]}) == {"pw", "token"})

# 이름 바꾸기가 고치는 자리
_r = _g([{"id": "n1", "type": "if",
          "condition": {"type": "all", "conditions": [
              {"type": "paramCompare", "param": "count", "op": "==", "value": 1},
              {"type": "not", "condition": {"type": "paramCompare",
                                            "param": "count"}}]}},
         {"id": "n2", "type": "setVar", "name": "count",
          "value": {"$param": "count"}},
         {"id": "n3", "type": "getVar", "name": "count"},
         {"id": "n4", "type": "call", "macro": "T",
          "args": {"slot": {"$param": "count"}, "other": {"$param": "word"}},
          "into": {"found": "count"}},
         {"id": "n5", "type": "return", "values": {"found": {"$param": "count"}}},
         {"id": "n6", "type": "repeat",
          "while": {"type": "paramCompare", "param": "count"}}],
        variables=_copy.deepcopy(_VARS))
check("변수 이름 바꾸기: 조건·값 넣기·값 읽기·넘길 값·받는 변수·돌려주는 값",
      graph_model.rename_uses(_r, "count", "n") == 9, "")
check("다른 이름은 건드리지 않는다",
      _r["nodes"][3]["args"]["other"] == {"$param": "word"}
      and _r["nodes"][3]["into"] == {"found": "n"}
      and "count" not in json.dumps(_r["nodes"]))
check("선언 이름 바꾸기",
      graph_model.rename_decl(_r, "variables", "count", "n") == 1
      and graph_model.decl_names(_r, "variables") == ["n", "word"])

_c = _g([{"id": "n1", "type": "call", "macro": "T", "args": {"slot": 1},
          "into": {"found": "flag"}},
         {"id": "n2", "type": "call", "macro": "U", "args": {"slot": 2}},
         {"id": "g1", "type": "getVar", "name": "count"},
         {"id": "n3", "type": "setVar", "name": "flag", "value": False}],
        dataLinks=[{"from": "g1", "out": "value", "to": "n1", "in": "slot"},
                   {"from": "n1", "out": "found", "to": "n3", "in": "value"}])
_is_t = lambda ref: ref == "T"
check("호출하는 쪽의 입력 이름: 넘길 값과 값 선",
      graph_model.rename_call_io(_c, _is_t, "params", "slot", "index") == 2
      and _c["nodes"][0]["args"] == {"index": 1}
      and _c["dataLinks"][0]["in"] == "index")
check("다른 매크로를 부르는 호출은 건드리지 않는다",
      _c["nodes"][1]["args"] == {"slot": 2})
check("호출하는 쪽의 출력 이름: 받는 자리와 값 선",
      graph_model.rename_call_io(_c, _is_t, "outputs", "found", "ok") == 2
      and _c["nodes"][0]["into"] == {"ok": "flag"}
      and _c["dataLinks"][1]["out"] == "ok")
_o = _g([{"id": "g1", "type": "getVar", "name": "count"},
         {"id": "n1", "type": "return", "values": {"found": True}}],
        outputs=_copy.deepcopy(_outs),
        dataLinks=[{"from": "g1", "out": "value", "to": "n1", "in": "found"}])
check("출력을 선언한 쪽: 돌려주기 노드의 값과 값 선",
      graph_model.rename_output_uses(_o, "found", "ok") == 2
      and _o["nodes"][1]["values"] == {"ok": True}
      and _o["dataLinks"][0]["in"] == "ok")
# 지울 때: 호출하는 쪽에 걸려 있던 것을 치운다 (위에서 index / ok 로 바뀌어 있다)
check("치울 자리를 세기만 하고 고치지 않는다",
      graph_model.call_io_uses(_c, _is_t, "params", "index") == 2
      and _c["nodes"][0]["args"] == {"index": 1})
check("지워진 입력: 넘기던 값과 값 선을 치운다",
      graph_model.drop_call_io(_c, _is_t, "params", "index") == 2
      and _c["nodes"][0]["args"] == {} and len(_c["dataLinks"]) == 1
      and _c["nodes"][1]["args"] == {"slot": 2})
check("지워진 출력: 받던 자리와 값 선을 치우고 빈 목록을 남기지 않는다",
      graph_model.drop_call_io(_c, _is_t, "outputs", "ok") == 2
      and "into" not in _c["nodes"][0] and "dataLinks" not in _c)
check("없는 이름은 아무것도 건드리지 않는다",
      graph_model.drop_call_io(_c, _is_t, "params", "nope") == 0)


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
