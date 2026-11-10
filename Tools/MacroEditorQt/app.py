# -*- coding: utf-8 -*-
"""Qt 편집기 진입점 (개발 중 - `Docs\\Qt-Migration.md`).

실행 (개발용 가상 환경에서)
    .venv\\Scripts\\python.exe Tools\\MacroEditorQt\\app.py [macro.json]

    --shot out.png   창을 그림으로 저장하고 끝낸다. 포커스를 가져가지 않는다.
                     눈으로 확인할 때 쓴다 (`editor-ui-check` skill).

사용자의 `layout.json` 을 건드리지 않으려면 `OCULIX_EDITOR_SETTINGS` 로 다른
파일을 가리킨다 (tkinter 편집기와 같은 규칙).
"""

import argparse
import sys

import shared_path  # noqa: F401  (import 경로. 다른 모듈보다 먼저)

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow

import theme_qt

TITLE = u"OculiX 매크로 편집기"


def create_app(argv=None):
    """QApplication 을 만들고 테마를 건다. 이미 있으면 그것을 돌려준다."""
    app = QApplication.instance()
    if app is None:
        app = QApplication(list(argv or sys.argv[:1]))
    app.setApplicationName(TITLE)
    theme_qt.apply(app)
    return app


class MainWindow(QMainWindow):
    """1단계에서 `main_window.py` 로 옮겨 채운다. 지금은 틀만 있다."""

    def __init__(self):
        QMainWindow.__init__(self)
        self.setWindowTitle(TITLE + u" (Qt, 개발 중)")
        self.resize(1200, 760)
        note = QLabel(u"Qt 편집기를 만드는 중입니다.\n"
                      u"지금은 「매크로 편집기.bat」 의 편집기를 쓰세요.")
        note.setAlignment(Qt.AlignCenter)
        self.setCentralWidget(note)


def save_shot(window, path):
    """창을 PNG 로 저장한다. 다른 창은 찍히지 않는다."""
    return window.grab().save(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument("macro", nargs="?")
    parser.add_argument("--shot", help=u"창을 이 PNG 로 저장하고 끝낸다")
    parser.add_argument("--shot-delay", type=int, default=700,
                        help=u"저장하기 전에 기다릴 시간 (ms)")
    args = parser.parse_args(argv)

    app = create_app()
    window = MainWindow()
    if args.shot:
        window.setAttribute(Qt.WA_ShowWithoutActivating)
    window.show()
    if args.shot:
        def finish():
            ok = save_shot(window, args.shot)
            print(u"SAVED %s" % args.shot if ok else u"ERROR 저장 실패: %s" % args.shot)
            app.exit(0 if ok else 1)
        QTimer.singleShot(max(0, args.shot_delay), finish)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
