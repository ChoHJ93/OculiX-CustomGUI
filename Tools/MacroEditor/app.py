# -*- coding: utf-8 -*-
"""편집기 진입점. 실행 파일 배포본(`Tools\\Build\\build-release.ps1`)도 이 파일로 시작한다.

실행 (개발용 가상 환경에서. 루트의 「매크로 편집기.bat」 이 이렇게 띄운다)
    .venv\\Scripts\\python.exe Tools\\MacroEditor\\app.py [macro.json]

    --shot out.png   창을 그림으로 저장하고 끝낸다. 포커스를 가져가지 않고
                     설정도 저장하지 않는다. 눈으로 확인할 때 쓴다
                     (`editor-ui-check` skill).
    --noadmin        (실행 파일) 관리자 권한을 묻지 않고 일반 권한으로 뜬다.

사용자의 `layout.json` 을 건드리지 않으려면 `OCULIX_EDITOR_SETTINGS` 로 다른
파일을 가리킨다.
"""

import argparse
import datetime
import os
import sys
import tempfile
import traceback

import shared_path  # noqa: F401  (import 경로. 다른 모듈보다 먼저)

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

import envcheck
import paths

import theme_qt
import workspace

TITLE = u"OculiX 매크로 편집기"
NOADMIN_ARG = "--noadmin"
ELEVATED_ARG = "--elevated"
NO_ADMIN_TEXT = (
    u"관리자 권한을 받지 못했습니다.\n\n일반 권한으로 계속할까요?\n\n"
    u"일반 권한에서도 편집과 대부분의 매크로 실행은 됩니다. 다만 관리자 권한으로 "
    u"뜬 창은 매크로의 클릭과 키 입력을 받지 않습니다.\n\n"
    u"매번 묻지 않게 하려면 바로 가기의 대상 끝에 %s 을 붙이세요." % NOADMIN_ARG)


def needs_elevation(argv, frozen=None, is_admin=None):
    """관리자 권한으로 다시 띄워야 하는가.

    실행 파일일 때만이다. 소스로 띄울 때는 띄우는 쪽(배치 파일)이 정한다.
    `--noadmin` 이면 건너뛴다. `--elevated` 는 다시 띄운 쪽에 붙는 표시로,
    판정이 어긋나도 권한을 두 번 묻지 않게 한다.
    """
    frozen = paths.FROZEN if frozen is None else frozen
    if not frozen:
        return False
    if NOADMIN_ARG in argv or ELEVATED_ARG in argv:
        return False
    return not (envcheck.is_admin() if is_admin is None else is_admin)


def relaunch_elevated(argv):
    """실행 파일 배포본을 관리자 권한으로 다시 띄운다. 이 프로세스를 끝내야 하면 True.

    관리자 권한으로 뜬 창(예: Hyper-V 관리자)은 일반 권한 프로세스의 클릭을
    받지 않아서 편집기도 같은 수준으로 돌아야 한다.
    """
    if not needs_elevation(argv):
        return False
    import ctypes
    import subprocess
    arguments = subprocess.list2cmdline(list(argv) + [ELEVATED_ARG])
    try:
        code = ctypes.windll.shell32.ShellExecuteW(
            None, u"runas", sys.executable, arguments, None, 1)
    except Exception:
        code = 0
    if code > 32:                   # ShellExecute 는 32 보다 크면 성공이다
        return True
    # 사용자가 UAC 창에서 [아니요] 를 눌렀거나 관리자 권한을 얻을 수 없는 계정이다.
    from PySide6.QtWidgets import QMessageBox
    create_app()
    answer = QMessageBox.question(None, TITLE, NO_ADMIN_TEXT)
    return answer != QMessageBox.Yes


def create_app(argv=None):
    """QApplication 을 만들고 테마를 건다. 이미 있으면 그것을 돌려준다."""
    app = QApplication.instance()
    if app is None:
        app = QApplication(list(argv or sys.argv[:1]))
    app.setApplicationName(TITLE)
    theme_qt.apply(app)
    install_korean(app)
    return app


def install_korean(app):
    """Qt 가 스스로 그리는 글(예/아니요, 파일 창의 버튼)을 한국어로 한다.

    번역 파일은 PySide6 에 들어 있다. 없어도 영어로 나올 뿐이므로 실패는 넘긴다.
    """
    if getattr(app, "_korean", None) is not None:
        return True
    from PySide6.QtCore import QLibraryInfo, QTranslator
    translator = QTranslator(app)
    folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if not translator.load("qtbase_ko", folder):
        return False
    app.installTranslator(translator)
    app._korean = translator            # 지워지지 않게 붙들어 둔다
    return True


def save_shot(window, path):
    """창을 PNG 로 저장한다. 다른 창은 찍히지 않는다."""
    return window.grab().save(path)


def crash_log_path():
    """편집기 기록 파일. 프로젝트(배포본이면 exe 옆)의 Logs 폴더다."""
    return os.path.join(workspace.PROJECT, "Logs", "editor-crash.log")


def crash_log(stage):
    """시작 중 죽었을 때 흔적을 남긴다. 적은 파일의 경로를 돌려준다.

    콘솔 없이 띄우면 traceback 이 어디에도 남지 않는다. "창이 안 뜨는데 이유를
    알 수 없는" 상황을 막으려고 파일로 적는다.
    """
    text = (u"\n===== %s %s (Qt) =====\npython      : %s\n실행파일    : %s\n"
            u"작업디렉터리: %s\n%s\n" % (
                datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), stage,
                sys.version.replace("\n", " "), sys.executable, os.getcwd(),
                traceback.format_exc()))
    for path in (crash_log_path(),
                 os.path.join(tempfile.gettempdir(), "oculix-editor-crash.log")):
        try:
            folder = os.path.dirname(path)
            if not os.path.isdir(folder):
                os.makedirs(folder)
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(text)
            return path
        except Exception:
            continue                    # 다음 후보로
    return None


def open_initial(window, macro_path=None):
    """시작할 때 보여 줄 매크로를 정한다."""
    if macro_path and os.path.exists(macro_path):
        # python app.py <macro.json> 으로 바로 열 수 있다
        window.open_macro_path(macro_path)
    elif not window.open_last_macro():
        if not workspace.available_macros() and workspace.example_macros():
            # 처음 받은 사람: 매크로가 하나도 없다. 어디서 시작할지 알려 준다.
            window.log_line(u"처음이라면 [파일 > 예제 매크로 열기] 로 예제를 "
                            u"열어 보세요.", "info")
    return window.environment_blocked()


def run(argv=None):
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument("macro", nargs="?")
    parser.add_argument("--shot", help=u"창을 이 PNG 로 저장하고 끝낸다")
    parser.add_argument("--shot-delay", type=int, default=900,
                        help=u"저장하기 전에 기다릴 시간 (ms)")
    parser.add_argument(NOADMIN_ARG, action="store_true",
                        help=u"(실행 파일) 관리자 권한을 묻지 않는다")
    parser.add_argument(ELEVATED_ARG, action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if not args.shot and relaunch_elevated(sys.argv[1:] if argv is None else argv):
        return 0

    # 콘솔 없이 떠도 Qt 의 치명 오류와 처리되지 않은 예외가 파일에 남게 한다
    import diagnostics
    diagnostics.install(crash_log_path())
    app = create_app()
    from main_window import MainWindow
    window = MainWindow()
    if args.shot:
        window.setAttribute(Qt.WA_ShowWithoutActivating)
    window.show()
    app.processEvents()             # 창 크기가 정해져야 보는 위치를 잡을 수 있다
    blocked = open_initial(window, args.macro)
    if blocked and not args.shot:
        # 처음 받은 사람이 가장 먼저 겪는 상황이다. 로그 한 줄로는 놓친다.
        QTimer.singleShot(400, window.show_environment)
    if args.shot:
        def finish():
            ok = save_shot(window, args.shot)
            print(u"SAVED %s" % args.shot if ok else u"ERROR 저장 실패: %s" % args.shot)
            # 확인용 실행은 설정을 저장하지 않는다 (closeEvent 를 거치지 않는다)
            app.exit(0 if ok else 1)
        QTimer.singleShot(max(0, args.shot_delay), finish)
    return app.exec()


def main(argv=None):
    try:
        return run(argv)
    except SystemExit:
        raise
    except Exception:
        where = crash_log(u"편집기 시작 실패")
        # 창 없는 실행 파일에는 stderr 가 없다
        if where and sys.stderr is not None:
            sys.stderr.write(u"시작하지 못했습니다. 기록: %s\n" % where)
        raise


if __name__ == "__main__":
    sys.exit(main())
