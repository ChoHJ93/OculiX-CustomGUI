# -*- coding: utf-8 -*-
"""노드 그래프의 장면(`GraphScene`)과 보기(`GraphView`).

조작 (1단계까지 된 것)
    노드 드래그            이동 (여러 개를 골랐으면 함께)
    빈 곳에서 드래그        범위 선택
    Ctrl + 클릭            선택에 추가 / 제외
    출력 핀에서 드래그      다른 노드에 놓으면 연결, 빈 곳에 놓으면 해제
    가운데 버튼 드래그      화면 이동
    휠                     커서 위치를 중심으로 확대 / 축소

장면은 매크로 데이터(`graph_model.Graph`)를 직접 고치고, 고칠 때마다
`on_modified` 를 부른다. 창이 그것을 `Document.mark_dirty()` 에 잇는다.
"""

import os

import shared_path  # noqa: F401

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QGraphicsScene, QGraphicsView,
                               QMenu)

import graph_model
import colors as theme

from graph.items import NodeItem, WireItem

BG = theme.BG_DARKEST
GRID = "#22222a"
GRID_MAJOR = "#2a2a34"
GRID_STEP = 32.0

ZOOM_MIN, ZOOM_MAX = 0.15, 3.0
# 라이브러리 목록에서 끌어 온 매크로 참조 (panels.library 가 싣는다)
MACRO_REF_MIME = "application/x-oculix-macro-ref"
FIT_MARGIN = 60


class GraphScene(QGraphicsScene):
    """그래프 데이터와 화면 항목을 잇는다."""

    def __init__(self, graph, image_dir, on_modified=None):
        QGraphicsScene.__init__(self)
        self.graph = graph
        self.image_dir = image_dir
        self.on_modified = on_modified
        self.loading = True             # 짓는 동안의 위치 설정은 수정이 아니다
        self.on_link_changed = None     # (출발 id, 핀, 도착 id 또는 None) - 로그용
        # 활성 노드: 속성 패널에 보이는 하나. 여럿을 골랐을 때 마지막에 누른 것.
        self.active_id = None
        # 검사에서 문제가 나온 노드 {id: "err" | "warn"}. 창이 채운다.
        self.problems = {}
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
        self.loading = False

    def notify_modified(self):
        if self.on_modified and not self.loading:
            self.on_modified()

    def resolve_image(self, name):
        """이미지 이름을 절대 경로로. 파일이 없으면 None."""
        if not name:
            return None
        if os.path.isabs(name):
            return name if os.path.isfile(name) else None
        if not self.image_dir:
            return None
        found = graph_model.locate_image(self.image_dir, name)
        return found["path"] if found else None

    def node_items(self):
        return list(self.items_by_id.values())

    def selected_ids(self):
        return [item.node_id for item in self.selectedItems()
                if isinstance(item, NodeItem)]

    def select_ids(self, node_ids):
        wanted = set(node_ids or [])
        for node_id, item in self.items_by_id.items():
            item.setSelected(node_id in wanted)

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
        """출력 핀의 연결을 바꾼다. target_id 가 None 이면 끊는다."""
        if self.graph.target(source_id, pin) == target_id:
            return False
        old = self.wire_items.pop((source_id, pin), None)
        touched = set([source_id])
        if old is not None:
            touched.add(old.target.node_id)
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
        self.notify_modified()
        if self.on_link_changed:
            self.on_link_changed(source_id, pin, target_id)
        return True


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
        # 범위 선택은 사각형 안에 **완전히** 들어온 것만 잡는다. 빽빽한
        # 그래프에서 옆 노드가 딸려오지 않는다.
        self.setRubberBandSelectionMode(Qt.ContainsItemShape)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.host = None                # 편집 동작을 맡는 창 (MainWindow)
        self._pan_from = None
        self._connect = None            # 끌고 있는 임시 연결선
        self._remove_base = None        # Alt 범위 선택을 시작할 때의 선택

    def focusNextPrevChild(self, _next):
        # Tab 을 다음 위젯으로 넘기지 않는다. 여기서는 노드 검색을 연다.
        return False

    def pointer_scene_pos(self):
        """마우스가 이 보기 위에 있으면 그 자리의 장면 좌표 (x, y). 밖이면 None."""
        pos = self.viewport().mapFromGlobal(QCursor.pos())
        if not self.viewport().rect().contains(pos):
            return None
        spot = self.mapToScene(pos)
        return spot.x(), spot.y()

    def zoom(self):
        return self.transform().m11()

    def dragging(self):
        """마우스로 노드를 끌거나 연결선을 긋는 중인가.

        실행 취소 기록을 끊을 때 본다 - 끄는 도중에 끊으면 한 번의 이동이
        여러 단계로 쪼개진다.
        """
        return self._connect is not None or bool(
            QApplication.mouseButtons() & Qt.LeftButton)

    def _changed(self):
        if self.on_view_changed:
            self.on_view_changed()

    # ------------------------------------------------------------ 배경

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QColor(BG))
        if GRID_STEP * self.zoom() < 10:
            return
        painter.setRenderHint(QPainter.Antialiasing, False)
        first_x = int(rect.left() // GRID_STEP)
        first_y = int(rect.top() // GRID_STEP)
        for major, colour in ((False, GRID), (True, GRID_MAJOR)):
            painter.setPen(QPen(QColor(colour), 0))
            index = first_x
            while index * GRID_STEP <= rect.right():
                if (index % 4 == 0) == major:
                    x = index * GRID_STEP
                    painter.drawLine(QPointF(x, rect.top()),
                                     QPointF(x, rect.bottom()))
                index += 1
            index = first_y
            while index * GRID_STEP <= rect.bottom():
                if (index % 4 == 0) == major:
                    y = index * GRID_STEP
                    painter.drawLine(QPointF(rect.left(), y),
                                     QPointF(rect.right(), y))
                index += 1

    # ------------------------------------------------------------ 보기

    def wheelEvent(self, event):
        self.zoom_by(1.15 if event.angleDelta().y() > 0 else 1 / 1.15)

    def zoom_by(self, factor):
        target = max(ZOOM_MIN, min(ZOOM_MAX, self.zoom() * factor))
        factor = target / self.zoom()
        if abs(factor - 1.0) > 1e-6:
            self.scale(factor, factor)
            self._changed()

    def fit_all(self):
        """노드 전체가 보이게. 확대는 100% 를 넘기지 않는다."""
        scene = self.scene()
        nodes = scene.node_items() if scene is not None else []
        if not nodes:
            self.resetTransform()
            self.centerOn(0, 0)
            self._changed()
            return
        rect = QRectF()
        for item in nodes:
            rect = rect.united(item.sceneBoundingRect())
        self.fitInView(rect.adjusted(-FIT_MARGIN, -FIT_MARGIN,
                                     FIT_MARGIN, FIT_MARGIN), Qt.KeepAspectRatio)
        if self.zoom() > 1.0:
            self.resetTransform()
            self.centerOn(rect.center())
        elif self.zoom() < ZOOM_MIN:
            factor = ZOOM_MIN / self.zoom()
            self.scale(factor, factor)
        self._changed()

    def center_on_node(self, node_id):
        scene = self.scene()
        item = scene.items_by_id.get(node_id) if scene is not None else None
        if item is None:
            return False
        self.centerOn(item.body_rect().center())
        self._changed()
        return True

    def visible_scene_rect(self):
        return self.mapToScene(self.viewport().rect()).boundingRect()

    def view_state(self):
        """실행 취소로 장면을 다시 지을 때 보던 자리를 지키려고 쓴다."""
        return {"transform": self.transform(),
                "center": self.visible_scene_rect().center()}

    def restore_view_state(self, state):
        if not state:
            return
        self.setTransform(state["transform"])
        self.centerOn(state["center"])
        self._changed()

    def pan_by(self, dx, dy):
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - dx)
        self.verticalScrollBar().setValue(self.verticalScrollBar().value() - dy)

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
        if event.button() == Qt.LeftButton and self.scene() is not None:
            pos = event.position().toPoint()
            node = self._node_at(pos)
            removing = bool(event.modifiers() & Qt.AltModifier)
            if node is None and removing:
                # Alt + 빈 곳 드래그: 범위 안의 노드를 선택에서 뺀다
                self._remove_base = set(self.scene().selected_ids())
            if node is not None:
                local = node.mapFromScene(self.mapToScene(pos))
                # 접기 줄이 몸통보다 먼저다. 몸통으로 넘어가면 드래그가 시작된다.
                strip = node.collapse_rect()
                if strip is not None and strip.contains(local) and self.host:
                    self.host.editing.toggle_images(node.node_id)
                    return
                if removing:
                    node.setSelected(False)     # 빼낸 노드를 끌고 다니지 않는다
                    return
                self.scene().active_id = node.node_id
                pin = node.pin_at(local)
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
            source_id = wire.source.node_id
            if target is None:
                self.scene().set_link(source_id, wire.pin, None)
            elif target is not wire.source:
                self.scene().set_link(source_id, wire.pin, target.node_id)
            return
        QGraphicsView.mouseReleaseEvent(self, event)
        if event.button() == Qt.LeftButton and self._remove_base is not None:
            base, self._remove_base = self._remove_base, None
            if self.scene() is not None:
                inside = set(self.scene().selected_ids())
                self.scene().select_ids(base - inside)

    def mouseDoubleClickEvent(self, event):
        if event.button() != Qt.LeftButton or self.scene() is None or not self.host:
            QGraphicsView.mouseDoubleClickEvent(self, event)
            return
        pos = event.position().toPoint()
        node = self._node_at(pos)
        if node is not None:
            if node.node.get("type") == "call":
                self.host.open_macro_ref(node.node.get("macro"))
            else:
                self.host.focus_properties()
            return
        if self.items(pos):
            return                      # 연결선 위 - 빈 곳이 아니다
        spot = self.mapToScene(pos)
        self.host.open_node_palette((spot.x(), spot.y()),
                                    event.globalPosition().toPoint())

    def keyPressEvent(self, event):
        host = self.host
        if host is None or self.scene() is None:
            QGraphicsView.keyPressEvent(self, event)
            return
        key = event.key()
        ctrl = bool(event.modifiers() & Qt.ControlModifier)
        if key == Qt.Key_Tab:
            at = self.pointer_scene_pos()
            host.open_node_palette(at, QCursor.pos() if at else None)
        elif key == Qt.Key_Delete:
            host.editing.delete_selection()
        elif ctrl and key == Qt.Key_C:
            host.editing.copy_selection()
        elif ctrl and key == Qt.Key_V:
            host.editing.paste_clipboard(at=self.pointer_scene_pos())
        else:
            QGraphicsView.keyPressEvent(self, event)

    def contextMenuEvent(self, event):
        host = self.host
        if host is None or self.scene() is None:
            return
        node = self._node_at(event.pos())
        spot = self.mapToScene(event.pos())
        at = (spot.x(), spot.y())
        if node is not None:
            if not node.isSelected():
                # 고르지 않은 노드를 우클릭하면 그 노드로 선택을 옮긴다
                self.scene().active_id = node.node_id
                self.scene().select_ids([node.node_id])
            entries = host.editing.node_menu(node.node_id, at)
        else:
            entries = host.editing.empty_menu(at, event.globalPos())
        menu = QMenu(self)
        fill_menu(menu, entries)
        menu.exec(event.globalPos())

    # ------------------------------------------------- 라이브러리에서 끌어다 놓기

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MACRO_REF_MIME) and self.scene() is not None:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        data = event.mimeData()
        if not data.hasFormat(MACRO_REF_MIME) or self.host is None \
                or self.scene() is None:
            event.ignore()
            return
        ref = bytes(data.data(MACRO_REF_MIME)).decode("utf-8")
        event.acceptProposedAction()
        self.host.editing.drop_call_node(
            ref, self.mapToScene(event.position().toPoint()))


def fill_menu(menu, entries):
    """[(글, 동작)] 을 메뉴로. None 은 구분선, 동작이 list 면 하위 메뉴."""
    for entry in entries:
        if entry is None:
            menu.addSeparator()
        elif isinstance(entry[1], list):
            fill_menu(menu.addMenu(entry[0]), entry[1])
        else:
            menu.addAction(entry[0]).triggered.connect(
                lambda _checked=False, run=entry[1]: run())
