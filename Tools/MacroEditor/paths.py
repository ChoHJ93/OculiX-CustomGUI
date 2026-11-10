# -*- coding: utf-8 -*-
"""프로젝트 위치와 실행 환경(Java, OculiX JAR) 찾기.

배포하면 받는 사람마다 설치 위치가 다르다. 그래서 경로를 코드에 적어 두지
않는다.

* 프로젝트 루트는 **이 파일의 위치**에서 계산한다 (Tools\\MacroEditor 의 두 단계 위).
  실행 파일 배포본에서는 exe 가 놓인 폴더다.
* Java 와 OculiX JAR 은 아래 순서로 찾고, 첫 번째로 실제 있는 것을 쓴다.

    Java   1. 편집기 설정 (도구 > 환경 점검 에서 고른 값)
           2. 환경 변수 OCULIX_JAVA
           3. <프로젝트>\\Runtime\\ 아래의 bin\\java.exe
           4. 환경 변수 JAVA_HOME
           5. PATH 의 java
           6. 예전 고정 위치 D:\\Apps\\jdk-*

    JAR    1. 편집기 설정
           2. 환경 변수 OCULIX_JAR
           3. <프로젝트>\\Runtime\\oculixide-*.jar
           4. 예전 고정 위치 D:\\Apps\\oculixide-*.jar

tkinter 에 의존하지 않는다. 테스트(graphtest, scaletest)도 이 모듈을 쓴다.
"""

import glob
import os
import shutil

import sys

import settings

HERE = os.path.dirname(os.path.abspath(__file__))
# 실행 파일로 묶은 배포본(PyInstaller)에서는 이 파일이 exe 안쪽 폴더에 들어가
# 있어서 위치가 기준이 되지 못한다. 그때는 exe 가 놓인 폴더가 프로젝트 루트다
# (Scripts\, Macros\, Runtime\ 이 exe 옆에 있다).
FROZEN = bool(getattr(sys, "frozen", False))
if FROZEN:
    PROJECT = os.path.dirname(os.path.abspath(sys.executable))
else:
    PROJECT = os.path.normpath(os.path.join(HERE, "..", ".."))

MACROS_DIR = os.path.join(PROJECT, "Macros")
EXAMPLES_DIR = os.path.join(PROJECT, "Examples")
LOGS_DIR = os.path.join(PROJECT, "Logs")
COMMON_DIR = os.path.join(PROJECT, "Scripts", "Common")
RUNTIME_DIR = os.path.join(PROJECT, "Runtime")

RUN_MACRO = os.path.join(PROJECT, "Scripts", "Runner", "RunMacro.sikuli")
CAPTURE_REGION = os.path.join(PROJECT, "Scripts", "Tests", "CaptureRegion.sikuli")
READ_PIXEL = os.path.join(PROJECT, "Scripts", "Tests", "ReadPixel.sikuli")

# 이 프로젝트가 처음 만들어진 PC 의 위치. 설정이 없는 기존 환경이 그대로 돌게 한다.
LEGACY_DIR = r"D:\Apps"

JAVA_KEY = "java"
JAR_KEY = "oculix_jar"


def _newest(pattern):
    """glob 에 걸린 것 중 이름이 가장 뒤인 것 (버전이 높은 쪽). 없으면 None."""
    found = sorted(glob.glob(pattern))
    return found[-1] if found else None


def _java_in(folder):
    """JDK 폴더(또는 그 안의 bin)에서 java.exe 를 찾는다."""
    if not folder:
        return None
    for candidate in (os.path.join(folder, "bin", "java.exe"),
                      os.path.join(folder, "java.exe")):
        if os.path.isfile(candidate):
            return candidate
    return None


def java_candidates(config=None):
    """[(출처 설명, 경로)] - 실제로 있는 것만, 우선순위 순서."""
    config = settings.load() if config is None else config
    raw = [
        (u"편집기 설정", config.get(JAVA_KEY)),
        (u"환경 변수 OCULIX_JAVA", os.environ.get("OCULIX_JAVA")),
        (u"Runtime 폴더", _newest(os.path.join(RUNTIME_DIR, "*", "bin", "java.exe"))),
        (u"환경 변수 JAVA_HOME", _java_in(os.environ.get("JAVA_HOME"))),
        (u"PATH", shutil.which("java")),
        (u"기본 위치", _newest(os.path.join(LEGACY_DIR, "jdk-*", "bin", "java.exe"))),
    ]
    return [(source, path) for source, path in raw
            if path and os.path.isfile(path)]


def jar_candidates(config=None):
    config = settings.load() if config is None else config
    raw = [
        (u"편집기 설정", config.get(JAR_KEY)),
        (u"환경 변수 OCULIX_JAR", os.environ.get("OCULIX_JAR")),
        (u"Runtime 폴더", _newest(os.path.join(RUNTIME_DIR, "oculixide-*.jar"))),
        (u"기본 위치", _newest(os.path.join(LEGACY_DIR, "oculixide-*.jar"))),
    ]
    return [(source, path) for source, path in raw
            if path and os.path.isfile(path)]


def java(config=None):
    """쓸 java.exe 경로. 못 찾으면 None."""
    found = java_candidates(config)
    return found[0][1] if found else None


def ide_jar(config=None):
    """쓸 OculiX IDE JAR 경로. 못 찾으면 None."""
    found = jar_candidates(config)
    return found[0][1] if found else None


def remember(java_path=None, jar_path=None):
    """사용자가 고른 경로를 편집기 설정에 적는다. 빈 문자열이면 지운다."""
    config = settings.load()
    for key, value in ((JAVA_KEY, java_path), (JAR_KEY, jar_path)):
        if value is None:
            continue
        if value:
            config[key] = value
        else:
            config.pop(key, None)
    settings.save(config)
    return config
