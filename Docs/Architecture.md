# 코드 구조

새 세션이 코드를 처음부터 다시 읽지 않도록 **어느 코드가 어디에 있는지**를 적은 지도다.
매크로 JSON 형식과 각 노드의 의미는 `Docs\Macro-Format.md`, 환경과 실측 기록은
`Docs\Environment.md` 에 있다. 이 문서는 그 내용을 되풀이하지 않는다.

* 위치는 줄 번호가 아니라 **파일·클래스·함수 이름**으로 적는다. 줄 번호는 금방 틀린다.
* 파일 책임, 실행 흐름, 노드 추가 절차가 바뀌면 같은 작업 안에서 이 문서도 고친다.
* 기준 시점: 2026-11-23, `feature/tk-improvements` (대화상자 취소, 파일 조작 안전장치,
  보이는 노드만 그리기). PySide6 전환은 폐기했다 — `feature/qt-migration` 에 기록만 남아 있다.

---

## 1. 한눈에 보기

```text
 ┌──────────────── 편집기 (CPython 3 + tkinter) ────────────────┐
 │ macro_editor.MacroEditorApp                                  │
 │   ├ node_canvas.NodeCanvas   그래프 편집                     │
 │   ├ 속성 패널                schema 표를 읽어 폼을 자동 생성 │
 │   └ runner.Job              java 프로세스 실행 / stdout 수신 │
 └──────┬──────────────────────────────────────────▲────────────┘
        │ 저장                                     │ stdout 줄 (로그)
        ▼                                          │
   Macros\<이름>\macro.json + *.png                │   Logs\pause-<pid>.flag  (일시정지)
        │                                          │   Logs\resume.json       (이어서 실행)
        ▼                                          │
 ┌──────────────── 실행 (Jython 2.7, OculiX JVM 안) ────────────┐
 │ Scripts\Runner\RunMacro.sikuli\RunMacro.py   인자 해석       │
 │   └ macro_engine.make_engine() → GraphEngine.run()           │
 │        ├ graph_model   검증, 핀, 참조 해석, 좌표 변환 계산   │
 │        ├ scale_runtime 창 측정, 템플릿 축소본 (해상도 대응)  │
 │        ├ pixel_util    픽셀 색                               │
 │        └ OculiX Screen / Region / Pattern                    │
 └──────────────────────────────────────────────────────────────┘
```

* **`graph_model.py` 는 양쪽이 함께 import 한다.** 그래서 Python 2.7 / 3 양쪽에서 도는
  문법만 쓴다 (f-string 금지, `except X as e`). 핀 정의, 검증, 참조 해석, 좌표 변환처럼
  편집기와 엔진이 같은 답을 내야 하는 것은 전부 여기 둔다.
* 편집기와 엔진은 **별도 프로세스**다. 둘을 잇는 것은 macro.json, stdout 줄,
  `Logs\` 아래 파일 두 개뿐이다.
* OculiX API 를 부르는 것은 엔진(`macro_engine`, `scale_runtime`, `pixel_util`)뿐이다.
  편집기의 화면 집기·캡처는 tkinter / GDI 로 직접 하거나 `Scripts\Tests\` 의
  보조 `.sikuli` 를 별도 프로세스로 돌린다 (`runner.capture_region`, `read_pixel_via_oculix`).

---

## 2. 파일 지도

### Scripts\Common — 엔진 (Jython). `graph_model` 만 Python 3 에서도 import 된다

| 파일 | 책임 |
|---|---|
| `macro_engine.py` | 실행기 전체. `Engine`(트리 실행 + 모든 말단 동작), `GraphEngine`(그래프 흐름, 호출, 반복, 예산, 재개), `WatchManager`(감시 매크로), `PauseGate`(일시정지), `make_engine()` |
| `graph_model.py` | 형식 정의와 검증. 매개변수, 핀, `Graph` 클래스와 `validate()`, 매크로 참조 해석, 감시 선언 검사, 해상도 변환 `Transform`, 이미지 위치 규칙, 트리→그래프 변환 |
| `scale_runtime.py` | 해상도 대응 중 JVM 안에서만 되는 일. 게임 창 측정, DPI, 템플릿 축소본 생성. 싱글턴 `SCALE`. `settings.scaling` 이 없으면 아무 코드도 돌지 않는다 |
| `pixel_util.py` | AWT Robot 으로 픽셀 읽기, 채널별 tolerance 비교, 색 대기 |
| `window_util.py` | `focusWindow` / `moveWindow` 의 Win32 작업 (JNA). 창 찾기(제목·클래스·프로세스), 상태 판정(보통/최소화/최대화/전체 화면), 포커스, 보이는 테두리 기준 이동. 창 노드를 만났을 때만 import 된다 |

### Scripts\Runner

| 파일 | 책임 |
|---|---|
| `RunMacro.sikuli\RunMacro.py` | 범용 실행기. `--from=`, `--resume`, `--pause-file=`, `--simulate-client=`, `--simulate-screen=` 를 해석하고 `make_engine()` → `run()`. 종료 코드 0 성공 / 1 실패 / 2 정의 오류 |

### Tools\MacroEditor — 편집기 (Python 3 + tkinter, 외부 패키지 없음)

| 파일 | 책임 |
|---|---|
| `macro_editor.py` | `MacroEditorApp`: 메뉴, 도킹 패널, 라이브러리·하위 매크로 관리, 속성 패널, 설정·감시 대화상자, 실행·일시정지·로그. `ConditionEditor`: 조건 편집 위젯 |
| `node_canvas.py` | `NodeCanvas`: 노드 그리기, 선택, 연결, 이동, 복사/붙여넣기, 우클릭 메뉴 |
| `schema.py` | 노드·조건의 **편집기용 정의표** (`STEP_TYPES`, `CONDITION_TYPES`, `COMMON_FIELDS`). 폼 생성과 노드 요약 글(`summarize`)이 이 표를 쓴다 |
| `model.py` | `Macro`: 파일 로드/저장, 트리 형식 경로 조작, 이미지 누락·위험 검사. tkinter 비의존 |
| `runner.py` | java 실행 (`Job`), 일시정지 신호 파일, `resume.json` 읽기, 영역 캡처·픽셀 읽기 보조 실행 |
| `nodeclip.py` | 노드 복사 꾸러미: id 재발급, 이미지 따라 복사, 이름 충돌 처리. 고른 노드 **사이**의 실행 선(`links`)과 값 선(`dataLinks`)을 함께 옮긴다. 변수 선언은 옮기지 않는다 — 붙인 뒤 캔버스(`_warn_pasted_names`)가 없는 이름을 알린다 |
| `docking.py` | 4영역 패널 도킹. 영역 안 순서 바꾸기(`move_panel(key, area, index)`, `shift_panel`), 숨기기(`hide_panel` / `show_panel`, 숨긴 패널도 화면에 붙이지 않는 틀에 **짓기는 한다** — 앱의 위젯 참조가 깨지지 않게), 크기 유지(`_capture` → `_ratios_from_shares`). 레이아웃이 바뀌면 패널을 **다시 짓는다** (`save_state`/`restore_state`). 분할선은 끄는 동안 안내선만 옮기고 멈추거나 놓을 때 배치한다 — Tk 는 위젯 100여 개를 다시 배치하는 데 0.1~0.25초가 걸려서(실측) 움직임마다 배치하면 커서를 못 따라온다 |
| `project_panel.py` | Macros 폴더 트리와 이미지 미리보기 |
| `imagepicker.py` / `keypicker.py` / `pickers.py` | 이미지 고르기 / 키 조합 고르기 / 화면에서 좌표·색·영역 집기 오버레이 |
| `imagecache.py` | PNG 썸네일 캐시 (`zoom`/`subsample` 조합) |
| `pnginfo.py` | PNG 의 투명 픽셀·DPI 검사 (OculiX 마스크 크기 버그 예방) |
| `screenutil.py` | 논리 ↔ 물리 좌표 변환, GDI 픽셀 읽기, 지점의 창 정보(`window_at`: 제목·클래스·안쪽 사각형·프로세스) |
| `runlog.py` | `Logs\Runs\` 실행 로그 파일 (최근 60개) |
| `hotkey.py` | 실행 중에만 등록하는 전역 단축키 (F6 일시정지). 등록 스레드를 띄우기 전에 메인에서 `gc.collect()` 한다 (11절) |
| `mousenav.py` | 마우스 뒤로/앞으로 버튼으로 앞서 연 매크로 오가기. `SideButtons`(Tk 8.6 이 옆 버튼 이벤트를 주지 않아 `GetAsyncKeyState` 를 30ms 마다 읽는다. 편집기 창이 앞에 있을 때만), `Trail`(연 순서 기록, tkinter 비의존). 기록은 `apply_mode` 와 저장에서 쌓는다 (`_note_trail`) |
| `notify.py` | Windows 토스트 알림 (PowerShell `-EncodedCommand`) |
| `settings.py` / `theme.py` | `layout.json` 개인 설정 (`OCULIX_EDITOR_SETTINGS` 로 다른 파일 지정 가능) / 다크 테마 |
| `paths.py` | 프로젝트 루트(파일 위치에서 계산)와 Java·OculiX JAR 찾기. **경로 상수는 여기에만 있다.** tkinter 비의존 |
| `envcheck.py` | 실행 환경 점검 (`run_checks`: Python, Java, JAR, 프로젝트 파일, 화면보호기, 권한)과 점검 창 (`show`). 읽기만 한다 |
| `livevalues.py` | 실행 중 변수의 지금 값 (`Tracker`). 엔진과 따로 통신하지 않고 **실행 로그의 줄을 읽는다** (줄 앞의 시각 `[시:분:초]` 은 뗀다): 값 넣기 노드의 `이름: 예전 값 -> 새 값`, 호출 출력의 `이름 = 값`, 이어서 실행의 `변수 값을 되살립니다: a=1, b=2`. 선언된 이름만 받는다. 엔진(`_set_var`, 출력 받기, `_restore_vars` 쪽)의 이 로그 문구를 바꾸면 여기와 `guitest` · `datatest` 를 함께 고친다. 화면은 `macro_editor` 의 `_panel_live` (실행 로그 패널 오른쪽, 변수가 없으면 숨는다), `_live_begin` (실행 시작), `_live_feed` (`_drain_log` 가 줄마다 부른다), `_live_check` (다른 매크로를 열면 치운다) |
| `varpanel.py` | 변수 패널 (`VariablePanel`). 선언을 구역별 줄로 **보여 주고 고르기만** 한다 (`SECTIONS` 에 구역을 더한다). 고치는 일은 `macro_editor` 의 `add_decl` / `remove_decl` / `move_decl` / `rename_decl` / `set_decl_*` 가 한다 — 이름을 바꾸거나 지울 때 호출하는 다른 파일을 찾고(`_decl_callers`), 묻고, 사본을 남기고 고치는(`_apply_to_callers`) 절차가 거기 있다. 고칠 자리를 찾고 바꾸는 규칙은 `graph_model` 의 `rename_uses` / `rename_call_io` / `drop_call_io`. 고른 선언은 `app.decl_selection` (구역, 번호)이고, 있으면 `build_properties` 가 노드 대신 `_build_decl_properties` 를 짓는다. 노드를 고르면 풀린다. 줄을 캔버스로 끌면 `app.drop_value` 가 값 읽기 / 값 넣기 노드를 만든다 (`READABLE` / `WRITABLE` 구역, Ctrl = 읽기, Shift = 넣기). 선이 꽂힌 입력의 속성 칸은 `_wired_notice` 가 [선 빼기] 로 바꾼다 |
| `history.py` | 실행 취소/다시 실행. 매크로 데이터 전체의 스냅샷 기록 (`History`). tkinter 비의존 |
| `widgets.py` | 공용 위젯: `Tooltip`/`tip`, `MenuBar`(다크 메뉴 막대), `SearchPalette`+`filter_items`, `dark_titlebar` |
| `selftest.py` `guitest.py` `graphtest.py` `scaletest.py` `datatest.py` | 테스트. 9절 참조 |
| `testdata\Example\` | 테스트가 읽는 매크로와 이미지 (트리 형식 예제, `never_matches.png`). 사용자의 `Macros\` 대신 이것을 쓴다 |

### 배포에 딸린 것

| 위치 | 책임 |
|---|---|
| `Examples\<이름>\macro.json` | 함께 배포하는 예제. 편집기 [파일 > 예제 매크로 열기] (`open_example`) 가 `Macros\` 로 **복사한 뒤** 연다. 같은 이름이 있으면 덮어쓰지 않고 있는 것을 연다. 입력을 보내는 노드를 넣지 않는다 (`guitest` 가 확인) |
| `Tools\Build\build-release.ps1` | Python 없이 도는 배포본 빌드 (PyInstaller, 폴더형). 저장소 밖 가상환경에 설치하고 `dist\OculixMacroEditor\` 와 zip 을 만든다. `build\`, `dist\` 는 git 제외 |
| `Tools\Build\release-files\` | 배포본에만 들어가는 안내문 (`README.txt`, `Runtime\README.txt`) |
| `README.md` | 받는 사람용 설치·첫 실행 안내. 메뉴·노드 이름을 적었으므로 그 이름을 바꾸면 여기도 고친다 |

### Scripts\Tests — 검증용 `.sikuli` 와 테스트 대상 창

* `TestTarget.ps1`, `OcrTarget.ps1`: 클릭·키 입력을 상태 파일에 기록하는 전용 창. 입력 검증의 기준이다.
* `GuiAutomationTest.sikuli`: OculiX 기본 기능 20항목 (엔진을 거치지 않음).
* `CaptureRegion.sikuli`, `ReadPixel.sikuli`: 편집기가 실제로 부르는 보조 스크립트.
* 나머지 `*Probe.sikuli`, `*Survey.sikuli`: 일회성 진단. 결과는 `Docs\Environment.md` 에 있다.

---

## 3. 실행 한 번의 흐름

```text
편집기 F5
  MacroEditorApp.run_macro()
    → runner.run_macro(path, start_node, resume)
        java -jar oculixide.jar -r RunMacro.sikuli -c -- <macro.json> [--from=] [--resume] --pause-file=Logs\pause-<pid>.flag
RunMacro.main()
  → resume 이면 load_resume() 로 Logs\resume.json 확인 (같은 매크로인지 대조)
  → macro_engine.make_engine(macro, base_dir, start_node, resume_path, macro_path)
       1. _adopt_parent_context  하위 매크로면 부모 settings 와 부모 폴더(base_dir)로 바꿈
       2. validate_scaling → SCALE.configure(settings.scaling)
       3. params 미지정이면 _standalone_params (선언 기본값)
       4. 그래프면 GraphEngine, 트리면 Engine
       5. 하위 매크로 단독 실행이면 부모 감시를 inherited_handlers 로 넘김
  → engine.run()
       GraphEngine.run
         1. self.graph.validate()  오류면 실행 안 함
         2. 루트면 _start_watch() (전역 감시) + 예산 시작 (deadline)
         3. resume 경로가 있으면 그 머리 노드에서 시작
         4. _run_chain(start, 0, resume)
         5. 실패 → _save_resume() / 성공 → _clear_resume()
편집기
  stdout 줄을 실행 로그 패널 + Logs\Runs\*.log 에 기록
  [일시정지] / [재개] 표식(graph_model.PAUSED_MARK)을 보고 버튼 상태를 바꿈
  종료 코드로 성공·실패 알림, resume.json 유무로 [이어서 실행] 버튼 갱신
```

---

## 4. 엔진 — `macro_engine.py`

### 클래스와 전역 상태

| 이름 | 역할 |
|---|---|
| `Engine` | 트리 형식 실행기이자 **모든 말단 동작의 구현**. `_dispatch()` 가 노드 종류별 분기. 조건 평가 `evaluate()`, 대상 찾기 `_target()`, OCR, settle |
| `GraphEngine(Engine)` | 그래프 흐름. `_run_chain`, `_run_call`, `_run_loop`, `_run_foreach`, 예산 `_spend`, 실패 `_on_failure`, 재개 프레임. 값: `_scope`, `_literal`, `_pin_value`, `_with_pins`, `_set_var`, `_do_return`, `_take_outputs`, 값 오류 `_DataError` → `_data_failed` |
| `WatchManager` / `_Handler` | 감시 매크로 목록(호출 단계마다 한 겹 `scopes`)과 확인 `tick()`. 루트 엔진 하나가 소유 |
| `PAUSE` (`PauseGate`) | 일시정지 신호 파일 확인. **프로세스 전역** |
| `SCALE` (`scale_runtime.ScaleState`) | 해상도 대응 상태. **프로세스 전역**, 실행 하나에 기준 하나 |
| OCR 언어 / psm | OculiX 전역 설정이라 감시 매크로가 바꾸면 `_reapply_ocr()` 로 되돌린다 |

### 노드 하나가 처리되는 순서 (`GraphEngine._run_chain`)

```text
_consume_resume      재개 경로의 머리면 안쪽 경로를 꺼냄
_pause_point         일시정지 요청이 있으면 노드 실행 전 여기서 멈춤
_spend               루트 예산 차감 (maxSteps / maxSeconds, 멈춘 시간 제외) → 초과 시 BudgetExceeded
_watch_node_start    progress += 1, 감시 tick
enabled == False     skip_pin(type) 으로 건너뜀
break                → BREAK 반환
if                   evaluate(condition) → true / false 핀
repeat               _run_loop (times / while / forEach) → completed 핀
call                 _run_call → next 핀
그 외                 _attempt → Engine._dispatch → next 핀
실패                  _on_failure: ① fail 핀 연결 → ② onFail=continue → ③ 중단(_note_failure)
```

* 반환 상태: `NORMAL`, `BREAK`, `ABORT`, `END_OF_CHAIN`(이어갈 노드 없이 정상 종료).
* 예외의 의미:
  * `MacroError` — 정의 오류. 단계 실패로 삼키지 않고 위로 올라간다.
  * `BudgetExceeded`, `WatchStuck` — 실행 전체 중단. 호출된 엔진은 다시 던지고 루트가 처리한다.
  * 그 밖의 예외(`Exception`, Java `Throwable`) — `_attempt` 가 잡아서 **그 단계의 실패**로 만든다.
* 말단 노드는 `_dispatch` 에서 `True`(성공) / `False`(실패)를 돌려준다.

### 대기와 끼어들기

* 기다리는 동작은 모두 `_watched(timeout, attempt)` 를 거친다. `_sliced()` 가 참이면
  (`PAUSE`/`SCALE`/감시 중 하나라도 켜짐) `WATCH_SLICE`(0.5초) 단위로 잘라 기다리고,
  조각 사이에 `_wait_tick()` 으로 일시정지·감시를 처리한다. 처리에 쓴 시간은 제한시간에 더한다.
* 끼어들 것이 없는 명령줄 실행은 예전처럼 한 번에 기다린다.
* 감시는 **별도 스레드가 아니다.** `WatchManager.tick()` 은 노드 시작 전과 대기 조각 사이에만
  돈다. 마우스 버튼이 눌린 동안(`held`)과 감시 처리 중(`busy`)에는 돌지 않는다.

### 대상 찾기 (`Engine._target`)

`image` → `text`(OCR) → `point` → (허용된 노드만) 현재 커서 위치 순서로 첫 번째로 지정된 것을 쓴다.

* 이미지: `_find` → `_pattern`(similarity, targetOffset, 해상도 변환, DPI 보정) → `_settled`(settleFor).
* 글자: `_find_text` → `_scan_text` → `_match_span`(한글 음절 조각을 이어 붙여 찾음) → `TextHit`.
* 좌표: `_map_point`(해상도 대응이면 `Transform.point`).
* 검색 영역: `_make_region` (노드 region → settings.searchRegion → 화면 전체).

### 변수와 값 (`GraphEngine`)

* 변수는 가족마다 한 벌이다 (`root.var_store[가족 폴더]`). 하위 매크로는 `base_dir` 이 부모 폴더라 같은 칸을 본다.
  엔진을 만들 때 그 가족이 호출 사슬에 없으면(`root.family_active`) 기본값으로 다시 채운다 — 다른 가족은
  들어올 때마다 기본값에서 시작한다.
* 지역 변수(`self.locals`)·출력(`self.outputs`)·호출 노드가 받아 둔 출력(`self.node_outputs`)은 엔진 인스턴스의 것이다.
* 값은 `_scope()` 로 읽는다 (변수 < 입력·반복 변수 < 지역 변수. 이름이 겹치면 검사에서 오류라 순서는 뜻이 없다).
* 값 선은 받는 쪽이 실행될 때 `_pin_value` 가 거슬러 읽는다. `_with_pins` 는 값 핀을 꺼낸 칸을 채운 **노드 사본**을
  만든다 (매크로 데이터는 바꾸지 않는다).
* 값을 구하지 못하면 `_DataError`. `_attempt` 는 이것을 삼키지 않고 올리고, `_run_chain` 이 `_data_fault` 를 세워
  `_fail_step` 에 넘긴다 — 실패 핀은 쓰되 `onFail=continue` 는 무시한다.
* 감시 본체는 `locked`(본 흐름의 가족들)를 받고, 호출된 엔진이 그대로 물려받는다. 잠긴 가족의 변수는 쓰지 못한다.
* 이어서 실행: `_vars_to_save`(가족의 상대 이름별), `_with_states`(프레임에 지역 변수·받아 둔 출력) → `_restore_vars`,
  `_restore_frame`. 숨기기로 한 값(`secrets`)은 로그에 `_show` 로 가려 찍고 파일에 넣지 않는다.
* `caller` 는 이 엔진을 부른 엔진이다. `_with_states` 가 호출 사슬을 거슬러 오를 때 쓴다.

### 호출 (`GraphEngine._run_call`)

```text
resolve_macro_ref → 하위 매크로 소유 검사(family_root, 파일 위치 기준)
→ 순환(call_stack) / 깊이(MAX_CALL_DEPTH=16) 검사 → JSON 읽기
→ 하위 매크로면 settings 를 호출한 쪽 것으로, base_dir 를 부모 폴더로
→ resolve_args({"$param"} 를 현재 값으로) → bind_params(선언과 대조)
→ 호출된 매크로에 handlers 가 있으면 watch.push
→ root.frames 에 call 프레임 → 새 GraphEngine(root=루트, call_stack=공유).run()
→ finally: 프레임·호출 사슬·감시 겹 제거
```

* **예산은 루트 하나를 호출 사슬 전체가 공유**한다 (`self.root`).
* 감시 매크로 실행은 자기 `call_stack=[자기 경로]` 로 시작한다. 메인이 지나는 매크로를 감시가 불러도 순환이 아니다.

### 재개 (이어서 실행)

* `root.frames` 에 반복(`enter="loop"`, `done`)과 호출(`enter="call"`) 프레임이 쌓인다.
* 실패하면 `_note_failure` 가 **가장 안쪽** 위치 하나를 `failed_at` 에 남기고, 루트가 `Logs\resume.json` 에 쓴다.
* `--resume` 실행은 그 경로를 `_consume_resume` 으로 한 칸씩 따라 내려가 실패한 노드부터 다시 돈다.
* 실패 핀이나 onFail=continue 로 넘어가면 `_forget_failure` 가 기록을 지운다.
* 실패 핀으로 넘어간 노드가 곧바로 또 실패해 중단되면 `_fail_step` 이 넘겨 준 **처음 실패한 노드**(`_run_chain` 의 `fallback_of` → `origin`)를 남긴다. 노드 하나가 성공하면 끊긴다.

---

## 5. `graph_model.py` 구역 지도

| 구역 | 주요 이름 |
|---|---|
| 매개변수 | `PARAM_TYPES`, `declared_params`, `coerce_param`, `validate_params`, `bind_params`, `resolve_args`, `PARAM_REF`(`{"$param": 이름}`) |
| forEach | `foreach_spec`, `loop_params`, `validate_foreach`, `foreach_values` |
| 변수·출력·값 선 | `VARIABLES` `OUTPUTS` `LOCALS` `DATA_LINKS`, `declared`, `decl_types`, `initial_values`, `readable_types` / `writable_types`(이름 범위), `validate_decls`, `validate_names`, `validate_data`(검사의 입구), `pin_compatible`, `data_inputs` / `data_outputs`(노드의 값 핀), `DATA_TYPE_COLORS`, `PURE_TYPES`, `secret_names` |
| 값 핀으로 꺼낼 칸 | `PINNABLE`, `pinnable`, `validate_pins`, `pin_range_problem` |
| 흐름 살펴보기 | `stale_reads`(호출을 거치지 않고 그 출력을 읽는 값 선), `ends_without_return` |
| 트리 형식·requires | `tree_data_problems`, `REQUIRES`, `unknown_requires`, `uses_variables`, `stamp_requires` |
| 노드가 쓰는 값 이름 | `node_value_names(node)` — 노드 찾기(Ctrl+F)와 붙여넣기 뒤의 "없는 이름" 알림이 쓴다 |
| 이름 바꾸기 | `rename_decl`, `rename_uses`(한 매크로 안), `rename_call_io`(호출하는 쪽), `rename_output_uses`(돌려주기 노드), `drop_call_io` / `call_io_uses`(지워진 입력·출력을 호출하는 쪽에서 치우기) — 고치는 자리는 여기 한 곳에만 적는다 |
| 조건 | `CONDITION_TYPES`, `_all_conditions`, `compare_params` |
| 핀 | `EXEC_PINS`, `DEFAULT_PINS`, `FAIL_PIN`, `NO_FAIL_PIN`, `SKIP_PINS`, `LOOP_TYPES`, `exec_pins()`, `skip_pin()` |
| 상한 | `DEFAULT_MAX_STEPS`, `DEFAULT_MAX_SECONDS`, `MAX_CALL_DEPTH` (엔진의 `HARD_ITERATION_CAP` 은 `macro_engine`) |
| 그래프 | `Graph` (노드·링크 조작, `reachable`, `find_cycles`, `unbounded_cycles`, `validate`) |
| 매크로 참조 | `find_macros_root`, `family_root`, `is_sub_macro`, `list_sub_macros`, `resolve_macro_ref`, `list_macros`, `find_call_cycle` |
| 감시 | `watch_condition`, `handler_refs`, `handler_interval`, `validate_handler_decl`, `validate_watch`, `check_handler_refs`, `HANDLER_REPEAT_LIMIT`, `PAUSED_MARK` |
| 해상도 대응 | `SPACE_*`, `SAME_RECT_SLACK`, `REGION_PAD`, `Transform`, `scaling_of`, `validate_scaling`, `locate_image`, `capture_folders`, `scaled_image_path` |
| 노드 파라미터 검사 | `validate_node_params` (트리·그래프 공통, 오류와 경고 `cautions`) |
| 생성 / 변환 | `blank`, `from_tree` |

`Graph.validate()` 가 실행 전 검사의 입구다. 엔진(`GraphEngine.run`)과 편집기(`validate_macro`) 가 같은 함수를 쓴다.

---

## 6. 편집기 — `macro_editor.py`

### `MacroEditorApp` 구역 (파일 안의 `# ----` 머리줄 순서)

| 구역 | 대표 메서드 |
|---|---|
| 레이아웃·패널 | `_build_menu`(`widgets.MenuBar`), `_build_toolbar`, `_build_status`, `_build_body`, `_panel_*`, `_save_*_state` / `_restore_*_state` |
| 환경·도움말·최근 파일·예제 | `_check_environment`, `environment_blocked`, `show_environment`, `show_shortcuts`(`SHORTCUT_HELP`), `_note_recent`, `recent_macros`, `example_macros`, `open_example` |
| 실행 취소 | `mark_dirty` → `_schedule_history` → `_commit_history`; `undo`, `redo`, `_restore_snapshot`, `_sync_history_owner` |
| 노드 검색·찾기 | `open_node_palette`, `node_palette_items`, `add_from_palette`, `open_node_finder`, `reveal_node` |
| 매크로 라이브러리 | `refresh_library`, `insert_call_node`, 끌어다 놓기, `rename_macro`(호출 참조 갱신 `_rewrite_call_refs`), `duplicate_macro`, `delete_macro` |
| 하위 매크로 | `refresh_submacros`, `new_submacro`, `rename_submacro`, `delete_submacro` |
| 프로젝트 패널 연동 | `open_macro_path`, `assign_image_to_selected`, `find_image_users`, `rename_image_references`, `check_call_targets`, `check_handler_targets` |
| 모드 | `apply_mode`(트리/그래프 전환), `on_node_selected`, `convert_to_graph` |
| 트리·단계 편집 | `refresh_tree`, `add_step`, `delete_step`, `move_step` (트리 형식 전용) |
| 속성 패널 | `build_properties` → `schema.fields_for(type)` 를 돌며 `build_field`; `condition` 은 `ConditionEditor`, `target` 은 image/point/offset 묶음 |
| 피커·해상도 | `_pick_point`, `_pick_region`, `_capture_image`, `_stored_point`/`_stored_region`(현재 화면 값을 기준 좌표로 되돌림), `_pick_screen_point`(변환 없이 저장), `_pick_window`(창 조건 세 칸 채움) |
| 파일 | `new_macro`, `open_macro`, `save_macro`, `save_macro_as` |
| 도구 | `edit_settings`, `edit_watch`, `_build_param_editor`, `validate_macro` |
| 실행 | `run_macro`, `run_from_selected_node`, `resume_macro`, `toggle_pause`, `_drain_log`, `_on_run_done`, `_notify_run_done` |

### 실행 취소가 도는 방식

편집 동작마다 되돌리는 코드를 두지 않는다. **매크로 데이터를 고치는 모든 코드가 `mark_dirty()` 를
부른다**는 약속 하나에 걸려 있다.

```text
mark_dirty() → _schedule_history()  350ms 뒤로 예약 (연달아 오면 다시 미룸 = 한 단계로 묶임)
_commit_history()                   끄는 중(canvas.dragging())이면 또 미룸
  → history.commit(macro.data)      지난 스냅샷과 다르면 undo 쪽에 쌓음
undo() / redo()
  → flush_property_edits            속성칸에 치던 값 먼저 반영
  → history.undo(data)              아직 기록 안 된 변경도 여기서 기록한 뒤 되돌림
  → _restore_snapshot               같은 dict 를 비우고 채움 → apply_mode() 로 화면 다시 지음
```

* 기록의 주인은 `Macro` **객체**다. `self.macro` 가 다른 객체로 바뀌면 `apply_mode` 안의
  `_sync_history_owner` 가 기록을 비운다. 되돌릴 때 `self.macro` 를 새로 만들면 안 되는 이유다.
* `lastSelected` 는 스냅샷에서 뺀다 (`history.IGNORED_KEYS`). 노드를 눌러 보기만 해도 바뀌는 값이다.
* 파일 조작(이미지 복사, 매크로 이름 변경, 하위 매크로 삭제)은 되돌려지지 않는다. 데이터만 되돌린다.
* 트리 → 그래프 변환(`convert_to_graph`)은 같은 dict 를 비우고 채우므로 되돌릴 수 있다.

### 대화상자의 취소

매크로 설정(`edit_settings`), 감시 매크로(`edit_watch`), 조건 편집(`ConditionEditor._edit_dialog`)은
열려 있는 동안 실제 데이터를 고치는 위젯을 쓴다. [취소]·Esc·창 닫기가 정말 취소가 되도록:

* `_quiet_until_closed(dialog)` — 대화상자가 떠 있는 동안 `mark_dirty()` 가 아무 일도 하지 않는다
  (`_quiet_edits`). 창이 어떤 경로로 닫히든 `<Destroy>` 에서 한 번만 풀린다.
* 열 때 건드릴 수 있는 최상위 키(`_SETTINGS_KEYS`, `_WATCH_KEYS`)를 떠 두고, 취소하면 되돌린다.
  확인하면 떠 둔 값과 달라졌을 때만 `mark_dirty()` 를 한 번 부른다 (실행 취소 한 단계).
* 설정의 [확인]은 모든 칸을 먼저 검사한 뒤에 적용한다. 틀린 칸이 있으면 아무것도 바뀌지 않는다.
* 새 대화상자가 데이터를 고친다면 같은 방식으로 만든다. 테스트는 `dialog.apply_changes` /
  `dialog.cancel_changes` 로 누른다.

### 파일 조작과 열려 있는 매크로

`rename_macro` / `delete_macro` / `foldarize_macro` 는 지금 열린 매크로가 대상 자신, 그 폴더 안의
하위 매크로, 호출하는 쪽 중 무엇인지 먼저 본다 (`_open_macro_inside`, `_open_macro_among`).
걸리면 저장 여부를 묻고, 끝난 뒤 `_reload_macro` 로 디스크에서 다시 읽는다. 호출 참조는
`_rewrite_call_refs` 가 고친다. 이미지 이름은 `schema.image_params` / `schema.rewrite_images` 로
찾으므로 조건 안의 이미지와 드래그의 양 끝 이미지도 따라온다.

### 속성 패널을 다시 짓는 때

`build_properties` 는 위젯을 전부 부수고 새로 만든다. Tk 에서 위젯 하나를 만들어 화면에 올리는 데
1ms 안팎이 들어서 노드 하나에 50~75ms 다 (2026-11-23 실측, 이 비용 자체는 줄이지 못했다).

* 마우스로 **이미 고른 노드를 다시 누를 때**는 짓지 않는다 (`on_node_selected(pressed=True)` →
  `_properties_current`). 패널이 그 노드를 보여 주고 있고, 지은 뒤로 `mark_dirty()` 가 한 번도
  불리지 않았을 때만이다 (`_edit_serial`, `_props_built`). 실측 75ms → 12ms.
* 그래서 **데이터를 고치고 `mark_dirty()` 를 빼먹으면** 실행 취소뿐 아니라 속성 패널도 낡은 값을 보여 준다.
* 코드가 `on_node_selected(id)` 나 `build_properties()` 를 직접 부르면 늘 다시 짓는다.

### 내부 오류

tkinter 콜백에서 난 예외는 `_on_callback_error` (`root.report_callback_exception`) 가 받아
`_crash_log` 로 파일에 남기고 로그 패널과 상태 줄에 알린다. 편집기는 계속 돈다.

### 검사 결과 표시

`validate_macro` → `_mark_problem_nodes` 가 메시지 속의 노드 id (`NODE_ID_RE`) 를 찾아
`NodeCanvas.set_problems({id: "err"|"warn"})` 로 넘기고, 캔버스가 노드 모서리에 표식을 그린다.
로그에서는 `LINKABLE_PREFIXES` 로 시작하는 줄(검사 결과)의 id 만 누를 수 있다 (`_insert_log`, `_on_log_link`).
실행 로그의 `(n12)` 는 호출된 매크로의 노드일 수 있어서 바로가기로 삼지 않는다.

### 필드 타입과 위젯

`schema` 의 필드 `type` 은 `build_field` 의 분기로 위젯이 된다.

* 입력: `bool`, `choice`, `keycombo`, `macro_ref`, `param_name`, `var_name`(값을 넣을 수 있는 이름만), `var_value`(값 또는 `$이름`), `foreach`, `call_args`, `call_into`(출력을 받을 변수), `return_values`(돌려주기 노드의 출력 값), `text`, 그 밖(`str`/`int`/`float` 등 한 줄 입력)
* 집기 버튼 (`_add_field_buttons`): `image`, `point`, `points`, `rgb`, `region`,
  `screenpoint`(해상도 변환·화면 밖 경고 없이 찍은 그대로), `window`(창을 눌러 `title`/`windowClass`/`process` 채움)
* 글자 ↔ 값 변환: `_value_to_text`, `_text_to_value` (`int`, `float`, `points`, `tolerance` …)
* 특수: `condition` → `ConditionEditor`, `target` → `build_properties` 안에서 image/point/targetOffset 으로 펼침
* `space` 필드는 `field_visible()` 이 해상도 대응 매크로에서만 보여 준다.

### 캔버스 — `node_canvas.NodeCanvas`

* 노드 색은 `schema.STEP_TYPES[type]["group"]` → `GROUP_COLORS`. 없는 그룹이면 `DEFAULT_COLOR`.
* 노드 아래 요약 줄은 `schema.summarize()` 의 `—` 뒤 부분 (`_detail`).
* 핀 목록은 `graph_model.exec_pins(type)`. 썸네일은 `schema.image_params()` 로 이미지 필드를 찾는다.
* 노드 추가: `add_node(stype)` → `schema.new_step(stype)` + `Graph.add_node`. 호출 노드는 `add_call_node(ref)`.
* Tab / 빈 곳 더블클릭 / 우클릭 메뉴 첫 줄 → `app.open_node_palette` (이름으로 검색해 추가).
  팔레트 목록은 `schema.STEP_TYPES` 에서 만들어지므로 노드를 추가해도 따로 등록할 것이 없다.
* `reveal_node(id)` 는 고르고 가운데로 옮긴다. `center_on_node` 는 보는 위치만, `focus_node` 는 선택만 바꾼다.
* `dragging()` — 노드를 끌거나 연결선을 긋는 중. 편집기가 실행 취소 기록을 끊지 않는 데 쓴다.
* `redraw()` 는 **보이는 것만** 그린다 (`_viewport`, `_in_view`, 여유 `VIEW_MARGIN`). 선은 양 끝
  노드가 아니라 곡선의 네 점이 만드는 사각형으로 가른다. 그래서 캔버스 아이템으로 노드를 찾으면
  안 된다 — 범위 선택 등은 `node_rect` 좌표로 계산한다. `drawn_nodes` 는 마지막에 그린 노드 수.
  실측(2026-11-23): 노드 40개 21ms → 8ms, 200개 90ms → 7~10ms.
* 호출 노드의 **값 줄** (`value_rows`, `_draw_values`) 은 대상 매크로의 입력 선언에서 만든다. 선언은
  편집기의 `call_decls(ref)` 가 캐시한다 (`DECL_CACHE_SECONDS` 동안은 파일을 보지 않고, 그 뒤에는 수정
  시각이 달라졌을 때만 다시 읽는다. 저장·라이브러리 새로 고침·매크로 전환 때 `forget_call_decls`).
  값 줄은 **실행 핀 줄 아래**에만 붙어서 `_output_anchor` 가 그대로다 (그어 둔 선의 모양이 변하지 않는다).
  줄마다 누를 판을 깔지 않고 어느 줄인지는 높이로 계산한다 (`value_row_at`).
  글자 폭은 `_text_width` 가 기억한다 (`_width_cache`) — `Font.measure` 는 Tcl 을 다녀오는 호출이라
  값 줄을 넣자 그리는 시간의 큰 몫이 됐다.
  실측(2026-12-08, 다시 그리기 중앙값): `MBM_Daily`(노드 40, 값 줄 5) 7.8ms → 6.8ms.
  호출 노드만 40개·값 줄 120개 9.1ms → 11.4ms, 200개·값 줄 600개 10.3ms → 13.5ms
  (축소 0.4 배: 27.9 → 39.1ms, 40.8 → 55.4ms). 폭 캐시 전에는 각각 20ms, 21ms 였다.
* **값 핀과 값 선.** 값 줄은 호출 말고도 값 넣기(`value`)·돌려주기(출력마다)에 생긴다. 값 읽기 노드
  (`graph_model.is_pure`)는 실행 핀 없이 한 줄만 그린다. 값 핀의 자리는 `data_anchor(node, 쪽, 핀)`,
  타입은 `data_pin_type`. 어느 줄인지는 `value_row_hit`(줄 전체 = 선을 놓는 자리), 값 핀을 잡았는지는
  `data_pin_at`(줄 끝 `PIN_GRAB` 만 = 선을 긋기 시작하는 자리, 나머지는 노드를 끄는 자리). 긋는 중은
  `_connect_data`, 고른 값 선은 `selected_data_link = (도착 노드, 입력)`, 캔버스 태그는 `dwire:도착:입력`.
  잇고 빼는 것은 `connect_data` / `disconnect_data` (타입 확인, 로그, `mark_dirty`, 속성 패널 다시 짓기).
  이름의 타입은 `_scope_types()` 가 다시 그릴 때마다 한 번 읽는다.
* 한 번 그리는 동안의 값 줄과 "선이 꽂힌 입력" 집합은 `_frame` 에 기억한다 (그리는 중이 아니면 None 이라
  늘 새로 계산한다). 값 선마다 양 끝 노드의 값 줄을 다시 만들면 선 수 × 줄 수가 된다.
  실측(2026-12-08, 호출 200개·값 줄 800개·값 선 199개): 캐시 전 36.7ms, 후 15.8ms (값 선 없을 때 14.6ms).
* 일반 노드가 `pins` 로 꺼낸 칸도 값 줄이 된다 (`_value_rows`, 이름은 `schema.field_label`). 켜고 끄는
  것은 편집기의 `set_field_pin(node, 칸, 켬)` — `build_field` 가 `pinnable_type` 이 있는 칸에 [값 핀] 을
  붙인다 (`pin_toggles`). 끌 때 꽂혀 있던 값 선을 함께 뺀다.
* 값 줄을 우클릭하면 `promote_pin(노드, 핀)` 이 그 값을 변수로 꺼낸다: 선언 추가 (적혀 있던 값이 기본값,
  하위 매크로에서는 `locals`), 값 읽기 노드 추가, 값 선 연결을 한 번에 한다.
* `auto_layout` 은 실행 선을 따라 열로 놓고, 값 읽기 노드는 그 값을 받는 노드의 바로 위에 쌓는다
  (어디에도 안 꽂힌 것은 떨어진 노드들과 함께 아래). 값 읽기 노드가 없는 그래프의 결과는 예전과 같다.

---

## 7. 새 노드 종류 추가 체크리스트

말단 노드(흐름을 바꾸지 않는 동작)를 추가할 때 고칠 곳이다.

1. **`schema.STEP_TYPES`** 에 항목 추가 — `label`, `group`, `fields`.
   새 그룹이면 `node_canvas.GROUP_COLORS` 에도 색을 넣는다.
2. **`schema.summarize`** — 노드 요약 줄이 필요하면 분기 추가.
   이미지 필드 이름이 `image` 가 아니면 `schema.image_params` / `rewrite_images` 도 본다
   (썸네일, 이미지 이름 변경, 복사/붙여넣기가 이것을 쓴다).
3. **`macro_engine.Engine._dispatch`** — 실행 분기 추가. 성공 `True` / 실패 `False`.
   정의가 잘못됐으면 `MacroError`. 기다리는 동작이면 `_watched()` 를 거친다.
   한글 서식 문자열은 `u"..."`. 전역 함수(`click()` 등) 대신 `self.screen` / `Region` 메서드.
4. **`graph_model.validate_node_params`** — 필수 필드 검사 (오류) / 주의할 점 (cautions).
5. 핀이 `next` + `fail` 이 아니면 `graph_model.EXEC_PINS`, `SKIP_PINS`, `NO_FAIL_PIN`.
6. 새 필드 `type` 이 필요하면 `MacroEditorApp.build_field`(와 필요하면 `_add_field_buttons`, `_text_to_value`).
7. 좌표를 갖는 노드면 해상도 대응: 엔진은 `_map_point`/`_make_region`, 편집기는 `_stored_point`/`_stored_region`.
   게임 창과 무관한 화면 좌표(예: `moveWindow.point`)는 변환하지 않는다 — 필드 타입을 `screenpoint` 로 둔다.
8. **테스트** — `selftest.py` 의 `engine_steps` 목록에 이름 추가 (스키마와 대조한다).
   `guitest.py` 는 `STEP_TYPES` 전체의 폼 생성을 자동으로 돈다. 실행 확인은 `graphtest.py` 에 사례 추가.
9. **문서** — `Docs\Macro-Format.md` 의 "단계 종류" 절.

**흐름 노드**(`if`/`repeat`/`call`/`break` 같은 것)는 `_dispatch` 가 아니라
`GraphEngine._run_chain` 에서 가로채야 하고, 재개 프레임(`root.frames`)과
`_on_failure` 처리를 함께 맞춰야 한다. 트리 형식 지원 여부(`Engine._dispatch`, `model.CONTAINER_KEYS`)도 정한다.

### 새 조건 종류

`graph_model.CONDITION_TYPES` + `Engine.evaluate` + `schema.CONDITION_TYPES` + `schema.describe_condition`.
감시 조건으로 쓸 수 있는 화면 조건이면 `macro_engine._SCREEN_CONDITIONS` 에도 넣는다
(감시는 기다리지 않고 한 번만 본다 — `_instant`).
`selftest.py` / `guitest.py` 가 두 `CONDITION_TYPES` 가 같은지 대조한다.

---

## 8. 편집기 ↔ 엔진 사이의 약속

어느 한쪽만 바꾸면 깨지는 것들이다.

| 약속 | 엔진 쪽 | 편집기 쪽 |
|---|---|---|
| 실행 인자 | `RunMacro.main` | `runner.run_macro` |
| 일시정지 신호 | `PauseGate` (`--pause-file`) | `runner.Job.pause` / `unpause`, `PAUSE_FILE` |
| 일시정지 로그 표식 | `graph_model.PAUSED_MARK` / `RESUMED_MARK` 를 찍음 | 같은 상수로 줄을 읽음 (`_note_pause_line`) |
| 재개 파일 | `macro_engine.RESUME_FILE` 쓰기·지우기 | `runner.RESUME_FILE` 읽기 (`read_resume`) |
| 노드 id 로그 | `_log_entry` 가 `(n12)` 를 붙임 | 캔버스 머리줄의 id 와 대조 |
| 노드·조건 목록 | `_dispatch`, `evaluate`, `graph_model.CONDITION_TYPES` | `schema.STEP_TYPES`, `CONDITION_TYPES` |
| 좌표 변환 | `graph_model.Transform` (공유) | 같은 클래스 |
| 창 노드 좌표계 | `window_util` 이 창을 다룰 때만 스레드를 DPI 비인식 문맥으로 바꿈 | 편집기가 DPI 비인식 프로세스라 [찍기] 값이 같은 좌표계 |
| 프로세스 이름 | `window_util.window_process` | `screenutil.window_process` — 둘 다 실행 파일 이름(`QueryFullProcessImageName` 의 마지막 조각) |

---

## 9. 테스트

모두 `python Tools\MacroEditor\<파일>` 로 돌린다 (작업 폴더 무관). 결과는 `PASS`/`FAIL` 줄과 끝의 합계.

| 파일 | 대상 | 필요한 것 | 입력을 보내나 |
|---|---|---|---|
| `selftest.py` | 스키마·데이터 모델·검증 규칙·변환 계산 (GUI 없음) | 없음 | 아니오 |
| `guitest.py` | 편집기 코드 경로. 위젯 생성 함수를 직접 부름 (창은 띄우지 않음) | tkinter | 아니오 |
| `scaletest.py` | 해상도 대응. RunMacro 를 `--simulate-*` 로 실제 실행 | Java + OculiX | **아니오** (게임 켜 둬도 됨) |
| `datatest.py` | 변수·입력·출력·값 선. RunMacro 를 실제 실행하되 로그·대기·분기·반복·호출과 값 노드만 쓴다 | Java + OculiX | **아니오** (게임 켜 둬도 됨) |
| `graphtest.py` | 그래프 실행 전체를 실제 OculiX 로 | Java + OculiX, 화면보호기 꺼짐 | **예** — 게임을 끄고 돌린다 |
| `Scripts\Tests\GuiAutomationTest.sikuli` | OculiX 기본 기능 20항목 | `TestTarget.ps1` 창 | 예 |

* 테스트는 사용자의 `Macros\` 에 기대지 않는다 (git 밖이라 새로 받은 사람에게는 없다).
  `guitest` 는 `testdata\Example` 과 직접 만든 호출 예시로 임시 매크로 폴더를 채워
  `macro_editor.MACROS_DIR` 로 삼는다 (`MACROS_TEST`). 실제 `Macros\RunHyperV` 의 이미지가
  필요한 썸네일 검사만 예외이고, 없으면 `[SKIP]` 으로 적고 끝줄에 건너뜀 수를 낸다.
* `graphtest.py` 의 글자 인식 실측은 `Scripts\Tests\TestTarget.ps1` / `OcrTarget.ps1` 창이 떠 있을 때만
  돌고, 없으면 **건너뛴 채 통과**로 끝난다. 결과의 건너뜀 수를 확인한다.
* 무엇을 고쳤을 때 무엇을 돌리는지:

| 고친 곳 | 돌릴 것 |
|---|---|
| `graph_model.py` | `selftest` → `guitest` → `datatest` → `graphtest` |
| `macro_engine.py`, `RunMacro.py` | `datatest` → `graphtest` (해상도 관련이면 `scaletest` 도) |
| `scale_runtime.py`, `Transform` | `selftest` → `scaletest` |
| `schema.py`, `model.py`, `history.py`, `paths.py`, `envcheck.py` | `selftest` → `guitest` |
| 편집기 UI 파일 | `guitest` |

최근 결과 기록은 `Docs\Environment.md` 의 "테스트 결과" 절.

---

## 10. 경로를 찾는 방식

경로는 코드에 적지 않는다. 프로젝트를 다른 곳에 풀어도 그대로 돈다.

| 값 | 어떻게 정해지나 |
|---|---|
| 프로젝트 루트 | `paths.PROJECT` — `Tools\MacroEditor` 의 두 단계 위. 실행 파일 배포본(`paths.FROZEN`)에서는 **exe 가 놓인 폴더**. `runner`, `runlog`, `macro_editor`, 테스트가 이것을 쓴다 |
| 편집기 설정 `layout.json` | `settings.PATH` — `OCULIX_EDITOR_SETTINGS` → 소스 실행이면 `Tools\MacroEditor\`, 배포본이면 exe 옆 |
| 예제 | `paths.EXAMPLES_DIR` — `<프로젝트>\Examples` |
| `Scripts\Common` (엔진 쪽) | `RunMacro.py` / `ReadPixel.py` 의 `_add_common_to_path` — `getBundlePath()` → `__file__` → `sys.argv[0]` 순서로 `.sikuli` 위치를 얻어 계산 |
| Java | `paths.java()` — 편집기 설정 → `OCULIX_JAVA` → `Runtime\*\bin\java.exe` → `JAVA_HOME` → PATH → `D:\Apps\jdk-*` |
| OculiX IDE JAR | `paths.ide_jar()` — 편집기 설정 → `OCULIX_JAR` → `Runtime\oculixide-*.jar` → `D:\Apps\oculixide-*.jar` |
| 재개 파일 `Logs\resume.json` | `macro_engine.RESUME_FILE`(자기 위치에서 계산), `runner.RESUME_FILE` |
| 대상 창 상태 파일 | `TestTarget.ps1` / `OcrTarget.ps1` 이 `$PSScriptRoot` 에서 계산 |

* `runner.JAVA` / `runner.IDE_JAR` 는 import 시점에 찾은 값이다. 못 찾으면 `None` 이고
  `runner.available()` 이 무엇이 없는지 알려 준다. 환경 점검에서 경로를 바꾸면 `runner.configure()` 가 다시 찾는다.
* 마지막 `D:\Apps` 는 이 프로젝트가 만들어진 PC 의 위치다 (`paths.LEGACY_DIR`). 설정 없이도 기존 환경이 돌게 하는 예비다.
* **실행 파일 배포본.** exe 안에는 편집기 모듈과 `graph_model` 이 묶여 있고, 엔진(`Scripts\`)은
  Java 가 디스크에서 읽으므로 exe 옆에 파일로 둔다. `__file__` 은 `_internal\` 안을 가리키므로
  새 코드에서 프로젝트 위치를 `__file__` 로 계산하지 말고 `paths.PROJECT` 를 쓴다.
  exe 는 pythonw 와 같은 매니페스트라 **DPI 비인식**이다 (8절의 좌표계 약속이 그대로 선다).
  관리자 권한은 `macro_editor._relaunch_elevated` 가 시작할 때 UAC 로 다시 띄워 얻는다
  (`--noadmin` 으로 건너뜀, 배치 파일의 `noadmin` 과 같은 역할).
* 아직 고정 경로가 남은 곳: `Scripts\Tests\` 의 일회성 진단 스크립트(`*Probe.sikuli`, `SettleLive.sikuli`)의
  `sys.path.append` 와 머리 주석의 사용 예. 편집기와 실행기는 이것들을 부르지 않는다.

---

## 11. 자주 밟는 함정

규칙 자체는 `CLAUDE.md` 에 있다. 코드에서 마주치는 위치만 적는다.

* Jython 에서 한글 서식은 `u"..."` — `macro_engine` 전체, `RunMacro.say`.
* 엔진은 OculiX 전역 함수를 못 부른다 — `macro_engine` 머리 주석, `Environment.md` Known Issues 8.
* Java 예외는 `Exception` 으로 안 잡힌다 — `except (Exception, Throwable)`.
* Python 3 `round()` 는 2.7 과 다르다 — `graph_model._rounded` 를 쓴다.
* tkinter 는 위젯 부모를 못 바꾼다 — 도킹이 패널을 다시 짓는다. 콜백 안에서 패널을 다시 지으면
  호출 중인 위젯이 사라지므로 `after_idle` 로 미룬다 (`_repeat_mode_condition`).
* `.bak-*` 파일이 소스 옆에 많다 (git 제외). 검색 결과에 섞이므로 무시한다.
* Jython 에서 Java `char[]` 는 `jarray.zeros(n, Character.TYPE)` 로 만든다. 타입 코드 `"c"` 는
  JNA 인자로 넘어가지 않는다 (`GetWindowText(): 2nd arg can't be coerced to char[]`) — `window_util`.
* JVM 은 DPI 인식, 편집기는 DPI 비인식이라 Win32 창 좌표가 다르다. 창 노드는
  `SetThreadDpiAwarenessContext` 로 맞추고, 문맥과 무관하게 물리값을 주는 `DwmGetWindowAttribute`
  만 따로 환산한다 — `window_util` 머리 주석.
* tkinter 객체를 버린 뒤 **다른 스레드에서 GC 가 돌면** `Variable.__del__` 이 메인 루프를 기다린다.
  메인이 그 스레드를 기다리는 중이면 둘 다 멈춘다. 그래서 `hotkey.start()` 가 스레드를 띄우기 전에
  메인에서 `gc.collect()` 한다. 증상은 속성 폼을 많이 만든 뒤 F6 등록이 "응답이 없습니다".
* 편집기는 닫을 때 `layout.json` 을 쓴다. 확인용으로 띄울 때는 `OCULIX_EDITOR_SETTINGS` 로 임시 파일을
  가리킨다 (`.claude\skills\editor-ui-check\scripts\capture-editor.ps1` 이 그렇게 한다).
* 분할선은 **비율**(`ratios`)로 저장·복원한다. 픽셀(`sashes`)은 예전 설정 파일을 읽기 위한 것이다.
  픽셀만 쓰면 작은 창으로 한 번 열었을 때 오른쪽·아래 패널이 구석에 밀린 채 저장돼 굳는다 — `docking`.
* Windows 의 메뉴 막대는 OS 가 그려서 어둡게 칠할 수 없다. `root.config(menu=...)` 대신 `widgets.MenuBar` 를 쓴다.
* `PrintWindow` 캡처는 캡처하는 쪽도 DPI 비인식이어야 크기가 맞는다. DPI 인식으로 바꾸면 물리 크기
  비트맵 구석에 그림이 작게 그려진다. 별도 창(팔레트, 대화상자)은 찍히지 않는다.
* `TestTarget.ps1` 을 `Start-Process -WindowStyle Hidden` 으로 띄우면 **폼도 숨는다**
  (`IsWindowVisible` 0, 사각형은 있음). 콘솔만 숨기려면 `-WindowStyle Hidden` 을 powershell 인자로 넘긴다.
