# -*- coding: utf-8 -*-
"""매크로가 놓인 위치와 목록. 화면 코드가 아니다.

`MACROS_DIR` 등은 **부를 때마다** 이 모듈에서 읽는다 (`workspace.MACROS_DIR`).
테스트가 임시 폴더로 바꿔 끼우므로 다른 모듈에 값을 복사해 두면 안 된다.
"""

import os
import subprocess

import shared_path  # noqa: F401

import graph_model
import paths

PROJECT = paths.PROJECT
MACROS_DIR = paths.MACROS_DIR
EXAMPLES_DIR = paths.EXAMPLES_DIR


def available_macros():
    """Macros 폴더 아래의 매크로 [(참조 이름, 표시 이름)]."""
    try:
        return [(ref, name)
                for ref, name, _path in graph_model.list_macros(MACROS_DIR)]
    except Exception:
        return []


def example_macros():
    """함께 배포되는 예제 [(폴더 이름, 표시 이름)]."""
    try:
        return [(ref, name) for ref, name, _path
                in graph_model.list_macros(EXAMPLES_DIR)
                if "/" not in ref and not ref.lower().endswith(".json")]
    except Exception:
        return []


def ref_label(ref, name):
    return ref if name == ref else u"%s  —  %s" % (ref, name)


def shown_path(path):
    """상태줄에 보일 경로. 프로젝트 안이면 상대 경로로 줄인다."""
    try:
        shown = os.path.relpath(path, PROJECT)
    except ValueError:                  # 다른 드라이브
        return path
    return path if shown.startswith("..") else shown


def recent_label(path):
    """최근 매크로 메뉴에 보일 이름."""
    try:
        shown = os.path.relpath(os.path.dirname(path), MACROS_DIR)
    except ValueError:
        shown = path
    if shown.startswith(".."):
        shown = path
    return shown.replace(os.sep, u" › ")


def reveal(path):
    """탐색기에서 보여 준다. 실패해도 조용히 넘어간다."""
    try:
        if os.path.isdir(path):
            subprocess.Popen(["explorer", os.path.normpath(path)])
        else:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    except Exception:
        pass
