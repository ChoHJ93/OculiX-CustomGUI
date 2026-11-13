# -*- coding: utf-8 -*-
"""속성 패널 - 고른 노드의 값을 고친다.

칸은 `schema` 의 필드 정의에서 만든다. 새 노드 종류는 스키마에 항목만 넣으면
여기 코드를 고치지 않아도 폼이 생긴다. 필드 타입마다 어떤 위젯을 쓰는지는
`build_field` 에 있다.

**값이 들어가는 시점.** 글자 칸은 Enter 를 치거나 칸을 벗어날 때 들어간다.
그런데 Ctrl+S, 실행 취소, 다른 노드 선택처럼 칸을 벗어나지 않고 일어나는 일이
있어서, 그 전에 `flush()` 로 아직 안 들어간 입력을 먼저 반영한다. 순서가
반대면 방금 친 값이 조용히 사라진다.

매크로 데이터를 고친 뒤에는 `changed()` 를 부른다. 그것이 `mark_dirty()`
(실행 취소 기록)와 노드 다시 그리기로 이어진다.
"""

import shared_path  # noqa: F401

import shiboken6
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

import graph_model
import keynames
import schema
import colors as theme

import theme_qt
import workspace
from properties.values import text_to_value, value_to_text

LABEL_W = 96
EMPTY_HELP = (u"노드를 선택하세요.\n\n"
              u"Tab 또는 빈 곳 더블클릭 → 이름으로 노드 추가\n"
              u"빈 곳 우클릭 → 노드 추가 메뉴\n"
              u"출력 핀에서 드래그 → 다른 노드에 놓으면 연결\n"
              u"연결선 클릭 후 Delete → 연결 삭제\n"
              u"가운데 버튼 드래그 → 화면 이동, 휠 → 확대/축소\n"
              u"Ctrl+Z → 실행 취소, Ctrl+F → 노드 찾기\n\n"
              u"F1 을 누르면 전체 단축키가 나옵니다.")
# 드래그의 시작/끝처럼 {이미지 | 좌표} 로 된 대상의 안쪽 필드
TARGET_FIELDS = [
    {"name": "image", "type": "image", "label": u"이미지"},
    {"name": "point", "type": "point", "label": u"좌표"},
    {"name": "targetOffset", "type": "point", "label": u"오프셋",
     "help": u"이미지를 찾았을 때 그 중앙에서 이만큼 떨어진 곳을 잡는다. "
             u"좌표를 직접 준 경우에는 쓰이지 않는다"},
]
# 화면에서 집는 버튼 (`picking.actions.PickActions`). 필드 타입 -> [(버튼 글, 설명)]
PICK_BUTTONS = {
    "image": [(u"캡처", u"화면에서 영역을 끌어 이미지로 저장합니다."),
              (u"선택", u"이미 있는 이미지에서 고릅니다.")],
    "point": [(u"찍기", u"화면을 눌러 좌표를 넣습니다.")],
    "screenpoint": [(u"찍기", u"화면을 눌러 좌표를 넣습니다.")],
    "window": [(u"찍기", u"창을 눌러 제목·클래스·프로세스를 채웁니다.")],
    "rgb": [(u"찍기", u"화면을 눌러 그 자리의 색을 넣습니다.")],
    "region": [(u"드래그", u"화면에서 끌어 영역을 넣습니다.")],
    "points": [(u"추가", u"화면을 눌러 경유지를 하나 더합니다.")],
}


def dim_label(text, small=True):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet("color: %s;" % theme.FG_DIM)
    if small:
        label.setFont(theme_qt.font(11))
    return label


class PropertyPanel(QScrollArea):

    def __init__(self, window):
        QScrollArea.__init__(self)
        self.window = window
        self.node = None
        self.note = None                # 노드가 없을 때 보일 글. None 이면 그래프 도움말
        # 0 보다 크면 칸의 변화를 매크로 수정으로 치지 않는다. 대화상자가 이
        # 패널의 칸을 빌려 초안을 편집하는 동안 올려 둔다.
        self.quiet = 0
        self.fields = []                # [(target dict, 필드 이름, 위젯)]
        self._commits = []              # [(위젯, 아직 안 넣었나?, 넣기)]
        self._flushing = False
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.box = QVBoxLayout(self.body)
        self.box.setContentsMargins(10, 10, 10, 10)
        self.box.setSpacing(4)
        self.setWidget(self.body)
        self._trash = QWidget(self)     # 치운 위젯이 삭제될 때까지 머무는 곳
        self._trash.hide()
        self.rebuild()

    # ------------------------------------------------------- 아직 안 들어간 입력

    def watch(self, widget, read, commit):
        """글자 칸 하나를 '아직 안 넣었을 수 있는 것' 으로 등록한다.

        돌려주는 함수를 Enter / 칸 벗어남에 건다. 건드리지 않은 칸은 flush 가
        건너뛴다 - 값이 그대로인데 넣으면 반복 노드의 '횟수/조건' 처럼 서로를
        지우는 필드가 엉킨다.
        """
        state = {"was": read()}

        def commit_now(*_args):
            commit()
            # 넣었으면 기준값을 새로 잡는다. 값이 잘못돼 거절됐다면 그 글자가
            # 기준이 되어, 같은 이유로 경고가 되풀이되지 않는다.
            if shiboken6.isValid(widget):
                state["was"] = read()

        self._commits.append((widget, lambda: read() != state["was"], commit_now))
        return commit_now

    def flush(self):
        """아직 반영되지 않은 입력을 지금 반영한다."""
        if self._flushing:
            return
        self._flushing = True
        try:
            alive = []
            for entry in list(self._commits):
                widget, pending, commit_now = entry
                if not shiboken6.isValid(widget):
                    continue            # 위젯이 사라졌다 - 등록을 버린다
                alive.append(entry)
                if pending():
                    commit_now()
            self._commits = alive
        finally:
            self._flushing = False

    def clear(self, layout):
        """레이아웃 안의 위젯을 치운다. 그 위젯들의 등록도 함께 버린다."""
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is None:
                if item.layout() is not None:
                    self.clear(item.layout())
                continue
            self._commits = [e for e in self._commits
                             if e[0] is not widget and not widget.isAncestorOf(e[0])]
            self.fields = [f for f in self.fields
                           if f[2] is not widget and not widget.isAncestorOf(f[2])]
            # 부모를 None 으로 떼면 잠깐 독립 창이 되고, 그 창이 삭제될 때 Qt 가
            # 열려 있는 팝업(검색 팔레트)을 닫아 버린다. 보이지 않는 보관함으로
            # 옮겼다가 지운다.
            widget.setParent(self._trash)
            widget.deleteLater()

    # ------------------------------------------------------------------ 구성

    def show_node(self, node, note=None):
        """`node` 의 폼을 보인다. None 이면 `note` (없으면 그래프 조작 도움말)."""
        if node is self.node and note == self.note:
            return
        self.flush()                    # 떠나는 노드의 입력을 먼저 넣는다
        self.node = node
        self.note = note
        self.rebuild()

    def rebuild(self):
        self.flush()
        self.clear(self.box)
        node = self.node
        if node is None:
            self.box.addWidget(dim_label(self.note or EMPTY_HELP, small=False))
            self.box.addStretch(1)
            return
        stype = node.get("type")
        title = QLabel(schema.step_label(stype))
        title.setFont(theme_qt.font(15, bold=True))
        self.box.addWidget(title)
        for field in schema.fields_for(stype):
            self.build_any(self.box, field, node)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color: %s;" % theme.BORDER)
        self.box.addWidget(line)
        for field in schema.COMMON_FIELDS:
            self.build_field(self.box, field, node)
        self.box.addStretch(1)

    def rebuild_later(self):
        """지금은 위젯의 콜백 안이다. 여기서 다시 지으면 호출 중인 위젯이
        사라지므로 콜백이 끝난 뒤로 미룬다."""
        node = self.node
        QTimer.singleShot(0, lambda: self.rebuild() if self.node is node else None)

    def field_visible(self, field):
        """좌표 기준은 해상도 대응을 쓰는 매크로에서만 뜻이 있다."""
        return field["name"] != "space" or \
            self.window.document.macro.scaling is not None

    def changed(self):
        """매크로 데이터를 고쳤다. 실행 취소 기록과 노드 그림을 맞춘다."""
        if self.quiet:
            return                      # 고친 것은 대화상자의 초안이다
        self.window.node_edited(self.node)

    def widget_for(self, name, target=None):
        """테스트와 다른 코드가 칸을 찾을 때 쓴다. 없으면 None."""
        for owner, field_name, widget in self.fields:
            if field_name == name and (target is None or owner is target):
                return widget
        return None

    def build_any(self, layout, field, target):
        """묶음으로 그려야 하는 필드(조건, 대상)까지 포함해 하나를 만든다."""
        from properties.condition import ConditionEditor
        ftype = field["type"]
        if ftype == "condition":
            group = QGroupBox(field["label"])
            inner = QVBoxLayout(group)
            editor = ConditionEditor(
                self, lambda f=field: target.get(f["name"]),
                lambda value, f=field: self._set_condition(target, f["name"], value))
            inner.addWidget(editor)
            if field.get("help"):
                inner.addWidget(dim_label(field["help"]))
            layout.addWidget(group)
            self.fields.append((target, field["name"], editor))
        elif ftype == "target":
            group = QGroupBox(field["label"])
            inner = QVBoxLayout(group)
            sub = target.setdefault(field["name"], {})
            for sub_field in TARGET_FIELDS:
                self.build_field(inner, sub_field, sub)
            layout.addWidget(group)
        elif self.field_visible(field):
            self.build_field(layout, field, target)

    def _set_condition(self, step, name, value):
        step[name] = value
        if name == "while" and step.get("type") == "repeat":
            # 횟수와 조건이 함께 남으면 실행기가 거부한다. 조건을 고르는 순간
            # 횟수를 치운다.
            dropped = [label for key, label in (("times", u"반복 횟수"),
                                                ("forEach", u"값 목록"))
                       if key in step]
            step.pop("times", None)
            step.pop("forEach", None)
            if "maxIterations" not in step:
                # 조건 반복에는 필수다. 비워 두면 검사에서 막힌다.
                step["maxIterations"] = 100
            if dropped:
                self.window.set_status(
                    u"조건 반복으로 바꿨습니다 - '%s'을 비웠습니다"
                    % u"', '".join(dropped))
            self.rebuild_later()
        self.changed()

    # ------------------------------------------------------------- 필드 하나

    def _row(self, layout, label_text):
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 2, 0, 2)
        label = QLabel(label_text)
        label.setFixedWidth(LABEL_W)
        label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        row.addWidget(label)
        layout.addWidget(holder)
        return row

    def _add_help(self, layout, text):
        label = dim_label(text)
        label.setContentsMargins(LABEL_W + 6, 0, 0, 2)
        layout.addWidget(label)

    def build_field(self, layout, field, target, on_change=None):
        """스키마 필드 하나에 해당하는 위젯을 만든다."""
        if target is None:
            return None
        ftype = field["type"]
        name = field["name"]
        row = self._row(layout, field["label"])

        def changed():
            self.changed()
            if on_change:
                on_change()

        if ftype == "bool":
            widget = self._build_bool(row, field, target, changed)
        elif ftype == "choice":
            widget = self._build_choice(row, field, target, changed)
        elif ftype == "keycombo":
            widget = self._build_keycombo(row, target)
        elif ftype == "macro_ref":
            widget = self._build_macro_ref(row, field, target, changed)
        elif ftype == "param_name":
            widget = self._build_param_name(row, field, target, changed)
        elif ftype == "foreach":
            widget = self._build_foreach(layout, target, changed)
        elif ftype == "call_args":
            widget = self._build_call_args(layout, target, changed)
        elif ftype == "text":
            widget = self._build_text(row, field, target, changed)
        else:
            widget = self._build_entry(row, field, target, changed)
        self.fields.append((target, name, widget))
        if field.get("help"):
            self._add_help(layout, field["help"])
        return widget

    def _build_bool(self, row, field, target, changed):
        name = field["name"]
        box = QCheckBox()
        box.setChecked(bool(target.get(name, field.get("default", False))))

        def toggle(_state=None):
            default = field.get("default")
            if default is not None and box.isChecked() == default:
                target.pop(name, None)      # 기본값이면 키를 남기지 않는다
            else:
                target[name] = box.isChecked()
            changed()
        box.clicked.connect(toggle)
        row.addWidget(box)
        row.addStretch(1)
        return box

    def _build_choice(self, row, field, target, changed):
        name = field["name"]
        combo = QComboBox()
        values = []
        for value, label in field["options"]:
            combo.addItem(label)
            values.append(value)
        current = target.get(name, field.get("default", ""))
        combo.setCurrentIndex(values.index(current) if current in values else -1)

        def on_choice(index):
            value = values[index]
            if value == "" or value == field.get("default"):
                target.pop(name, None)
            else:
                target[name] = value
            changed()
        combo.activated.connect(on_choice)
        combo.values = values
        row.addWidget(combo, 1)
        return combo

    def _build_keycombo(self, row, target):
        # key 와 modifiers 를 한 필드로 다룬다. 이름을 손으로 치면 오타가 나기
        # 쉬워서 선택 창으로 고른다.
        display = QLabel(keynames.describe(target.get("key"),
                                           target.get("modifiers")))
        display.setFont(theme_qt.font(13, bold=True, mono=True))
        display.setStyleSheet("background: %s; color: %s; padding: 4px 8px;"
                              % (theme.BG_DARKEST, theme.ACCENT))
        row.addWidget(display, 1)
        button = QPushButton(u"선택...")
        button.setProperty("accent", True)
        button.setToolTip(u"실제 키를 눌러 잡거나 목록에서 고릅니다.")
        button.clicked.connect(
            lambda _checked=False: self.window.picking.choose_key(target))
        row.addWidget(button)
        display.choose = button
        return display

    def _build_macro_ref(self, row, field, target, changed):
        name = field["name"]
        combo = QComboBox()
        combo.setEditable(True)
        for ref, shown in workspace.available_macros():
            combo.addItem(workspace.ref_label(ref, shown))
        combo.setCurrentText(target.get(name, "") or "")

        def commit():
            ref = combo.currentText().strip().split(u"  —  ")[0].strip()
            if ref:
                target[name] = ref
            else:
                target.pop(name, None)
            combo.setCurrentText(ref)
            changed()
            if ref and graph_model.resolve_macro_ref(
                    ref, self.window.document.macro.folder
                    or workspace.MACROS_DIR) is None:
                self.window.log_line(
                    u"주의: 호출 대상을 찾을 수 없습니다: %s" % ref, "err")
            self.rebuild_later()        # '넘길 값' 칸은 대상의 선언에서 만든다
        watched = self.watch(combo, combo.currentText, commit)
        combo.activated.connect(watched)
        combo.lineEdit().editingFinished.connect(
            lambda: watched() if combo.currentText().strip()
            != (target.get(name) or "") else None)
        row.addWidget(combo, 1)
        button = QPushButton(u"열기")
        button.setToolTip(u"이 매크로를 편집하러 엽니다.")
        button.clicked.connect(
            lambda _checked=False: self.window.open_macro_ref(target.get(name)))
        row.addWidget(button)
        return combo

    def _build_param_name(self, row, field, target, changed):
        # 이 매크로가 선언한 매개변수(와 forEach 반복 변수)만 고를 수 있다.
        # 직접 치게 두면 이름을 바꿨을 때 조건이 조용히 어긋난다.
        name = field["name"]
        names = list(graph_model.scope_param_names(self.window.document.macro.data))
        combo = QComboBox()
        current = target.get(name)
        shown = list(names)
        if current and current not in names:
            # 선언에서 사라진 이름. 지우지 않고 보여 줘야 사용자가 안다.
            shown.append(current)
        combo.addItems(shown)
        combo.setCurrentIndex(shown.index(current) if current in shown else -1)

        def on_param(index):
            target[name] = shown[index]
            changed()
        combo.activated.connect(on_param)
        row.addWidget(combo, 1)
        if not names:
            row.addWidget(dim_label(u"(선언된 매개변수 없음)"))
        return combo

    def _build_text(self, row, field, target, changed):
        name = field["name"]
        edit = QPlainTextEdit()
        edit.setPlainText(target.get(name, "") or "")
        edit.setFixedHeight(66)
        edit.setTabChangesFocus(True)

        def on_text():
            value = edit.toPlainText()
            if value == (target.get(name) or ""):
                return
            if value:
                target[name] = value
            else:
                target.pop(name, None)
            changed()
        edit.textChanged.connect(on_text)
        row.addWidget(edit, 1)
        return edit

    def _build_entry(self, row, field, target, changed):
        ftype = field["type"]
        name = field["name"]
        entry = QLineEdit(value_to_text(target.get(name)))

        def commit():
            text = entry.text().strip()
            if text == "":
                if name in target:
                    target.pop(name, None)
                    changed()
                return
            try:
                value = text_to_value(ftype, text)
            except ValueError as exc:
                self.window.set_status(u"%s: %s" % (field["label"], exc))
                return
            # 값이 실제로 바뀌었을 때만 건드린다. 칸을 지나치기만 해도 commit 이
            # 도는데, 그때 상대 필드(조건)가 지워지면 안 된다.
            if name in target and target[name] == value:
                return
            target[name] = value
            if name == "times" and target.get("type") == "repeat" \
                    and ("while" in target or "forEach" in target):
                gone = [label for key, label in (("while", u"조건"),
                                                 ("forEach", u"값 목록"))
                        if key in target]
                for key in ("while", "maxIterations", "forEach"):
                    target.pop(key, None)
                self.window.set_status(
                    u"횟수 반복으로 바꿨습니다 - '%s'을 비웠습니다"
                    % u"', '".join(gone))
                self.rebuild_later()
            if ftype == "rgb":
                self._paint_swatch(entry.swatch, value)
            changed()
        watched = self.watch(entry, entry.text, commit)
        entry.editingFinished.connect(watched)
        entry.commit = watched
        row.addWidget(entry, 1)

        if ftype == "rgb":
            entry.swatch = QLabel()
            entry.swatch.setFixedSize(26, 22)
            self._paint_swatch(entry.swatch, target.get(name))
            row.addWidget(entry.swatch)
        entry.buttons = {}              # {버튼 글: 버튼}
        for text, tip in PICK_BUTTONS.get(ftype, []):
            button = QPushButton(text)
            button.setToolTip(tip)
            button.clicked.connect(
                lambda _checked=False, label=text: self._pick(ftype, label, entry,
                                                              target))
            row.addWidget(button)
            entry.buttons[text] = button
        if ftype == "points":
            wipe = QPushButton(u"지우기")
            wipe.setToolTip(u"경유지를 모두 지웁니다.")
            wipe.clicked.connect(
                lambda _checked=False: (entry.setText(u""), watched()))
            row.addWidget(wipe)
        return entry

    def _pick(self, ftype, label, entry, target):
        """칸 옆의 버튼. 화면에서 집어 이 칸에 넣는다."""
        picking = self.window.picking
        if ftype == "image":
            if label == u"캡처":
                return picking.capture_image(entry)
            return picking.browse_image(entry)
        return picking.pick_into(ftype, entry, target)

    @staticmethod
    def _paint_swatch(label, rgb):
        try:
            red, green, blue = [max(0, min(255, int(v))) for v in rgb]
            colour = "#%02x%02x%02x" % (red, green, blue)
        except Exception:
            colour = theme.BG_LIGHT
        label.setStyleSheet("background: %s; border: 1px solid %s;"
                            % (colour, theme.BORDER))
        label.colour = colour

    # ------------------------------------------------------- 값 목록 반복

    def _build_foreach(self, layout, node, changed):
        """값 목록으로 도는 반복. 변수 이름 / 타입 / 값 목록 세 칸이다.

        이름을 비우면 forEach 자체를 지워 횟수 반복으로 돌아간다 - 빈 껍데기가
        남으면 검사에서 '값이 하나 이상 필요합니다' 로만 보여 원인을 알기 어렵다.
        """
        spec = node.get("forEach")
        if not isinstance(spec, dict):
            spec = {}
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(LABEL_W + 6, 0, 0, 0)
        line = QHBoxLayout()
        line.addWidget(QLabel(u"변수 이름"))
        name_edit = QLineEdit(spec.get("param") or "")
        line.addWidget(name_edit, 1)
        line.addWidget(QLabel(u"타입"))
        type_combo = QComboBox()
        types = list(graph_model.PARAM_TYPES)
        type_combo.addItems(types)
        current_type = spec.get("type") or "int"
        type_combo.setCurrentIndex(types.index(current_type)
                                   if current_type in types else 0)
        line.addWidget(type_combo)
        box.addLayout(line)
        line = QHBoxLayout()
        line.addWidget(QLabel(u"값 목록"))
        values_edit = QLineEdit(
            u", ".join(u"%s" % v for v in (spec.get("values") or [])))
        line.addWidget(values_edit, 1)
        box.addLayout(line)
        box.addWidget(dim_label(u"쉼표로 구분합니다. 예: 2, 3, 4, 5, 6"))
        if name_edit.text():
            box.addWidget(dim_label(
                u"호출 노드의 '넘길 값'에 $%s 라고 적으면 전달됩니다"
                % name_edit.text()))
        layout.addWidget(holder)

        def commit():
            window = self.window
            name = name_edit.text().strip()
            if not name:
                if "forEach" in node:
                    node.pop("forEach", None)
                    changed()
                return
            ptype = type_combo.currentText()
            raw = [t.strip() for t in values_edit.text().split(",")]
            raw = [t for t in raw if t != ""]
            if not raw:
                window.set_status(u"값을 하나 이상 적으세요 (쉼표로 구분)")
                return
            values = []
            for index, text in enumerate(raw):
                try:
                    values.append(graph_model.coerce_param(
                        text, ptype, u"%d번째 값" % (index + 1)))
                except graph_model.ParamError as exc:
                    window.set_status(u"%s" % exc)
                    return
            if name in graph_model.param_names(window.document.macro.data):
                window.set_status(
                    u"'%s' 는 선언된 매개변수와 이름이 같습니다. 다른 이름을 쓰세요"
                    % name)
                return
            # 값 반복은 횟수/조건과 함께 쓸 수 없다. 고른 쪽만 남긴다.
            gone = [label for key, label in (("times", u"반복 횟수"),
                                             ("while", u"조건"))
                    if key in node]
            for key in ("times", "while", "maxIterations", "allowMaxIterations"):
                node.pop(key, None)
            node["forEach"] = {"param": name, "type": ptype, "values": values}
            if gone:
                window.set_status(u"값 목록 반복으로 바꿨습니다 - '%s'을 비웠습니다"
                                  % u"', '".join(gone))
                self.rebuild_later()
            changed()

        read = lambda: (name_edit.text(), values_edit.text())      # noqa: E731
        for edit in (name_edit, values_edit):
            edit.editingFinished.connect(self.watch(edit, read, commit))
        type_combo.activated.connect(lambda _index: commit())
        holder.name_edit, holder.values_edit = name_edit, values_edit
        holder.type_combo, holder.commit = type_combo, commit
        return holder

    # --------------------------------------------------------- 호출 인자

    def _build_call_args(self, layout, node, changed):
        """호출 노드가 넘길 값.

        칸을 스키마가 아니라 **대상 매크로의 선언** 에서 만든다. 그래서 대상을
        바꾸면 칸도 따라 바뀐다. 선언에 없는데 남아 있는 값은 지우지 않고 따로
        보여 준다 - 조용히 버리면 이름을 바꿨을 때 알아채지 못한다.
        """
        window = self.window
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(LABEL_W + 6, 0, 0, 0)
        layout.addWidget(holder)
        holder.entries = {}
        holder.stale = []

        ref = node.get("macro")
        path = graph_model.resolve_macro_ref(
            ref, window.document.macro.folder or workspace.MACROS_DIR) if ref else None
        data = graph_model.read_macro_file(path) if path else None
        if data is None:
            box.addWidget(dim_label(u"대상 매크로를 먼저 고르세요"))
            return holder

        own = window.document.macro.data
        declared = graph_model.declared_params(data)
        args = node.setdefault("args", {})
        if not declared:
            box.addWidget(dim_label(u"이 매크로는 매개변수를 선언하지 않았습니다"))
        for param in declared:
            pname = param.get("name")
            if not pname:
                continue
            ptype = param.get("type")
            text = u"%s (%s)" % (pname, graph_model.PARAM_TYPE_LABELS.get(ptype, ptype))
            if "default" in param:
                text += u" 기본 %s" % (param["default"],)
            if graph_model.loop_params(own):
                text += u"  ($이름 으로 반복 변수)"
            line = QHBoxLayout()
            line.addWidget(QLabel(text))
            entry = QLineEdit(value_to_text(args.get(pname)))
            line.addWidget(entry, 1)
            box.addLayout(line)

            def commit(pname=pname, ptype=ptype, entry=entry):
                text = entry.text().strip()
                if text == "":
                    if pname in args:
                        args.pop(pname, None)
                        changed()
                    return
                if text.startswith("$"):
                    # 반복 변수를 그대로 넘긴다. 값이 아니라 이름이므로 여기서
                    # 타입 변환을 하지 않는다 - 실행 시점에 맞춘다.
                    name = text[1:].strip()
                    known = graph_model.scope_param_names(own)
                    if name not in known:
                        window.set_status(
                            u"'%s' 는 이 매크로에 없는 이름입니다 (쓸 수 있는 것: %s)"
                            % (name, u", ".join(known) or u"없음"))
                        return
                    args[pname] = graph_model.param_ref(name)
                    changed()
                    return
                try:
                    args[pname] = graph_model.coerce_param(text, ptype, pname)
                except graph_model.ParamError as exc:
                    window.set_status(u"%s" % exc)
                    return
                changed()
            watched = self.watch(entry, entry.text, commit)
            entry.editingFinished.connect(watched)
            entry.commit = watched
            holder.entries[pname] = entry

        known = set(p.get("name") for p in declared)
        for key in [k for k in sorted(args.keys()) if k not in known]:
            line = QHBoxLayout()
            warn = QLabel(u"⚠ %s = %s" % (key, args[key]))
            warn.setStyleSheet("color: %s;" % theme.WARN)
            line.addWidget(warn)
            line.addWidget(dim_label(u"대상에 없는 값"))
            drop = QPushButton(u"지우기")

            def remove(_checked=False, key=key):
                args.pop(key, None)
                changed()
                self.rebuild_later()
            drop.clicked.connect(remove)
            drop.remove = remove
            line.addWidget(drop)
            line.addStretch(1)
            box.addLayout(line)
            holder.stale.append((key, drop))
        return holder
