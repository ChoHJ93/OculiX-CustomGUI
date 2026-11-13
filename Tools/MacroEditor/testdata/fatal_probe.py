# -*- coding: utf-8 -*-
"""qttest 가 별도 프로세스로 돌린다: diagnostics 가 Qt 치명 오류와 처리되지 않은 예외를 남기는가.

python fatal_probe.py <편집기 폴더> <기록 파일> fatal|exception
치명 오류는 프로세스를 끝내므로 qttest 안에서 직접 낼 수 없다. 콘솔 없는 실행처럼 stderr 를 없앤다.
"""
import os
import sys

editor, log_path, mode = sys.argv[1], sys.argv[2], sys.argv[3]
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, editor)
import shared_path  # noqa: E402,F401
import diagnostics  # noqa: E402

sys.stderr = None                      # pythonw 와 같게
diagnostics.install(log_path)
from PySide6.QtCore import QTimer, qFatal, qWarning  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

app = QApplication([])
qWarning("probe warning before the fatal one")


def in_slot():
    if mode == "fatal":
        qFatal("probe fatal from a slot")
    raise ValueError("probe exception in a slot")


button = QPushButton()
button.clicked.connect(in_slot)
QTimer.singleShot(0, button.click)
QTimer.singleShot(300, lambda: (print("STILL_RUNNING"), app.exit(7)))
code = app.exec()
print("EXIT", code)
sys.stdout.flush()
os._exit(code)
