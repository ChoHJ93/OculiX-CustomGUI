# -*- coding: utf-8 -*-
"""대화상자: 매크로 설정, 감시 설정, 환경 점검.

값을 고치는 대화상자는 초안에 편집하고 [확인] 때 한 번에 넣는다 (`try_accept`).
취소하면 매크로가 그대로다. 창을 여는 쪽은 `MainWindow.run_dialog()` 를 쓴다 -
테스트가 그 메서드를 바꿔 끼워 창을 띄우지 않고 흐름을 확인한다.
"""

from PySide6.QtCore import QEventLoop
from PySide6.QtWidgets import QDialog, QDialogButtonBox


def exec_dialog(dialog):
    """대화상자를 띄우고 닫힐 때까지 기다린다. [확인] 으로 닫혔으면 True.

    `QDialog.exec()` 를 쓰지 않는다. exec 로 띄운 창은 숨기는 순간 끝난 것으로
    처리되는데, 대화상자 안에서 화면을 집을 때 (좌표 [찍기], 기준 창 등록) 그
    창을 잠깐 숨겨야 한다. 여기서는 닫혔을 때(`finished`)만 끝난다.
    """
    loop = QEventLoop()
    dialog.finished.connect(loop.quit)
    dialog.setModal(True)
    dialog.show()
    loop.exec()
    dialog.finished.disconnect(loop.quit)
    return dialog.result() == QDialog.Accepted


def ok_cancel(dialog, on_ok):
    """[확인] [취소] 버튼 줄."""
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText(u"확인")
    buttons.button(QDialogButtonBox.Cancel).setText(u"취소")
    buttons.accepted.connect(on_ok)
    buttons.rejected.connect(dialog.reject)
    return buttons
