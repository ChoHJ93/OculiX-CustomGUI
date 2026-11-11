# -*- coding: utf-8 -*-
"""화면을 덮는 반투명 창. 클릭(좌표)이나 드래그(영역)를 받는다.

모니터마다 창을 하나씩 띄운다. 모니터의 배율이 서로 다르면 창 하나로 전체를
덮을 수 없다. 드래그는 시작한 모니터 안에서 끝난다 (매크로는 주 모니터에서만
돌므로 걸쳐 잡을 일이 없다).

돌려주는 좌표는 매크로 좌표다. Qt 의 `globalPosition()` 이 그대로 매크로 좌표다.
"""

import shared_path  # noqa: F401

from PySide6.QtCore import QEventLoop, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

import theme_qt

OPACITY = 0.35
MIN_REGION = 4                  # 이보다 작은 드래그는 실수로 본다
HINTS = {"point": u"클릭해서 선택  /  ESC 취소",
         "region": u"드래그해서 영역 선택  /  ESC 취소"}
TOO_SMALL = u"너무 작습니다. 다시 드래그하세요."


def span(a, b):
    """두 점을 모서리로 하는 사각형. 어느 쪽으로 끌었든 왼쪽 위와 크기로 준다.

    `QRect(a, b).normalized()` 는 거꾸로 끌었을 때 1픽셀씩 어긋난다.
    """
    return QRect(min(a.x(), b.x()), min(a.y(), b.y()),
                 abs(a.x() - b.x()), abs(a.y() - b.y()))


class Overlay(QWidget):
    """모니터 하나를 덮는 창. 입력은 전부 `PickSession` 으로 넘긴다."""

    def __init__(self, session, geometry):
        QWidget.__init__(self, None, Qt.FramelessWindowHint
                         | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.session = session
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setWindowOpacity(OPACITY)
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setGeometry(geometry)

    def _global(self, event):
        return event.globalPosition().toPoint()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.session.press(self, self._global(event))
        elif event.button() == Qt.RightButton:
            self.session.cancel()

    def mouseMoveEvent(self, event):
        self.session.move(self, self._global(event))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.session.release(self, self._global(event))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.session.cancel()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0))
        session = self.session
        if session.owner is self and session.start is not None \
                and session.current is not None:
            rect = span(self.mapFromGlobal(session.start),
                        self.mapFromGlobal(session.current))
            painter.fillRect(rect, QColor(60, 60, 60))
            painter.setPen(QPen(QColor("#00ff88"), 2))
            painter.drawRect(rect)
        if session.readout_on is self:
            painter.setFont(theme_qt.font(17, mono=True))
            metrics = painter.fontMetrics()
            width = metrics.horizontalAdvance(session.readout) + 24
            box = QRect(20, 20, width, metrics.height() + 14)
            painter.fillRect(box, QColor("#111111"))
            painter.setPen(QColor("#ffffff"))
            painter.drawText(box, Qt.AlignCenter, session.readout)


class PickSession(object):
    """집기 한 번. `run()` 이 결과를 돌려준다 (취소하면 None).

    point  -> (x, y)
    region -> (x, y, 가로, 세로)
    """

    def __init__(self, mode):
        self.mode = mode
        self.result = None
        self.start = None               # 드래그 시작점 (전역 좌표)
        self.current = None
        self.owner = None               # 드래그가 시작된 창
        self.overlays = []
        self.readout = HINTS[mode]
        self.readout_on = None
        self._loop = None

    # ---------------------------------------------------------------- 입력

    def _say(self, overlay, text):
        self.readout = text
        self.readout_on = overlay
        for item in self.overlays:
            item.update()

    def press(self, overlay, pos):
        if self.mode == "point":
            self.finish((pos.x(), pos.y()))
            return
        self.owner = overlay
        self.start = QPoint(pos)
        self.current = QPoint(pos)
        overlay.update()

    def move(self, overlay, pos):
        if self.mode == "region" and self.start is not None:
            self.current = QPoint(pos)
            rect = span(self.start, self.current)
            self._say(overlay, u"%d x %d   시작 (%d, %d)   %s"
                      % (rect.width(), rect.height(), rect.x(), rect.y(),
                         HINTS[self.mode]))
        else:
            self._say(overlay, u"(%d, %d)   %s" % (pos.x(), pos.y(),
                                                   HINTS[self.mode]))

    def release(self, overlay, pos):
        if self.mode != "region" or self.start is None:
            return
        left, top = min(self.start.x(), pos.x()), min(self.start.y(), pos.y())
        width, height = abs(pos.x() - self.start.x()), abs(pos.y() - self.start.y())
        self.start = self.current = self.owner = None
        if width < MIN_REGION or height < MIN_REGION:
            self._say(overlay, TOO_SMALL)
            return
        self.finish((left, top, width, height))

    def cancel(self):
        self.finish(None)

    def finish(self, result):
        self.result = result
        if self._loop is not None:
            self._loop.quit()

    # ---------------------------------------------------------------- 실행

    def open(self):
        """모니터마다 창을 띄운다. 테스트는 이것만 부르고 입력을 직접 넣는다."""
        self.overlays = [Overlay(self, screen.geometry())
                         for screen in QGuiApplication.screens()]
        under = QGuiApplication.screenAt(QCursor.pos())
        for index, overlay in enumerate(self.overlays):
            overlay.show()
            overlay.raise_()
            if QGuiApplication.screens()[index] is under or index == 0:
                self.readout_on = overlay
        target = self.readout_on or (self.overlays[0] if self.overlays else None)
        if target is not None:
            target.activateWindow()     # ESC 를 받으려면 포커스가 있어야 한다
            target.setFocus()
        return self.overlays

    def close(self):
        for overlay in self.overlays:
            overlay.close()
            overlay.deleteLater()
        self.overlays = []

    def run(self):
        self.open()
        self._loop = QEventLoop()
        try:
            self._loop.exec()
        finally:
            self._loop = None
            self.close()
        return self.result


def pick_point():
    return PickSession("point").run()


def pick_region():
    return PickSession("region").run()
