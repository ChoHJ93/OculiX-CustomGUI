---
name: run-tests
description: 이 프로젝트의 테스트(selftest, qttest, scaletest, graphtest)를 고친 파일에 맞게 골라 돌리고 결과를 판정한다. "테스트 돌려줘", "검증해줘", 코드 수정 뒤 확인, 커밋 전 확인에 쓴다. 실제 마우스·키보드 입력을 보내는 테스트의 사전 확인과, 환경 탓 실패와 코드 탓 실패를 가르는 방법을 담고 있다.
---

# 테스트 실행과 판정

## 1. 무엇을 돌릴지

고친 파일로 정한다. 왼쪽부터 순서대로, 앞이 실패하면 뒤는 돌리지 않는다.

| 고친 곳 | 돌릴 것 |
|---|---|
| `graph_model.py` | `selftest` → `qttest` → `graphtest` |
| `macro_engine.py`, `RunMacro.py`, `window_util.py`, `pixel_util.py` | `graphtest` (해상도 관련이면 `scaletest` 도) |
| `scale_runtime.py`, `Transform` | `selftest` → `scaletest` |
| 화면과 무관한 편집기 모듈 (`schema`, `model`, `history`, `paths`, `envcheck`, `runner`, `runlog`, `settings`, `hotkey`, `notify` …) | `selftest` → `qttest` |
| 편집기 화면 코드 (`main_window.py`, `graph\`, `properties\`, `dialogs\`, `picking\`, `panels\` …) | `qttest` (+ 눈으로 확인은 `editor-ui-check` skill) |
| `Tools\Build\build-release.ps1`, 배포에 들어가는 것 | `qttest` → 빌드 → exe 를 `--noadmin --shot` 으로 띄워 본다 (`editor-ui-check`) |

**`qttest` 는 `.venv` 의 Python 으로** 돌린다. PC 의 Python 에는 PySide6 가 없다.
`.venv` 가 없으면 `python -m venv .venv` 후 `.venv\Scripts\python.exe -m pip install -r Tools\MacroEditor\requirements.txt`
(PyPI 에서 고정 버전을 받는다 — 처음이면 사용자에게 알리고 한다).

```powershell
python Tools\MacroEditor\selftest.py                     # 몇 초. 화면 없음 (F24 를 잠깐 전역 등록한다)
.venv\Scripts\python.exe Tools\MacroEditor\qttest.py     # 1~2분. 창을 띄우지 않고 입력도 보내지 않는다
python Tools\MacroEditor\scaletest.py                    # 분 단위 (사례마다 JVM 을 띄운다). 입력은 보내지 않는다
python Tools\MacroEditor\graphtest.py                    # 가장 길다. 실제 입력을 보낸다 - 백그라운드로 돌린다
```

출력이 길다. 파일로 받고 `FAIL`, `Traceback`, `passed` 줄만 본다. **`| tail` 로 자르면 종료 코드가
`tail` 것이 되어 실패를 놓친다.**

```powershell
.venv\Scripts\python.exe Tools\MacroEditor\qttest.py > $env:TEMP\qttest.txt 2>&1; $LASTEXITCODE
Select-String -Path $env:TEMP\qttest.txt -Pattern 'FAIL|Traceback|passed'
```

## 2. `graphtest` 를 돌리기 전에 (입력을 보낸다)

하나라도 걸리면 돌리지 않고 사용자에게 알린다.

1. **게임이 떠 있는가.** 안티치트가 합성 입력을 전역 차단한다. 결과가 전부 "입력이 전달되지" 로 나온다.
   ```powershell
   Get-Process | Where-Object { $_.ProcessName -match 'Mabinogi' } | Select-Object ProcessName, Id
   ```
   떠 있으면 **끄지 않는다.** 사용자에게 알리고 기다린다. 사용자 프로세스를 종료하지 않는다.
2. **화면보호기.** 켜져 있고 대기 시간이 짧으면 도중에 화면이 검정으로 읽힌다.
   ```powershell
   Get-ItemProperty 'HKCU:\Control Panel\Desktop' | Select-Object ScreenSaveActive, ScreenSaveTimeOut
   ```
   설정을 바꾸지는 않는다 (사용자 판단 사항). 알리기만 한다.
3. **사용자가 PC 를 쓰는 중인가.** 마우스가 실제로 움직이고 포커스를 빼앗는다. 모르면 묻는다.
4. 글자 인식(OCR) 실측은 `Scripts\Tests\TestTarget.ps1` / `OcrTarget.ps1` 창이 떠 있을 때만 돈다.
   없으면 **건너뛴 채 통과**한다. 필요하면 띄운다 — 콘솔만 숨기고 폼은 보이게:
   ```powershell
   Start-Process powershell -ArgumentList '-NoProfile','-WindowStyle','Hidden','-ExecutionPolicy','Bypass','-File','Scripts\Tests\TestTarget.ps1'
   ```
   (`Start-Process -WindowStyle Hidden` 으로 띄우면 폼까지 숨는다.) 끝나면 내가 띄운 창만 `WM_CLOSE` 로 닫는다.

`scaletest` 는 입력을 보내지 않으므로 게임이 켜져 있어도 된다.

## 3. 결과 판정

* 끝줄 `SELFTEST_OK` / `QTTEST_OK` / `SCALETEST_OK` 와 `passed N / N` 을 본다.
* **건너뜀 수를 반드시 본다.** `건너뜀 3` 은 3개를 검증하지 않았다는 뜻이지 통과가 아니다.
* 실패가 나오면 고치기 전에 **내 변경 탓인지** 먼저 가른다.
  ```powershell
  git stash; python Tools\MacroEditor\scaletest.py > $env:TEMP\base.txt 2>&1; git stash pop
  ```
  변경 전에도 같은 항목이 실패하면 환경 탓이다. 아래 표와 대조하고, 코드를 고치지 않는다.
* 테스트를 통과시키려고 테스트를 끄거나 기대값을 느슨하게 바꾸지 않는다.

### 환경 탓으로 알려진 실패

| 증상 | 원인 |
|---|---|
| `scaletest` 의 "영역…" 항목들과 "시스템 DPI 120 으로 돈다" 가 함께 실패, 로그에 `시스템 DPI 144` | 주 모니터나 배율이 문서의 기준(2560x1440 @125%)과 다르다. 로그온 시점의 DPI 가 다른 모니터 것 |
| `selftest` 의 "RegisterHotKey 로 등록된다" 실패 (`다른 프로그램이 이미 이 키를 쓰고 있습니다`) | 다른 프로그램이 F24 를 전역 등록했다. 드물다 |
| `qttest` 가 `ModuleNotFoundError: PySide6` | PC 의 Python 으로 돌렸다. `.venv` 의 Python 으로 돌린다 |
| `graphtest` 전반에 `입력이 전달되지` | 게임(안티치트) 실행 중 |
| `checkMousePosition: should be L[..] - but is L[..]@S(2)`, `PointerInfo == null` | 화면보호기. 좌표계 문제가 아니다 |
| 화면 인덱스가 실행마다 다름 | 정상. 주 모니터만 항상 `Screen(0)` |

표에 없는 실패는 환경 탓이라고 단정하지 않는다. 확인된 사실 / 가능성이 높은 원인 / 확인되지 않은 부분을 나눠 보고한다.

## 4. 마무리

* 테스트가 만든 임시 파일과 내가 띄운 창을 정리한다.
* 결과가 지난 기록과 달라졌으면 (항목 수 증가, 새 환경 탓 실패) `Docs\Environment.md` 의 "테스트 결과" 절에 날짜와 함께 적는다.
* 보고에는 돌린 것, 통과/실패/건너뜀 수, 돌리지 않은 것과 그 이유를 적는다.
