# -*- coding: utf-8 -*-
"""특수키 / 조합키 선택 창.

두 가지 방법을 함께 준다.

* **캡처** — 실제로 키를 누르면 그대로 잡는다. 오타가 불가능하고 조합키가 한 번에 된다.
  다만 Windows 가 가로채는 키(Win 단독, PrintScreen, Alt+Tab 등)는 잡히지 않는다.
* **목록** — 캡처로 못 잡는 키를 위해 60개 전체를 묶음별로 고를 수 있다.

키 이름은 `keynames` 에 있다 (`selftest` 가 OculiX 실측 목록과 대조한다).
"""

import shared_path  # noqa: F401

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QGroupBox,
                               QHBoxLayout, QLabel, QListWidget, QPushButton,
                               QVBoxLayout)

import keynames
import colors as theme

import theme_qt
from properties.form import dim_label

# Qt 의 키 -> OculiX 키 이름
QT_KEYS = {
    Qt.Key_Return: "ENTER", Qt.Key_Enter: "ENTER",
    Qt.Key_Tab: "TAB", Qt.Key_Backtab: "TAB", Qt.Key_Space: "SPACE",
    Qt.Key_Backspace: "BACKSPACE", Qt.Key_Delete: "DELETE",
    Qt.Key_Insert: "INSERT", Qt.Key_Escape: "ESC",
    Qt.Key_Up: "UP", Qt.Key_Down: "DOWN", Qt.Key_Left: "LEFT", Qt.Key_Right: "RIGHT",
    Qt.Key_Home: "HOME", Qt.Key_End: "END",
    Qt.Key_PageUp: "PAGE_UP", Qt.Key_PageDown: "PAGE_DOWN",
    Qt.Key_CapsLock: "CAPS_LOCK", Qt.Key_NumLock: "NUM_LOCK",
    Qt.Key_ScrollLock: "SCROLL_LOCK", Qt.Key_Pause: "PAUSE",
    Qt.Key_Print: "PRINTSCREEN", Qt.Key_Menu: "CONTEXT",
}
for _i in range(1, 16):
    QT_KEYS[getattr(Qt, "Key_F%d" % _i)] = "F%d" % _i
# 숫자패드에서 누른 키. Qt 는 같은 키 코드에 KeypadModifier 를 붙여 알려 준다.
KEYPAD_KEYS = {
    Qt.Key_Plus: "ADD", Qt.Key_Minus: "MINUS", Qt.Key_Asterisk: "MULTIPLY",
    Qt.Key_Slash: "DIVIDE", Qt.Key_Period: "DECIMAL", Qt.Key_Comma: "SEPARATOR",
    Qt.Key_Enter: "ENTER", Qt.Key_Delete: "DELETE", Qt.Key_Insert: "INSERT",
    Qt.Key_Up: "UP", Qt.Key_Down: "DOWN", Qt.Key_Left: "LEFT", Qt.Key_Right: "RIGHT",
    Qt.Key_Home: "HOME", Qt.Key_End: "END",
    Qt.Key_PageUp: "PAGE_UP", Qt.Key_PageDown: "PAGE_DOWN",
}
for _i in range(10):
    KEYPAD_KEYS[getattr(Qt, "Key_%d" % _i)] = "NUM%d" % _i
MODIFIER_KEYS = {Qt.Key_Control: "CTRL", Qt.Key_Shift: "SHIFT", Qt.Key_Alt: "ALT",
                 Qt.Key_Meta: "META", Qt.Key_AltGr: "ALT"}
MODIFIER_FLAGS = (("CTRL", Qt.ControlModifier), ("SHIFT", Qt.ShiftModifier),
                  ("ALT", Qt.AltModifier), ("META", Qt.MetaModifier))

IDLE_TEXT = u"여기를 클릭한 뒤 원하는 키를 누르세요"
WAIT_TEXT = u"● 키를 누르세요..."


def qt_key_name(key, text=u"", keypad=False):
    """Qt 의 키를 OculiX 키 이름으로. 일반 문자는 그 글자 그대로. 모르면 None.

    수정키(Ctrl 등)는 여기서 다루지 않는다 - `MODIFIER_KEYS` 를 본다.
    """
    key = Qt.Key(key) if not isinstance(key, Qt.Key) else key
    if keypad and key in KEYPAD_KEYS:
        return KEYPAD_KEYS[key]
    if key in QT_KEYS:
        return QT_KEYS[key]
    if text and len(text) == 1 and text.isprintable() and not text.isspace():
        return text.lower()
    # Ctrl 을 누른 채면 글자 대신 제어 문자가 온다. 키 코드에서 글자를 얻는다.
    code = int(key.value) if hasattr(key, "value") else int(key)
    if 0x21 <= code <= 0x7e:
        return chr(code).lower()
    return None


def held_modifiers(flags):
    return [name for name, flag in MODIFIER_FLAGS if flags & flag]


class CaptureArea(QLabel):
    """눌러서 포커스를 주면 다음 키 입력을 잡는 칸."""

    def __init__(self, dialog):
        QLabel.__init__(self, IDLE_TEXT)
        self.dialog = dialog
        self.setAlignment(Qt.AlignCenter)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(46)
        self.paint(False)

    def paint(self, active, text=None):
        self.setText(text or (WAIT_TEXT if active else IDLE_TEXT))
        self.setStyleSheet(
            "background: %s; color: %s; border-radius: 3px;"
            % ((theme.ACCENT_DARK, "#ffffff") if active
               else (theme.BG_LIGHT, theme.FG_DIM)))

    def mousePressEvent(self, _event):
        self.setFocus()

    def focusInEvent(self, event):
        QLabel.focusInEvent(self, event)
        self.paint(True)

    def focusOutEvent(self, event):
        QLabel.focusOutEvent(self, event)
        self.paint(False)

    def event(self, event):
        # Tab 은 보통 포커스를 옮기는 데 쓰여 keyPressEvent 까지 오지 않는다.
        if event.type() == event.Type.KeyPress and event.key() in (
                Qt.Key_Tab, Qt.Key_Backtab):
            self.keyPressEvent(event)
            return True
        return QLabel.event(self, event)

    def keyPressEvent(self, event):
        self.dialog.capture(event.key(), event.text(), event.modifiers())
        event.accept()


class KeyPickerDialog(QDialog):

    def __init__(self, window, key=u"", modifiers=None):
        QDialog.__init__(self, window)
        self.setWindowTitle(u"키 선택")
        self.result_value = None        # {"key", "modifiers"}
        self.key = key or u""
        self.modifiers = list(modifiers or [])
        self._keys = []                 # 지금 목록에 보이는 키 이름
        layout = QVBoxLayout(self)

        layout.addWidget(dim_label(u"만들어질 조합"))
        self.preview = QLabel()
        self.preview.setFont(theme_qt.font(19, bold=True, mono=True))
        self.preview.setStyleSheet("background: %s; color: %s; padding: 10px 12px;"
                                   % (theme.BG_DARKEST, theme.ACCENT))
        layout.addWidget(self.preview)

        box = QGroupBox(u"조합키")
        row = QHBoxLayout(box)
        self.checks = {}
        for name, label in keynames.MODIFIERS:
            check = QCheckBox(label)
            check.setChecked(name in self.modifiers)
            check.clicked.connect(lambda _checked=False: self._from_checks())
            self.checks[name] = check
            row.addWidget(check)
        row.addWidget(dim_label(u"Win = Cmd = Meta (OculiX 에서 같은 값)"))
        row.addStretch(1)
        layout.addWidget(box)

        box = QGroupBox(u"① 키 캡처 — 가장 빠른 방법")
        inner = QVBoxLayout(box)
        self.capture_area = CaptureArea(self)
        inner.addWidget(self.capture_area)
        inner.addWidget(dim_label(
            u"Windows 가 가로채는 키(Win 단독, PrintScreen, Alt+Tab)는 잡히지 "
            u"않습니다. 아래 목록을 쓰세요."))
        layout.addWidget(box)

        box = QGroupBox(u"② 목록에서 고르기")
        row = QHBoxLayout(box)
        self.group_list = QListWidget()
        self.group_list.setFixedWidth(130)
        self.group_list.addItems([group for group, _entries in keynames.KEY_GROUPS])
        self.group_list.currentRowChanged.connect(lambda _row: self._fill_keys())
        self.key_list = QListWidget()
        self.key_list.currentRowChanged.connect(lambda _row: self._from_list())
        self.key_list.itemDoubleClicked.connect(lambda _item: self.try_accept())
        row.addWidget(self.group_list)
        row.addWidget(self.key_list, 1)
        self.group_list.setFixedHeight(190)
        self.key_list.setFixedHeight(190)
        layout.addWidget(box)

        bar = QHBoxLayout()
        clear = QPushButton(u"지우기")
        clear.setToolTip(u"고른 키와 조합키를 모두 비웁니다.")
        clear.clicked.connect(lambda _checked=False: self.clear())
        bar.addWidget(clear)
        bar.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(u"확인")
        buttons.button(QDialogButtonBox.Cancel).setText(u"취소")
        # Enter 를 캡처하려는데 [확인] 이 먼저 눌리면 안 된다
        for button in buttons.buttons() + [clear]:
            button.setAutoDefault(False)
            button.setDefault(False)
        buttons.accepted.connect(self.try_accept)
        buttons.rejected.connect(self.reject)
        bar.addWidget(buttons)
        layout.addLayout(bar)

        self._select_initial()
        self._refresh()
        self.capture_area.setFocus()

    # ------------------------------------------------------------------ 캡처

    def capture(self, key, text, flags):
        """키 하나가 눌렸다. 수정키만 눌렸으면 기다리고, 아니면 조합을 정한다."""
        key = Qt.Key(key)
        held = held_modifiers(flags)
        if key in MODIFIER_KEYS:
            if held:
                self.capture_area.paint(
                    True, u"● %s + ..." % keynames.describe(None, held))
            return False
        name = qt_key_name(key, text, bool(flags & Qt.KeypadModifier))
        if not name:
            return False
        self.key = name
        self.modifiers = held
        self._sync_checks()
        self._refresh()
        self._select_in_list(name)
        self.capture_area.paint(
            True, u"✔ %s" % keynames.describe(self.key, self.modifiers))
        return True

    # ------------------------------------------------------------------ 목록

    def _fill_keys(self, select=None):
        index = max(0, self.group_list.currentRow())
        _group, entries = keynames.KEY_GROUPS[index]
        self.key_list.blockSignals(True)
        self.key_list.clear()
        self._keys = []
        for name, label in entries:
            self._keys.append(name)
            self.key_list.addItem(u"%s   (%s)" % (label, name))
        self.key_list.setCurrentRow(self._keys.index(select)
                                    if select in self._keys else -1)
        self.key_list.blockSignals(False)

    def _select_in_list(self, name):
        for index, (_group, entries) in enumerate(keynames.KEY_GROUPS):
            if name in [n for n, _label in entries]:
                self.group_list.blockSignals(True)
                self.group_list.setCurrentRow(index)
                self.group_list.blockSignals(False)
                self._fill_keys(select=name)
                return True
        return False

    def _select_initial(self):
        if self.key and self._select_in_list(self.key):
            return
        self.group_list.blockSignals(True)
        self.group_list.setCurrentRow(0)
        self.group_list.blockSignals(False)
        self._fill_keys()

    def pick_from_list(self, name):
        """목록에서 이 키를 고른다 (테스트와 코드용)."""
        if not self._select_in_list(name):
            return False
        self._from_list()
        return True

    def _from_list(self):
        row = self.key_list.currentRow()
        if 0 <= row < len(self._keys):
            self.key = self._keys[row]
            self._refresh()

    def _from_checks(self):
        self.modifiers = [name for name, _label in keynames.MODIFIERS
                          if self.checks[name].isChecked()]
        self._refresh()

    def _sync_checks(self):
        for name, check in self.checks.items():
            check.setChecked(name in self.modifiers)

    def clear(self):
        self.key = u""
        self.modifiers = []
        self._sync_checks()
        self._refresh()
        self.capture_area.paint(self.capture_area.hasFocus())

    def _refresh(self):
        self.preview.setText(keynames.describe(self.key, self.modifiers))

    def try_accept(self):
        if not self.key:
            self.preview.setText(u"키를 먼저 고르세요")
            QTimer.singleShot(1200, self._refresh)
            return False
        self.result_value = {"key": self.key, "modifiers": list(self.modifiers)}
        self.accept()
        return True
