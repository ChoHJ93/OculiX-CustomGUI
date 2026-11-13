---
name: diagnose-run
description: 매크로 실행이 실패하거나 멈췄을 때 실행 로그, resume.json, 일시정지 신호 파일을 읽어 원인을 진단한다. "매크로가 실패했어", "중간에 멈췄어", "왜 클릭이 안 돼", "이미지를 못 찾아", "로그 봐줘" 같은 요청에 쓴다. 확인된 사실과 추정을 구분해 보고하고, 알려진 증상(화면보호기, 안티치트 입력 차단, OCR 빈 결과, 해상도 차이)을 먼저 대조한다.
---

# 매크로 실행 실패 진단

추측으로 넘기지 않는다. **로그에 적힌 것**과 **거기서 짐작한 것**을 끝까지 구분한다.

## 1. 자료 모으기

| 파일 | 내용 |
|---|---|
| `Logs\Runs\<날짜-시각>_<매크로>.log` | 실행 하나당 하나. 편집기에서 돌린 실행만 남는다 |
| `Logs\Runs\latest.log` | **끝난** 실행 중 가장 최근 것의 사본. 지금 도는 실행이 아니다 |
| `Logs\resume.json` | 마지막 실패 위치 (이어서 실행용). 성공하거나 처음부터 다시 돌리면 지워진다 |
| `Logs\pause-<pid>.flag` | 있으면 그 편집기의 실행이 **일시정지** 중 |
| `Logs\editor-crash.log` | 편집기가 뜨다가 죽었을 때, 쓰는 중에 Qt 치명 오류로 꺼졌을 때(메시지·그때의 Python 호출 위치·최근 Qt 메시지), 처리되지 않은 오류(편집기는 계속 돈다). 기록이 없으면 Windows 이벤트 로그(응용 프로그램, `Application Error`)에서 `pythonw.exe` / `매크로 편집기.exe` 를 본다 |

```powershell
Get-ChildItem Logs\Runs -Filter *.log | Sort-Object LastWriteTime -Descending | Select-Object -First 5 Name, Length, LastWriteTime
Get-ChildItem Logs -Filter 'pause-*.flag'
Get-Process java -ErrorAction SilentlyContinue | Select-Object Id, StartTime
```

**실행 중인 로그는 목록에 0바이트로 보인다.** 공유 모드로 직접 연다.

```powershell
$fs = [System.IO.File]::Open('<로그 경로>', 'Open', 'Read', 'ReadWrite')
$sr = New-Object System.IO.StreamReader($fs, [System.Text.Encoding]::UTF8)
$sr.ReadToEnd() -split "`n" | Select-Object -Last 60; $sr.Close()
```

Java 프로세스가 살아 있는데 로그가 안 늘어나면 **멈춘 것이 아니라 일시정지**일 수 있다 — `pause-*.flag` 를 본다.
읽기만 한다. 로그·resume.json·flag 를 지우거나 프로세스를 종료하지 않는다.

## 2. 로그 읽는 법

```text
[21:16:49] --> click (n31)            노드 시작. 괄호 안이 노드 id
[21:16:49]     좌표 지정 (140,294)     그 노드가 한 일 (들여쓰기)
[log] CLICK on L[140,294]@S(0)        OculiX 자체 로그
[21:16:58]     Check.png 없음 (정확도 0.90 이상, 제한 5초, 범위 [..] -> [..])
[21:16:58]     조건 -> False
===== 단계 실패로 중단 (exit 1) =====
```

* **노드 id 는 그 줄을 찍은 매크로의 것이다.** `call` 로 들어간 뒤의 `(n3)` 은 호출된 매크로의 n3 이다.
  어느 매크로인지는 위쪽의 호출 진입 줄이나 `resume.json` 의 프레임으로 확인한다.
* `범위 [a] -> [b]` 는 해상도 대응이 검색 영역을 바꿨다는 뜻이다. 첫머리의 `해상도 대응:` 줄에 화면·창·DPI 가 나온다.
* 종료 코드: `0` 성공 / `1` 단계 실패 / `2` 매크로 정의 오류 / `127` Java·OculiX 를 실행하지 못함.
* `-- 사용자가 중지했습니다 --` 가 있으면 실패가 아니라 사용자가 멈춘 것이다. 실패 원인을 찾지 않는다.

`resume.json`: `macro`(최상위 매크로 경로), `failedAt`(바깥에서 안쪽으로의 프레임 목록 —
`enter: "loop"` 는 `done` 회 돌았던 반복, `enter: "call"` 은 `ref` 호출), `failedName`, `reason`, `savedAt`.
마지막 프레임의 `node` 가 실제로 실패한 노드다.

## 3. 알려진 증상부터 대조

| 로그에 보이는 것 | 원인 | 확인 방법 |
|---|---|---|
| `checkMousePosition: should be L[..] - but is L[..]@S(2)` / `PointerInfo == null` | **화면보호기** (좌표계 문제가 아니다) | `HKCU\Control Panel\Desktop` 의 `ScreenSaveActive`, `ScreenSaveTimeOut`. 실패 직전 유휴 시간 |
| 모든 이미지가 `없음`, 픽셀이 전부 검정 | 화면보호기 또는 화면 꺼짐 | 위와 같음 |
| `입력이 전달되지` | 게임 안티치트가 합성 입력을 차단 | 게임 프로세스가 떠 있는가. **우회는 시도하지 않는다** |
| 클릭 로그는 찍히는데 대상 창이 반응 없음 | 대상이 관리자 권한 창인데 편집기는 일반 권한 | 편집기 [도구 > 환경 점검] 의 권한 줄 |
| `Empty page!!`, 글자 인식이 통째로 빔 | `ocrPsm` (기본 11 이어야 한다) 또는 언어 불일치 | 매크로 설정의 `ocrPsm`, `ocrLanguage` |
| 글자가 엉뚱하게 읽힘 (`0060 56 네 ㅁ`) | OCR 언어가 화면과 다르다. 한 번에 한 언어만 된다 | `ocrLanguage` |
| 이미지 `없음` 인데 화면에는 보임 | similarity 가 빠듯하거나, 해상도·창 크기가 기준과 다름 | 아래 4절 |
| `waitVanish` 가 끝나지 않음 | 템플릿이 단색·무특징이라 다른 곳과 매칭 | 템플릿 이미지를 직접 본다 |
| `매크로 정의 오류: image not found` | 이미지 파일이 없다. 하위 매크로는 **부모 폴더**에서 찾는다 | 파일 위치 |
| `예산` 초과 | `maxSteps` / `maxSeconds`. 호출 사슬 전체가 최상위 것을 공유한다 | 반복이 예상보다 많이 돌았는가 |
| 낡은 좌표로 엉뚱한 창을 누름 | 창이 움직였다 | 좌표 노드 앞에 창 확인이 있는가 |

## 4. 이미지를 못 찾을 때

1. 로그의 `정확도`, `제한`, `범위` 를 적는다. 범위가 화면 전체면 그것부터 문제다.
2. 실제 점수를 잰다 — `Scripts\Tests\MatchProbe.sikuli` (입력을 보내지 않는다).
3. 점수가 임계값 바로 아래면 0.90 → 0.88 → 0.85 로 **조금씩** 내린다. 크게 낮추지 않는다.
4. 해상도 대응 매크로면 창 크기를 본다. 자동 축소는 점수가 0.02~0.06 내려간다. 빠듯하면 그 환경에서 다시 찍는다
   (`@가로x세로` 폴더). Windows 배율을 바꾼 뒤 게임을 다시 시작하지 않았으면 창 안쪽이 최대 6px 어긋난다.
5. 숫자·시간·애니메이션이 든 템플릿은 원래 불안정하다. 대상을 바꾼다.

## 5. 보고 형식

```text
확인된 사실        로그·파일에서 그대로 읽은 것. 오류 메시지는 원문 그대로
가능성이 높은 원인  위 사실에서 짐작한 것. 근거가 된 줄을 함께
확인되지 않은 부분  아직 보지 못한 것
다음 진단 방법      무엇을 하면 가려지는지
```

고치기 전에 원인을 먼저 확인한다. 진단만 요청받았으면 매크로나 코드를 고치지 않는다.
`Macros\` 는 git 밖이라 되돌릴 수 없다 — 고칠 때는 내용을 먼저 확인하고 사본을 남긴다.
엔진 버그로 보이면 재현하는 최소 매크로를 `graphtest.py` 사례로 만든다 (`run-tests` skill).
새로 알게 된 증상은 `Docs\Environment.md` 의 Known Issues 와 이 표에 추가한다.
