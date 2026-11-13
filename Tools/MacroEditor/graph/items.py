# -*- coding: utf-8 -*-
"""노드 그래프의 항목: 노드와 연결선.

치수와 색은 예전 tkinter 편집기와 같게 잡았다 (손에 익은 모양 그대로). 좌표는 매크로의
`ui.x` / `ui.y` 를 그대로 장면 좌표로 쓴다 (확대는 보기가 맡는다).
"""

import shared_path  # noqa: F401

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFontMetricsF, QPainterPath,
                           QPainterPathStroker, QPen, QPixmap, QPolygonF)
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPathItem, QStyle

import graph_model
import schema
import colors as theme

import theme_qt

NODE_W = 208
HEADER_H = 28
PIN_ROW_H = 22
DETAIL_H = 18
THUMB_MAX_W = 120
THUMB_MAX_H = 64
THUMB_PAD = 6
THUMB_GAP = 6
THUMB_LABEL_H = 13
COLLAPSE_H = 16                 # 이미지 접기 줄
PAD = 8
CORNER = 7
PIN_SIZE = 5
PIN_HIT = 11
BADGE_R = 8                     # 검사 표식의 반지름

GROUP_COLORS = {
    u"기본": ("#3d3d47", "#4a4a57"),
    u"화면": ("#1c4b78", "#2563a0"),
    u"마우스": ("#1d5c3c", "#26804f"),
    u"키보드": ("#7a4614", "#a15f1c"),
    u"흐름": ("#54307d", "#6f3fa5"),
    u"창": ("#16605f", "#1f8483"),
}
DEFAULT_COLOR = ("#3d3d47", "#4a4a57")

NODE_BODY = "#26262e"
NODE_BODY_OFF = "#202026"
NODE_BORDER = "#14141a"
WIRE = "#b9b9c6"

TEXT_LOD = 0.38                 # 이보다 작게 보이면 글자를 그리지 않는다


class Fonts(object):
    """QApplication 이 만들어진 뒤에 채운다 (`ensure`)."""
    title = small = mono = badge = None
    title_fm = small_fm = mono_fm = badge_fm = None

    @classmethod
    def ensure(cls):
        if cls.title is not None:
            return
        cls.title = theme_qt.font(12, bold=True)
        cls.small = theme_qt.font(10)
        cls.badge = theme_qt.font(10, bold=True)
        cls.mono = theme_qt.font(10, mono=True)
        cls.title_fm = QFontMetricsF(cls.title)
        cls.small_fm = QFontMetricsF(cls.small)
        cls.mono_fm = QFontMetricsF(cls.mono)
        cls.badge_fm = QFontMetricsF(cls.badge)


_PIXMAPS = {}


def pixmap_for(path):
    cached = _PIXMAPS.get(path)
    if cached is None:
        cached = QPixmap(path)
        _PIXMAPS[path] = cached
    return cached


def forget_pixmaps():
    """이미지 파일이 바뀌었다 (캡처로 덮어씀, 이름 변경, 삭제). 다음에 다시 읽는다."""
    _PIXMAPS.clear()


def forget_pixmap(path=None):
    """파일이 바뀌었을 때. 경로를 주지 않으면 전부 버린다."""
    if path is None:
        _PIXMAPS.clear()
    else:
        _PIXMAPS.pop(path, None)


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
        Fonts.ensure()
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

    @property
    def node_id(self):
        return self.node.get("id")

    # ------------------------------------------------------------ 치수

    def relayout(self):
        node = self.node
        self.pins = graph_model.exec_pins(node.get("type"))
        self.detail = node_detail(node)
        self.thumbs = []                # [(라벨, QPixmap 또는 None, w, h)]
        self.thumb_row_h = 0
        images = []
        for label, name in schema.image_params(node):
            path = self.model.resolve_image(name)
            if path:
                images.append((label, path))
        self.image_count = len(images)
        # 접어 둔 상태는 노드의 ui 에 저장돼 매크로를 다시 열어도 유지된다
        self.collapsed = bool((node.get("ui") or {}).get("imagesCollapsed"))
        if images and not self.collapsed:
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
        if self.image_count:
            # 접기 줄은 접었을 때도 남는다. 다시 펼 수 있어야 한다.
            height += COLLAPSE_H
        if self.thumbs:
            height += self.thumb_row_h + THUMB_PAD * 2
        if self.detail:
            height += DETAIL_H
        self.prepareGeometryChange()
        self.height = height + PAD

    def collapse_rect(self):
        """이미지 접기 줄 (노드 안 좌표). 이미지가 없으면 None."""
        if not self.image_count:
            return None
        top = HEADER_H + max(1, len(self.pins)) * PIN_ROW_H
        return QRectF(2, top, NODE_W - 4, COLLAPSE_H)

    def boundingRect(self):
        # 위쪽 여유는 왼쪽 위 모서리에 걸치는 검사 표식 자리다
        return QRectF(-PIN_HIT, -BADGE_R - 2, NODE_W + PIN_HIT * 2,
                      self.height + BADGE_R + 6)

    def shape(self):
        path = QPainterPath()
        path.addRect(QRectF(-PIN_SIZE, 0, NODE_W + PIN_SIZE * 2, self.height))
        return path

    def body_rect(self):
        """장면 좌표의 몸통 사각형."""
        return QRectF(self.pos().x(), self.pos().y(), NODE_W, self.height)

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
            # 속성 패널에 보이는 노드(활성 노드)는 더 굵게
            outline = QPen(QColor(theme.WARN),
                           3.2 if node_id == self.model.active_id else 2.2)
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
        if self.image_count:
            if with_text:
                painter.setFont(Fonts.small)
                painter.setPen(QColor(theme.FG_DIM))
                painter.drawText(QRectF(10, cursor_y, 14, COLLAPSE_H),
                                 Qt.AlignVCenter | Qt.AlignLeft,
                                 u"▶" if self.collapsed else u"▼")
                painter.setPen(QColor(theme.FG_FAINT))
                painter.drawText(
                    QRectF(24, cursor_y, NODE_W - 34, COLLAPSE_H),
                    Qt.AlignVCenter | Qt.AlignLeft,
                    (u"이미지 %d장" % self.image_count) if self.collapsed
                    else u"이미지")
            cursor_y += COLLAPSE_H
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

        # 검사에서 걸린 노드. 왼쪽 위 모서리에 걸쳐 그려서 축소해도 눈에 띈다.
        level = self.model.problems.get(node_id)
        if level:
            painter.setPen(QPen(QColor(NODE_BORDER), 1))
            painter.setBrush(QColor(theme.ERR if level == "err" else theme.WARN))
            painter.drawEllipse(QPointF(0, 0), BADGE_R, BADGE_R)
            painter.setFont(Fonts.badge)
            painter.setPen(QColor("#1a1a1f"))
            painter.drawText(QRectF(-BADGE_R, -BADGE_R, BADGE_R * 2, BADGE_R * 2),
                             Qt.AlignCenter, u"!")

    def _paint_text(self, painter, node, node_id, ntype, in_type, disabled):
        graph = self.model.graph
        right = NODE_W - 8.0

        # 오른쪽부터 채운다: [시작] [노드 id]. 남는 자리에 이름을 넣는다.
        # 로그와 검사 메시지가 이 id 로 노드를 가리키므로 화면에서 바로
        # 대조할 수 있어야 한다.
        painter.setFont(Fonts.mono)
        painter.setPen(QColor(theme.FG_DIM))
        id_w = Fonts.mono_fm.horizontalAdvance(node_id or "")
        painter.drawText(QRectF(right - id_w, 0, id_w, HEADER_H),
                         Qt.AlignVCenter | Qt.AlignRight, node_id or "")
        right -= id_w + 6

        if node_id == graph.entry:
            painter.setFont(Fonts.badge)
            painter.setPen(QColor(theme.OK))
            width = Fonts.badge_fm.horizontalAdvance(u"시작")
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
        painter.setFont(Fonts.mono)
        painter.setPen(QColor(theme.FG_FAINT))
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
            painter.setPen(QPen(QColor("#4a4a57"), 1))
            painter.setBrush(QColor("#15151a"))
            painter.drawRect(QRectF(left - 2, y - 2, width + 4, height + 4))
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
            for wire in self.wires:
                wire.refresh()
            if not self.model.loading:
                ui = self.node.setdefault("ui", {})
                # 매크로 파일에는 정수로 적는다 (tkinter 편집기와 같은 형식)
                x, y = int(round(self.pos().x())), int(round(self.pos().y()))
                if ui.get("x") != x or ui.get("y") != y:
                    ui["x"], ui["y"] = x, y
                    self.model.notify_modified()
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
