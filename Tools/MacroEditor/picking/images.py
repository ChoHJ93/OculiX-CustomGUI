# -*- coding: utf-8 -*-
"""이미지 선택 창.

이미 있는 이미지를 썸네일로 훑어보고 고른다. 세 가지 경로가 있다.

* **이 매크로 폴더** — 그대로 쓴다. 파일 이름만 저장되므로 매크로를 옮겨도 된다
* **다른 매크로 폴더** — 고르면 이 매크로 폴더로 **복사**한다
* **파일에서 가져오기** — 아무 위치의 파일을 이 매크로 폴더로 **복사**한다

밖의 파일을 절대 경로로 참조하지 않고 복사하는 이유는, 매크로 폴더만 옮기면
어디서든 돌아가야 하기 때문이다.
"""

import os
import shutil

import shared_path  # noqa: F401

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QPushButton,
                               QVBoxLayout)

import graph_model
import colors as theme

from properties.form import dim_label

IMAGE_EXT = (".png", ".gif")
THUMB = 44
PREVIEW_W, PREVIEW_H = 200, 150
ENTRY_ROLE = Qt.UserRole
OTHER_HEADER = u"— 다른 매크로의 이미지 (고르면 이 매크로 폴더로 복사됩니다) —"
EMPTY = u"(이미지가 없습니다)"
FILE_FILTER = u"PNG / GIF (*.png *.gif);;모든 파일 (*.*)"


def is_image(name):
    return name.lower().endswith(IMAGE_EXT)


def scan_images(macro_folder, macros_root):
    """(구분, 표시 이름, 절대 경로) 목록. 이 매크로 폴더가 먼저 온다."""
    here = []
    others = []
    folder_norm = os.path.normcase(os.path.abspath(macro_folder)) \
        if macro_folder else None
    if macro_folder and os.path.isdir(macro_folder):
        for name in sorted(os.listdir(macro_folder)):
            path = os.path.join(macro_folder, name)
            if os.path.isfile(path) and is_image(name):
                here.append(("here", name, path))
        # 다른 화면에서 새로 찍어 `@폴더` 에만 있는 이미지도 이 매크로의 것이다
        known = set(name.lower() for _kind, name, _path in here)
        for folder in graph_model.capture_folders(macro_folder):
            for name in sorted(os.listdir(folder)):
                if is_image(name) and name.lower() not in known:
                    known.add(name.lower())
                    here.append(("here", name, os.path.join(folder, name)))
    if macros_root and os.path.isdir(macros_root):
        for dirpath, dirs, files in os.walk(macros_root):
            dirs[:] = [d for d in dirs if not graph_model.is_image_folder(d)]
            if folder_norm and os.path.normcase(os.path.abspath(dirpath)) == folder_norm:
                continue
            for name in sorted(files):
                if is_image(name):
                    path = os.path.join(dirpath, name)
                    others.append(("other", os.path.relpath(
                        path, macros_root).replace("\\", "/"), path))
    return here + others


def copy_into_folder(window, folder, source):
    """바깥 이미지를 매크로 폴더로 복사하고 파일 이름을 돌려준다. 취소하면 None.

    같은 이름이 이미 있으면 덮어쓸지, 다른 이름으로 둘지 묻는다.
    """
    if not folder:
        return None
    name = os.path.basename(source)
    target = os.path.join(folder, name)
    if os.path.exists(target):
        if os.path.normcase(os.path.abspath(source)) == \
                os.path.normcase(os.path.abspath(target)):
            return name                 # 이미 이 폴더에 있는 파일이다
        picked = window.ask_choice(
            u"이름 충돌", u"'%s' 이 이미 이 폴더에 있습니다." % name,
            [u"다른 이름으로 저장", u"덮어쓰기"])
        if picked is None:
            return None
        if picked == 0:
            new_name = window.ask_text(u"다른 이름", u"저장할 파일 이름", name)
            if not new_name:
                return None
            if not is_image(new_name):
                new_name += os.path.splitext(name)[1] or ".png"
            if os.path.exists(os.path.join(folder, new_name)):
                window.show_error(u"다른 이름", u"그 이름도 이미 있습니다: %s"
                                  % new_name)
                return None
            name = new_name
            target = os.path.join(folder, name)
    try:
        shutil.copyfile(source, target)
    except Exception as exc:
        window.show_error(u"이미지 복사", u"복사하지 못했습니다.\n\n%s" % exc)
        return None
    return name


class ImagePickerDialog(QDialog):

    def __init__(self, window, macro_folder, macros_root, current=None,
                 can_capture=True):
        QDialog.__init__(self, window)
        self.window = window
        self.macro_folder = macro_folder
        self.macros_root = macros_root
        self.result_name = None         # 고른 이미지의 파일 이름
        self.wants_capture = False      # [화면 캡처] 로 닫혔다
        self.setWindowTitle(u"이미지 선택")
        layout = QVBoxLayout(self)
        layout.addWidget(dim_label(
            u"이 매크로 폴더의 이미지는 파일 이름만 저장됩니다. 다른 곳의 이미지는 "
            u"이 폴더로 복사됩니다."))

        body = QHBoxLayout()
        self.list = QListWidget()
        self.list.setIconSize(QSize(THUMB, THUMB))
        self.list.currentItemChanged.connect(lambda _now, _before: self._on_select())
        self.list.itemDoubleClicked.connect(lambda _item: self.try_accept())
        body.addWidget(self.list, 1)
        side = QVBoxLayout()
        side.addWidget(dim_label(u"미리보기"))
        self.preview = QLabel()
        self.preview.setFixedSize(PREVIEW_W, PREVIEW_H)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet("background: %s;" % theme.BG_DARKEST)
        side.addWidget(self.preview)
        self.info = dim_label(u"")
        self.info.setFixedWidth(PREVIEW_W)
        side.addWidget(self.info)
        side.addStretch(1)
        body.addLayout(side)
        layout.addLayout(body, 1)

        bar = QHBoxLayout()
        load = QPushButton(u"파일에서 가져오기...")
        load.setToolTip(u"다른 위치의 이미지 파일을 이 매크로 폴더로 복사합니다.")
        load.clicked.connect(lambda _checked=False: self.import_file())
        bar.addWidget(load)
        if can_capture:
            grab = QPushButton(u"화면 캡처...")
            grab.setToolTip(u"화면에서 영역을 끌어 새 이미지로 저장합니다.")
            grab.clicked.connect(lambda _checked=False: self.capture())
            bar.addWidget(grab)
        bar.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(u"확인")
        buttons.button(QDialogButtonBox.Cancel).setText(u"취소")
        buttons.accepted.connect(self.try_accept)
        buttons.rejected.connect(self.reject)
        bar.addWidget(buttons)
        layout.addLayout(bar)
        self.resize(640, 460)
        self.reload(select=current)

    # ------------------------------------------------------------------ 목록

    def reload(self, select=None):
        self.list.clear()
        entries = scan_images(self.macro_folder, self.macros_root)
        if not entries:
            item = QListWidgetItem(EMPTY)
            item.setFlags(Qt.NoItemFlags)
            self.list.addItem(item)
            self._on_select()
            return
        header_done = False
        chosen = None
        first = None
        for kind, label, path in entries:
            if kind == "other" and not header_done:
                header_done = True
                header = QListWidgetItem(OTHER_HEADER)
                header.setFlags(Qt.NoItemFlags)
                self.list.addItem(header)
            item = QListWidgetItem(label)
            pixmap = QPixmap(path)
            if not pixmap.isNull():
                item.setIcon(QIcon(pixmap.scaled(THUMB, THUMB, Qt.KeepAspectRatio,
                                                 Qt.SmoothTransformation)))
            item.setData(ENTRY_ROLE, (kind, label, path))
            self.list.addItem(item)
            first = first or item
            if select and kind == "here" and label == select:
                chosen = item
        self.list.setCurrentItem(chosen or first)
        self._on_select()

    def entries(self):
        """목록의 (구분, 표시 이름) - 머리글 줄은 빼고."""
        out = []
        for row in range(self.list.count()):
            entry = self.list.item(row).data(ENTRY_ROLE)
            if entry:
                out.append((entry[0], entry[1]))
        return out

    def selected(self):
        item = self.list.currentItem()
        entry = item.data(ENTRY_ROLE) if item is not None else None
        return tuple(entry) if entry else None

    def select(self, label):
        for row in range(self.list.count()):
            entry = self.list.item(row).data(ENTRY_ROLE)
            if entry and entry[1] == label:
                self.list.setCurrentRow(row)
                return True
        return False

    def _on_select(self):
        entry = self.selected()
        self.preview.clear()
        if not entry:
            self.info.setText(u"")
            return
        _kind, label, path = entry
        pixmap = QPixmap(path)
        detail = label
        if not pixmap.isNull():
            shown = pixmap
            if pixmap.width() > PREVIEW_W - 10 or pixmap.height() > PREVIEW_H - 10:
                shown = pixmap.scaled(PREVIEW_W - 10, PREVIEW_H - 10,
                                      Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.preview.setPixmap(shown)
            try:
                size = os.path.getsize(path)
            except OSError:
                size = 0
            detail += u"\n%d x %d · %d bytes" % (pixmap.width(), pixmap.height(), size)
        self.info.setText(detail)

    # ------------------------------------------------------------------ 동작

    def import_file(self):
        window = self.window
        path = window.ask_file(u"이미지 파일 선택", FILE_FILTER)
        if not path:
            return None
        if not is_image(path) and not window.ask_yes_no(
                u"이미지 형식", u"OculiX 템플릿은 PNG 를 씁니다.\n"
                               u"이 파일은 PNG/GIF 가 아닌데 그래도 가져올까요?"):
            return None
        name = copy_into_folder(window, self.macro_folder, path)
        if name:
            self.reload(select=name)
        return name

    def capture(self):
        self.wants_capture = True
        self.reject()

    def try_accept(self):
        entry = self.selected()
        if not entry:
            return False
        kind, label, path = entry
        if kind == "here":
            self.result_name = label
        else:
            name = copy_into_folder(self.window, self.macro_folder, path)
            if not name:
                return False
            self.result_name = name
        self.accept()
        return True
