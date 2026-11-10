---
name: editor-ui-check
description: 매크로 편집기(tkinter)의 화면을 실제로 띄워 창만 캡처해 눈으로 확인한다. 편집기 UI 를 고친 뒤, "화면 확인해줘", "어떻게 보이는지 봐줘", 레이아웃·테마·툴바·패널 변경을 검증할 때 쓴다. 사용자의 창 배치 설정을 덮어쓰지 않고, 다른 창을 찍지 않고, 프로세스를 죽이지 않는 캡처 스크립트를 포함한다.
---

# 편집기 UI 확인

`guitest.py` 는 위젯을 만들 수 있는지만 본다. 글자가 잘리거나 패널이 구석으로 밀리는 것은
잡지 못한다. UI 를 고쳤으면 한 번은 눈으로 본다.

편집기는 두 벌이다 (`Docs\Qt-Migration.md`). 고친 쪽에 맞는 방법을 쓴다.

## Qt 편집기 (`Tools\MacroEditorQt`) 캡처

Qt 편집기는 스스로 찍는다. 아래 캡처 스크립트(`capture-editor.ps1`)는 쓰지 않는다.

```powershell
$env:OCULIX_EDITOR_SETTINGS = "<scratchpad>\layout.json"     # 사용자의 layout.json 을 건드리지 않는다
.venv\Scripts\python.exe Tools\MacroEditorQt\app.py --shot <scratchpad>\editor.png
Remove-Item Env:OCULIX_EDITOR_SETTINGS
```

* 포커스를 가져가지 않고(`WA_ShowWithoutActivating`), 다른 창이 찍히지 않고, 저장한 뒤 스스로 끝난다.
* 창이 늦게 채워지면 `--shot-delay <ms>` 를 늘린다 (기본 700).
* 특정 상태(노드를 고른 상태 등)는 작은 Python 파일에서 `app.create_app()` 으로 창을 만들어
  상태를 잡고 `app.save_shot(window, path)` 를 부른다.
* 실행은 반드시 `.venv` 의 Python 으로 한다. PC 의 Python 에는 PySide6 가 없다.
* 대화상자·팝업은 그 위젯에 `grab().save()` 를 부르면 따로 찍을 수 있다 (tkinter 쪽과 다른 점).
* 끝나면 `.venv\Scripts\python.exe Tools\MacroEditorQt\qttest.py` 를 돌린다.

## tkinter 편집기 (`Tools\MacroEditor`) 캡처

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .claude\skills\editor-ui-check\scripts\capture-editor.ps1 `
    -Out <scratchpad>\editor.png -Fresh -Macro Macros\ExampleGraph\macro.json
```

그 뒤 `Read` 도구로 PNG 를 연다. 결과는 프로젝트 폴더가 아니라 scratchpad 에 둔다.

| 인자 | 뜻 |
|---|---|
| `-Out` | 저장할 PNG (필수) |
| `-Macro` | 열어 둘 매크로. 없으면 지난번에 보던 매크로 |
| `-Fresh` | 저장된 설정 없이 띄운다 = **처음 쓰는 사람이 보는 화면**. 기본 배치를 볼 때 쓴다 |
| `-Script` | `macro_editor.py` 대신 돌릴 Python 파일. 특정 상태를 만들어 찍을 때 (아래) |
| `-WaitSec` | 창이 뜬 뒤 기다릴 초 (기본 3) |
| `-Keep` | 닫지 않고 둔다. 이때는 직접 `WM_CLOSE` 로 닫아야 한다 |

스크립트가 지키는 것 — 고칠 때도 깨뜨리지 않는다.

* **사용자의 `layout.json` 을 쓰지 않는다.** 편집기는 닫을 때 창 크기와 패널 배치를 저장한다.
  그래서 `OCULIX_EDITOR_SETTINGS` 환경 변수로 임시 사본을 가리키게 한다. 이 격리 없이 편집기를
  띄웠다 닫아서 사용자의 배치를 망가뜨린 사고가 있었다. **캡처 말고 다른 이유로 편집기를 띄울 때도
  이 환경 변수를 건다.**
* `PrintWindow` 로 **편집기 창만** 찍는다. 화면 전체를 찍지 않는다 (다른 창의 내용이 들어간다).
* `CloseMainWindow`(WM_CLOSE) 로 닫는다. `Stop-Process` 를 쓰지 않는다. 안 닫히면 경고만 내고 둔다.
* 스크립트 내용은 ASCII 로 유지한다 (PowerShell 5.1 은 BOM 없는 파일을 ANSI 로 읽는다).

## 특정 상태를 찍기

노드를 고른 상태, 검사 표식이 붙은 상태 등은 작은 Python 파일로 만든다 (scratchpad 에 두고 끝나면 지운다).

```python
# -*- coding: utf-8 -*-
import sys, tkinter as tk
sys.path.insert(0, r"<프로젝트>\Tools\MacroEditor")
import macro_editor, model, theme, graph_model

root = tk.Tk(); theme.apply(root)
app = macro_editor.MacroEditorApp(root)
app.macro = model.Macro(graph_model.blank(u"화면 확인"))
app.apply_mode(); root.update()
node = app.canvas_view.add_node("click", 80, 80)
app.validate_macro()
app.macro.dirty = False      # 닫을 때 "저장할까요?" 가 뜨면 WM_CLOSE 로 안 닫힌다
root.mainloop()
```

`-Script <그 파일>` 로 넘긴다. 창 제목이 `OculiX` 로 시작해야 스크립트가 찾는다.

## 한계 — 캡처로 확인되지 않는 것

* **별도 창**(검색 팔레트, 툴팁, 대화상자, 우클릭 메뉴)은 찍히지 않는다. `PrintWindow` 는 창 하나만 그린다.
  이것들은 `guitest` 의 로직 검사와 사용자의 직접 확인에 맡기고, 보고할 때 "눈으로는 확인하지 못했다" 고 적는다.
* **제목 표시줄 색**. DWM 이 그리는 부분이라 캡처에는 늘 밝게 나온다.
* 마우스 조작 (드래그, 연결선 긋기, 휠 확대).

## 볼 것

* 글자가 잘리거나 겹치지 않는가. 특히 좁은 창(`-Fresh` 는 화면이 작으면 1300x740 안팎으로 뜬다)에서.
* 패널 여섯 개가 모두 보이는가. 실행 로그가 제목줄만 남지 않았는가.
* 색: 밝은 OS 기본 위젯이 섞이지 않았는가. 색은 `theme.py` 의 팔레트 상수를 쓰고 코드에 직접 적지 않는다.
* 흐린 글자(`FG_FAINT`)가 읽히는가. 설명 글은 `Dim.TLabel` 스타일.
* 고치기 전 화면과 나란히 놓고 의도하지 않은 변화가 없는가.

## tkinter 에서 자주 밟는 것

* 위젯의 부모를 바꿀 수 없어서 도킹은 패널을 **다시 짓는다**. 패널 안 위젯 참조는 `_before_dock_rebuild` 에서 비운다.
  콜백 안에서 패널을 다시 지으면 호출 중인 위젯이 사라진다 → `after_idle` 로 미룬다.
* 분할선 위치는 **비율**로 저장한다 (`docking.get_layout` 의 `ratios`). 픽셀만 쓰면 창 크기가 다른 PC 에서 패널이 구석으로 밀린다.
* Windows 의 메뉴 막대는 OS 가 그려서 색을 못 바꾼다. 그래서 `widgets.MenuBar` 를 쓴다. `root.config(menu=...)` 로 되돌리지 않는다.
* 새 버튼에는 `widgets.tip()` 으로 툴팁을, 새 동작에는 단축키 도움말(`SHORTCUT_HELP`)과 메뉴 항목을 함께 단다.
* 매크로 데이터를 고치는 코드는 끝에 `mark_dirty()` 를 부른다. 실행 취소 기록이 거기에 걸려 있다.

끝나면 `python Tools\MacroEditor\guitest.py` 를 돌린다.
