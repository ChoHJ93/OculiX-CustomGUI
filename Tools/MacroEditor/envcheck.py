# -*- coding: utf-8 -*-
"""실행 환경 점검 - 매크로를 돌릴 수 있는 상태인지 한눈에 보여 준다.

배포받은 사람이 처음 겪는 문제는 대부분 "실행을 눌렀는데 아무 일도 안
일어난다" 이다. 원인은 Java 가 없거나, OculiX JAR 위치를 모르거나,
화면보호기가 켜져 있거나 하는 것들이다. 그걸 실행 전에 알려 준다.

`run_checks()` 는 tkinter 없이 돈다 (테스트용). 대화상자는 `show()` 다.
읽기만 한다 - 레지스트리나 시스템 설정은 고치지 않는다.
"""

import os
import subprocess
import sys

import paths

OK = "ok"
WARN = "warn"
ERR = "err"
INFO = "info"

_NO_WINDOW = 0x08000000

MIN_JAVA = 11           # OculiX 4.0.0 의 최소 요구 (Docs\Environment.md)
SCREENSAVER_SAFE_SEC = 600


def _item(key, label, status, detail, hint=u""):
    return {"key": key, "label": label, "status": status,
            "detail": detail, "hint": hint}


def java_version(java_path):
    """`java -version` 의 첫 줄과 주 버전 숫자. 못 읽으면 (None, None)."""
    try:
        proc = subprocess.Popen([java_path, "-version"],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                creationflags=_NO_WINDOW)
        out, _ = proc.communicate(timeout=10)
    except Exception:
        return None, None
    text = out.decode("utf-8", "replace").strip()
    first = text.splitlines()[0] if text else u""
    major = None
    if '"' in first:
        version = first.split('"')[1]
        parts = version.split(".")
        try:
            # 1.8.0_xxx 는 8, 그 뒤로는 첫 숫자가 주 버전이다
            major = int(parts[1]) if parts[0] == "1" else int(parts[0].split("-")[0])
        except (ValueError, IndexError):
            major = None
    return first or None, major


def is_admin():
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def screensaver():
    """(켜짐?, 대기 초). 읽지 못하면 (None, None)."""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\Desktop")
        try:
            def read(name):
                try:
                    return winreg.QueryValueEx(key, name)[0]
                except OSError:
                    return None
            active = read("ScreenSaveActive")
            program = read("SCRNSAVE.EXE")
            timeout = read("ScreenSaveTimeOut")
        finally:
            winreg.CloseKey(key)
    except Exception:
        return None, None
    enabled = str(active) == "1" and bool(program)
    try:
        seconds = int(timeout) if timeout is not None else None
    except ValueError:
        seconds = None
    return enabled, seconds


def run_checks(config=None, probe_java=True):
    """점검 결과 목록. 항목은 key/label/status/detail/hint 를 가진 dict."""
    results = []

    version = sys.version.split()[0]
    results.append(_item(
        "python", u"Python", OK if sys.version_info >= (3, 8) else WARN,
        version, u"" if sys.version_info >= (3, 8)
        else u"Python 3.8 이상을 권장합니다."))

    found = paths.java_candidates(config)
    if not found:
        results.append(_item(
            "java", u"Java", ERR, u"찾지 못했습니다",
            u"JDK %d 이상이 필요합니다 (권장 17 또는 21 LTS). 설치한 뒤 "
            u"[찾아보기] 로 bin\\java.exe 를 지정하세요." % MIN_JAVA))
    else:
        source, path = found[0]
        first, major = java_version(path) if probe_java else (None, None)
        detail = u"%s\n(%s)" % (path, source)
        if first:
            detail = u"%s\n%s" % (first, detail)
        if probe_java and first is None:
            results.append(_item("java", u"Java", ERR, detail,
                                 u"실행되지 않습니다. 다른 java.exe 를 지정하세요."))
        elif major is not None and major < MIN_JAVA:
            results.append(_item("java", u"Java", ERR, detail,
                                 u"OculiX 는 Java %d 이상이 필요합니다." % MIN_JAVA))
        else:
            results.append(_item("java", u"Java", OK, detail))

    found = paths.jar_candidates(config)
    if not found:
        results.append(_item(
            "jar", u"OculiX", ERR, u"찾지 못했습니다",
            u"공식 GitHub Releases (oculix-org/Oculix) 에서 oculixide-*.jar 를 "
            u"받아 [찾아보기] 로 지정하거나 프로젝트의 Runtime 폴더에 넣으세요."))
    else:
        source, path = found[0]
        results.append(_item("jar", u"OculiX", OK, u"%s\n(%s)" % (path, source)))

    missing = [p for p in (paths.RUN_MACRO, paths.COMMON_DIR)
               if not os.path.exists(p)]
    if missing:
        results.append(_item(
            "project", u"프로젝트 파일", ERR, u"\n".join(missing),
            u"편집기와 Scripts 폴더가 같은 프로젝트 안에 있어야 합니다. "
            u"압축을 통째로 다시 풀어 주세요."))
    else:
        results.append(_item("project", u"프로젝트 파일", OK, paths.PROJECT))

    if os.path.isdir(paths.MACROS_DIR):
        results.append(_item("macros", u"매크로 폴더", OK, paths.MACROS_DIR))
    else:
        results.append(_item("macros", u"매크로 폴더", INFO,
                             u"아직 없습니다 - 첫 매크로를 저장하면 만들어집니다"))

    enabled, seconds = screensaver()
    if enabled and seconds is not None and seconds < SCREENSAVER_SAFE_SEC:
        results.append(_item(
            "screensaver", u"화면보호기", WARN, u"켜짐 - %d초 뒤 시작" % seconds,
            u"화면보호기가 뜨면 화면이 검정으로 읽히고 클릭이 전달되지 않습니다. "
            u"긴 매크로를 돌리기 전에 Windows 설정에서 끄거나 시간을 늘리세요."))
    elif enabled:
        results.append(_item("screensaver", u"화면보호기", INFO,
                             u"켜짐 - %s초 뒤 시작" % (seconds if seconds else u"?")))
    elif enabled is None:
        results.append(_item("screensaver", u"화면보호기", INFO, u"확인하지 못했습니다"))
    else:
        results.append(_item("screensaver", u"화면보호기", OK, u"꺼짐"))

    if is_admin():
        results.append(_item("admin", u"권한", OK, u"관리자 권한으로 실행 중"))
    else:
        results.append(_item(
            "admin", u"권한", INFO, u"일반 권한으로 실행 중",
            u"관리자 권한으로 뜬 창(예: Hyper-V 관리자)은 일반 권한 프로세스의 "
            u"클릭을 받지 않습니다. 그런 창을 다룰 때만 관리자로 실행하세요."))
    return results


def problems(results):
    return [r for r in results if r["status"] == ERR]


def summary(results):
    """로그 한 줄 요약과 태그."""
    errors = problems(results)
    warnings = [r for r in results if r["status"] == WARN]
    if errors:
        return (u"환경 점검: 실행할 수 없습니다 - %s. [도구 > 환경 점검] 을 여세요."
                % u", ".join(r["label"] for r in errors)), "err"
    if warnings:
        return (u"환경 점검: 주의 %d건 - %s. [도구 > 환경 점검] 참조."
                % (len(warnings), u", ".join(r["label"] for r in warnings))), "err"
    return u"환경 점검: 이상 없음", "ok"


# ------------------------------------------------------------ 대화상자

def show(parent, on_changed=None):
    """환경 점검 창을 띄운다. 경로를 바꾸면 `on_changed()` 를 부른다."""
    import tkinter as tk
    from tkinter import ttk, filedialog

    import theme
    import widgets

    marks = {OK: (u"●", theme.OK), WARN: (u"▲", theme.WARN),
             ERR: (u"✕", theme.ERR), INFO: (u"○", theme.FG_DIM)}

    dialog = tk.Toplevel(parent)
    dialog.title(u"환경 점검")
    dialog.configure(bg=theme.BG)
    dialog.transient(parent)
    dialog.minsize(620, 300)

    ttk.Label(dialog, text=u"매크로를 실행할 수 있는 환경인지 확인합니다.",
              style="Dim.TLabel").pack(anchor="w", padx=14, pady=(12, 4))
    body = ttk.Frame(dialog)
    body.pack(fill="both", expand=True, padx=14, pady=4)
    body.columnconfigure(2, weight=1)

    def choose(key):
        if key == "java":
            path = filedialog.askopenfilename(
                parent=dialog, title=u"java.exe 선택",
                filetypes=[("java.exe", "java.exe"), (u"실행 파일", "*.exe")])
            if path:
                paths.remember(java_path=os.path.normpath(path))
        else:
            path = filedialog.askopenfilename(
                parent=dialog, title=u"OculiX IDE JAR 선택",
                filetypes=[("OculiX IDE JAR", "oculixide*.jar"), ("JAR", "*.jar")])
            if path:
                paths.remember(jar_path=os.path.normpath(path))
        if path:
            if on_changed:
                on_changed()
            rebuild()

    def rebuild():
        for child in body.winfo_children():
            child.destroy()
        for row, result in enumerate(run_checks()):
            mark, colour = marks[result["status"]]
            tk.Label(body, text=mark, fg=colour, bg=theme.BG,
                     font=theme.FONT_BOLD).grid(row=row * 2, column=0,
                                                sticky="nw", pady=(8, 0))
            ttk.Label(body, text=result["label"],
                      font=theme.FONT_BOLD).grid(row=row * 2, column=1,
                                                 sticky="nw", padx=(6, 14),
                                                 pady=(8, 0))
            ttk.Label(body, text=result["detail"], justify="left",
                      wraplength=420).grid(row=row * 2, column=2,
                                           sticky="nw", pady=(8, 0))
            if result["key"] in ("java", "jar"):
                ttk.Button(body, text=u"찾아보기...",
                           command=lambda k=result["key"]: choose(k)).grid(
                               row=row * 2, column=3, sticky="ne",
                               padx=(10, 0), pady=(6, 0))
            if result["hint"]:
                ttk.Label(body, text=result["hint"], style="Dim.TLabel",
                          justify="left", wraplength=520).grid(
                              row=row * 2 + 1, column=2, columnspan=2,
                              sticky="nw")

    bar = ttk.Frame(dialog)
    bar.pack(fill="x", padx=14, pady=12)
    ttk.Button(bar, text=u"닫기", command=dialog.destroy).pack(side="right")
    ttk.Button(bar, text=u"다시 점검", command=rebuild).pack(side="right", padx=6)

    rebuild()
    widgets.dark_titlebar(dialog)
    dialog.bind("<Escape>", lambda e: dialog.destroy())
    return dialog
