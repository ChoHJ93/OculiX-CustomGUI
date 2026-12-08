# -*- coding: utf-8 -*-
"""변수·입력·출력·값 선 검증 - 실제 OculiX 로 돌려서 로그를 확인한다.

**입력을 보내지 않는다.** 쓰는 노드는 로그, 대기, 조건 분기, 반복, 호출과
값 노드(값 넣기, 값 읽기, 돌려주기)뿐이다. 감시 사례 하나가 화면의 작은
영역을 읽는다 (없는 이미지가 없는지 확인). 게임을 켜 둔 채로 돌려도 된다.

매크로는 임시 폴더에 만든다. `Macros\\` 를 읽지도 쓰지도 않는다.
`Logs\\resume.json` 은 돌리기 전 내용으로 되돌린다.

실행: python datatest.py
"""

import atexit
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(PROJECT, "Scripts", "Common"))

import graph_model

import paths

JAVA = paths.java()
JAR = paths.ide_jar()
if not JAVA or not JAR:
    print("Java / OculiX JAR not found: java=%r jar=%r" % (JAVA, JAR))
    sys.exit(2)
RUNNER = os.path.join(PROJECT, "Scripts", "Runner", "RunMacro.sikuli")

PASS = []
FAIL = []
WORK = tempfile.mkdtemp(prefix="datatest_")
MACROS = os.path.join(WORK, "Macros")

# 일부러 실패시키는 매크로가 있어서 엔진이 이 파일에 위치를 남긴다. 그대로 두면
# 사용자의 [이어서 실행] 기록이 테스트 매크로 것으로 바뀐다.
RESUME_FILE = os.path.join(PROJECT, "Logs", "resume.json")
SAVED_RESUME = None
if os.path.isfile(RESUME_FILE):
    with open(RESUME_FILE, "rb") as handle:
        SAVED_RESUME = handle.read()


def cleanup():
    if SAVED_RESUME is not None:
        with open(RESUME_FILE, "wb") as out:
            out.write(SAVED_RESUME)
    elif os.path.isfile(RESUME_FILE):
        os.remove(RESUME_FILE)
    shutil.rmtree(WORK, ignore_errors=True)


atexit.register(cleanup)


def check(name, condition, detail=""):
    (PASS if condition else FAIL).append(name)
    print(u"  [%s] %s" % ("PASS" if condition else "FAIL", name))
    if not condition and detail:
        print(u"         %s" % detail.replace(u"\n", u"\n         "))


def section(title):
    print(u"\n=== %s ===" % title)


def build(name, nodes, links=None, **extra):
    """노드와 실행 선으로 그래프 매크로를 만든다.

    nodes 는 id 가 든 dict 목록. links 를 주지 않으면 적힌 순서대로 '다음' 으로
    잇는다 (값 읽기 노드는 건너뛴다). links 는 (from, pin, to) 목록.
    """
    data = graph_model.blank(name)
    data["settings"]["maxSeconds"] = 60
    graph = graph_model.Graph(data)
    for index, node in enumerate(nodes):
        graph.add_node(dict(node), 0, index * 100)
    if links is None:
        chain = [n["id"] for n in nodes if n.get("type") != "getVar"]
        links = [(a, "next", b) for a, b in zip(chain, chain[1:])]
    for source, pin, target in links:
        graph.connect(source, pin, target)
    data["entry"] = [n["id"] for n in nodes if n.get("type") != "getVar"][0]
    data.update(extra)
    return data


def save(ref, data):
    """`Macros` 아래 ref 자리에 저장한다. 'P/Sub' 는 P 의 하위 매크로."""
    folder = os.path.join(MACROS, *ref.split("/"))
    if not os.path.isdir(folder):
        os.makedirs(folder)
    path = os.path.join(folder, "macro.json")
    with open(path, "wb") as out:
        out.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))
    return path


def run(path, args=()):
    """(종료 코드, 출력 전체) 를 준다."""
    command = [JAVA, "-Dfile.encoding=UTF-8", "-Dsun.stdout.encoding=UTF-8",
               "-jar", JAR, "-r", RUNNER, "-c", "--", path] + list(args)
    done = subprocess.run(command, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, cwd=WORK, timeout=180,
                          creationflags=0x08000000)
    return done.returncode, done.stdout.decode("utf-8", "replace")


def tail(text, lines=25):
    return u"\n".join(text.splitlines()[-lines:])


def write_png(path, width=40, height=40):
    """화면과 겹칠 리 없는 무늬의 PNG."""
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            value = (x * 2654435761 ^ y * 40503) & 0xFFFFFF
            rows.extend(((value >> 16) & 255, (value >> 8) & 255, value & 255))

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    with open(path, "wb") as out:
        out.write(b"\x89PNG\r\n\x1a\n"
                  + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height,
                                               8, 2, 0, 0, 0))
                  + chunk(b"IDAT", zlib.compress(bytes(rows)))
                  + chunk(b"IEND", b""))


def log(node_id, message):
    return {"id": node_id, "type": "log", "message": message}


def compare(name, op, value):
    return {"type": "paramCompare", "param": name, "op": op, "value": value}


def ref(name):
    return {"$param": name}


# =====================================================================
section(u"1. 새 필드가 없는 매크로는 예전과 같이 돈다")

save("Plain/Step", build(u"Step", [
    {"id": "n1", "type": "if", "condition": compare("n", ">=", 2)},
    log("n2", u"BIG"),
    log("n3", u"SMALL"),
], links=[("n1", "true", "n2"), ("n1", "false", "n3")],
    params=[{"name": "n", "type": "int", "default": 0}]))
path = save("Plain", build(u"Plain", [
    log("n1", u"START"),
    {"id": "n2", "type": "wait", "seconds": 0.1},
    {"id": "n3", "type": "repeat",
     "forEach": {"param": "i", "type": "int", "values": [1, 2]}},
    {"id": "n4", "type": "call", "macro": "./Step", "args": {"n": ref("i")}},
    log("n5", u"END"),
], links=[("n1", "next", "n2"), ("n2", "next", "n3"), ("n3", "body", "n4"),
          ("n3", "completed", "n5")]))
code, out = run(path)
check(u"끝까지 돈다", code == 0, tail(out))
order = [out.find(word) for word in (u"START", u"SMALL", u"BIG", u"END")]
check(u"로그 순서가 START, SMALL, BIG, END 다",
      -1 not in order and order == sorted(order), tail(out))
check(u"변수 관련 줄이 로그에 없다",
      u"값 받음" not in out and u"받은 출력" not in out
      and u"돌려줌" not in out and u"단독 실행" not in out,
      tail(out))
with open(path, "rb") as handle:
    saved = json.loads(handle.read().decode("utf-8"))
check(u"매크로 파일에 새 필드가 생기지 않았다",
      not [k for k in ("variables", "outputs", "locals", "dataLinks",
                       "requires") if k in saved])


# =====================================================================
section(u"2. 변수: 넣기, 더하기, 조건에서 읽기, 하위 매크로와 함께 쓰기")

save("Fam/Bump", build(u"Bump", [
    {"id": "n1", "type": "if", "condition": compare("count", "==", 5)},
    {"id": "n2", "type": "setVar", "name": "count", "op": "add", "value": 10},
    log("n3", u"SUB_DID_NOT_SEE_5"),
], links=[("n1", "true", "n2"), ("n1", "false", "n3")]))
path = save("Fam", build(u"Fam", [
    {"id": "n1", "type": "setVar", "name": "count", "value": 3},
    {"id": "n2", "type": "setVar", "name": "count", "op": "add", "value": 2},
    {"id": "n3", "type": "setVar", "name": "ratio", "op": "add", "value": -0.5},
    {"id": "n4", "type": "call", "macro": "./Bump"},
    {"id": "n5", "type": "if", "condition": compare("count", "==", 15)},
    log("n6", u"PARENT_SEES_15"),
    {"id": "n7", "type": "setVar", "name": "label", "value": ref("word")},
], links=[("n1", "next", "n2"), ("n2", "next", "n3"), ("n3", "next", "n4"),
          ("n4", "next", "n5"), ("n5", "true", "n6"), ("n6", "next", "n7")],
    variables=[{"name": "count", "type": "int", "default": 2},
               {"name": "ratio", "type": "float"},
               {"name": "label", "type": "string"}],
    params=[{"name": "word", "type": "string", "default": u"안녕"}]))
code, out = run(path)
check(u"끝까지 돈다", code == 0, tail(out))
check(u"기본값에서 시작해 넣는다 (2 -> 3)", u"count: 2 -> 3" in out, tail(out))
check(u"더하기 (3 -> 5)", u"count: 3 -> 5" in out, tail(out))
check(u"기본값 없는 실수는 0.0 에서 시작하고 음수를 더하면 뺀다",
      u"ratio: 0.0 -> -0.5" in out, tail(out))
check(u"하위 매크로가 부모의 변수를 읽고 바꾼다",
      u"count: 5 -> 15" in out and u"SUB_DID_NOT_SEE_5" not in out, tail(out))
check(u"하위가 바꾼 값을 부모가 읽는다", u"PARENT_SEES_15" in out, tail(out))
check(u"입력을 $이름 으로 변수에 넣는다", u'label: "" -> "안녕"' in out, tail(out))

sub = os.path.join(MACROS, "Fam", "Bump", "macro.json")
code, out = run(sub)
check(u"하위 매크로 단독 실행: 부모 변수가 기본값에서 시작한다고 알린다",
      u"단독 실행 - 부모의 변수는 기본값에서 시작합니다" in out
      and u"SUB_DID_NOT_SEE_5" in out, tail(out))


# =====================================================================
section(u"3. 출력: 돌려주기, 변수에 받기, 지역 변수")

save("Out/Find", build(u"Find", [
    {"id": "n1", "type": "setVar", "name": "tries", "op": "add", "value": 1},
    {"id": "n2", "type": "repeat", "times": 3},
    {"id": "n3", "type": "return", "values": {"found": True}},
    log("n4", u"AFTER_RETURN"),
], links=[("n1", "next", "n2"), ("n2", "body", "n3"), ("n2", "completed", "n4")],
    params=[{"name": "slot", "type": "int", "default": 1}],
    outputs=[{"name": "found", "type": "bool"},
             {"name": "n", "type": "int", "default": 7}],
    locals=[{"name": "tries", "type": "int"}]))
save("Out/Quiet", build(u"Quiet", [log("n1", u"QUIET")],
                        outputs=[{"name": "n", "type": "int", "default": 4}]))
path = save("Out", build(u"Out", [
    {"id": "n1", "type": "call", "macro": "./Find", "args": {"slot": 2},
     "into": {"found": "flag", "n": "count"}},
    {"id": "n2", "type": "call", "macro": "./Find"},
    {"id": "n3", "type": "if", "condition": compare("flag", "==", True)},
    log("n4", u"FLAG_TRUE"),
    {"id": "n5", "type": "call", "macro": "./Quiet", "into": {"n": "count"}},
    {"id": "n6", "type": "return"},
    log("n7", u"AFTER_TOP_RETURN"),
], links=[("n1", "next", "n2"), ("n2", "next", "n3"), ("n3", "true", "n4"),
          ("n4", "next", "n5"), ("n5", "next", "n6")],
    variables=[{"name": "flag", "type": "bool"},
              {"name": "count", "type": "int"}]))
code, out = run(path)
check(u"끝까지 돈다", code == 0, tail(out))
check(u"돌려주기가 출력을 채운다 (적지 않은 출력은 기본값)",
      u"돌려줌: found=true, n=7" in out, tail(out))
check(u"돌려주기는 반복 안에서도 매크로를 끝낸다",
      u"AFTER_RETURN" not in out, tail(out))
check(u"출력을 변수에 받는다",
      u"flag = true" in out and u"count = 7" in out, tail(out))
check(u"지역 변수는 호출마다 새로 시작한다",
      out.count(u"tries: 0 -> 1") == 2, tail(out))
check(u"받은 변수를 조건에서 읽는다", u"FLAG_TRUE" in out, tail(out))
check(u"돌려주기 없이 끝나면 출력은 기본값이고 검사가 경고한다",
      u"count = 4" in out and u"돌려주기 노드를 거치지 않고" in out, tail(out))
check(u"최상위 매크로의 돌려주기는 '여기서 끝내기' 다",
      u"AFTER_TOP_RETURN" not in out, tail(out))


# =====================================================================
section(u"4. 값 선")

save("Wire/Echo", build(u"Echo", [
    {"id": "n1", "type": "return", "values": {"out": ref("x")}},
], params=[{"name": "x", "type": "int"}],
    outputs=[{"name": "out", "type": "int"}]))
save("Wire/Half", build(u"Half", [
    {"id": "n1", "type": "getVar", "name": "f"},
    {"id": "n2", "type": "return"},
], params=[{"name": "f", "type": "float"}],
    outputs=[{"name": "out", "type": "float"}],
    dataLinks=[{"from": "n1", "out": "value", "to": "n2", "in": "out"}]))
path = save("Wire", build(u"Wire", [
    {"id": "g1", "type": "getVar", "name": "count"},
    {"id": "n1", "type": "call", "macro": "./Echo", "args": {"x": 99}},
    {"id": "n2", "type": "call", "macro": "./Echo"},
    {"id": "n3", "type": "setVar", "name": "total", "op": "add", "value": 0},
    {"id": "n4", "type": "call", "macro": "./Half"},
    {"id": "n5", "type": "setVar", "name": "ratio", "value": 0},
], variables=[{"name": "count", "type": "int", "default": 6},
              {"name": "total", "type": "int", "default": 1},
              {"name": "ratio", "type": "float"}],
    dataLinks=[{"from": "g1", "out": "value", "to": "n1", "in": "x"},
               {"from": "n1", "out": "out", "to": "n2", "in": "x"},
               {"from": "n2", "out": "out", "to": "n3", "in": "value"},
               {"from": "n2", "out": "out", "to": "n4", "in": "f"},
               {"from": "n4", "out": "out", "to": "n5", "in": "value"}]))
code, out = run(path)
check(u"끝까지 돈다", code == 0, tail(out))
check(u"변수 -> 호출 입력 (선이 적어 둔 값보다 우선한다)",
      u"입력: x=6" in out and u"x=99" not in out, tail(out))
check(u"호출 출력 -> 다음 호출 입력", out.count(u"입력: x=6") == 2, tail(out))
check(u"호출 출력 -> 값 넣기 (더하기)", u"total: 1 -> 7" in out, tail(out))
check(u"정수 -> 실수는 자동으로 바뀐다",
      u"입력: f=6.0" in out and u"ratio: 0.0 -> 6.0" in out, tail(out))
check(u"입력을 값 읽기로 꺼내 돌려주기에 꽂는다",
      u"돌려줌: out=6.0" in out, tail(out))

bad = build(u"BadWire", [
    {"id": "g1", "type": "getVar", "name": "word"},
    {"id": "n1", "type": "setVar", "name": "count", "value": 0},
], variables=[{"name": "count", "type": "int"},
              {"name": "word", "type": "string"}],
    dataLinks=[{"from": "g1", "out": "value", "to": "n1", "in": "value"}])
code, out = run(save("BadWire", bad))
check(u"타입이 다른 값 선은 실행하지 않는다",
      code != 0 and u"타입이 다릅니다" in out
      and u"정의 오류로 실행하지 않음" in out, tail(out))


# =====================================================================
section(u"5. 값 오류")

save("Err/Give", build(u"Give", [{"id": "n1", "type": "return",
                                   "values": {"v": 5}}],
                       outputs=[{"name": "v", "type": "int"}]))


def stale(on_fail, with_pin):
    nodes = [
        {"id": "n1", "type": "if", "condition": compare("count", "==", 1)},
        {"id": "n2", "type": "call", "macro": "./Give"},
        {"id": "n3", "type": "setVar", "name": "count", "value": 0},
        log("n4", u"RECOVERED"),
        log("n5", u"WENT_ON"),
    ]
    if on_fail:
        nodes[2]["onFail"] = "continue"
    links = [("n1", "true", "n2"), ("n1", "false", "n3"), ("n2", "next", "n3"),
             ("n3", "next", "n5")]
    if with_pin:
        links.append(("n3", "fail", "n4"))
    return build(u"Err", nodes, links=links,
                 variables=[{"name": "count", "type": "int"}],
                 dataLinks=[{"from": "n2", "out": "v", "to": "n3",
                             "in": "value"}])


path = save("Err", stale(False, False))
code, out = run(path)
check(u"아직 돌지 않은 호출의 출력을 읽으면 값 오류로 멈춘다",
      code != 0 and u"값 오류" in out and u"아직" in out, tail(out))
check(u"검사가 그 값 선을 미리 경고한다",
      u"그 호출을 거치지 않고도" in out, tail(out))
code, out = run(save("Err", stale(True, False)))
check(u"값 오류는 '무시하고 계속' 으로 넘어가지 않는다",
      code != 0 and u"WENT_ON" not in out
      and u"'무시하고 계속' 으로 넘어가지 않습니다" in out, tail(out))
code, out = run(save("Err", stale(True, True)))
check(u"값 오류를 실패 핀으로는 받을 수 있다",
      code == 0 and u"RECOVERED" in out, tail(out))

# 다시 돌아 실패하면 앞서 성공한 결과도 지워진다
save("Wipe/Maybe", build(u"Maybe", [
    {"id": "n1", "type": "if", "condition": compare("x", "==", 2)},
    {"id": "n2", "type": "call", "macro": "./Nope"},
    {"id": "n3", "type": "return", "values": {"v": ref("x")}},
], links=[("n1", "true", "n2"), ("n1", "false", "n3")],
    params=[{"name": "x", "type": "int"}],
    outputs=[{"name": "v", "type": "int"}]))
path = save("Wipe", build(u"Wipe", [
    {"id": "n1", "type": "repeat",
     "forEach": {"param": "i", "type": "int", "values": [1, 2]}},
    {"id": "n2", "type": "call", "macro": "./Maybe", "args": {"x": ref("i")},
     "into": {"v": "kept"}, "onFail": "continue"},
    {"id": "n3", "type": "setVar", "name": "count", "value": 0},
    log("n4", u"READ_FAILED_OK"),
], links=[("n1", "body", "n2"), ("n1", "completed", "n3"),
          ("n3", "fail", "n4")],
    variables=[{"name": "count", "type": "int"},
               {"name": "kept", "type": "int"}],
    dataLinks=[{"from": "n2", "out": "v", "to": "n3", "in": "value"}]))
code, out = run(path)
check(u"실패한 호출은 받을 변수를 그대로 두고 알린다",
      u"kept = 1" in out and u"kept = 2" not in out
      and u"실패해서 출력을 받지 못했습니다" in out, tail(out))
check(u"호출이 다시 돌아 실패하면 앞서 받은 출력도 읽을 수 없다",
      code == 0 and u"READ_FAILED_OK" in out, tail(out))


# =====================================================================
section(u"6. 다른 가족의 변수는 들어올 때마다 기본값에서 시작한다")

save("Counter/Inc", build(u"Inc", [
    {"id": "n1", "type": "setVar", "name": "c", "op": "add", "value": 1}]))
save("Counter", build(u"Counter", [
    {"id": "n1", "type": "setVar", "name": "c", "op": "add", "value": 1},
    {"id": "n2", "type": "call", "macro": "./Inc"},
], variables=[{"name": "c", "type": "int"}]))
path = save("Twice", build(u"Twice", [
    {"id": "n1", "type": "call", "macro": "Counter"},
    {"id": "n2", "type": "call", "macro": "Counter"},
]))
code, out = run(path)
check(u"두 번 불러도 매번 0 에서 시작한다",
      code == 0 and out.count(u"c: 0 -> 1") == 2
      and out.count(u"c: 1 -> 2") == 2, tail(out))
code, out = run(os.path.join(MACROS, "Counter", "macro.json"))
check(u"혼자 돌릴 때와 같다",
      out.count(u"c: 0 -> 1") == 1 and out.count(u"c: 1 -> 2") == 1, tail(out))


# =====================================================================
section(u"7. 막아야 하는 것")

save("Guard/HasVars", build(u"HasVars", [log("n1", u"SHOULD_NOT_RUN_1")],
                            variables=[{"name": "mine", "type": "int"}]))
save("Guard/Tree", {"name": u"Tree", "version": 1, "steps": [
    {"type": "if", "condition": compare("count", "==", 0),
     "then": [{"type": "log", "message": u"SHOULD_NOT_RUN_2"}]}]})
save("Future", build(u"Future", [log("n1", u"SHOULD_NOT_RUN_3")],
                     requires="teleport"))
path = save("Guard", build(u"Guard", [
    {"id": "n1", "type": "call", "macro": "./HasVars", "onFail": "continue"},
    {"id": "n2", "type": "call", "macro": "./Tree", "onFail": "continue"},
    {"id": "n3", "type": "call", "macro": "Future", "onFail": "continue"},
    log("n4", u"GUARD_DONE"),
], variables=[{"name": "count", "type": "int"}]))
code, out = run(path)
check(u"하위 매크로 파일의 변수 선언은 호출을 실패시킨다",
      u"SHOULD_NOT_RUN_1" not in out and u"부모 매크로에만 선언" in out,
      tail(out, 40))
check(u"트리 형식 하위 매크로가 부모 변수를 읽으려 하면 실패한다",
      u"SHOULD_NOT_RUN_2" not in out and u"그래프로 변환하세요" in out,
      tail(out, 40))
check(u"모르는 requires 값을 가진 매크로는 실행하지 않는다",
      u"SHOULD_NOT_RUN_3" not in out and u"모르는 기능(teleport)" in out,
      tail(out, 40))
check(u"세 호출 모두 실패로 처리되고 흐름은 이어진다",
      code == 0 and u"GUARD_DONE" in out, tail(out, 40))

for title, data, needle in (
    (u"입력에는 값을 넣을 수 없다",
     build(u"X", [{"id": "n1", "type": "setVar", "name": "p", "value": 1}],
           params=[{"name": "p", "type": "int", "default": 0}]),
     u"입력이나 반복 변수라 값을 넣을 수 없습니다"),
    (u"변수와 입력의 이름이 겹치면 실행하지 않는다",
     build(u"X", [log("n1", u"x")],
           variables=[{"name": "p", "type": "int"}],
           params=[{"name": "p", "type": "int", "default": 0}]),
     u"함께 씁니다"),
    (u"꺼낼 수 없는 칸의 값 핀은 실행하지 않는다",
     build(u"X", [{"id": "n1", "type": "call", "macro": "Counter",
                   "pins": {"macro": "string"}}]),
     u"값 핀으로 꺼낼 수 없습니다"),
    (u"$이름 의 타입이 다르면 실행하지 않는다",
     build(u"X", [{"id": "n1", "type": "setVar", "name": "n",
                   "value": ref("s")}],
           variables=[{"name": "n", "type": "int"},
                      {"name": "s", "type": "string"}]),
     u"자리에 넣을 수 없습니다"),
    (u"값 읽기 노드에 실행 선을 이으면 실행하지 않는다",
     build(u"X", [log("n1", u"x"), {"id": "g1", "type": "getVar", "name": "n"}],
           links=[("n1", "next", "g1")],
           variables=[{"name": "n", "type": "int"}]),
     u"실행 선을 이을 수"),
):
    code, out = run(save("Reject", data))
    check(title, code != 0 and needle in out
          and u"정의 오류로 실행하지 않음" in out, tail(out))

tree = {"name": u"TreeVars", "version": 1,
        "variables": [{"name": "n", "type": "int"}],
        "steps": [{"type": "log", "message": u"SHOULD_NOT_RUN_4"}]}
code, out = run(save("TreeVars", tree))
check(u"트리 형식 매크로의 변수 선언은 실행하지 않는다",
      code != 0 and u"SHOULD_NOT_RUN_4" not in out
      and u"트리 형식 매크로에는" in out, tail(out))


# =====================================================================
section(u"8. 일반 노드의 칸에 값 꽂기")

path = save("Pins", build(u"Pins", [
    {"id": "g1", "type": "getVar", "name": "secs"},
    {"id": "g2", "type": "getVar", "name": "word"},
    {"id": "g3", "type": "getVar", "name": "times"},
    {"id": "g4", "type": "getVar", "name": "minus"},
    {"id": "n1", "type": "wait", "seconds": 30, "pins": {"seconds": "float"}},
    {"id": "n2", "type": "log", "message": u"적어 둔 글", "pins": {"message": "string"}},
    {"id": "n3", "type": "repeat", "times": 9, "pins": {"times": "int"}},
    log("n4", u"BODY"),
    {"id": "n5", "type": "wait", "seconds": 0.1, "pins": {"seconds": "float"}},
    log("n6", u"NEGATIVE_CAUGHT"),
], links=[("n1", "next", "n2"), ("n2", "next", "n3"), ("n3", "body", "n4"),
          ("n3", "completed", "n5"), ("n5", "fail", "n6")],
    variables=[{"name": "secs", "type": "float", "default": 0.1},
               {"name": "word", "type": "string", "default": u"꽂은 글"},
               {"name": "times", "type": "int", "default": 2},
               {"name": "minus", "type": "float", "default": -1}],
    dataLinks=[{"from": "g1", "out": "value", "to": "n1", "in": "seconds"},
               {"from": "g2", "out": "value", "to": "n2", "in": "message"},
               {"from": "g3", "out": "value", "to": "n3", "in": "times"},
               {"from": "g4", "out": "value", "to": "n5", "in": "seconds"}]))
code, out = run(path)
check(u"끝까지 돈다 (30초 대기가 0.1초로 바뀌었다)", code == 0, tail(out))
check(u"대기 시간을 변수로 준다", u"값 받음: seconds = 0.1" in out, tail(out))
check(u"로그 글을 변수로 준다",
      u"꽂은 글" in out and u"    적어 둔 글" not in out, tail(out))
check(u"반복 횟수를 변수로 준다", out.count(u"    BODY") == 2, tail(out))
check(u"범위를 벗어난 값은 그 노드의 값 오류다",
      u"0 이상의 값이 필요합니다" in out and u"NEGATIVE_CAUGHT" in out, tail(out))


# =====================================================================
section(u"9. 값 숨기기")

path = save("Secret", build(u"Secret", [
    {"id": "n1", "type": "setVar", "name": "pw", "value": u"hunter2"},
    {"id": "n2", "type": "setVar", "name": "count", "value": 4},
    {"id": "n3", "type": "call", "macro": "./Nope"},
], variables=[{"name": "pw", "type": "string", "secret": True},
              {"name": "count", "type": "int"}]))
code, out = run(path)
check(u"숨기기로 한 값은 로그에 (숨김) 으로 찍힌다",
      u"pw: (숨김) -> (숨김)" in out and u"hunter2" not in out, tail(out))
resume_text = u""
if os.path.isfile(RESUME_FILE):
    with open(RESUME_FILE, "rb") as handle:
        resume_text = handle.read().decode("utf-8")
check(u"이어서 실행 파일에도 남지 않는다 (다른 변수는 남는다)",
      u"hunter2" not in resume_text and u'"count": 4' in resume_text,
      resume_text[-400:])
check(u"가족 이름은 절대 경로가 아니라 상대 이름으로 적힌다",
      u'"Secret": {' in resume_text,
      resume_text[-400:])


# =====================================================================
section(u"10. 이어서 실행: 변수, 지역 변수, 받아 둔 출력")

save("Res/Leaf", build(u"Leaf", [{"id": "n1", "type": "return",
                                   "values": {"v": 5}}],
                       outputs=[{"name": "v", "type": "int"}]))
save("Res/Mid", build(u"Mid", [
    {"id": "n1", "type": "setVar", "name": "t", "value": 9},
    {"id": "n2", "type": "call", "macro": "./Leaf"},
    {"id": "n3", "type": "call", "macro": "./Later"},
    {"id": "n4", "type": "setVar", "name": "count", "op": "add", "value": 0},
    {"id": "n5", "type": "if", "condition": compare("t", "==", 9)},
    log("n6", u"LOCAL_T_IS_9"),
], links=[("n1", "next", "n2"), ("n2", "next", "n3"), ("n3", "next", "n4"),
          ("n4", "next", "n5"), ("n5", "true", "n6")],
    locals=[{"name": "t", "type": "int"}],
    dataLinks=[{"from": "n2", "out": "v", "to": "n4", "in": "value"}]))
path = save("Res", build(u"Res", [
    {"id": "n1", "type": "setVar", "name": "count", "value": 4},
    {"id": "n2", "type": "call", "macro": "./Mid"},
    log("n3", u"RES_DONE"),
], variables=[{"name": "count", "type": "int"},
              {"name": "gone", "type": "int", "default": 1}]))
code, out = run(path)
check(u"첫 실행은 없는 하위 매크로에서 멈춘다",
      code != 0 and u"이어서 실행할 수 있습니다" in out, tail(out))
save("Res/Later", build(u"Later", [log("n1", u"LATER_RAN")]))
# 그 사이 매크로를 고쳤다: 변수 하나를 지웠다
with open(path, "rb") as handle:
    edited = json.loads(handle.read().decode("utf-8"))
edited["variables"] = [v for v in edited["variables"] if v["name"] != "gone"]
save("Res", edited)
code, out = run(path, ["--resume"])
check(u"이어서 실행이 끝까지 돈다",
      code == 0 and u"LATER_RAN" in out and u"RES_DONE" in out, tail(out, 40))
check(u"변수 값을 되살린다",
      u"변수 값을 되살립니다: count=4" in out, tail(out, 40))
check(u"지금 선언에 없는 이름은 버린다고 알린다",
      u"'gone' 는 지금 선언에 없어 버립니다" in out, tail(out, 40))
check(u"호출 안의 지역 변수를 되살린다", u"LOCAL_T_IS_9" in out, tail(out, 40))
check(u"앞서 받아 둔 호출 출력을 값 선으로 읽는다",
      u"count: 4 -> 9" in out, tail(out, 40))


# =====================================================================
section(u"11. 고른 노드부터 실행")

path = save("From", build(u"From", [
    {"id": "n1", "type": "call", "macro": "Res/Leaf"},
    {"id": "n2", "type": "setVar", "name": "count", "value": 0},
], variables=[{"name": "count", "type": "int"}],
    dataLinks=[{"from": "n1", "out": "v", "to": "n2", "in": "value"}]))
code, out = run(path, ["--from=n2"])
check(u"아직 돌지 않은 호출의 출력을 읽는 노드부터 돌리면 실행 전에 알린다",
      u"알림: 노드 n2 는 호출 노드 n1 의 출력 'v' 를 읽는데" in out
      and code != 0, tail(out))


# =====================================================================
section(u"12. 감시 매크로는 본 흐름의 변수를 읽기만 한다")

os.makedirs(os.path.join(MACROS, "Main"))
write_png(os.path.join(MACROS, "Main", "nowhere.png"))
save("Main/Poke", build(u"Poke", [
    {"id": "n1", "type": "setVar", "name": "count", "value": 77}]))
save("Main/Watcher", build(u"Watcher", [
    {"id": "n1", "type": "setVar", "name": "mine", "value": 1},
    {"id": "n2", "type": "if", "condition": compare("count", "==", 3)},
    log("n3", u"WATCH_READS_3"),
    {"id": "n4", "type": "setVar", "name": "count", "value": 99,
     "onFail": "continue"},
    {"id": "n5", "type": "call", "macro": "./Poke", "onFail": "continue"},
    {"id": "n6", "type": "call", "macro": "Counter"},
], links=[("n1", "next", "n2"), ("n2", "true", "n3"), ("n3", "next", "n4"),
          ("n4", "fail", "n5"), ("n5", "next", "n6")],
    locals=[{"name": "mine", "type": "int"}],
    watch={"type": "imageMissing", "image": "nowhere.png",
           "region": [0, 0, 120, 120], "timeout": 0}))
path = save("Main", build(u"Main", [
    {"id": "n1", "type": "setVar", "name": "count", "value": 3},
    {"id": "n2", "type": "wait", "seconds": 1.5},
    {"id": "n3", "type": "if", "condition": compare("count", "==", 3)},
    log("n4", u"MAIN_STILL_3"),
], links=[("n1", "next", "n2"), ("n2", "next", "n3"), ("n3", "true", "n4")],
    variables=[{"name": "count", "type": "int"}],
    handlers=["./Watcher"]))
code, out = run(path)
check(u"감시가 걸렸다", u"감시 'Watcher' 걸림" in out or u"걸림" in out, tail(out, 50))
check(u"감시가 본 흐름의 변수를 읽는다", u"WATCH_READS_3" in out, tail(out, 50))
check(u"감시가 본 흐름의 변수를 바꾸지 못한다",
      u"감시 매크로는 변수 'count' 를 바꿀 수 없습니다" in out
      and u"count: 3 -> 99" not in out, tail(out, 50))
check(u"감시가 부른 하위 매크로도 바꾸지 못한다",
      u"count: 3 -> 77" not in out, tail(out, 50))
check(u"감시 매크로 자기 지역 변수는 쓸 수 있다",
      u"mine: 0 -> 1" in out, tail(out, 50))
check(u"감시가 부른 다른 가족은 자기 변수를 쓴다",
      u"c: 0 -> 1" in out, tail(out, 50))
check(u"본 흐름의 값은 그대로다",
      code == 0 and u"MAIN_STILL_3" in out, tail(out, 50))


# =====================================================================
section(u"13. 함께 배포하는 예제 '캐릭터 세기'")

# 예제는 받는 사람이 처음 돌려 보는 매크로다. 편집기가 저장한 그대로
# (requires 포함) 실행기에서 끝까지 도는지 본다. 입력을 보내는 노드는 없다.
_example = os.path.join(PROJECT, "Examples", "CountCharacters")
shutil.copytree(_example, os.path.join(MACROS, "CountCharacters"))
_example_data = json.loads(open(os.path.join(_example, "macro.json"), "rb")
                           .read().decode("utf-8"))
check(u"예제에 입력을 보내는 노드가 없다",
      all(n.get("type") in ("log", "repeat", "call", "if", "setVar")
          for n in _example_data["nodes"]))
check(u"예제는 변수를 쓴다고 적혀 있다",
      graph_model.requires_of(_example_data) == ["variables"]
      and not graph_model.unknown_requires(_example_data))
code, out = run(os.path.join(MACROS, "CountCharacters", "macro.json"))
check(u"하위 매크로가 올린 변수를 부모가 읽는다 (예제가 끝까지 돈다)",
      code == 0 and u"세 명을 모두 셌습니다" in out
      and u"아직 세 명이 안 됩니다" not in out, tail(out, 40))
check(u"세 번 더한 것이 로그에 보인다",
      u"charNo: 2 -> 3" in out and u"charNo: 3 -> 0" in out, tail(out, 40))


# =====================================================================
section(u"14. 함께 배포하는 예제 '찾았는지 돌려주기'")

_example = os.path.join(PROJECT, "Examples", "ReturnFound")
shutil.copytree(_example, os.path.join(MACROS, "ReturnFound"))
_example_nodes = []
for _rel in ("macro.json", os.path.join("LookFor", "macro.json")):
    _example_nodes.extend(json.loads(open(os.path.join(_example, _rel), "rb")
                                     .read().decode("utf-8"))["nodes"])
check(u"출력 예제에 입력을 보내는 노드가 없다",
      all(n.get("type") in ("log", "call", "if", "return")
          for n in _example_nodes))
code, out = run(os.path.join(MACROS, "ReturnFound", "macro.json"))
check(u"하위 매크로가 돌려준 출력을 부모가 변수에 받는다 (예제가 끝까지 돈다)",
      code == 0 and u"2 는 찾았습니다" in out and u"9 는 못 찾았습니다" in out
      and u"2 는 못 찾았습니다" not in out and u"9 는 찾았습니다" not in out,
      tail(out, 60))
check(u"받은 출력이 로그에 보인다",
      u"받은 출력: found=" in out and u"found = " in out, tail(out, 60))


# =====================================================================
section(u"15. 함께 배포하는 예제 '기다릴 시간을 변수로'")

_example = os.path.join(PROJECT, "Examples", "WaitFromVariable")
shutil.copytree(_example, os.path.join(MACROS, "WaitFromVariable"))
_example_data = json.loads(open(os.path.join(_example, "macro.json"), "rb")
                           .read().decode("utf-8"))
check(u"값 핀 예제에 입력을 보내는 노드가 없다",
      all(n.get("type") in ("log", "wait", "getVar", "setVar")
          for n in _example_data["nodes"]))
code, out = run(os.path.join(MACROS, "WaitFromVariable", "macro.json"))
check(u"변수의 값이 기다릴 시간 칸으로 들어간다 (예제가 끝까지 돈다)",
      code == 0 and u"두 번 기다렸습니다" in out
      and u"값 받음: seconds = 0.3" in out, tail(out, 60))
check(u"변수를 바꾼 뒤에는 바뀐 값으로 기다린다 (적어 둔 1초는 쓰이지 않는다)",
      u"값 받음: seconds = 0.6" in out, tail(out, 60))

# 편집기의 값 목록은 이 로그를 읽어 변수의 지금 값을 보여 준다
import livevalues
_live = livevalues.Tracker()
_live.declare(_example_data, graph_model.VARIABLES)
_live_start = dict(_live.values)
_live_changed = []
for _line in out.splitlines():
    _live_changed.extend(_live.feed(_line.rstrip()))
check(u"값 목록이 실제 실행 로그에서 변수의 바뀐 값을 읽는다",
      _live_start == {"pause": u"0.3"} and _live_changed == ["pause"]
      and _live.values == {"pause": u"0.6"},
      u"%r %r %r" % (_live_start, _live_changed, _live.values))


print(u"\n" + u"=" * 60)
print(u"passed %d / %d" % (len(PASS), len(PASS) + len(FAIL)))
if FAIL:
    print(u"실패:")
    for name in FAIL:
        print(u"  - %s" % name)
    sys.exit(1)
print(u"DATATEST_OK")
