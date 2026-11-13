---
name: add-node
description: 매크로 시스템에 새 노드 종류나 새 조건 종류를 추가한다. "노드 추가", "새 단계 종류", "조건 추가", "~하는 노드 만들어줘" 같은 요청, 또는 schema.STEP_TYPES / Engine._dispatch / CONDITION_TYPES 를 함께 고쳐야 하는 작업에 쓴다. 편집기 스키마, 엔진, 검증, 테스트, 문서를 빠짐없이 맞춘다.
---

# 노드·조건 종류 추가

노드 하나는 **편집기(Python 3)와 엔진(Jython 2.7) 양쪽**에 정의가 있다. 한쪽만 고치면
편집기에서는 만들어지는데 실행하면 `unknown step type` 으로 죽거나, 그 반대가 된다.
아래 순서를 건너뛰지 않는다.

## 0. 먼저 정할 것

구현 전에 다음을 정하고, 모호하면 사용자에게 묻는다.

* **말단 노드인가 흐름 노드인가.** 흐름을 바꾸지 않는 동작(클릭, 대기, 창 이동)은 말단이다.
  분기·반복·호출처럼 다음에 갈 곳을 정하는 것은 흐름 노드이고 훨씬 손이 많이 간다 (아래 6절).
* **좌표를 갖는가, 그 좌표는 어느 좌표계인가.** 게임 창 안이면 해상도 변환 대상(`point`/`region`),
  게임 창과 무관한 화면 좌표면 `screenpoint` 다.
* **기다리는 동작인가.** 그렇다면 제한시간이 있어야 하고 `_watched()` 를 거쳐야 한다.
* **입력을 보내는가.** 보낸다면 실측은 게임을 끈 상태에서 한다 (`run-tests` skill).
* 이름: JSON `type` 은 camelCase (`waitImage`, `focusWindow`), 라벨은 한국어.

기존 노드 가운데 가장 비슷한 것을 하나 골라 그 구현을 본뜬다. 새 패턴을 만들지 않는다.

## 1. 말단 노드 — 고칠 곳

| # | 파일 | 할 일 |
|---|---|---|
| 1 | `Tools\MacroEditor\schema.py` `STEP_TYPES` | 항목 추가: `label`, `group`, `fields`. 필드마다 `name`/`type`/`label`, 필요하면 `default`/`help` |
| 2 | `Tools\MacroEditor\schema.py` `summarize` | 노드 아래 요약 줄. 사용자가 노드를 열지 않고도 무엇을 하는지 알 수 있어야 한다 |
| 3 | `Scripts\Common\macro_engine.py` `Engine._dispatch` | 실행 분기. 성공 `True` / 실패 `False`, 정의가 잘못됐으면 `MacroError` |
| 4 | `Scripts\Common\graph_model.py` `validate_node_params` | 필수 필드 검사(오류)와 주의할 점(`cautions`) |
| 5 | `Tools\MacroEditor\selftest.py` | `engine_steps` 목록에 이름 추가 |
| 6 | `Tools\MacroEditor\graphtest.py` | 실제 실행 사례 추가 |
| 7 | `Docs\Macro-Format.md` | "단계 종류" 절에 형식과 의미 |

조건부로 고칠 곳:

* 새 **그룹**이면 `graph\items.GROUP_COLORS` 에 색.
* 이미지 필드 이름이 `image` 가 아니면 `schema.image_params` / `rewrite_images`
  (썸네일, 이미지 이름 변경, 복사/붙여넣기가 이것을 쓴다).
* 핀이 `next` + `fail` 이 아니면 `graph_model.EXEC_PINS`, `SKIP_PINS`, `NO_FAIL_PIN`.
* 새 필드 `type` 이 필요하면 `properties\form.PropertyPanel.build_field` (와 칸 옆 버튼이면
  `form.PICK_BUTTONS` + `picking\actions.PickActions.pick_into`, 글자 변환이면 `properties\values.text_to_value`).
  빠뜨리면 `qttest` 의 "스키마의 필드 타입을 모두 안다" 가 실패한다.
* 좌표가 있으면 엔진은 `_map_point` / `_make_region`, 편집기는 `PickActions.stored_point` / `stored_region`.
  창 위치처럼 게임 창과 무관한 화면 좌표는 필드 타입을 `screenpoint` 로 둔다 (변환하지 않고 창 노드 좌표계로 찍는다).

노드 검색 팔레트와 우클릭 메뉴는 `schema.STEP_TYPES` 를 읽어 자동으로 채워지므로 따로 등록하지 않는다.

## 2. 엔진 코드에서 반드시 지킬 것

`macro_engine.py` 는 OculiX JVM 안의 **Jython 2.7** 에서 돈다.

* 한글이 든 서식 문자열은 `u"..."`. 바이트 문자열에 unicode 를 넣으면 latin-1 로 깨진다.
* `click()` 같은 OculiX **전역 함수를 부르지 않는다** — import 된 모듈에서는 `NameError` 다.
  `self.screen` / `Region` 인스턴스 메서드를 쓴다.
* Java 예외는 `Exception` 으로 안 잡힌다 — `except (Exception, Throwable)`.
* 기다리는 동작은 `self._watched(timeout, attempt)` 를 거친다. 그래야 일시정지와 감시 매크로가 끼어든다.
* 무한 대기를 만들지 않는다. 제한시간이 없는 대기 노드는 받아들이지 않는다.
* `graph_model.py` 에 손대면 **Python 2/3 공통 문법**만 쓴다 (f-string 금지, `round()` 대신 `_rounded`).

## 3. 조건 종류 추가

`graph_model.CONDITION_TYPES` + `Engine.evaluate` + `schema.CONDITION_TYPES` + `schema.describe_condition`.
화면을 보는 조건이라 감시(`watch`)에 쓸 수 있으면 `macro_engine._SCREEN_CONDITIONS` 에도 넣는다.
두 `CONDITION_TYPES` 가 어긋나면 `selftest` 가 잡는다. 조건 편집기 생성은 `qttest` 가 모든 종류를 돈다.

## 4. 깨뜨리면 안 되는 것

* `settings.scaling` 이 없는 매크로와 기준 환경의 동작. 지금 도는 매크로가 망가진다.
* 기존 매크로 JSON 의 의미. 필드를 **추가**하되 기본값은 예전 동작과 같아야 한다.
* 하위 매크로의 이미지·설정 상속, 예산(`maxSteps`/`maxSeconds`) 공유, 순환 호출 차단.

## 5. 검증 — 끝났다고 말하기 전에

```powershell
python Tools\MacroEditor\selftest.py     # 스키마와 엔진 목록 대조
.venv\Scripts\python.exe Tools\MacroEditor\qttest.py   # STEP_TYPES 전체를 그래프·트리에 추가하고 폼 생성
python Tools\MacroEditor\graphtest.py    # 실제 실행 - 입력을 보낸다. 게임을 끄고.
```

`graphtest` 는 입력을 보내므로 `run-tests` skill 의 사전 확인을 먼저 한다.
돌리지 못했으면 "실행 검증은 하지 않았다" 고 분명히 말한다. 통과하지 않은 것을 됐다고 하지 않는다.

`Docs\Architecture.md` 의 표(파일 책임, 필드 타입, 약속)가 바뀌었으면 같은 작업에서 고친다.

## 6. 흐름 노드일 때

`_dispatch` 가 아니라 `GraphEngine._run_chain` 에서 가로챈다. 함께 맞출 것:

* 핀 정의 (`EXEC_PINS`, `SKIP_PINS`, `NO_FAIL_PIN`), `Graph.validate` 의 순환·도달 검사
* 재개 프레임 (`root.frames`, `_consume_resume`) — 그 노드 안에서 실패했을 때 이어서 실행이 되는가
* `_on_failure` 처리, 예산 차감 (`_spend`)
* 트리 형식 지원 여부 (`Engine._dispatch`, `model.CONTAINER_KEYS`). 지원하지 않으면 검증에서 막는다

흐름 노드는 설계를 먼저 사용자에게 보여 주고 시작한다.
