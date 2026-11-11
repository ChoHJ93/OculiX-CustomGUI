# -*- coding: utf-8 -*-
"""대화상자: 매크로 설정, 감시 설정, 환경 점검.

값을 고치는 대화상자는 초안에 편집하고 [확인] 때 한 번에 넣는다 (`try_accept`).
취소하면 매크로가 그대로다. 창을 여는 쪽은 `MainWindow.run_dialog()` 를 쓴다 -
테스트가 그 메서드를 바꿔 끼워 창을 띄우지 않고 흐름을 확인한다.
"""

from PySide6.QtWidgets import QDialogButtonBox


def ok_cancel(dialog, on_ok):
    """[확인] [취소] 버튼 줄."""
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText(u"확인")
    buttons.button(QDialogButtonBox.Cancel).setText(u"취소")
    buttons.accepted.connect(on_ok)
    buttons.rejected.connect(dialog.reject)
    return buttons
