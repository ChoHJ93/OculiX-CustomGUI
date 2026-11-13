# -*- coding: utf-8 -*-
"""import 경로를 잡는다. 다른 모듈보다 먼저 import 한다.

편집기는 이 폴더(`Tools\\MacroEditor`)의 모듈과 엔진의 `graph_model`
(`Scripts\\Common`)을 함께 쓴다. `graph_model` 은 OculiX(Jython) 안의 엔진도 쓰는
파일이라 **복사하지 않고** 그 자리에서 가져온다. 두 벌이 되면 어긋난다.

`python app.py` 로 띄우면 이 폴더는 이미 경로에 있지만, 테스트나 다른 위치에서
import 할 때를 위해 함께 넣는다.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EDITOR = HERE
COMMON = os.path.normpath(os.path.join(HERE, "..", "..", "Scripts", "Common"))

for _path in (COMMON, HERE):
    if _path in sys.path:
        sys.path.remove(_path)
    sys.path.insert(0, _path)
