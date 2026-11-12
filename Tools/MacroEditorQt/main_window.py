# -*- coding: utf-8 -*-
"""편집기 창: 메뉴, 툴바, 상태줄, 도킹 패널, 설정 저장·복원, 매크로 열기·저장.

매크로의 상태는 `Document` 가 갖고 있고 이 창은 그 시그널을 듣고 다시 그린다.
대화상자는 `ask_*` / `show_*` 메서드로만 띄운다 - 테스트가 그 메서드를 바꿔
끼워서 창 없이 흐름을 확인한다.

실행은 `run_control.RunControl` (`window.runs`), 그래프 편집은 `window.editing`,
파일·이미지 조작은 `window.files` / `window.images`, 화면 집기는 `window.picking` 이
맡는다. 이 창은 메뉴와 버튼을 그 동작들에 잇는다.
"""

import os
import shutil

import shared_path  # noqa: F401

import shiboken6
from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QDockWidget,
                               QFileDialog, QInputDialog, QLabel, QMainWindow,
                               QMenu, QMessageBox, QPlainTextEdit,
                               QStackedWidget, QToolBar, QToolButton,
                               QVBoxLayout, QWidget)

import envcheck
import helptext
import notify
import paths
import runlog
import runner
import schema
import settings
import colors as theme

import coords
import scaling_qt
import theme_qt
import workspace
from dialogs import exec_dialog
from dialogs.environment import EnvironmentDialog
from dialogs.macro_settings import MacroSettingsDialog
from dialogs.watch import WatchDialog
from document import Document
from image_files import ImageFiles
from macro_files import MacroFiles
from picking.actions import PickActions
from run_control import RunControl
from graph.actions import GraphActions
from graph.view import GraphScene, GraphView
from palette import SearchPalette
from properties.condition import edit_condition_dialog
from properties.form import PropertyPanel
from panels.library import LibraryPanel, SubMacroPanel
from panels.log import LogPanel
from panels.project import ProjectPanel
from tree_view import PICK_STEP, StepTree

TITLE = u"OculiX 매크로 편집기"
QT_GEOMETRY = "qt_geometry"         # layout.json 의 키. tkinter 편집기의
QT_STATE = "qt_state"               # geometry / layout 키는 건드리지 않는다
DEFAULT_SIZE = (1320, 860)
BAD_NAME_CHARS = '\\/:*?"<>|'

# 아직 옮기지 않은 동작 {이름: Qt 전환 단계}. 7단계에서 모두 옮겨 비었다.
# 기능을 잠시 떼어 둘 일이 생기면 여기에 적고 `not_yet(이름)` 으로 알린다.
PENDING = {}

PANELS = (("library", u"매크로 라이브러리"), ("submacros", u"하위 매크로"),
          ("project", u"프로젝트"), ("properties", u"속성"), ("log", u"실행 로그"))


class MainWindow(QMainWindow):

    def __init__(self):
        QMainWindow.__init__(self)
        self.config = settings.load()
        self.document = Document(self)
        self.scene = None
        self.status_text = u""
        self.env_results = []
        self.actions_by_name = {}
        self._restored_layout = False
        # 그래프 편집 동작. (QWidget.actions() 와 겹치지 않게 editing 이라 부른다)
        self.editing = GraphActions(self)
        self.runs = RunControl(self)    # 실행·중지·일시정지·이어서 실행
        self.files = MacroFiles(self)   # 이름 변경·복제·삭제 같은 파일 조작
        self.images = ImageFiles(self)  # 이미지 지정·이름 변경·삭제
        self.picking = PickActions(self)    # 화면에서 집기, 캡처, 키 선택
        self.env_dialog = None          # 열려 있는 환경 점검 창
        self.palette = None             # 열려 있는 검색 팔레트
        # 검사에서 문제가 나온 노드 {id: "err" | "warn"}. 다음 검사나 다른
        # 매크로를 열 때까지 노드에 표식으로 남는다.
        self.problems = {}

        self.setWindowTitle(TITLE)
        self.resize(*DEFAULT_SIZE)
        self.setDockNestingEnabled(True)
        # 아래 패널(실행 로그)이 창 폭 전체를 쓴다 - tkinter 편집기와 같은 배치
        self.setCorner(Qt.BottomLeftCorner, Qt.BottomDockWidgetArea)
        self.setCorner(Qt.BottomRightCorner, Qt.BottomDockWidgetArea)

        self._build_center()
        self._build_panels()
        self._build_menu()
        self._build_toolbar()
        self._build_status()

        self.document.changed.connect(self._on_document_changed)
        self.document.titleChanged.connect(self._update_title)
        self.document.historyChanged.connect(self._refresh_history_actions)
        self.document.is_busy = self.view.dragging

        self._restore_window()
        if self.config.get("expanded"):
            self.project.set_expanded(self.config["expanded"])
        self.project.refresh()
        self._on_document_changed("new")
        self._refresh_history_actions()
        self._check_environment()

    # ============================================================ 화면 구성

    def _build_center(self):
        holder = QWidget()
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.view_header = QLabel()
        self.view_header.setStyleSheet(
            "QLabel { background: %s; color: %s; padding: 5px 8px; "
            "font-weight: bold; }" % (theme.BG_DARK, theme.FG_DIM))
        layout.addWidget(self.view_header)
        self.stack = QStackedWidget()
        self.view = GraphView(self._update_status_info)
        self.view.host = self
        self.stack.addWidget(self.view)
        self.tree = StepTree(self)      # 트리 형식(steps) 매크로일 때 보인다
        self.stack.addWidget(self.tree)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(holder)

    def _build_panels(self):
        self.library = LibraryPanel(self)
        self.submacros = SubMacroPanel(self)
        self.project = ProjectPanel(self)
        self.properties = PropertyPanel(self)
        self.log = LogPanel()
        self.log.node_clicked.connect(self.editing.reveal_node)
        widgets = {"library": self.library, "submacros": self.submacros,
                   "project": self.project, "properties": self.properties,
                   "log": self.log}
        self.docks = {}
        for key, title in PANELS:
            dock = QDockWidget(title, self)
            dock.setObjectName(key)     # saveState 가 이 이름으로 자리를 기억한다
            dock.setWidget(widgets[key])
            self.docks[key] = dock
        self.arrange_default()

    def arrange_default(self):
        """기본 배치: 왼쪽에 목록 셋, 오른쪽에 속성, 아래에 로그."""
        docks = self.docks
        for dock in docks.values():
            dock.setFloating(False)
            dock.show()
        self.addDockWidget(Qt.LeftDockWidgetArea, docks["library"])
        self.addDockWidget(Qt.LeftDockWidgetArea, docks["submacros"])
        self.addDockWidget(Qt.LeftDockWidgetArea, docks["project"])
        self.splitDockWidget(docks["library"], docks["submacros"], Qt.Vertical)
        self.splitDockWidget(docks["submacros"], docks["project"], Qt.Vertical)
        self.addDockWidget(Qt.RightDockWidgetArea, docks["properties"])
        self.addDockWidget(Qt.BottomDockWidgetArea, docks["log"])
        self._apply_default_sizes()

    def _apply_default_sizes(self):
        docks = self.docks
        self.resizeDocks([docks["library"], docks["properties"]], [280, 360],
                         Qt.Horizontal)
        self.resizeDocks([docks["library"], docks["submacros"], docks["project"]],
                         [190, 250, 300], Qt.Vertical)
        self.resizeDocks([docks["log"]], [170], Qt.Vertical)

    def showEvent(self, event):
        QMainWindow.showEvent(self, event)
        if not self._restored_layout:
            # 창이 실제 크기를 얻은 뒤에야 패널 크기가 제대로 먹는다
            self._restored_layout = True
            QTimer.singleShot(0, self._apply_default_sizes)

    # ------------------------------------------------------------------ 메뉴

    def _add(self, menu, text, slot=None, shortcut=None, pending=None, key=None):
        """메뉴 항목 하나. pending 은 아직 옮기지 않은 동작의 이름(PENDING 의 키)."""
        action = QAction(text, self)
        if shortcut:
            keys = shortcut if isinstance(shortcut, (list, tuple)) else [shortcut]
            action.setShortcuts([QKeySequence(k) for k in keys])
        if pending:
            slot = lambda name=pending: self.not_yet(name)      # noqa: E731
        action.triggered.connect(lambda _checked=False, run=slot: run())
        menu.addAction(action)
        self.actions_by_name[key or text] = action
        return action

    def _build_menu(self):
        bar = self.menuBar()
        add = self._add

        m_file = bar.addMenu(u"파일")
        add(m_file, u"새 매크로", self.new_macro, "Ctrl+N")
        add(m_file, u"열기...", self.open_macro, "Ctrl+O")
        self.recent_menu = m_file.addMenu(u"최근 매크로")
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        self.example_menu = m_file.addMenu(u"예제 매크로 열기")
        self.example_menu.aboutToShow.connect(self._fill_example_menu)
        m_file.addSeparator()
        add(m_file, u"저장", self.save_macro, "Ctrl+S")
        add(m_file, u"다른 이름으로 저장...", self.save_macro_as)
        m_file.addSeparator()
        add(m_file, u"끝내기", self.close)

        m_edit = bar.addMenu(u"편집")
        self.undo_action = add(m_edit, u"실행 취소", self.undo, "Ctrl+Z")
        self.redo_action = add(m_edit, u"다시 실행", self.redo,
                               ["Ctrl+Y", "Ctrl+Shift+Z"])
        m_edit.addSeparator()
        add(m_edit, u"노드 추가 검색...\tTab", self.open_node_palette)
        add(m_edit, u"노드 찾기...", self.open_node_finder, "Ctrl+F")
        m_edit.addSeparator()
        add(m_edit, u"복제", self.duplicate_selection, "Ctrl+D")
        add(m_edit, u"사용 / 해제", self.toggle_enabled)

        m_run = bar.addMenu(u"실행")
        add(m_run, u"실행", self.runs.run, "F5")
        add(m_run, u"선택한 노드부터 실행", self.runs.run_from_selected, "Shift+F5")
        add(m_run, u"이어서 실행 (실패한 노드부터)", self.runs.resume, "Ctrl+F5")
        m_run.addSeparator()
        add(m_run, u"일시정지 / 재개", self.runs.toggle_pause, "F6")
        add(m_run, u"중지", self.runs.stop)
        m_run.addSeparator()
        add(m_run, u"매크로 검사", self.validate_macro, "F7")

        m_tools = bar.addMenu(u"도구")
        add(m_tools, u"매크로 설정...", self.edit_settings)
        add(m_tools, u"감시 설정...", self.edit_watch)
        m_tools.addSeparator()
        add(m_tools, u"그래프로 변환 (트리 형식 → 노드)", self.convert_to_graph)
        add(m_tools, u"노드 자동 정렬", self.editing.auto_layout)
        add(m_tools, u"노드 보기 초기화", self.reset_view)
        m_tools.addSeparator()
        add(m_tools, u"환경 점검...", self.show_environment, key=u"도구/환경 점검")
        add(m_tools, u"좌표계 대조 (OculiX와 비교)",
            self.picking.verify_coordinates)
        add(m_tools, u"화면 정보", self.show_screen_info)
        m_tools.addSeparator()
        add(m_tools, u"실행 로그 폴더 열기", self.open_log_folder)
        self.notify_action = add(m_tools, u"실행이 끝나면 Windows 알림",
                                 self._on_notify_toggle)
        self.notify_action.setCheckable(True)
        self.notify_action.setChecked(bool(self.config.get("notify_on_done", True)))
        self.notify_action.setEnabled(notify.available())

        m_view = bar.addMenu(u"보기")
        for key, _title in PANELS:
            m_view.addAction(self.docks[key].toggleViewAction())
        m_view.addSeparator()
        add(m_view, u"시작 노드로 이동", self.goto_entry_node)
        m_view.addSeparator()
        add(m_view, u"레이아웃 초기화", self.reset_layout)
        add(m_view, u"레이아웃 지금 저장", self.save_settings)

        m_help = bar.addMenu(u"도움말")
        add(m_help, u"단축키와 조작법", self.show_shortcuts, "F1")
        add(m_help, u"매크로 형식 문서 열기",
            lambda: self.open_document("Macro-Format.md"))
        add(m_help, u"환경 점검...", self.show_environment, key=u"도움말/환경 점검")

    def menu_titles(self):
        return [action.text() for action in self.menuBar().actions()]

    def menu_labels(self, title):
        """그 메뉴의 항목 글 (구분선은 None). 단축키 표시는 뗀다."""
        for action in self.menuBar().actions():
            if action.text() == title:
                return [None if a.isSeparator() else a.text().split("\t")[0]
                        for a in action.menu().actions()]
        return []

    # ------------------------------------------------------------------ 툴바

    def _build_toolbar(self):
        bar = QToolBar(u"도구 모음", self)
        bar.setObjectName("toolbar")
        bar.setMovable(False)
        bar.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.addToolBar(bar)
        self.toolbar = bar
        self.tool_buttons = {}

        def button(name, text, slot, tip, accent=False):
            action = QAction(text, self)
            action.setToolTip(tip)
            action.triggered.connect(lambda _checked=False: slot())
            bar.addAction(action)
            widget = bar.widgetForAction(action)
            if accent:
                widget.setProperty("accent", True)
            self.tool_buttons[name] = action
            return action

        # 실행 묶음이 맨 앞이다. 가장 자주 누르는 것이 가장 찾기 쉬워야 한다.
        button("run", u"▶ 실행 (F5)", self.runs.run,
               u"저장하고 검사한 뒤 시작 노드부터 실행합니다.\nShift+F5: 고른 노드부터",
               accent=True)
        button("stop", u"■ 중지", self.runs.stop,
               u"실행을 즉시 끝냅니다 (OculiX 프로세스 종료).").setEnabled(False)
        button("pause", u"⏸ 일시정지 (F6)", self.runs.toggle_pause,
               u"진행 중인 동작이 끝나면 멈춥니다.\n"
               u"실행 중에는 다른 창에서도 F6 이 듣습니다.").setEnabled(False)
        button("resume", u"⏭ 이어서 실행 (Ctrl+F5)",
               self.runs.resume,
               u"지난 실행이 실패한 노드부터 다시 돕니다.\n"
               u"반복 횟수와 호출 위치도 되살립니다.").setEnabled(False)
        bar.addSeparator()

        add_button = QToolButton()
        add_button.setText(u"＋ 단계 추가")
        add_button.setPopupMode(QToolButton.InstantPopup)
        add_button.setToolTip(u"노드(단계)를 추가합니다.\n"
                              u"캔버스에서 Tab 을 누르면 이름으로 바로 찾습니다.")
        menu = QMenu(add_button)
        menu.addAction(u"검색해서 추가...\tTab").triggered.connect(
            lambda _checked=False: self.open_node_palette())
        menu.addSeparator()
        for group, entries in schema.grouped_types().items():
            sub = menu.addMenu(group)
            for stype, label in entries:
                sub.addAction(label).triggered.connect(
                    lambda _checked=False, t=stype: self.add_step(t))
        add_button.setMenu(menu)
        bar.addWidget(add_button)
        self.add_step_menu = menu

        self.undo_button = button("undo", u"↶ 취소", self.undo, u"실행 취소 (Ctrl+Z)")
        self.redo_button = button("redo", u"↷ 다시", self.redo, u"다시 실행 (Ctrl+Y)")
        bar.addSeparator()
        button("check", u"✓ 검사 (F7)", self.validate_macro,
               u"실행하지 않고 매크로의 문제를 찾습니다.\n"
               u"문제가 있는 노드에 표식이 붙고, 로그의 노드 id 를 누르면 그 노드로 갑니다.")
        button("find", u"노드 찾기 (Ctrl+F)", self.open_node_finder,
               u"id, 이름, 내용으로 노드를 찾아 이동합니다 (Ctrl+F)")
        button("entry", u"⌖ 시작 노드로 이동", self.goto_entry_node,
               u"시작 노드가 화면 가운데 오도록 보는 위치를 옮깁니다.")

    def _build_status(self):
        self.status_info = QLabel()
        self.status_info.setStyleSheet("color: %s; padding: 0 8px;" % theme.FG_FAINT)
        self.statusBar().addPermanentWidget(self.status_info)
        self.set_status(u"준비")

    # ============================================================ 알림 / 로그

    def set_status(self, text):
        self.status_text = text
        self.statusBar().showMessage(text)

    def log_line(self, text, tag=None):
        self.log.add(text, tag)
        self.runs.write_log(text)       # 실행 중이면 로그 파일에도 남긴다

    def not_yet(self, name):
        """아직 Qt 로 옮기지 않은 동작."""
        phase = PENDING.get(name)
        self.set_status(u"'%s' 은(는) 이 편집기에 아직 없습니다" % name)
        self.log_line(
            u"'%s' 은(는) Qt 편집기에 아직 옮기지 않았습니다 (전환 %s단계). "
            u"지금은 「매크로 편집기.bat」 의 편집기를 쓰세요."
            % (name, phase if phase else u"?"), "info")
        return False

    # 패널이 부르는 파일 조작. 실제 일은 `macro_files.MacroFiles` 가 한다.
    def new_submacro(self):
        return self.files.new_submacro()

    def rename_macro(self, ref):
        return self.files.rename(ref)

    def duplicate_macro(self, ref):
        return self.files.duplicate(ref)

    def delete_macro(self, ref):
        return self.files.delete(ref)

    def foldarize_macro(self, ref):
        return self.files.foldarize(ref)

    # 프로젝트 패널이 부르는 이미지 조작. 실제 일은 `image_files.ImageFiles` 가 한다.
    def assign_image_to_selected(self, path):
        return self.images.assign(path)

    def rename_image(self, path):
        return self.images.rename(path)

    def delete_image(self, path):
        return self.images.delete(path)

    # ------------------------------------------------------------ 대화상자
    # 테스트가 바꿔 끼운다. 화면 코드의 다른 곳에서 QMessageBox 를 직접 쓰지 않는다.

    def ask_text(self, title, label, initial=u""):
        """글 한 줄을 받는다. 취소하면 None."""
        text, ok = QInputDialog.getText(self, title, label, text=initial)
        return text if ok else None

    def ask_yes_no(self, title, text):
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def ask_save_changes(self):
        """'save' | 'discard' | 'cancel'."""
        box = QMessageBox(self)
        box.setWindowTitle(u"저장하지 않은 변경")
        box.setText(u"변경 내용을 저장할까요?")
        save = box.addButton(u"저장", QMessageBox.AcceptRole)
        discard = box.addButton(u"저장 안 함", QMessageBox.DestructiveRole)
        box.addButton(u"취소", QMessageBox.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        return "save" if clicked is save else \
            "discard" if clicked is discard else "cancel"

    def ask_open_file(self, title, folder):
        path, _filter = QFileDialog.getOpenFileName(
            self, title, folder, u"매크로 (*.json)")
        return path or None

    def ask_file(self, title, file_filter):
        """아무 폴더에서나 파일 하나를 고른다. 취소하면 None."""
        path, _filter = QFileDialog.getOpenFileName(self, title, u"", file_filter)
        return path or None

    def ask_choice(self, title, label, labels):
        """목록에서 하나를 고른다. 고른 위치, 취소하면 None."""
        text, ok = QInputDialog.getItem(self, title, label, labels, 0, False)
        if not ok or text not in labels:
            return None
        return labels.index(text)

    def run_dialog(self, dialog):
        """값을 고치는 대화상자를 띄우고 기다린다. [확인] 으로 닫혔으면 True."""
        return exec_dialog(dialog)

    def show_error(self, title, text):
        QMessageBox.critical(self, title, text)

    def show_info(self, title, text):
        QMessageBox.information(self, title, text)

    # ============================================================ 매크로 표시

    def _on_document_changed(self, kind):
        """매크로가 통째로 바뀌었다. 가운데 화면과 패널을 다시 맞춘다."""
        if kind in ("restore", "reload"):
            self.rebuild_scene()
        else:
            self.problems = {}          # 다른 매크로의 표식을 끌고 오지 않는다
            self.tree.reset()
            self._release_scene()
            self._build_scene()
            self.focus_opened_macro()
        self.library.refresh()
        self.submacros.refresh()
        self._on_selection_changed()
        self._update_title()
        # 매크로가 바뀌면 [이어서 실행] 도 그 매크로 기준으로 다시 본다
        self.runs.refresh_resume_button()

    def _build_scene(self):
        """지금 매크로의 장면을 새로 짓는다. 그래프가 아니면 단계 트리를 보인다."""
        document = self.document
        if document.mode != "graph":
            self.scene = None
            self.view.setScene(None)
            self.stack.setCurrentWidget(self.tree)
            self.tree.refresh()
            return
        self.scene = GraphScene(document.graph, document.resource_dir,
                                on_modified=document.mark_dirty)
        self.scene.on_link_changed = self._log_link
        self.scene.problems = self.problems
        self.scene.selectionChanged.connect(self._on_selection_changed)
        self.view.setScene(self.scene)
        self.stack.setCurrentWidget(self.view)

    def rebuild_scene(self, select=None, active=None):
        """데이터가 바뀐 뒤 장면을 다시 짓는다. 보던 자리는 그대로 둔다.

        `select` 를 주지 않으면 지금 고른 노드를 유지한다 (없어진 것은 빠진다).
        """
        had_scene = self.scene is not None and shiboken6.isValid(self.scene)
        view_state = self.view.view_state() if had_scene else None
        if select is None:
            select = self.picked_ids()
        if active is None and had_scene:
            active = self.scene.active_id
        self._release_scene()
        self._build_scene()
        if self.scene is None:
            # 트리 형식. 같은 단계를 계속 고르고 있어도 값은 바뀌었을 수 있다.
            self.properties.rebuild()
            return
        if view_state:
            self.view.restore_view_state(view_state)
        else:
            # 방금까지 트리였다 (그래프 변환을 다시 실행). 보던 자리가 없다.
            self.focus_opened_macro()
        self.scene.active_id = active if active in self.scene.items_by_id else None
        self.scene.select_ids(select)
        self._on_selection_changed()
        # 같은 노드를 계속 고르고 있어도 값은 바뀌었을 수 있다 (사용 해제 등)
        self.properties.rebuild()

    def _log_link(self, source_id, pin, target_id):
        if target_id is None:
            self.log_line(u"연결 해제: %s.%s" % (source_id, pin))
        else:
            self.log_line(u"연결: %s.%s -> %s" % (source_id, pin, target_id))

    def active_id(self):
        """속성 패널에 보일 노드. 고른 것 중 마지막에 누른 것, 없으면 그래프 순서로 첫째."""
        picked = self.picked_ids()
        if not picked:
            return None
        if self.scene.active_id in picked:
            return self.scene.active_id
        wanted = set(picked)
        for node in self.document.graph.nodes:
            if node.get("id") in wanted:
                return node["id"]
        return picked[0]

    def _release_scene(self):
        """떠나는 장면이 더는 이 창을 부르지 않게 한다.

        장면은 버려지면서 선택을 비우는데, 그 신호가 이미 사라진 장면을
        가리킨 채 들어오면 죽는다.
        """
        if self.scene is None:
            return
        try:
            self.scene.selectionChanged.disconnect(self._on_selection_changed)
        except (RuntimeError, TypeError):
            pass
        self.scene = None

    def picked_ids(self):
        """고른 노드의 id 목록. 장면이 없으면 빈 목록."""
        if self.scene is None or not shiboken6.isValid(self.scene):
            return []
        return self.scene.selected_ids()

    def focus_opened_macro(self):
        """막 연 매크로의 보는 위치를 잡는다. 옮겼으면 True.

        100% 배율에서, 마지막으로 고른 노드를 가운데에 둔다. 그게 없으면
        (기록이 없거나 지워졌으면) 시작 노드로 간다. 전체를 한눈에 보려면
        [도구 > 노드 보기 초기화].
        """
        if self.scene is None:
            return False
        self.view.resetTransform()
        graph = self.document.graph
        target = graph.last_selected
        picked_before = target in self.scene.items_by_id if target else False
        if not picked_before:
            target = graph.entry
        if not target or not self.view.center_on_node(target):
            self.view.centerOn(0, 0)
            return False
        if picked_before:
            self.scene.active_id = target
            self.scene.select_ids([target])
        return True

    def on_step_selected(self):
        """트리 형식에서 고른 단계가 바뀌었다. 속성 패널을 맞춘다."""
        if self.document.mode == "graph":
            return
        step = self.tree.selected_step()
        bucket = self.tree.bucket_label()
        if step is not None:
            self.properties.show_node(step)
            self.set_status(u"선택: %s" % schema.summarize(step))
        elif bucket:
            self.properties.show_node(
                None, u"'%s' 안에 넣을 단계를 [단계 추가]로 고르세요." % bucket)
        else:
            self.properties.show_node(None, PICK_STEP)
        self._update_status_info()

    def _on_selection_changed(self):
        if self.document.mode != "graph":
            self.on_step_selected()
            return
        active = self.active_id()
        node = self.document.graph.node(active) if active is not None else None
        if node is not None:
            # 마지막으로 고른 노드. 편집 내용이 아니라서 수정 표시를 하지 않는다.
            self.document.graph.last_selected = active
        self.properties.show_node(node)
        self._update_status_info()

    def node_edited(self, node):
        """속성 패널이 노드의 값을 고쳤다. 실행 취소 기록과 노드 그림을 맞춘다."""
        self.document.mark_dirty()
        if self.document.mode != "graph":
            self.tree.refresh_labels()
            return
        item = self.scene.items_by_id.get(node.get("id")) \
            if self.scene is not None and node is not None else None
        if item is not None:
            item.relayout()             # 요약 글이나 이미지가 바뀌면 높이가 달라진다
            item.update()
            for wire in item.wires:
                wire.refresh()

    def ask_condition(self, cond):
        """조건 하나를 따로 뜬 창에서 고친다. [확인] 이면 True."""
        return edit_condition_dialog(self, cond)

    def focus_properties(self):
        """노드를 더블클릭했을 때. 속성 패널을 보이게 하고 첫 칸으로 간다."""
        dock = self.docks["properties"]
        dock.show()
        dock.raise_()
        self.properties.setFocus()

    def _update_title(self):
        document = self.document
        mark = u" *" if document.dirty else u""
        self.setWindowTitle(u"%s — %s%s" % (TITLE, document.name, mark))
        name = document.name
        root, editing_sub = document.family_state()
        if editing_sub:
            name = u"%s › %s" % (os.path.basename(root), name)
        kind = u"노드 그래프" if document.mode == "graph" else u"단계 트리"
        self.view_header.setText(u"%s — %s" % (kind, name))
        self._update_status_info()

    def _update_status_info(self):
        """상태줄 오른쪽: 노드 수 · 선택 · 확대율 · 파일 위치."""
        document = self.document
        parts = []
        if document.mode == "graph":
            parts.append(u"노드 %d개" % len(document.graph.nodes))
            picked = len(self.picked_ids())
            if picked > 1:
                parts.append(u"선택 %d개" % picked)
            parts.append(u"%d%%" % int(round(self.view.zoom() * 100)))
        else:
            parts.append(u"단계 %d개" % document.macro.count())
        parts.append(workspace.shown_path(document.path) if document.path
                     else u"저장 안 됨")
        self.status_info.setText(u"   ·   ".join(parts))

    def _refresh_history_actions(self):
        can_undo, can_redo = self.document.can_undo(), self.document.can_redo()
        for action in (self.undo_action, self.undo_button):
            action.setEnabled(can_undo)
        for action in (self.redo_action, self.redo_button):
            action.setEnabled(can_redo)

    # ============================================================ 파일 조작

    def confirm_discard(self):
        """지금 매크로를 떠나도 되는가. 수정이 있으면 저장할지 묻는다."""
        # 아직 안 들어간 입력이 있으면 수정 표시가 없어서 묻지도 않고 버려진다.
        self.properties.flush()
        document = self.document
        if document.dirty:
            answer = self.ask_save_changes()
            if answer == "cancel":
                return False
            if answer == "save":
                return self.save_macro()
        problem = document.flush_last_selected()
        if problem:
            self.log_line(u"마지막 선택 노드를 기록하지 못했습니다: %s" % problem,
                          "err")
        return True

    def new_macro(self):
        if not self.confirm_discard():
            return False
        name = self.ask_text(u"새 매크로", u"매크로 이름", u"새 매크로")
        if not name:
            return False
        self.document.new(name)
        self.set_status(u"새 매크로: %s" % name)
        self.log_line(u"빈 곳을 우클릭해서 첫 노드를 추가하세요.", "info")
        return True

    def open_macro(self):
        if not self.confirm_discard():
            return False
        folder = workspace.MACROS_DIR
        if not os.path.isdir(folder):
            os.makedirs(folder)
        path = self.ask_open_file(u"매크로 열기", folder)
        if not path:
            return False
        return self._load(path)

    def open_macro_path(self, path):
        if not os.path.isfile(path):
            self.log_line(u"파일이 없습니다: %s" % path, "err")
            return False
        if not self.confirm_discard():
            return False
        return self._load(path)

    def open_macro_ref(self, ref):
        if not ref:
            return False
        return self.open_macro_path(self.document.macro_path(ref))

    def open_parent_macro(self):
        root, editing_sub = self.document.family_state()
        if not editing_sub:
            return False
        return self.open_macro_path(os.path.join(root, "macro.json"))

    def _load(self, path):
        """확인을 마친 뒤 실제로 연다."""
        try:
            self.document.load(path)
        except Exception as exc:
            self.show_error(u"열기 실패", u"%s\n\n%s" % (path, exc))
            return False
        document = self.document
        self._note_recent(path)
        self.set_status(u"열림: %s" % path)
        unknown = document.unknown_step_types()
        if unknown:
            self.log_line(u"경고: 편집기가 모르는 단계가 있습니다: %s"
                          % ", ".join(u"%s" % t for t in unknown), "err")
        if document.mode != "graph":
            self.log_line(u"트리 형식 매크로입니다. [도구 > 그래프로 변환] 으로 "
                          u"노드 그래프로 바꿀 수 있습니다.", "info")
        missing = document.macro.missing_images()
        if missing:
            self.log_line(u"경고: 없는 이미지 %d건 - %s"
                          % (len(missing), ", ".join(n for _p, n in missing)), "err")
        return True

    def save_macro(self):
        # 칸에 Enter 를 치지 않은 채 Ctrl+S 를 눌러도 방금 친 값이 들어가야 한다.
        self.properties.flush()
        if not self.document.path:
            return self.save_macro_as()
        try:
            self.document.save()
        except Exception as exc:
            self.show_error(u"저장 실패", u"%s" % exc)
            return False
        self.set_status(u"저장됨: %s" % self.document.path)
        self._after_save()
        return True

    def save_macro_as(self):
        """매크로마다 자기 폴더를 만들어 저장한다.

        파일 대화상자로 받으면 이름만 바꿔 저장했을 때 폴더 없이 Macros 루트에
        파일이 놓인다. 그 상태는 라이브러리 규칙에 맞지 않고 이미지 기준 폴더도
        어긋난다. 그래서 이름만 받는다.
        """
        macros = workspace.MACROS_DIR
        if not os.path.isdir(macros):
            os.makedirs(macros)
        suggestion = "".join(c for c in self.document.name
                             if c not in BAD_NAME_CHARS).strip() or u"Macro"
        while True:
            folder_name = self.ask_text(
                u"매크로 저장",
                u"매크로 이름을 입력하세요.\n"
                u"Macros\\<이름>\\macro.json 으로 저장되고,\n"
                u"이 매크로가 쓰는 이미지도 그 폴더에 놓입니다.", suggestion)
            if not folder_name or not folder_name.strip():
                return False
            folder_name = folder_name.strip()
            if set(BAD_NAME_CHARS) & set(folder_name):
                self.show_error(u"저장", u"이름에 쓸 수 없는 문자가 있습니다: %s"
                                % u" ".join(BAD_NAME_CHARS))
                suggestion = folder_name
                continue
            target = os.path.join(macros, folder_name, "macro.json")
            if os.path.exists(target) and not self.ask_yes_no(
                    u"덮어쓰기", u"'%s' 이 이미 있습니다. 덮어쓸까요?" % folder_name):
                suggestion = folder_name
                continue
            break
        had_folder = self.document.resource_dir
        try:
            self.document.save(target)
        except Exception as exc:
            self.show_error(u"저장 실패", u"%s" % exc)
            return False
        self.set_status(u"저장됨: %s" % target)
        self._note_recent(target)
        self._after_save()
        if self.scene is not None and had_folder != self.document.resource_dir:
            # 이제 이미지 폴더가 생겼다. 장면이 예전 기준(대개 None)을 들고
            # 있으면 썸네일이 갈 곳을 잃는다.
            self.scene.image_dir = self.document.resource_dir
            for item in self.scene.node_items():
                item.relayout()
                item.update()
        self.log_line(u"이미지는 이 폴더에 놓입니다: %s" % self.document.resource_dir,
                      "info")
        return True

    def _after_save(self):
        self.runs.refresh_resume_button()   # 저장 위치가 바뀌었을 수 있다
        self.library.refresh()
        self.submacros.refresh()
        self.project.refresh()
        self._update_title()

    # ------------------------------------------------- 최근 매크로 / 예제

    def _note_recent(self, path):
        """최근 연 매크로 목록 맨 앞에 올린다. 편집기를 닫을 때 저장된다."""
        if not path:
            return
        path = os.path.abspath(path)
        same = os.path.normcase(path)
        recent = [p for p in (self.config.get("recent") or [])
                  if os.path.normcase(p) != same]
        recent.insert(0, path)
        self.config["recent"] = recent[:helptext.RECENT_LIMIT]

    def recent_macros(self):
        """아직 파일이 있는 최근 매크로 [(표시 이름, 경로)]."""
        return [(workspace.recent_label(path), path)
                for path in self.config.get("recent") or []
                if os.path.isfile(path)]

    def _fill_recent_menu(self):
        menu = self.recent_menu
        menu.clear()
        entries = self.recent_macros()
        for shown, path in entries:
            menu.addAction(shown).triggered.connect(
                lambda _checked=False, p=path: self.open_macro_path(p))
        if not entries:
            menu.addAction(u"(없음)").setEnabled(False)

    def _fill_example_menu(self):
        menu = self.example_menu
        menu.clear()
        entries = workspace.example_macros()
        for ref, name in entries:
            menu.addAction(name).triggered.connect(
                lambda _checked=False, r=ref: self.open_example(r))
        if not entries:
            menu.addAction(u"(예제가 없습니다)").setEnabled(False)

    def open_example(self, ref):
        """예제를 내 매크로 폴더로 복사한 뒤 연다.

        원본(Examples)은 그대로 둔다 - 고쳐 저장해도 예제가 망가지지 않는다.
        같은 이름의 폴더가 이미 있으면 덮어쓰지 않고 있는 것을 연다. 지난번에
        복사해 고친 예제이거나 사용자가 만든 매크로일 수 있어서다.
        """
        macros = workspace.MACROS_DIR
        source = os.path.join(workspace.EXAMPLES_DIR, ref)
        target = os.path.join(macros, ref)
        target_json = os.path.join(target, "macro.json")
        if not os.path.isfile(os.path.join(source, "macro.json")):
            self.log_line(u"예제를 찾을 수 없습니다: %s" % source, "err")
            return False
        if not self.confirm_discard():
            return False
        if os.path.exists(target):
            if not os.path.isfile(target_json):
                self.log_line(
                    u"예제를 복사하지 못했습니다: 같은 이름의 폴더가 이미 있는데 "
                    u"매크로가 아닙니다 (%s). 그 폴더의 이름을 바꾼 뒤 다시 "
                    u"시도하세요." % target, "err")
                return False
            self.log_line(u"이미 있는 매크로를 엽니다 (예제를 다시 복사하지 "
                          u"않았습니다): %s" % target, "info")
        else:
            try:
                if not os.path.isdir(macros):
                    os.makedirs(macros)
                shutil.copytree(source, target)
            except Exception as exc:
                self.log_line(
                    u"예제를 복사하지 못했습니다: %s\n매크로 폴더에 쓸 수 있는지 "
                    u"확인하세요: %s" % (exc, macros), "err")
                return False
            self.log_line(u"예제를 내 매크로 폴더로 복사했습니다: %s" % target,
                          "info")
            self.project.refresh()
        if not self._load(target_json):
            return False
        self.log_line(u"이 예제는 마우스와 키보드를 움직이지 않습니다.", "info")
        return True

    # ============================================================ 편집 / 보기

    def add_step(self, step_type):
        """툴바의 [단계 추가]. 그래프면 보이는 화면의 왼쪽 위 근처에 놓고,
        트리면 고른 단계의 아래(묶음 단계면 그 안)에 넣는다."""
        if self.document.mode != "graph":
            self.properties.flush()
            return self.tree.add_step(step_type)
        return self.editing.add_node(step_type)

    def duplicate_selection(self):
        if self.document.mode != "graph":
            self.properties.flush()
            return self.tree.duplicate_step()
        return self.editing.duplicate_selection()

    def toggle_enabled(self):
        if self.document.mode != "graph":
            self.properties.flush()
            return self.tree.toggle_step()
        return self.editing.toggle_enabled()

    def convert_to_graph(self):
        """트리 형식을 노드 그래프로 바꾼다. 실행 취소로 되돌릴 수 있다."""
        self.properties.flush()
        if self.document.mode == "graph":
            self.show_info(u"변환", u"이미 그래프 형식입니다.")
            return False
        if not self.ask_yes_no(
                u"그래프로 변환",
                u"트리 형식을 노드 그래프로 바꿉니다.\n"
                u"중첩 구조가 실행 연결로 펼쳐지며 동작은 같습니다.\n\n"
                u"저장하기 전에는 실행 취소(Ctrl+Z)로 되돌릴 수 있습니다.\n"
                u"원본을 남기려면 변환 후 [다른 이름으로 저장] 을 쓰세요."):
            return False
        self.document.convert_to_graph()
        self.editing.auto_layout()
        self.log_line(u"그래프로 변환: 노드 %d개" % self.document.macro.count(), "ok")
        self.set_status(u"그래프로 변환했습니다")
        return True

    def insert_call_node(self, ref=None):
        """목록 패널의 [호출 노드 추가]."""
        if not ref:
            self.set_status(u"목록에서 매크로를 먼저 고르세요")
            return None
        if self.document.mode != "graph":
            self.show_info(u"노드 모드 필요",
                           u"호출 노드는 노드 그래프에서만 추가할 수 있습니다.")
            return None
        return self.editing.add_call_node(ref)

    def open_node_palette(self, at=None, global_pos=None):
        """이름으로 노드를 골라 추가한다. `at` 은 놓을 장면 좌표 (x, y)."""
        if not self.editing.ready():
            return None
        self.palette = SearchPalette(
            self, self.editing.palette_items(),
            lambda value: self.editing.add_from_palette(value, at), global_pos,
            hint=u"추가할 노드 이름  (↑↓ 고르기, Enter 추가, Esc 닫기)")
        return self.palette

    def open_node_finder(self):
        if not self.editing.ready():
            return None
        self.palette = SearchPalette(
            self, self.editing.finder_items(), self.editing.reveal_node,
            hint=u"노드 찾기 - id, 이름, 내용  (Enter 이동, Esc 닫기)")
        return self.palette

    def validate_macro(self):
        """실행하지 않고 매크로의 문제를 찾는다. 문제가 없으면 True.

        결과는 로그에 적고, 메시지가 가리키는 노드에 표식을 붙인다.
        """
        self.properties.flush()
        document = self.document
        macro = document.macro
        warnings = []
        if document.mode == "graph":
            problems, warnings = document.graph.validate()
        else:
            problems = macro.validate(warnings)
        problems = list(problems) + self.editing.check_call_targets()
        handler_errors, handler_warnings = document.check_handler_targets()
        problems.extend(handler_errors)
        warnings = list(warnings) + handler_warnings
        warnings.extend(u"이미지 %s (%s): %s" % (name, where, why)
                        for where, name, why in macro.risky_images(self.system_dpi()))
        warnings.extend(scaling_qt.warnings(macro))
        missing = macro.missing_images()
        self._mark_problem_nodes(problems, warnings)
        for line in warnings:
            self.log_line(u"경고: %s" % line, "err")
        if not problems and not missing:
            unit = u"노드" if document.mode == "graph" else u"단계"
            self.log_line(u"검사 통과 - %d%s, 오류 없음" % (macro.count(), unit), "ok")
            self.set_status(u"검사 통과%s" % (u" (경고 %d건)" % len(warnings)
                                           if warnings else u""))
            return True
        for line in problems:
            self.log_line(u"정의 오류: %s" % line, "err")
        for where, name in missing:
            self.log_line(u"이미지 없음: %s (%s)" % (name, where), "err")
        self.set_status(u"문제 %d건" % (len(problems) + len(missing)))
        return False

    @staticmethod
    def system_dpi():
        """OculiX 가 보는 시스템 DPI. 96 x 주 모니터 배율 (125% 면 120).

        투명 템플릿 검사(pnginfo.mask_dpi_risk)의 기준이다.
        """
        from PySide6.QtGui import QGuiApplication
        screen = QGuiApplication.primaryScreen()
        return 96.0 * (screen.devicePixelRatio() if screen is not None else 1.0)

    def _mark_problem_nodes(self, problems, warnings):
        """검사 메시지가 가리키는 노드에 표식을 붙인다. 오류가 경고보다 우선한다."""
        self.problems.clear()
        if self.document.mode != "graph":
            return {}
        known = set(node.get("id") for node in self.document.graph.nodes)
        for level, lines in (("warn", warnings), ("err", problems)):
            for line in lines:
                for node_id in helptext.NODE_ID_RE.findall(line):
                    if node_id in known:
                        self.problems[node_id] = level
        if self.scene is not None:
            for item in self.scene.node_items():
                item.update()
        return dict(self.problems)

    def undo(self):
        self.properties.flush()         # 칸에 치던 값도 한 단계다
        if self.document.undo():
            self.set_status(u"실행 취소")
            return True
        self.set_status(u"되돌릴 것이 없습니다")
        return False

    def redo(self):
        self.properties.flush()
        if self.document.redo():
            self.set_status(u"다시 실행")
            return True
        self.set_status(u"다시 실행할 것이 없습니다")
        return False

    def goto_entry_node(self):
        if self.scene is None:
            self.set_status(u"노드 모드에서만 됩니다")
            return False
        entry = self.document.graph.entry
        if not entry or not self.view.center_on_node(entry):
            self.set_status(u"시작 노드가 없습니다")
            return False
        self.scene.select_ids([entry])
        self.set_status(u"시작 노드: %s" % entry)
        return True

    def reset_view(self):
        if self.scene is None:
            self.set_status(u"노드 모드에서만 됩니다")
            return False
        self.view.resetTransform()
        self.view.fit_all()
        return True

    def reset_layout(self):
        if not self.ask_yes_no(u"레이아웃 초기화",
                               u"패널 배치를 기본값으로 되돌립니다. 계속할까요?"):
            return False
        self.arrange_default()
        self.log_line(u"레이아웃을 기본값으로 되돌렸습니다.", "info")
        return True

    # ============================================================ 설정 대화상자

    def edit_settings(self):
        """매크로 설정 (이름, 실행 설정, 매개변수, 해상도 대응). 바꿨으면 True."""
        self.properties.flush()
        dialog = MacroSettingsDialog(self)
        if not self.run_dialog(dialog) or not dialog.changed:
            return False
        self._after_settings(u"매크로 설정을 바꿨습니다 - 저장해야 반영됩니다")
        return True

    def edit_watch(self):
        """감시 설정 (걸 감시 목록, 이 매크로의 감시 조건). 바꿨으면 True."""
        self.properties.flush()
        dialog = WatchDialog(self)
        try:
            accepted = self.run_dialog(dialog)
        finally:
            dialog.release()
        if not accepted or not dialog.changed:
            return False
        self._after_settings(u"감시 설정을 바꿨습니다 - 저장해야 반영됩니다")
        return True

    def _after_settings(self, status):
        self.document.mark_dirty()
        # 좌표 기준 칸과 매개변수 목록은 설정에 따라 달라진다
        self.properties.rebuild()
        self._update_title()
        self.set_status(status)

    def show_environment(self):
        """환경 점검 창. 이미 열려 있으면 그 창을 앞으로 가져온다."""
        dialog = self.env_dialog
        if dialog is not None and shiboken6.isValid(dialog) and dialog.isVisible():
            dialog.rebuild()
            dialog.raise_()
            return dialog
        dialog = EnvironmentDialog(self, on_changed=self._on_environment_changed)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        self.env_dialog = dialog
        dialog.show()
        return dialog

    def _on_environment_changed(self):
        """환경 점검 창에서 경로를 바꿨다. 설정 파일의 값을 가져온다.

        창이 설정 파일에 직접 썼으므로, 여기서 가져오지 않으면 편집기를 닫을 때
        메모리의 옛 설정이 그 값을 덮어쓴다.
        """
        stored = settings.load()
        for key in (paths.JAVA_KEY, paths.JAR_KEY):
            if stored.get(key):
                self.config[key] = stored[key]
            else:
                self.config.pop(key, None)
        runner.configure(self.config)
        self.env_results = envcheck.run_checks(self.config, probe_java=False)
        text, tag = envcheck.summary(self.env_results)
        self.log_line(text, tag)

    def screen_info_text(self):
        from PySide6.QtWidgets import QApplication
        lines = []
        for screen in coords.screens_from_qt(QApplication.instance()):
            lines.append(
                u"%s  위치 (%d, %d)\n"
                u"  매크로 좌표 크기 : %d x %d%s\n"
                u"  실제 해상도      : %d x %d\n"
                u"  배율             : %d%%"
                % (u"주 모니터" if screen.primary else u"보조 모니터",
                   screen.x, screen.y, screen.width, screen.height,
                   u"   ← 매크로 좌표는 이 기준" if screen.primary else u"",
                   int(round(screen.width * screen.ratio)),
                   int(round(screen.height * screen.ratio)),
                   int(round(screen.ratio * 100))))
        return (u"%s\n\n"
                u"매크로는 주 모니터에서만 동작합니다. 편집기에서 찍는 좌표는 "
                u"OculiX 와 같은 좌표계입니다.\n\n해상도 대응\n%s"
                % (u"\n\n".join(lines),
                   scaling_qt.describe(self.document.macro.scaling)))

    def show_screen_info(self):
        self.show_info(u"화면 정보", self.screen_info_text())

    # ============================================================ 도움말 / 환경

    def show_shortcuts(self):
        dialog = QDialog(self)
        dialog.setWindowTitle(u"단축키와 조작법")
        layout = QVBoxLayout(dialog)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setLineWrapMode(QPlainTextEdit.NoWrap)
        text.setFont(theme_qt.font(13))
        text.setPlainText(helptext.SHORTCUT_HELP)
        layout.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText(u"닫기")
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(680, 620)
        dialog.show()
        return dialog

    def open_document(self, name):
        path = os.path.join(workspace.PROJECT, "Docs", name)
        try:
            os.startfile(path)
        except Exception as exc:
            self.log_line(u"문서를 열지 못했습니다: %s (%s)" % (path, exc), "err")

    def open_log_folder(self):
        folder = runlog.LOG_DIR
        try:
            if not os.path.isdir(folder):
                os.makedirs(folder)
            os.startfile(folder)
        except Exception as exc:
            self.log_line(u"로그 폴더를 열지 못했습니다: %s (%s)" % (folder, exc),
                          "err")

    def _on_notify_toggle(self):
        self.config["notify_on_done"] = bool(self.notify_action.isChecked())

    def _check_environment(self):
        """시작할 때 한 번. 결과는 로그로 알린다."""
        runner.configure(self.config)
        # java -version 은 느려서 시작할 때는 돌리지 않는다.
        self.env_results = envcheck.run_checks(self.config, probe_java=False)
        text, tag = envcheck.summary(self.env_results)
        self.log_line(text, tag)
        self.log_line(self.describe_screens(), "info")

    def environment_blocked(self):
        """실행 자체가 불가능한 문제가 있는가 (Java, OculiX, 프로젝트 파일)."""
        return bool(envcheck.problems(self.env_results))

    def describe_screens(self):
        from PySide6.QtWidgets import QApplication
        found = coords.screens_from_qt(QApplication.instance())
        parts = []
        for screen in found:
            parts.append(u"%s %dx%d (배율 %d%%)" % (
                u"주 모니터" if screen.primary else u"보조",
                screen.width, screen.height, int(round(screen.ratio * 100))))
        return u"화면: " + u",  ".join(parts)

    # ============================================================ 설정 / 종료

    def _restore_window(self):
        """지난번의 창 크기와 패널 배치. 저장된 것이 없으면 기본 배치 그대로."""
        geometry = self.config.get(QT_GEOMETRY)
        state = self.config.get(QT_STATE)
        try:
            if geometry:
                # 모니터 구성이 바뀌어 저장 위치가 화면 밖이면 Qt 가 보이는
                # 화면으로 옮겨 준다.
                self.restoreGeometry(QByteArray.fromBase64(geometry.encode("ascii")))
            if state and self.restoreState(
                    QByteArray.fromBase64(state.encode("ascii"))):
                self._restored_layout = True
        except Exception:
            self._restored_layout = False

    def save_settings(self):
        """창 크기, 패널 배치, 프로젝트 트리 펼침 상태, 마지막 매크로를 저장한다.

        tkinter 편집기가 쓰는 키(geometry, layout)는 그대로 둔다. 같은 파일을
        두 편집기가 함께 쓴다.
        """
        data = dict(self.config)
        data[QT_GEOMETRY] = bytes(self.saveGeometry().toBase64()).decode("ascii")
        data[QT_STATE] = bytes(self.saveState().toBase64()).decode("ascii")
        data["expanded"] = self.project.get_expanded()
        data["last_macro"] = self.document.path
        self.config = data
        if settings.save(data):
            return True
        self.log_line(u"설정을 저장하지 못했습니다: %s" % settings.PATH, "err")
        return False

    def open_last_macro(self):
        """지난번에 보던 매크로를 다시 연다. 없어졌으면 조용히 넘어간다."""
        last = self.config.get("last_macro")
        if last and os.path.isfile(last):
            return self._load(last)
        return False

    def closeEvent(self, event):
        if not self.runs.confirm_close() or not self.confirm_discard():
            event.ignore()
            return
        self.runs.shutdown()
        self.save_settings()
        self._release_scene()
        self.view.setScene(None)
        event.accept()
