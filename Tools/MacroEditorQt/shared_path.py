# -*- coding: utf-8 -*-
"""화면과 무관한 모듈을 찾을 수 있게 import 경로를 잡는다.

Qt 편집기는 모델·스키마·실행기(`Tools\\MacroEditor`)와 `graph_model`
(`Scripts\\Common`)을 **복사하지 않고** 가져다 쓴다. 두 벌이 되면 어긋난다.
다른 모듈보다 먼저 import 한다.

이 폴더의 모듈 이름은 `Tools\\MacroEditor` 의 것과 겹치면 안 된다 (둘 다 경로에
있어서 먼저 잡힌 쪽이 이긴다). 그래서 `theme_qt`, `picking` 처럼 다르게 짓는다.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EDITOR_TK = os.path.normpath(os.path.join(HERE, "..", "MacroEditor"))
COMMON = os.path.normpath(os.path.join(HERE, "..", "..", "Scripts", "Common"))

for _path in (COMMON, EDITOR_TK, HERE):
    if _path in sys.path:
        sys.path.remove(_path)
    sys.path.insert(0, _path)
