# -*- coding: utf-8 -*-
"""Qt 편집기 진입점 (개발 중 - `Docs\\Qt-Migration.md`).

실행 (개발용 가상 환경에서)
    .venv\\Scripts\\python.exe Tools\\MacroEditorQt\\app.py [macro.json]

    --shot out.png   창을 그림으로 저장하고 끝낸다. 포커스를 가져가지 않고
                     설정도 저장하지 않는다. 눈으로 확인할 때 쓴다
                     (`editor-ui-check` skill).

사용자의 `layout.json` 을 건드리지 않으려면 `OCULIX_EDITOR_SETTINGS` 로 다른
파일을 가리킨다 (tkinter 편집기와 같은 규칙).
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

import theme_qt
import workspace

TITLE = u"OculiX 매크로 편집기"


def create_app(argv=None):
    """QApplication 을 만들고 테마를 건다. 이미 있으면 그것을 돌려준다."""
    app = QApplication.instance()
    if app is None:
        app = QApplication(list(argv or sys.argv[:1]))
    app.setApplicationName(TITLE)
    theme_qt.apply(app)
    return app


def save_shot(window, path):
    """창을 PNG 로 저장한다. 다른 창은 찍히지 않는다."""
    return window.grab().save(path)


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
    for path in (os.path.join(workspace.PROJECT, "Logs", "editor-crash.log"),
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
    if window.environment_blocked():
        window.log_line(u"실행에 필요한 것이 빠져 있습니다. 「매크로 편집기.bat」 "
                        u"의 편집기에서 [도구 > 환경 점검] 으로 확인하세요.", "err")


def run(argv=None):
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument("macro", nargs="?")
    parser.add_argument("--shot", help=u"창을 이 PNG 로 저장하고 끝낸다")
    parser.add_argument("--shot-delay", type=int, default=900,
                        help=u"저장하기 전에 기다릴 시간 (ms)")
    args = parser.parse_args(argv)

    app = create_app()
    from main_window import MainWindow
    window = MainWindow()
    if args.shot:
        window.setAttribute(Qt.WA_ShowWithoutActivating)
    window.show()
    app.processEvents()             # 창 크기가 정해져야 보는 위치를 잡을 수 있다
    open_initial(window, args.macro)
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
        if where:
            sys.stderr.write(u"시작하지 못했습니다. 기록: %s\n" % where)
        raise


if __name__ == "__main__":
    sys.exit(main())
