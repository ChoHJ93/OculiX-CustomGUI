# -*- coding: utf-8 -*-
"""환경 점검 창 - 매크로를 실행할 수 있는 상태인지 한눈에 보여 준다.

점검 자체는 `envcheck.run_checks()` 가 한다 (tkinter 편집기와 같은 것). 읽기만
한다 - 레지스트리나 시스템 설정은 고치지 않는다. 여기서 바꿀 수 있는 것은 Java 와
OculiX JAR 의 위치뿐이고, 그 값은 편집기 설정 파일에 적힌다.
"""

import os

import shared_path  # noqa: F401

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QGridLayout, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

import envcheck
import paths
import colors as theme

import theme_qt
from properties.form import dim_label

MARKS = {envcheck.OK: (u"●", theme.OK), envcheck.WARN: (u"▲", theme.WARN),
         envcheck.ERR: (u"✕", theme.ERR), envcheck.INFO: (u"○", theme.FG_DIM)}
# 항목 -> (파일 고르기 창의 제목, 파일 종류)
CHOOSERS = {
    "java": (u"java.exe 선택", u"java.exe (java.exe);;실행 파일 (*.exe)"),
    "jar": (u"OculiX IDE JAR 선택", u"OculiX IDE JAR (oculixide*.jar);;JAR (*.jar)"),
}


class EnvironmentDialog(QDialog):

    def __init__(self, window, on_changed=None):
        QDialog.__init__(self, window)
        self.window = window
        self.on_changed = on_changed
        self.results = []
        self.setWindowTitle(u"환경 점검")
        layout = QVBoxLayout(self)
        layout.addWidget(dim_label(u"매크로를 실행할 수 있는 환경인지 확인합니다.",
                                   small=False))
        self.body = QWidget()
        self.grid = QGridLayout(self.body)
        self.grid.setColumnStretch(2, 1)
        self.grid.setHorizontalSpacing(10)
        layout.addWidget(self.body, 1)
        bar = QHBoxLayout()
        bar.addStretch(1)
        again = QPushButton(u"다시 점검")
        again.setToolTip(u"Java 를 실제로 실행해 보는 것까지 다시 확인합니다.")
        again.clicked.connect(lambda _checked=False: self.rebuild())
        close = QPushButton(u"닫기")
        close.clicked.connect(self.close)
        bar.addWidget(again)
        bar.addWidget(close)
        layout.addLayout(bar)
        self.setMinimumSize(640, 320)
        self.rebuild()

    def rebuild(self):
        """다시 점검해서 줄을 새로 그린다."""
        while self.grid.count():
            widget = self.grid.takeAt(0).widget()
            if widget is not None:
                widget.hide()           # 부모는 그대로 둔 채 치운다
                widget.deleteLater()
        self.results = envcheck.run_checks()
        for index, result in enumerate(self.results):
            row = index * 2
            mark, colour = MARKS[result["status"]]
            sign = QLabel(mark)
            sign.setStyleSheet("color: %s;" % colour)
            sign.setFont(theme_qt.font(bold=True))
            self.grid.addWidget(sign, row, 0, Qt.AlignTop)
            label = QLabel(result["label"])
            label.setFont(theme_qt.font(bold=True))
            self.grid.addWidget(label, row, 1, Qt.AlignTop)
            detail = QLabel(result["detail"])
            detail.setWordWrap(True)
            detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.grid.addWidget(detail, row, 2, Qt.AlignTop)
            if result["key"] in CHOOSERS:
                button = QPushButton(u"찾아보기...")
                button.setToolTip(u"직접 위치를 지정합니다. 편집기 설정에 기억됩니다.")
                button.clicked.connect(
                    lambda _checked=False, key=result["key"]: self.choose(key))
                self.grid.addWidget(button, row, 3, Qt.AlignTop)
            if result["hint"]:
                self.grid.addWidget(dim_label(result["hint"]), row + 1, 2, 1, 2)
        return self.results

    def statuses(self):
        return dict((r["key"], r["status"]) for r in self.results)

    def choose(self, key):
        """Java 나 OculiX JAR 의 위치를 직접 고른다. 바꿨으면 True."""
        title, file_filter = CHOOSERS[key]
        path = self.window.ask_file(title, file_filter)
        if not path:
            return False
        path = os.path.normpath(path)
        if key == "java":
            paths.remember(java_path=path)
        else:
            paths.remember(jar_path=path)
        if self.on_changed:
            self.on_changed()
        self.rebuild()
        return True
