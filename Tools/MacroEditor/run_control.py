# -*- coding: utf-8 -*-
"""매크로 실행: 실행·중지·일시정지·재개, 고른 노드부터, 실패한 곳부터 이어서.

실행은 `runner.run_macro` 가 별도 스레드에서 OculiX 프로세스를 돌린다. 그
스레드와 전역 단축키 스레드는 화면을 직접 건드리면 안 되므로, 출력 줄과 종료,
F6 을 **시그널로** 메인 스레드에 넘긴다 (`line` / `done` / `pause_key`).

실행 전에 하는 일의 순서가 중요하다.
1. 환경이 안 되면 (Java, OculiX 없음) 환경 점검 창을 띄우고 끝낸다. 저장·검사까지
   다 하고 나서 "실행 실패" 한 줄로 끝나면 이유를 알 수 없다.
2. 칸에 치던 값을 넣는다. 그다음에 수정 여부를 본다 - 순서가 반대면 저장을
   건너뛰고 옛 파일이 실행된다.
3. 저장하고 검사한다. 문제가 있으면 그래도 돌릴지 묻는다.

`start_job` / `make_hotkey` / `notify` / `beep` 은 바깥(프로세스, Windows)을
건드리는 부분이다. `qttest` 가 이것들을 바꿔 끼운다.
"""

import os

import shared_path  # noqa: F401

from PySide6.QtCore import QObject, Signal

import graph_model
import hotkey
import notify
import runlog
import runner
import schema

RUN_LABEL = u"▶ 실행 (F5)"
PAUSE_LABEL = u"⏸ 일시정지 (F6)"
UNPAUSE_LABEL = u"▶ 재개 (F6)"
RESUME_LABEL = u"⏭ 이어서 실행 (Ctrl+F5)"


def _beep(frequency):
    """짧은 소리. 소리를 못 내도 실행에는 영향이 없어야 한다."""
    try:
        import winsound
        winsound.Beep(frequency, 120)
    except Exception:
        pass


def line_tag(text):
    """실행기가 찍은 줄의 종류 (로그 색)."""
    lowered = text.lower()
    if "[error]" in lowered or "fail" in lowered:
        return "err"
    if "ok ===" in lowered or u"정상" in text:
        return "ok"
    return None


class RunControl(QObject):

    line = Signal(str)          # 실행기의 출력 한 줄 (실행 스레드에서 보낸다)
    done = Signal(int)          # 실행이 끝났다, 종료 코드
    pause_key = Signal()        # 전역 F6 (단축키 스레드에서 보낸다)

    def __init__(self, window):
        QObject.__init__(self, window)
        self.window = window
        self.job = None
        self.runlog = None
        self.paused = False
        self.hotkey = None
        self.start_job = runner.run_macro
        self.make_hotkey = lambda on_press: hotkey.GlobalHotkey(hotkey.VK_F6,
                                                                on_press)
        self.notify = notify.notify
        self.beep = _beep
        self.line.connect(self._on_line)
        self.done.connect(self._on_done)
        self.pause_key.connect(self.toggle_pause)

    # ------------------------------------------------------------------ 상태

    def is_running(self):
        return bool(self.job and self.job.is_running())

    def _buttons(self):
        return self.window.tool_buttons

    def _set_running(self, running):
        buttons = self._buttons()
        buttons["run"].setEnabled(not running)
        buttons["stop"].setEnabled(running)
        buttons["pause"].setEnabled(running)
        buttons["pause"].setText(PAUSE_LABEL)
        if running:
            buttons["resume"].setEnabled(False)

    def refresh_resume_button(self):
        """[이어서 실행] 을 켤지 정한다. 이 매크로의 실패 기록이 있을 때만 켠다."""
        button = self._buttons()["resume"]
        if self.is_running():
            button.setEnabled(False)
            return None
        saved = runner.read_resume(self.window.document.path)
        if saved:
            button.setText(u"⏭ 이어서: %s" % (saved.get("failedName") or u"?"))
            button.setEnabled(True)
        else:
            button.setText(RESUME_LABEL)
            button.setEnabled(False)
        return saved

    # ------------------------------------------------------------------ 실행

    def run(self, start_node=None, resume=False):
        """저장하고 검사한 뒤 실행한다. 시작했으면 True."""
        window = self.window
        document = window.document
        if self.is_running():
            return False
        if window.environment_blocked():
            window.set_status(u"실행할 수 없는 환경입니다 - 환경 점검을 확인하세요")
            window.show_environment()
            return False
        window.properties.flush()
        if not document.path:
            window.show_info(u"먼저 저장", u"실행하려면 매크로를 저장해야 합니다.")
            if not window.save_macro():
                return False
        elif document.dirty and not window.save_macro():
            return False
        if not window.validate_macro() and not window.ask_yes_no(
                u"문제 발견", u"검사에서 문제가 나왔습니다. 그래도 실행할까요?"):
            return False

        node = document.graph.node(start_node) \
            if (start_node and document.mode == "graph") else None
        label = schema.summarize(node) if node else None
        window.log_line(u"")
        # 파일을 먼저 연다. 아래 머리말부터 파일에도 함께 들어가야 한다.
        self._open_runlog(start_node, label)
        window.log_line(u"===== 실행: %s =====" % document.path, "info")
        if start_node:
            window.log_line(u"===== 시작 노드: %s (%s) ====="
                            % (start_node, label or start_node), "info")
        window.set_status(u"실행 중...%s" % (
            u" (이어서)" if resume
            else (u" (선택 노드부터)" if start_node else u"")))
        if not resume:
            # 처음부터 도는 실행이다. 낡은 기록이 남아 있으면 이번 실행이
            # 성공해도 [이어서 실행] 이 켜진 채로 남는다.
            runner.clear_resume()
        self.paused = False
        self.job = self.start_job(document.path, self.line.emit, self.done.emit,
                                  start_node=start_node, resume=resume)
        self._set_running(True)
        self._start_hotkey()
        return True

    def run_from_selected(self):
        """노드 하나만 골라 뒀을 때, 그 노드부터 실행한다.

        긴 흐름의 뒷부분만 확인할 때 쓴다. 매크로에 저장된 시작 노드는 그대로
        두고 이번 실행에만 적용한다.
        """
        window = self.window
        if window.document.mode != "graph":
            window.set_status(u"노드 모드에서만 됩니다")
            return False
        picked = window.picked_ids()
        if len(picked) != 1:
            window.set_status(u"노드를 하나만 선택하세요 (지금 %d개)" % len(picked))
            return False
        return self.run(start_node=picked[0])

    def resume(self):
        """지난 실패 때 남긴 위치 - **실패한 노드** - 부터 이어서 실행한다."""
        window = self.window
        if self.is_running():
            return False
        saved = runner.read_resume(window.document.path)
        if not saved:
            window.set_status(u"이어서 실행할 위치가 없습니다")
            return False
        if not window.ask_yes_no(
                u"이어서 실행",
                u"실패한 노드부터 이어서 실행합니다.\n\n%s\n\n(%s 에 실패: %s)\n\n"
                u"지나고 있던 반복은 각각 그 회차부터 이어서 돕니다.\n"
                u"게임/앱 화면이 실패했던 그 자리에 있어야 합니다. 엉뚱한 화면이면 "
                u"그대로 입력이 들어갈 수 있습니다.\n\n계속할까요?"
                % (runner.describe_resume(saved), saved.get("savedAt") or u"?",
                   saved.get("reason") or u"?")):
            return False
        return self.run(resume=True)

    def stop(self):
        if not self.job:
            return False
        self.job.stop()
        return True

    # ------------------------------------------------------------ 일시정지

    def toggle_pause(self):
        """일시정지 / 재개. 툴바 버튼, 메뉴, F6 (전역 포함) 이 함께 쓴다."""
        window = self.window
        job = self.job
        if not self.is_running():
            return False
        button = self._buttons()["pause"]
        if self.paused:
            job.unpause()
            self.paused = False
            button.setText(PAUSE_LABEL)
            window.set_status(u"실행 중...")
            return True
        if not job.pause():
            window.set_status(u"일시정지를 요청하지 못했습니다")
            return False
        self.paused = True
        button.setText(UNPAUSE_LABEL)
        # 아직 멈춘 것이 아니다. 엔진이 멈추면 로그 표식으로 알려 온다.
        window.set_status(u"일시정지 요청 - 진행 중인 동작이 끝나면 멈춥니다")
        return True

    def _start_hotkey(self):
        """실행 중에만 전역 F6 을 등록한다. 등록해 두면 다른 프로그램이 못 쓴다."""
        if self.hotkey is None:
            # 단축키 스레드에서 불린다. 화면을 건드리지 않고 시그널만 보낸다.
            self.hotkey = self.make_hotkey(self.pause_key.emit)
        if not self.hotkey.start():
            self.window.log_line(
                u"전역 단축키 F6 을 쓸 수 없습니다: %s. 일시정지는 툴바 버튼이나 "
                u"편집기 창 안에서의 F6 으로 하세요" % self.hotkey.error, "err")

    def _stop_hotkey(self):
        """실행이 끝났다. F6 을 다른 프로그램에 돌려준다."""
        if self.hotkey is not None:
            self.hotkey.stop()

    def _note_pause_line(self, text):
        """엔진의 로그 줄에서 정말 멈췄는지 / 다시 가는지를 읽는다.

        게임 창을 보고 있으면 F6 이 먹었는지 눈으로 알 수 없으므로 소리로도
        알린다. 알림 창은 쓰지 않는다 - 화면에 뜨면 매칭을 가릴 수 있다.
        """
        if graph_model.PAUSED_MARK in text and u"주의" not in text:
            self.window.set_status(u"일시정지됨 - F6 또는 [재개] 로 이어서 진행합니다")
            self.beep(880)
        elif graph_model.RESUMED_MARK in text:
            self.window.set_status(u"실행 중...")
            self.beep(660)

    # ------------------------------------------------------- 실행기가 보낸 것

    def _on_line(self, text):
        self.window.log_line(text, line_tag(text))
        self._note_pause_line(text)

    def _on_done(self, code):
        window = self.window
        cancelled = bool(self.job and getattr(self.job, "cancelled", False))
        self.paused = False
        self._stop_hotkey()
        if code == 0:
            window.log_line(u"===== 정상 종료 (exit 0) =====", "ok")
            window.set_status(u"정상 종료")
        elif cancelled:
            window.log_line(u"===== 중지했습니다 =====", "err")
            window.set_status(u"중지했습니다")
        elif code == 1:
            window.log_line(u"===== 단계 실패로 중단 (exit 1) =====", "err")
            window.set_status(u"실패로 중단 - 로그에서 실패한 노드를 확인하세요")
        else:
            window.log_line(u"===== 종료 코드 %s =====" % code, "err")
            window.set_status(u"오류 (exit %s)" % code)
        self._close_runlog(code, cancelled)
        self.job = None
        self._set_running(False)
        self.refresh_resume_button()
        self._notify_done(code, cancelled)

    def _notify_done(self, code, cancelled):
        """매크로가 끝났다고 Windows 알림으로 알린다.

        긴 매크로는 사용자가 다른 창을 보는 동안 돈다. 알림이 실패해도 실행
        결과 처리에는 영향을 주지 않는다.
        """
        window = self.window
        if not window.config.get("notify_on_done", True):
            return False
        document = window.document
        name = (document.macro.data.get("name")
                or os.path.basename(document.macro.folder or u"") or u"매크로")
        if cancelled:
            result = u"중지했습니다"
        elif code == 0:
            result = u"정상 종료"
        elif code == 1:
            result = u"단계 실패로 중단"
        else:
            result = u"오류 (종료 코드 %s)" % code
        try:
            self.notify(u"OculiX 매크로 — %s" % name, result,
                        on_error=lambda text: window.log_line(text, "err"))
        except Exception as exc:
            window.log_line(u"알림을 띄우지 못했습니다: %s" % exc, "err")
        return True

    # ----------------------------------------------------------- 실행 로그

    def _open_runlog(self, start_node=None, start_label=None):
        """이번 실행을 기록할 파일을 연다. 열지 못해도 실행은 계속한다."""
        window = self.window
        self.runlog = None
        try:
            self.runlog = runlog.start(
                window.document.path,
                macro_name=window.document.macro.data.get("name"),
                start_node=start_node, start_label=start_label)
        except Exception as exc:
            window.log_line(u"실행 로그 파일을 열지 못했습니다: %s" % exc, "err")

    def _close_runlog(self, code, cancelled):
        """실행 결과를 적고 로그 파일을 닫는다. 경로를 패널에 알려 준다."""
        if not self.runlog:
            return
        path = self.runlog.path
        self.runlog.finish(code, cancelled)
        self.runlog = None
        self.window.log_line(u"===== 로그 저장: %s =====" % path, "info")

    def write_log(self, text):
        """실행 중이면 파일에도 같은 줄을 남긴다."""
        if self.runlog is not None:
            self.runlog.line(text)

    # ------------------------------------------------------------------ 종료

    def confirm_close(self):
        """편집기를 닫아도 되는가. 실행 중이면 중지할지 묻는다."""
        if self.is_running():
            if not self.window.ask_yes_no(u"실행 중",
                                          u"실행 중입니다. 중지하고 닫을까요?"):
                return False
            self.job.stop()
        return True

    def shutdown(self):
        """편집기를 닫는다. 단축키를 풀고 열린 로그를 마무리한다."""
        self._stop_hotkey()
        if self.runlog:
            self.runlog.abort(u"편집기를 닫음")
            self.runlog = None
