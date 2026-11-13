# -*- coding: utf-8 -*-
"""편집기가 예기치 않게 끝났을 때 이유를 파일로 남긴다.

편집기는 콘솔 없이 뜬다 (`pythonw`, 실행 파일). 그래서 Qt 의 경고와 치명 오류,
처리되지 않은 Python 예외가 **어디에도 남지 않고** 사라진다. 2026-11-12 에 패널
배치를 바꾸다 편집기가 꺼졌는데 (Qt 의 치명 오류 `qFatal` → 강제 종료) 이유를 알
수 없었다. 이 모듈이 그 순간의 기록을 `Logs\\editor-crash.log` 에 남긴다.

* Qt 메시지: 최근 것을 메모리에 모아 두었다가 치명 오류가 나면 함께 적는다.
  경고는 평소에도 많이 나와서 (예: 플랫폼이 지원하지 않는 기능) 파일에 바로 쓰지 않는다.
  심각한 오류(`qCritical`)는 바로 쓴다.
* 치명 오류: 메시지와 **그 순간의 Python 호출 위치**를 적는다. 이 함수가 돌아가면 Qt 가
  프로세스를 끝내므로 파일을 바로 닫는다.
* 처리되지 않은 Python 예외: 편집기를 끝내지 않는다 (Qt 가 이벤트를 계속 돈다). 기록만 한다.
* 접근 위반 같은 충돌: `faulthandler` 가 Python 호출 위치를 적는다. Qt 의 빠른 실패
  (`__fastfail`) 는 이것으로 잡히지 않는다 — 그쪽은 치명 오류 기록이 맡는다.

화면 코드에 기대지 않는 부분(`Recorder`)은 테스트가 임시 파일로 확인한다.
"""

import collections
import datetime
import faulthandler
import io
import os
import sys
import traceback

KEEP_MESSAGES = 60          # 치명 오류 때 함께 적을 최근 Qt 메시지 수
LEVELS = {0: u"debug", 1: u"warning", 2: u"critical", 3: u"FATAL", 4: u"info"}


def _now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Recorder(object):
    """기록 파일 하나. 열지 못해도 편집기를 막지 않는다."""

    def __init__(self, path):
        self.path = path
        self.recent = collections.deque(maxlen=KEEP_MESSAGES)
        self._fault_handle = None

    def write(self, text):
        """한 덩어리를 덧붙인다. 됐으면 True."""
        try:
            folder = os.path.dirname(self.path)
            if folder and not os.path.isdir(folder):
                os.makedirs(folder)
            with io.open(self.path, "a", encoding="utf-8") as handle:
                handle.write(text)
            return True
        except Exception:
            return False

    # ---------------------------------------------------------- Qt 메시지

    def qt_message(self, level, text, where=u""):
        """Qt 의 메시지 하나. level 은 QtMsgType 의 정수 값."""
        level = int(level)
        line = u"%s [%s] %s%s" % (_now(), LEVELS.get(level, level), text,
                                  (u"  (%s)" % where) if where else u"")
        self.recent.append(line)
        if level == 3:
            self.fatal(text)
        elif level == 2:
            self.write(line + u"\n")

    def fatal(self, text):
        """Qt 가 곧 프로세스를 끝낸다. 지금 알 수 있는 것을 모두 적는다."""
        # 마지막 세 줄은 이 기록 코드 자신이다 (fatal, qt_message, on_message)
        stack = u"".join(traceback.format_stack()[:-3]) or u"(Python 호출 없음)\n"
        self.write(
            u"\n===== %s 편집기가 Qt 치명 오류로 끝남 =====\n"
            u"메시지: %s\n"
            u"그때의 Python 호출 위치 (아래가 최근):\n%s"
            u"최근 Qt 메시지:\n%s\n"
            % (_now(), text, stack,
               u"\n".join(u"  " + line for line in self.recent) or u"  (없음)"))

    # ---------------------------------------------------- Python 예외

    def exception(self, kind, value, tb):
        """처리되지 않은 Python 예외. 편집기는 계속 돈다."""
        self.write(u"\n===== %s 처리되지 않은 오류 (편집기는 계속 돈다) =====\n%s"
                   % (_now(), u"".join(traceback.format_exception(kind, value, tb))))

    def enable_faulthandler(self):
        """충돌(접근 위반 등) 때 Python 호출 위치를 적게 한다."""
        try:
            folder = os.path.dirname(self.path)
            if folder and not os.path.isdir(folder):
                os.makedirs(folder)
            # faulthandler 는 열린 파일을 끝까지 쥐고 있어야 한다
            self._fault_handle = open(self.path, "a")
            faulthandler.enable(file=self._fault_handle, all_threads=True)
            return True
        except Exception:
            return False


def install(path):
    """Qt 메시지 처리기, 예외 처리기, faulthandler 를 건다. Recorder 를 돌려준다."""
    from PySide6.QtCore import qInstallMessageHandler

    recorder = Recorder(path)

    def on_message(kind, context, text):
        where = u""
        try:
            if context.file:
                where = u"%s:%s" % (context.file, context.line)
        except Exception:
            pass
        recorder.qt_message(int(kind.value) if hasattr(kind, "value") else int(kind),
                            text, where)

    qInstallMessageHandler(on_message)
    previous = sys.excepthook

    def on_exception(kind, value, tb):
        recorder.exception(kind, value, tb)
        if previous is not None and sys.stderr is not None:
            previous(kind, value, tb)       # 콘솔이 있으면 평소처럼 보인다

    sys.excepthook = on_exception
    recorder.enable_faulthandler()
    recorder.handler = on_message           # 지워지지 않게 붙들어 둔다
    return recorder
