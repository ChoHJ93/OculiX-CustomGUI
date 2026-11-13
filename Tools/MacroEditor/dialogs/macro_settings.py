# -*- coding: utf-8 -*-
"""매크로 설정: 이름, 실행 설정, 매개변수, 해상도 대응.

매개변수 선언은 macro.json 최상위 `params` 에 저장된다. 설정(settings)이 아니라
최상위인 이유: 실행 환경 설정이 아니라 이 매크로의 **인터페이스**다.

하위 매크로는 실행 설정과 해상도 대응을 부모 것으로 상속한다. 이름과 매개변수만
자기 것을 쓴다.
"""

import copy

import shared_path  # noqa: F401

from PySide6.QtWidgets import (QComboBox, QDialog, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QVBoxLayout, QWidget)

import graph_model
import colors as theme

import scaling_qt
from dialogs import ok_cancel
from properties.form import dim_label
from properties.values import text_to_value, value_to_text

# (settings 의 키, 화면에 보일 이름, 값 종류)
FIELDS = [
    ("screen", u"모니터 번호", "int"),
    ("defaultSimilarity", u"기본 정확도", "float"),
    ("defaultTimeout", u"기본 제한시간(초)", "float"),
    ("stepDelay", u"단계 간 대기(초)", "float"),
    ("defaultSettle", u"기본 멈춤 확인(초)", "float"),
    ("ocrLanguage", u"글자 인식 언어", "str"),
]
# 설치된 언어만 쓸 수 있고 한 번에 하나뿐이다. "kor+eng" 같은 조합은 OculiX 가 거부한다.
OCR_LANGUAGES = ["eng", "kor", "chi_sim", "fra", "hin", "spa"]
SPACE_LABELS = [u"게임 창 (창 크기에 맞춰 변환)", u"화면 (자리만 비례, 이미지 그대로)"]
SUB_NOTE = (u"⚠ 하위 매크로는 실행 설정(모니터·정확도·시간 등)을 부모의 것으로 "
            u"상속합니다. 여기의 실행 설정 값은 무시됩니다. 이름과 매개변수는 "
            u"그대로 쓰입니다.")


class ParamEditor(QWidget):
    """매개변수 선언 목록. 줄마다 이름 / 타입 / 기본값."""

    def __init__(self, params):
        QWidget.__init__(self)
        self.rows = []      # [{"name", "type", "default": 위젯, "holder", "extra"}]
        self.type_keys = list(graph_model.PARAM_TYPES)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        for text, stretch in ((u"이름", 3), (u"타입", 2), (u"기본값", 3)):
            head.addWidget(dim_label(text), stretch)
        head.addSpacing(58)
        layout.addLayout(head)
        self.body = QVBoxLayout()
        layout.addLayout(self.body)
        add = QPushButton(u"+ 매개변수 추가")
        add.setToolTip(u"이 매크로를 호출할 때 넘겨받을 값을 하나 선언합니다.")
        add.clicked.connect(lambda _checked=False: self.add())
        row = QHBoxLayout()
        row.addWidget(add)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addWidget(dim_label(
            u"기본값을 비우면 호출할 때 반드시 값을 넘겨야 합니다."))
        for param in params or []:
            if isinstance(param, dict):
                self._add_row(param)

    def _add_row(self, param):
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        name = QLineEdit(param.get("name", u"") or u"")
        combo = QComboBox()
        for key in self.type_keys:
            combo.addItem(graph_model.PARAM_TYPE_LABELS[key])
        ptype = param.get("type", "string")
        combo.setCurrentIndex(self.type_keys.index(ptype)
                              if ptype in self.type_keys else -1)
        default = QLineEdit(value_to_text(param.get("default"))
                            if "default" in param else u"")
        default.setPlaceholderText(u"(필수)")
        remove = QPushButton(u"삭제")
        remove.setFixedWidth(52)
        line.addWidget(name, 3)
        line.addWidget(combo, 2)
        line.addWidget(default, 3)
        line.addWidget(remove)
        self.body.addWidget(holder)
        row = {"name": name, "type": combo, "default": default, "holder": holder,
               "extra": copy.deepcopy(param)}
        remove.clicked.connect(lambda _checked=False, r=row: self.remove(r))
        self.rows.append(row)
        return row

    def names(self):
        return [row["name"].text().strip() for row in self.rows]

    def add(self):
        existing = set(self.names())
        number = len(self.rows) + 1
        while ("param%d" % number) in existing:
            number += 1
        return self._add_row({"name": "param%d" % number, "type": "string"})

    def remove(self, row):
        if isinstance(row, int):
            row = self.rows[row]
        self.rows.remove(row)
        self.body.removeWidget(row["holder"])   # 부모는 그대로 둔다 (독립 창이 되지 않게)
        row["holder"].hide()
        row["holder"].deleteLater()

    def collect(self):
        """(선언 목록, 문제). 문제가 있으면 목록은 None 이고 문제는 알릴 글이다."""
        params = []
        for row in self.rows:
            param = dict(row["extra"])
            name = row["name"].text().strip()
            index = row["type"].currentIndex()
            param["name"] = name
            if index >= 0:
                param["type"] = self.type_keys[index]
            text = row["default"].text().strip()
            if text == u"":
                param.pop("default", None)      # 기본값 없음 = 호출할 때 필수
            else:
                try:
                    param["default"] = graph_model.coerce_param(
                        text, param.get("type"), name or u"기본값")
                except graph_model.ParamError as exc:
                    return None, u"%s" % exc
            params.append(param)
        problems = graph_model.validate_params({"params": params})
        if problems:
            return None, u"\n".join(problems)
        return params, None


class ScalingEditor(QWidget):
    """해상도 대응: 기준 창과 이 매크로의 좌표 기준."""

    def __init__(self, window, editing_sub):
        QWidget.__init__(self)
        self.window = window
        macro = window.document.macro
        self.spec = macro.scaling
        self.touched = False            # 등록/해제를 눌렀을 때만 설정을 고친다
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.state = dim_label(u"")
        layout.addWidget(self.state)
        row = QHBoxLayout()
        self.register_button = QPushButton(u"기준 창 등록")
        self.register_button.setToolTip(
            u"게임 창을 눌러, 그 창의 지금 크기를 이 매크로의 기준으로 삼습니다.")
        self.register_button.clicked.connect(lambda _checked=False: self.register())
        self.clear_button = QPushButton(u"해제")
        self.clear_button.setToolTip(
            u"해상도 대응을 끕니다. 좌표와 이미지를 저장된 값 그대로 씁니다.")
        self.clear_button.clicked.connect(lambda _checked=False: self.set_spec(None))
        row.addWidget(self.register_button)
        row.addWidget(self.clear_button)
        if editing_sub:
            self.register_button.setEnabled(False)
            self.clear_button.setEnabled(False)
            row.addWidget(dim_label(u"하위 매크로는 부모 설정을 씁니다"))
        row.addStretch(1)
        layout.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel(u"이 매크로의 좌표 기준"))
        self.space = QComboBox()
        self.space.addItems(SPACE_LABELS)
        self.space.setCurrentIndex(
            1 if macro.data.get("space") == graph_model.SPACE_SCREEN else 0)
        self.space.setToolTip(
            u"게임 창 밖(실행기, 작업 표시줄)을 다루는 매크로는 '화면' 을 고르세요.")
        row.addWidget(self.space, 1)
        layout.addLayout(row)
        self._show()

    def _show(self):
        self.state.setText(scaling_qt.describe(self.spec))

    def set_spec(self, spec):
        """기준을 바꾼다 (None 이면 해제). [확인] 을 눌러야 매크로에 들어간다."""
        self.spec = spec
        self.touched = True
        self._show()

    def register(self):
        """게임 창을 눌러 그 창의 지금 크기를 기준으로 삼는다."""
        spec = self.window.picking.pick_scaling_spec()
        if spec is None:
            return False
        self.set_spec(spec)
        return True

    def screen_space(self):
        return self.space.currentIndex() == 1


class MacroSettingsDialog(QDialog):

    def __init__(self, window):
        QDialog.__init__(self, window)
        self.window = window
        self.changed = False
        document = window.document
        data = document.macro.data
        settings = data.get("settings") or {}
        _root, self.editing_sub = document.family_state()
        self.setWindowTitle(u"매크로 설정")
        layout = QVBoxLayout(self)

        if self.editing_sub:
            note = QLabel(SUB_NOTE)
            note.setWordWrap(True)
            note.setStyleSheet("color: %s;" % theme.WARN)
            layout.addWidget(note)

        form = QFormLayout()
        self.name = QLineEdit(data.get("name", u"") or u"")
        form.addRow(u"이름", self.name)
        self.entries = {}
        for key, label, _kind in FIELDS:
            text = value_to_text(settings.get(key))
            if key == "ocrLanguage":
                widget = QComboBox()
                widget.setEditable(True)
                widget.addItems(OCR_LANGUAGES)
                widget.setCurrentText(text)
                widget.setToolTip(u"한 번에 한 언어만 됩니다 (kor+eng 는 안 됩니다).")
            else:
                widget = QLineEdit(text)
            form.addRow(label, widget)
            self.entries[key] = widget
        region_row = QHBoxLayout()
        self.region = QLineEdit(value_to_text(settings.get("searchRegion")))
        self.region.setPlaceholderText(u"x, y, 가로, 세로  (비우면 화면 전체)")
        region_row.addWidget(self.region, 1)
        pick = QPushButton(u"드래그")
        pick.setToolTip(u"화면에서 끌어 영역을 넣습니다.")
        pick.clicked.connect(lambda _checked=False: self.pick_region())
        region_row.addWidget(pick)
        form.addRow(u"기본 검색 영역", region_row)
        layout.addLayout(form)

        box = QGroupBox(u"매개변수 (이 매크로를 호출할 때 넘길 값)")
        inner = QVBoxLayout(box)
        self.params = ParamEditor(data.get("params"))
        inner.addWidget(self.params)
        layout.addWidget(box)

        box = QGroupBox(u"해상도 대응")
        inner = QVBoxLayout(box)
        self.scaling = ScalingEditor(window, self.editing_sub)
        inner.addWidget(self.scaling)
        layout.addWidget(box)

        layout.addWidget(ok_cancel(self, self.try_accept))
        self.setMinimumWidth(480)

    def pick_region(self):
        """화면에서 끌어 기본 검색 영역을 넣는다."""
        stored = self.window.picking.pick_plain_region()
        if stored is None:
            return False
        self.region.setText(u"%d, %d, %d, %d" % tuple(stored))
        return True

    def _entry_text(self, key):
        widget = self.entries[key]
        text = widget.currentText() if isinstance(widget, QComboBox) else widget.text()
        return text.strip()

    def try_accept(self):
        """값을 확인해 매크로에 넣고 닫는다. 틀린 값이 있으면 알리고 열어 둔다."""
        if self.apply():
            self.accept()
            return True
        return False

    def apply(self):
        window = self.window
        data = window.document.macro.data
        # 먼저 전부 읽고 확인한다. 중간에 틀린 값이 나와도 매크로가 반쯤 바뀌지 않게.
        values = {}
        for key, label, kind in FIELDS:
            text = self._entry_text(key)
            if text:
                try:
                    values[key] = text_to_value(kind, text)
                except ValueError as exc:
                    window.show_error(u"입력 오류", u"%s: %s" % (label, exc))
                    return False
        text = self.region.text().strip()
        if text:
            try:
                values["searchRegion"] = text_to_value("region", text)
            except ValueError as exc:
                window.show_error(u"입력 오류", u"기본 검색 영역: %s" % exc)
                return False
        params, problem = self.params.collect()
        if problem:
            window.show_error(u"매개변수", problem)
            return False

        before = copy.deepcopy(data)
        if self.name.text() != (data.get("name") or u""):
            data["name"] = self.name.text()
        keys = [key for key, _label, _kind in FIELDS] + ["searchRegion"]
        if values or "settings" in data:
            settings = data.setdefault("settings", {})
            for key in keys:
                if key in values:
                    settings[key] = values[key]
                else:
                    settings.pop(key, None)
            if self.scaling.touched and not self.editing_sub:
                if self.scaling.spec:
                    settings["scaling"] = self.scaling.spec
                else:
                    settings.pop("scaling", None)
        elif self.scaling.touched and self.scaling.spec and not self.editing_sub:
            data["settings"] = {"scaling": self.scaling.spec}
        if self.scaling.screen_space():
            data["space"] = graph_model.SPACE_SCREEN
        else:
            data.pop("space", None)
        if params:
            data["params"] = params
        elif data.get("params"):
            data.pop("params")
        self.changed = data != before
        return True
