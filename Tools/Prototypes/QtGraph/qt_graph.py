# -*- coding: utf-8 -*-
"""노드 그래프 패널의 PySide6 시제품.

tkinter 편집기(`Tools\\MacroEditor\\node_canvas.py`)와 같은 매크로를 같은 모양으로
그려서 반응 속도와 조작감을 비교하려는 것이다. **제품의 일부가 아니다.**

* 매크로는 읽기만 한다. 노드를 옮기거나 연결을 바꿔도 **저장하지 않는다.**
* 모델·스키마(`graph_model`, `model`, `schema`, `theme`)는 편집기 것을 그대로 쓴다.
  화면 코드만 Qt 로 새로 썼다.

조작
    노드 드래그            이동 (여러 개를 골랐으면 함께)
    빈 곳에서 드래그        범위 선택
    Ctrl + 클릭            선택에 추가 / 제외
    출력 핀에서 드래그      다른 노드에 놓으면 연결, 빈 곳에 놓으면 해제
    가운데 버튼 드래그      화면 이동
    휠                     커서 위치를 중심으로 확대 / 축소
    F                      전체 보기

실행 (PySide6 는 Tools\\Prototypes\\.venv 에만 설치돼 있다)
    Tools\\Prototypes\\QtGraph\\run.bat [매크로 이름 또는 macro.json 경로]
    ... --stress 20        그래프를 20벌 복제해서 큰 그래프의 반응을 본다
    ... --bench            화면 이동·확대·패널 크기 조절에 걸리는 시간을 재고 끝낸다
    ... --shot out.png     창을 그림으로 저장하고 끝낸다
"""

import argparse
import copy
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EDITOR = os.path.normpath(os.path.join(HERE, "..", "..", "MacroEditor"))
COMMON = os.path.normpath(os.path.join(HERE, "..", "..", "..", "Scripts", "Common"))
sys.path.insert(0, EDITOR)
sys.path.insert(0, COMMON)

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (QAction, QBrush, QColor, QFont, QFontMetricsF,
                           QPainter, QPainterPath, QPainterPathStroker,
                           QPalette, QPen, QPixmap, QPolygonF)
from PySide6.QtWidgets import (QApplication, QDockWidget, QFileDialog,
                               QGraphicsItem, QGraphicsPathItem,
                               QGraphicsScene, QGraphicsView, QLabel,
                               QMainWindow, QPlainTextEdit, QStyle,
                               QTreeWidget, QTreeWidgetItem)

import graph_model
import model
import paths
import schema
import theme

# tkinter 쪽과 같은 치수 (node_canvas.py)
NODE_W = 208
HEADER_H = 28
PIN_ROW_H = 22
DETAIL_H = 18
THUMB_MAX_W = 120
THUMB_MAX_H = 64
THUMB_PAD = 6
THUMB_GAP = 6
THUMB_LABEL_H = 13
PAD = 8
CORNER = 7
PIN_SIZE = 5
PIN_HIT = 11

GROUP_COLORS = {
    u"기본": ("#3d3d47", "#4a4a57"),
    u"화면": ("#1c4b78", "#2563a0"),
    u"마우스": ("#1d5c3c", "#26804f"),
    u"키보드": ("#7a4614", "#a15f1c"),
    u"흐름": ("#54307d", "#6f3fa5"),
    u"창": ("#16605f", "#1f8483"),
}
DEFAULT_COLOR = ("#3d3d47", "#4a4a57")

BG = theme.BG_DARKEST
GRID = "#22222a"
GRID_MAJOR = "#2a2a34"
NODE_BODY = "#26262e"
NODE_BODY_OFF = "#202026"
NODE_BORDER = "#14141a"
WIRE = "#b9b9c6"

ZOOM_MIN, ZOOM_MAX = 0.15, 3.0
TEXT_LOD = 0.38                 # 이보다 작게 보이면 글자를 그리지 않는다

FONT_FAMILY = u"맑은 고딕"
MONO_FAMILY = "Consolas"


def make_font(family, pixels, bold=False):
    font = QFont(family)
    font.setPixelSize(pixels)
    font.setBold(bold)
    return font


class Fonts(object):
    """QApplication 이 만들어진 뒤에 채운다."""
    title = small = mono = badge = None
    title_fm = small_fm = mono_fm = None

    @classmethod
    def load(cls):
        cls.title = make_font(FONT_FAMILY, 12, bold=True)
        cls.small = make_font(FONT_FAMILY, 10)
        cls.badge = make_font(FONT_FAMILY, 10, bold=True)
        cls.mono = make_font(MONO_FAMILY, 10)
        cls.title_fm = QFontMetricsF(cls.title)
        cls.small_fm = QFontMetricsF(cls.small)
        cls.mono_fm = QFontMetricsF(cls.mono)


_PIXMAPS = {}


def pixmap_for(path):
    cached = _PIXMAPS.get(path)
    if cached is None:
        cached = QPixmap(path)
        _PIXMAPS[path] = cached
    return cached


def node_color(ntype):
    spec = schema.STEP_TYPES.get(ntype) or {}
    return GROUP_COLORS.get(spec.get("group"), DEFAULT_COLOR)


def node_detail(node):
    summary = schema.summarize(node)
    if u"—" in summary:
        return summary.split(u"—", 1)[1].strip()
    return u""


class NodeItem(QGraphicsItem):

    def __init__(self, node, scene_model):
        QGraphicsItem.__init__(self)
        self.node = node
        self.model = scene_model
        self.wires = []
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable
                      | QGraphicsItem.ItemSendsGeometryChanges)
        # 한 번 그린 노드는 그림으로 들고 있다가 옮길 때 그대로 찍는다.
        self.setCacheMode(QGraphicsItem.DeviceCoordinateCache)
        self.setZValue(1)
        ui = node.get("ui") or {}
        self.setPos(float(ui.get("x", 0)), float(ui.get("y", 0)))
        self.relayout()

    # ------------------------------------------------------------ 치수

    def relayout(self):
        node = self.node
        self.pins = graph_model.exec_pins(node.get("type"))
        self.detail = node_detail(node)
        self.thumbs = []                # [(라벨, QPixmap, w, h)]
        self.thumb_row_h = 0
        images = []
        for label, name in schema.image_params(node):
            path = self.model.resolve_image(name)
            if path:
                images.append((label, path))
        if images:
            count = len(images)
            slot_w = THUMB_MAX_W if count == 1 else max(
                28, (NODE_W - PAD * 2 - THUMB_GAP * (count - 1)) // count)
            for label, path in images:
                pix = pixmap_for(path)
                if pix.isNull():
                    self.thumbs.append((label, None, slot_w, 24))
                    continue
                ratio = min(1.0, float(slot_w) / pix.width(),
                            float(THUMB_MAX_H) / pix.height())
                self.thumbs.append((label, pix, max(4, pix.width() * ratio),
                                    max(4, pix.height() * ratio)))
            self.thumb_row_h = max(t[3] for t in self.thumbs)
            if count > 1:
                self.thumb_row_h += THUMB_LABEL_H
        height = HEADER_H + max(1, len(self.pins)) * PIN_ROW_H
        if self.thumbs:
            height += self.thumb_row_h + THUMB_PAD * 2
        if self.detail:
            height += DETAIL_H
        self.height = height + PAD
        self.prepareGeometryChange()

    def boundingRect(self):
        return QRectF(-PIN_HIT, -4, NODE_W + PIN_HIT * 2, self.height + 8)

    def shape(self):
        path = QPainterPath()
        path.addRect(QRectF(-PIN_SIZE, 0, NODE_W + PIN_SIZE * 2, self.height))
        return path

    def input_anchor(self):
        return self.mapToScene(QPointF(0, HEADER_H / 2.0))

    def output_local(self, pin):
        names = [name for name, _label in self.pins]
        index = names.index(pin) if pin in names else 0
        return QPointF(NODE_W, HEADER_H + PIN_ROW_H * (index + 0.5))

    def output_anchor(self, pin):
        return self.mapToScene(self.output_local(pin))

    def pin_at(self, local):
        """이 자리의 출력 핀 이름. 없으면 None."""
        for name, _label in self.pins:
            anchor = self.output_local(name)
            if abs(local.x() - anchor.x()) <= PIN_HIT and \
                    abs(local.y() - anchor.y()) <= PIN_ROW_H / 2.0:
                return name
        return None

    # ------------------------------------------------------------ 그리기

    @staticmethod
    def _triangle(painter, x, y, filled, colour):
        painter.setPen(QPen(QColor(colour), 1.2))
        painter.setBrush(QBrush(QColor(colour)) if filled else Qt.NoBrush)
        painter.drawPolygon(QPolygonF([
            QPointF(x - PIN_SIZE, y - PIN_SIZE),
            QPointF(x - PIN_SIZE, y + PIN_SIZE),
            QPointF(x + PIN_SIZE, y)]))

    def paint(self, painter, option, widget=None):
        node = self.node
        graph = self.model.graph
        node_id = node.get("id")
        ntype = node.get("type")
        dark, light = node_color(ntype)
        disabled = node.get("enabled") is False
        selected = bool(option.state & QStyle.State_Selected)
        lod = option.levelOfDetailFromTransform(painter.worldTransform())
        with_text = lod >= TEXT_LOD

        body = QRectF(0, 0, NODE_W, self.height)
        if selected:
            outline = QPen(QColor(theme.WARN), 2.5)
        elif node_id == graph.entry:
            outline = QPen(QColor(theme.OK), 2)
        else:
            outline = QPen(QColor(NODE_BORDER), 1)

        # 몸통과 머리
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(NODE_BODY_OFF if disabled else NODE_BODY))
        painter.drawRoundedRect(body, CORNER, CORNER)
        head = QPainterPath()
        head.setFillRule(Qt.WindingFill)
        head.addRoundedRect(QRectF(0, 0, NODE_W, HEADER_H), CORNER, CORNER)
        head.addRect(QRectF(0, HEADER_H - CORNER, NODE_W, CORNER))
        painter.fillPath(head.simplified(),
                         QColor("#3a3a44" if disabled else light))
        painter.fillRect(QRectF(0, HEADER_H - 1, NODE_W, 2), QColor(dark))
        painter.setPen(outline)
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(body, CORNER, CORNER)

        # 핀 (작게 보여도 그린다 - 연결 구조는 읽혀야 한다)
        in_type = graph_model.input_pin_type(ntype)
        self._triangle(painter, 0, HEADER_H / 2.0,
                       bool(graph.incoming(node_id)),
                       graph_model.pin_type_color(in_type))
        for name, _label in self.pins:
            anchor = self.output_local(name)
            ptype = graph_model.pin_type(ntype, name)
            self._triangle(painter, anchor.x(), anchor.y(),
                           graph.target(node_id, name) is not None,
                           graph_model.pin_type_color(ptype))

        if with_text:
            self._paint_text(painter, node, node_id, ntype, in_type, disabled)
        cursor_y = HEADER_H + max(1, len(self.pins)) * PIN_ROW_H
        if self.thumbs:
            cursor_y = self._paint_thumbs(painter, cursor_y, with_text)
        if self.detail and with_text:
            painter.setFont(Fonts.small)
            painter.setPen(QColor(theme.FG_DIM))
            painter.drawText(
                QRectF(10, cursor_y, NODE_W - 20, DETAIL_H),
                Qt.AlignVCenter | Qt.AlignLeft,
                Fonts.small_fm.elidedText(self.detail, Qt.ElideRight,
                                          NODE_W - 20))

    def _paint_text(self, painter, node, node_id, ntype, in_type, disabled):
        graph = self.model.graph
        right = NODE_W - 8.0
        header = QRectF(0, 0, NODE_W, HEADER_H)

        painter.setFont(Fonts.mono)
        painter.setPen(QColor(theme.FG_DIM))
        id_w = Fonts.mono_fm.horizontalAdvance(node_id or "")
        painter.drawText(QRectF(right - id_w, 0, id_w, HEADER_H),
                         Qt.AlignVCenter | Qt.AlignRight, node_id or "")
        right -= id_w + 6

        if node_id == graph.entry:
            painter.setFont(Fonts.badge)
            painter.setPen(QColor(theme.OK))
            width = QFontMetricsF(Fonts.badge).horizontalAdvance(u"시작")
            painter.drawText(QRectF(right - width, 0, width, HEADER_H),
                             Qt.AlignVCenter | Qt.AlignRight, u"시작")
            right -= width + 6

        title = node.get("label") or schema.step_label(ntype)
        if disabled:
            title = u"(사용 안 함) " + title
        painter.setFont(Fonts.title)
        painter.setPen(QColor(theme.FG))
        painter.drawText(
            QRectF(10, 0, max(0.0, right - 10), HEADER_H),
            Qt.AlignVCenter | Qt.AlignLeft,
            Fonts.title_fm.elidedText(title, Qt.ElideRight, max(0.0, right - 10)))

        painter.setFont(Fonts.mono)
        painter.setPen(QColor(theme.FG_FAINT))
        painter.drawText(QRectF(10, 0, 60, HEADER_H),
                         Qt.AlignVCenter | Qt.AlignLeft, u"")
        for name, label in self.pins:
            anchor = self.output_local(name)
            row = QRectF(0, anchor.y() - PIN_ROW_H / 2.0, NODE_W - 10, PIN_ROW_H)
            painter.setFont(Fonts.small)
            painter.setPen(QColor(theme.FG_DIM))
            painter.drawText(row, Qt.AlignVCenter | Qt.AlignRight, label)
            label_w = Fonts.small_fm.horizontalAdvance(label)
            painter.setFont(Fonts.mono)
            painter.setPen(QColor(theme.FG_FAINT))
            painter.drawText(
                QRectF(0, row.y(), NODE_W - 10 - label_w - 8, PIN_ROW_H),
                Qt.AlignVCenter | Qt.AlignRight,
                graph_model.pin_type_label(
                    graph_model.pin_type(ntype, name)))
        # 입력 핀의 타입 이름은 첫 출력 줄과 겹치지 않게 머리 아래 왼쪽에 둔다
        painter.drawText(
            QRectF(10, HEADER_H, 60, PIN_ROW_H), Qt.AlignVCenter | Qt.AlignLeft,
            graph_model.pin_type_label(in_type))

    def _paint_thumbs(self, painter, cursor_y, with_text):
        many = len(self.thumbs) > 1
        label_h = THUMB_LABEL_H if many else 0
        total_w = sum(t[2] for t in self.thumbs) + THUMB_GAP * (len(self.thumbs) - 1)
        left = (NODE_W - total_w) / 2.0
        top = cursor_y + THUMB_PAD
        pic_h = self.thumb_row_h - label_h
        for label, pix, width, height in self.thumbs:
            y = top + (pic_h - height)
            frame = QRectF(left - 2, y - 2, width + 4, height + 4)
            painter.setPen(QPen(QColor("#4a4a57"), 1))
            painter.setBrush(QColor("#15151a"))
            painter.drawRect(frame)
            if pix is not None:
                painter.drawPixmap(QRectF(left, y, width, height), pix,
                                   QRectF(pix.rect()))
            if many and with_text:
                painter.setFont(Fonts.small)
                painter.setPen(QColor(theme.FG_DIM))
                painter.drawText(QRectF(left - 10, top + pic_h, width + 20, label_h),
                                 Qt.AlignCenter, label)
            left += width + THUMB_GAP
        return top + self.thumb_row_h + THUMB_PAD

    # ------------------------------------------------------------ 이동

    def itemChange(self, change, value):
        if change == QGraphicsItem.ItemPositionHasChanged:
            ui = self.node.setdefault("ui", {})
            ui["x"], ui["y"] = self.pos().x(), self.pos().y()
            for wire in self.wires:
                wire.refresh()
        return QGraphicsItem.itemChange(self, change, value)


class WireItem(QGraphicsPathItem):

    def __init__(self, source, pin, target=None):
        QGraphicsPathItem.__init__(self)
        self.source = source
        self.pin = pin
        self.target = target
        self.loose_end = None           # 끌고 있는 임시 선의 끝점
        self.setZValue(0)
        if target is not None:
            self.setFlag(QGraphicsItem.ItemIsSelectable)
        self.refresh()

    def refresh(self):
        start = self.source.output_anchor(self.pin)
        if self.target is not None:
            end = self.target.input_anchor()
        elif self.loose_end is not None:
            end = self.loose_end
        else:
            return
        stretch = max(40.0, abs(end.x() - start.x()) * 0.5)
        path = QPainterPath(start)
        path.cubicTo(QPointF(start.x() + stretch, start.y()),
                     QPointF(end.x() - stretch, end.y()), end)
        self.setPath(path)

    def shape(self):
        stroker = QPainterPathStroker()
        stroker.setWidth(10)
        return stroker.createStroke(self.path())

    def boundingRect(self):
        return self.path().boundingRect().adjusted(-12, -12, 12, 12)

    def paint(self, painter, option, widget=None):
        selected = bool(option.state & QStyle.State_Selected)
        colour = QColor(theme.WARN if selected else WIRE)
        painter.setPen(QPen(colour, 2.4, Qt.SolidLine, Qt.RoundCap))
        painter.setBrush(Qt.NoBrush)
        path = self.path()
        painter.drawPath(path)
        if path.elementCount() < 2:
            return
        end = path.pointAtPercent(1.0)
        painter.setPen(Qt.NoPen)
        painter.setBrush(colour)
        painter.drawPolygon(QPolygonF([
            end, QPointF(end.x() - 11, end.y() - 4.5),
            QPointF(end.x() - 11, end.y() + 4.5)]))


class GraphScene(QGraphicsScene):
    """그래프 데이터와 화면 항목을 잇는다."""

    def __init__(self, graph, image_dir):
        QGraphicsScene.__init__(self)
        self.graph = graph
        self.image_dir = image_dir
        self.items_by_id = {}
        self.wire_items = {}            # (from, pin) -> WireItem
        self.setItemIndexMethod(QGraphicsScene.BspTreeIndex)
        self.setSceneRect(-50000, -50000, 100000, 100000)
        for node in graph.nodes:
            item = NodeItem(node, self)
            self.items_by_id[node.get("id")] = item
            self.addItem(item)
        for link in graph.links:
            self._add_wire(link)

    def resolve_image(self, name):
        if not name:
            return None
        if os.path.isabs(name):
            return name if os.path.isfile(name) else None
        if not self.image_dir:
            return None
        found = graph_model.locate_image(self.image_dir, name)
        return found["path"] if found else None

    def _add_wire(self, link):
        source = self.items_by_id.get(link.get("from"))
        target = self.items_by_id.get(link.get("to"))
        if source is None or target is None:
            return
        wire = WireItem(source, link.get("pin"), target)
        source.wires.append(wire)
        target.wires.append(wire)
        self.wire_items[(link.get("from"), link.get("pin"))] = wire
        self.addItem(wire)

    def set_link(self, source_id, pin, target_id):
        """출력 핀의 연결을 바꾼다. target_id 가 None 이면 끊는다. (메모리에서만)"""
        old = self.wire_items.pop((source_id, pin), None)
        touched = set([source_id])
        if old is not None:
            touched.add(old.target.node.get("id"))
            old.source.wires.remove(old)
            old.target.wires.remove(old)
            self.removeItem(old)
        self.graph.data["links"] = [
            l for l in self.graph.links
            if not (l.get("from") == source_id and l.get("pin") == pin)]
        if target_id is not None:
            link = {"from": source_id, "pin": pin, "to": target_id}
            self.graph.links.append(link)
            self._add_wire(link)
            touched.add(target_id)
        for node_id in touched:         # 핀이 채워졌는지가 바뀐다
            item = self.items_by_id.get(node_id)
            if item is not None:
                item.update()


class GraphView(QGraphicsView):

    def __init__(self, on_view_changed=None):
        QGraphicsView.__init__(self)
        self.on_view_changed = on_view_changed
        self.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing
                            | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setViewportUpdateMode(QGraphicsView.FullViewportUpdate)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setBackgroundBrush(QColor(BG))
        self._pan_from = None
        self._connect = None            # 끌고 있는 임시 연결선

    def zoom(self):
        return self.transform().m11()

    def _changed(self):
        if self.on_view_changed:
            self.on_view_changed()

    # ------------------------------------------------------------ 배경

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QColor(BG))
        step = 32.0
        if step * self.zoom() < 10:
            return
        painter.setRenderHint(QPainter.Antialiasing, False)
        minor = QPen(QColor(GRID), 0)
        major = QPen(QColor(GRID_MAJOR), 0)
        first_x = int(rect.left() // step)
        first_y = int(rect.top() // step)
        for group, pen in ((False, minor), (True, major)):
            painter.setPen(pen)
            index = first_x
            while index * step <= rect.right():
                if (index % 4 == 0) == group:
                    x = index * step
                    painter.drawLine(QPointF(x, rect.top()),
                                     QPointF(x, rect.bottom()))
                index += 1
            index = first_y
            while index * step <= rect.bottom():
                if (index % 4 == 0) == group:
                    y = index * step
                    painter.drawLine(QPointF(rect.left(), y),
                                     QPointF(rect.right(), y))
                index += 1

    # ------------------------------------------------------------ 보기

    def wheelEvent(self, event):
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        self.zoom_by(factor)

    def zoom_by(self, factor):
        target = max(ZOOM_MIN, min(ZOOM_MAX, self.zoom() * factor))
        factor = target / self.zoom()
        if abs(factor - 1.0) > 1e-6:
            self.scale(factor, factor)
            self._changed()

    def fit_all(self):
        scene = self.scene()
        if scene is None:
            return
        nodes = [i for i in scene.items() if isinstance(i, NodeItem)]
        if not nodes:
            return
        rect = QRectF()
        for item in nodes:
            rect = rect.united(item.sceneBoundingRect())
        self.fitInView(rect.adjusted(-60, -60, 60, 60), Qt.KeepAspectRatio)
        if self.zoom() > 1.0:
            self.resetTransform()
            self.centerOn(rect.center())
        elif self.zoom() < ZOOM_MIN:
            factor = ZOOM_MIN / self.zoom()
            self.scale(factor, factor)
        self._changed()

    def pan_by(self, dx, dy):
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - dx)
        self.verticalScrollBar().setValue(self.verticalScrollBar().value() - dy)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_F:
            self.fit_all()
            return
        QGraphicsView.keyPressEvent(self, event)

    # ------------------------------------------------------------ 마우스

    def _node_at(self, pos):
        for item in self.items(pos):
            if isinstance(item, NodeItem):
                return item
        return None

    def mousePressEvent(self, event):
        if event.button() == Qt.MiddleButton:
            self._pan_from = event.position().toPoint()
            self.setCursor(Qt.ClosedHandCursor)
            return
        if event.button() == Qt.LeftButton:
            pos = event.position().toPoint()
            node = self._node_at(pos)
            if node is not None:
                pin = node.pin_at(node.mapFromScene(self.mapToScene(pos)))
                if pin is not None:
                    wire = WireItem(node, pin)
                    wire.loose_end = self.mapToScene(pos)
                    wire.refresh()
                    self.scene().addItem(wire)
                    self._connect = wire
                    return
        QGraphicsView.mousePressEvent(self, event)

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()
        if self._pan_from is not None:
            delta = pos - self._pan_from
            self._pan_from = pos
            self.pan_by(delta.x(), delta.y())
            return
        if self._connect is not None:
            self._connect.loose_end = self.mapToScene(pos)
            self._connect.refresh()
            return
        QGraphicsView.mouseMoveEvent(self, event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MiddleButton and self._pan_from is not None:
            self._pan_from = None
            self.unsetCursor()
            return
        if event.button() == Qt.LeftButton and self._connect is not None:
            wire = self._connect
            self._connect = None
            self.scene().removeItem(wire)
            target = self._node_at(event.position().toPoint())
            source_id = wire.source.node.get("id")
            if target is None:
                self.scene().set_link(source_id, wire.pin, None)
            elif target is not wire.source:
                self.scene().set_link(source_id, wire.pin, target.node.get("id"))
            return
        QGraphicsView.mouseReleaseEvent(self, event)


def stress_copy(data, copies):
    """그래프를 여러 벌 복제해 격자로 늘어놓는다 (큰 그래프 시험용)."""
    nodes = data.get("nodes") or []
    links = data.get("links") or []
    if not nodes or copies <= 1:
        return data
    xs = [float((n.get("ui") or {}).get("x", 0)) for n in nodes]
    ys = [float((n.get("ui") or {}).get("y", 0)) for n in nodes]
    span_x = max(xs) - min(xs) + NODE_W + 200
    span_y = max(ys) - min(ys) + 400
    columns = max(1, int(round(copies ** 0.5)))
    out_nodes, out_links = [], []
    for index in range(copies):
        suffix = "" if index == 0 else "_%d" % index
        dx = (index % columns) * span_x
        dy = (index // columns) * span_y
        for node in nodes:
            clone = copy.deepcopy(node)
            clone["id"] = node.get("id", "") + suffix
            ui = clone.setdefault("ui", {})
            ui["x"] = float(ui.get("x", 0)) + dx
            ui["y"] = float(ui.get("y", 0)) + dy
            out_nodes.append(clone)
        for link in links:
            out_links.append({"from": link.get("from", "") + suffix,
                              "pin": link.get("pin"),
                              "to": link.get("to", "") + suffix})
    data["nodes"], data["links"] = out_nodes, out_links
    return data


class Window(QMainWindow):

    def __init__(self, stress=1):
        QMainWindow.__init__(self)
        self.stress = stress
        self.scene = None
        self.resize(1500, 900)
        self.setDockNestingEnabled(True)

        self.view = GraphView(self._update_status)
        self.setCentralWidget(self.view)

        self.props = QTreeWidget()
        self.props.setHeaderLabels([u"항목", u"값"])
        self.props.setRootIsDecorated(False)
        self.props.setAlternatingRowColors(True)
        dock = QDockWidget(u"속성 (읽기 전용)", self)
        dock.setObjectName("props")
        dock.setWidget(self.props)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self.props_dock = dock

        self.notes = QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setPlainText(
            u"PySide6 시제품입니다. 매크로를 읽기만 하고 저장하지 않습니다.\n"
            u"노드 드래그: 이동   빈 곳 드래그: 범위 선택   출력 핀 드래그: 연결\n"
            u"가운데 버튼 드래그: 화면 이동   휠: 확대/축소   F: 전체 보기\n"
            u"패널 제목을 끌면 떼어 내거나 다른 자리에 붙일 수 있습니다.")
        dock = QDockWidget(u"안내", self)
        dock.setObjectName("notes")
        dock.setWidget(self.notes)
        self.addDockWidget(Qt.BottomDockWidgetArea, dock)
        self.notes_dock = dock

        menu = self.menuBar().addMenu(u"파일")
        action = QAction(u"매크로 열기…", self)
        action.setShortcut("Ctrl+O")
        action.triggered.connect(self.choose)
        menu.addAction(action)
        view_menu = self.menuBar().addMenu(u"보기")
        action = QAction(u"전체 보기", self)
        action.setShortcut("F")
        action.triggered.connect(self.view.fit_all)
        view_menu.addAction(action)
        view_menu.addAction(self.props_dock.toggleViewAction())
        view_menu.addAction(self.notes_dock.toggleViewAction())

        self.info = QLabel()
        self.statusBar().addPermanentWidget(self.info)

    def choose(self):
        start = paths.MACROS_DIR if os.path.isdir(paths.MACROS_DIR) \
            else paths.EXAMPLES_DIR
        path, _ = QFileDialog.getOpenFileName(
            self, u"매크로 열기", start, u"매크로 (macro.json)")
        if path:
            self.open(path)

    def open(self, path):
        macro = model.Macro.load(path)
        if not macro.is_graph:
            self.statusBar().showMessage(
                u"그래프 형식 매크로가 아닙니다: %s" % path)
            return False
        data = stress_copy(copy.deepcopy(macro.data), self.stress)
        graph = graph_model.Graph(data)
        self.scene = GraphScene(graph, macro.resource_folder)
        self.scene.selectionChanged.connect(self._selection_changed)
        self.view.setScene(self.scene)
        self.view.resetTransform()
        self.setWindowTitle(u"%s — PySide6 시제품 (저장하지 않음)"
                            % (data.get("name") or os.path.basename(
                                os.path.dirname(path))))
        QTimer.singleShot(0, self.view.fit_all)
        self._selection_changed()
        return True

    def _selection_changed(self):
        self.props.clear()
        nodes = [i for i in self.scene.selectedItems()
                 if isinstance(i, NodeItem)] if self.scene else []
        if len(nodes) == 1:
            node = nodes[0].node
            rows = [(u"종류", schema.step_label(node.get("type")))]
            for key in sorted(node):
                if key in ("ui", "type"):
                    continue
                value = node[key]
                if isinstance(value, (dict, list)):
                    value = json.dumps(value, ensure_ascii=False)
                rows.append((key, u"%s" % (value,)))
            for key, value in rows:
                QTreeWidgetItem(self.props, [key, value])
            self.props.resizeColumnToContents(0)
        self._update_status()

    def _update_status(self):
        if not self.scene:
            return
        picked = len([i for i in self.scene.selectedItems()
                      if isinstance(i, NodeItem)])
        self.info.setText(u"노드 %d · 연결 %d · 선택 %d · %d%%" % (
            len(self.scene.graph.nodes), len(self.scene.graph.links), picked,
            round(self.view.zoom() * 100)))


def apply_dark(app):
    app.setStyle("Fusion")
    try:
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark)   # 제목 표시줄까지
    except AttributeError:
        pass
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(theme.BG))
    palette.setColor(QPalette.WindowText, QColor(theme.FG))
    palette.setColor(QPalette.Base, QColor(theme.BG_DARK))
    palette.setColor(QPalette.AlternateBase, QColor(theme.BG))
    palette.setColor(QPalette.Text, QColor(theme.FG))
    palette.setColor(QPalette.Button, QColor(theme.BG_LIGHT))
    palette.setColor(QPalette.ButtonText, QColor(theme.FG))
    palette.setColor(QPalette.ToolTipBase, QColor(theme.BG_LIGHT))
    palette.setColor(QPalette.ToolTipText, QColor(theme.FG))
    palette.setColor(QPalette.Highlight, QColor(theme.ACCENT_DARK))
    palette.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.PlaceholderText, QColor(theme.FG_FAINT))
    app.setPalette(palette)
    app.setFont(make_font(FONT_FAMILY, 12))


def resolve_macro(name):
    if not name:
        return os.path.join(paths.EXAMPLES_DIR, "FirstMacro", "macro.json")
    candidates = [name, os.path.join(name, "macro.json"),
                  os.path.join(paths.MACROS_DIR, name, "macro.json"),
                  os.path.join(paths.EXAMPLES_DIR, name, "macro.json")]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def run_bench(app, window):
    """화면을 실제로 다시 그리게 하면서 한 번에 걸리는 시간을 잰다."""
    view = window.view

    def measure(label, step, rounds=60):
        times = []
        for index in range(rounds):
            start = time.perf_counter()
            step(index)
            app.processEvents()
            view.viewport().repaint()
            times.append((time.perf_counter() - start) * 1000)
        times.sort()
        print("%-24s 중앙 %.2fms  90%% %.2fms  최대 %.2fms" % (
            label, times[len(times) // 2], times[int(len(times) * 0.9)],
            times[-1]))

    print("노드 %d, 연결 %d, 보기 %dx%d" % (
        len(window.scene.graph.nodes), len(window.scene.graph.links),
        view.viewport().width(), view.viewport().height()))
    measure(u"화면 이동", lambda i: view.pan_by(6 if i < 30 else -6, 3))
    measure(u"확대/축소", lambda i: view.zoom_by(1.03 if i < 30 else 1 / 1.03))
    nodes = [i for i in window.scene.items() if isinstance(i, NodeItem)]
    target = nodes[len(nodes) // 2]
    measure(u"노드 하나 끌기", lambda i: target.moveBy(4 if i < 30 else -4, 2))
    width = window.props_dock.width()

    def resize(index):
        offset = index if index < 30 else 60 - index
        window.resizeDocks([window.props_dock], [width + offset * 4],
                           Qt.Horizontal)
        window.repaint()
    measure(u"패널 분할선 끌기", resize)


def main():
    parser = argparse.ArgumentParser(description=u"노드 그래프 PySide6 시제품")
    parser.add_argument("macro", nargs="?", help=u"매크로 이름 또는 macro.json 경로")
    parser.add_argument("--stress", type=int, default=1,
                        help=u"그래프를 이만큼 복제한다")
    parser.add_argument("--bench", action="store_true")
    parser.add_argument("--shot", help=u"창을 이 PNG 로 저장하고 끝낸다")
    args = parser.parse_args()

    path = resolve_macro(args.macro)
    if path is None:
        print(u"매크로를 찾을 수 없습니다: %s" % args.macro)
        print(u"Macros\\ 또는 Examples\\ 안의 폴더 이름이나 macro.json 경로를 주세요.")
        return 2

    app = QApplication(sys.argv[:1])
    apply_dark(app)
    Fonts.load()
    window = Window(stress=max(1, args.stress))
    unattended = args.bench or args.shot
    if unattended:
        # 확인용으로 잠깐 띄울 때는 사용자가 쓰던 창의 포커스를 빼앗지 않는다
        window.setAttribute(Qt.WA_ShowWithoutActivating)
    if not window.open(path):
        print(u"그래프 형식 매크로가 아닙니다: %s" % path)
        return 2
    window.show()
    window.resizeDocks([window.notes_dock], [110], Qt.Vertical)
    window.resizeDocks([window.props_dock], [320], Qt.Horizontal)

    if unattended:
        def finish():
            if args.shot:
                window.grab().save(args.shot)
                print(u"저장: %s" % args.shot)
            if args.bench:
                run_bench(app, window)
            app.quit()
        QTimer.singleShot(700, finish)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
