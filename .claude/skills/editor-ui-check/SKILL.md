---
name: editor-ui-check
description: 매크로 편집기(PySide6)의 화면을 실제로 띄워 창만 그림으로 저장해 눈으로 확인한다. 편집기 UI 를 고친 뒤, "화면 확인해줘", "어떻게 보이는지 봐줘", 레이아웃·테마·툴바·패널·대화상자 변경을 검증할 때 쓴다. 사용자의 창 배치 설정을 덮어쓰지 않고, 포커스를 가져가지 않고, 다른 창을 찍지 않는다.
---

# 편집기 UI 확인

`qttest.py` 는 동작을 본다. 글자가 잘리거나 패널이 구석으로 밀리는 것은 잡지 못한다.
UI 를 고쳤으면 한 번은 눈으로 본다.

## 창 전체

편집기는 스스로 찍는다 (`app.py --shot`).

```powershell
$env:OCULIX_EDITOR_SETTINGS = "<scratchpad>\layout.json"     # 사용자의 layout.json 을 건드리지 않는다
.venv\Scripts\python.exe Tools\MacroEditor\app.py Examples\FirstMacro\macro.json --shot <scratchpad>\editor.png
Remove-Item Env:OCULIX_EDITOR_SETTINGS
```

그 뒤 `Read` 도구로 PNG 를 연다. 결과는 프로젝트 폴더가 아니라 scratchpad 에 둔다.

* 포커스를 가져가지 않고(`WA_ShowWithoutActivating`), 다른 창이 찍히지 않고, 저장한 뒤 스스로 끝난다.
  `--shot` 일 때는 설정을 저장하지 않고 관리자 권한도 묻지 않는다.
* 창이 늦게 채워지면 `--shot-delay <ms>` 를 늘린다 (기본 900).
* 실행은 반드시 `.venv` 의 Python 으로 한다. PC 의 Python 에는 PySide6 가 없다.
* 설정 파일을 격리하지 않은 `--shot` 은 사용자의 `layout.json` 을 **읽는다** (창 크기·패널 배치가 사용자 것으로
  나온다). 쓰지는 않지만, 처음 쓰는 사람이 보는 화면을 보려면 위처럼 빈 임시 파일을 가리킨다.
* **실행 파일 배포본**도 같다: `dist\OculixMacroEditor\매크로 편집기.exe --noadmin --shot <png> <macro.json>`.

## 특정 상태, 대화상자

노드를 고른 상태, 검사 표식, 대화상자는 작은 Python 파일로 만든다 (scratchpad 에 두고 끝나면 지운다).

```python
# -*- coding: utf-8 -*-
import os, sys
os.environ["OCULIX_EDITOR_SETTINGS"] = r"<scratchpad>\layout.json"   # 다른 import 보다 먼저
sys.path.insert(0, r"<프로젝트>\Tools\MacroEditor")
import shared_path                                    # noqa
from PySide6.QtCore import Qt
import app as qt_app, main_window
from dialogs.macro_settings import MacroSettingsDialog

app = qt_app.create_app()
window = main_window.MainWindow()
window.document.load(r"<프로젝트>\Examples\FirstMacro\macro.json")
window.setAttribute(Qt.WA_ShowWithoutActivating); window.show()
app.processEvents()
window.scene.select_ids(["n2"]); window.validate_macro(); app.processEvents()
qt_app.save_shot(window, r"<scratchpad>\state.png")

dialog = MacroSettingsDialog(window)                  # 대화상자는 띄우고 grab() 한다
dialog.setAttribute(Qt.WA_ShowWithoutActivating); dialog.show()
for _ in range(5): app.processEvents()
dialog.grab().save(r"<scratchpad>\dialog.png"); dialog.close()
```

* `window.close()` 를 부르지 않는다 — 닫을 때 설정을 저장한다. 스크립트가 끝나면 그냥 사라진다.
* 대화상자를 `exec()` 나 `window.run_dialog()` 로 띄우지 않는다. 닫힐 때까지 멈춘다.

## 한계 — 그림으로 확인되지 않는 것

* **제목 표시줄 색**. DWM 이 그리는 부분이라 `grab()` 에 들어가지 않는다.
* **화면 집기 오버레이** (화면 전체를 덮는 반투명 창), 우클릭 메뉴, 툴팁. 실제 화면 위에서만 의미가 있다.
* 마우스 조작의 느낌 (드래그, 연결선 긋기, 휠 확대).

이것들은 `qttest` 의 동작 검사와 사용자의 직접 확인에 맡기고, 보고할 때 "눈으로는 확인하지 못했다" 고 적는다.

## 볼 것

* 글자가 잘리거나 겹치지 않는가. 특히 좁은 창과 125%·150% 배율에서.
* 패널 다섯 개(라이브러리, 하위 매크로, 프로젝트, 속성, 실행 로그)가 모두 보이는가.
* 색: 밝은 OS 기본 위젯이 섞이지 않았는가. 색은 `colors.py` 의 상수를 쓰고 코드에 직접 적지 않는다.
* 흐린 설명 글(`properties.form.dim_label`)이 읽히는가.
* 화면의 글이 한국어인가 (Qt 기본 버튼도 `app.install_korean` 으로 한국어가 된다).
* 고치기 전 화면과 나란히 놓고 의도하지 않은 변화가 없는가.

## 고칠 때 지킬 것

* 새 버튼에는 `setToolTip` 을, 새 동작에는 메뉴 항목과 단축키 도움말(`helptext.SHORTCUT_HELP`)을 함께 단다.
* 매크로 데이터를 고치는 코드는 `document.mark_dirty()` 로 이어져야 한다 (실행 취소 기록이 거기에 걸려 있다).
* 대화상자는 `MainWindow.run_dialog` 로 띄운다 (`qttest` 가 바꿔 끼운다). 메시지 상자도 `ask_*` / `show_*` 로만.
* 치운 위젯의 부모를 `None` 으로 떼지 않는다 (`Docs\Architecture.md` 11절).

끝나면 `.venv\Scripts\python.exe Tools\MacroEditor\qttest.py` 를 돌린다 (`run-tests` skill).
