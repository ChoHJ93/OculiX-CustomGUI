# -*- coding: utf-8 -*-
"""패널 도킹 - 창을 끌어서 위치를 바꾼다.

영역은 네 개다.

    ┌──────┬────────────┬──────┐
    │ left │   center   │ right│
    ├──────┴────────────┴──────┤
    │          bottom          │
    └──────────────────────────┘

한 영역에 여러 패널이 오면 세로로 쌓인다.
패널 제목줄을 끌어서 다른 영역에 놓으면 옮겨진다. 놓는 높이에 따라 그 영역의
패널 사이에 끼워진다. 제목줄의 ✕ 로 숨기고 [보기] 메뉴에서 다시 보이게 한다.

숨긴 패널도 **짓기는 한다** (화면에 붙이지 않을 뿐). 앱이 패널 안의 위젯을
여기저기서 참조하는데, 숨겼다고 위젯이 없어지면 그 모든 자리가 깨진다.

**tkinter는 위젯의 부모를 바꿀 수 없다.** 그래서 레이아웃이 바뀌면 패널 내용을
다시 짓는다. 유지해야 하는 상태(로그 내용, 캔버스 확대율 등)는 각 패널이
`save_state` / `restore_state` 로 넘긴다.
"""

import tkinter as tk
from tkinter import ttk

import theme


AREAS = ("left", "center", "right", "bottom")
AREA_LABELS = {
    "left": u"왼쪽",
    "center": u"가운데",
    "right": u"오른쪽",
    "bottom": u"아래",
}

# 영역의 기본 몫 (가운데 줄의 폭에서 / 아래 영역은 전체 높이에서)
AREA_SHARE = {"left": 0.21, "center": 0.52, "right": 0.27, "bottom": 0.26}
MIN_SHARE = 0.03

# 분할선을 끌다가 이만큼 멈춰 있으면 그 자리로 패널을 다시 배치한다.
SASH_SETTLE_MS = 120
SASH_GUIDE_PX = 3


class DockPanel(object):

    def __init__(self, key, title, factory, save_state=None, restore_state=None,
                 min_width=140, min_height=90, closable=True):
        self.key = key
        self.closable = closable            # 숨길 수 있는 패널인가
        self.title = title
        self.factory = factory              # factory(parent_frame) -> None
        self.save_state = save_state        # () -> dict
        self.restore_state = restore_state  # (dict) -> None
        self.min_width = min_width
        self.min_height = min_height
        self.header = None


class DockManager(object):

    def __init__(self, master, on_change=None, on_before_rebuild=None):
        self.master = master
        self.on_change = on_change
        # 다시 짓기 직전에 호출된다. 앱이 갖고 있는 위젯 참조를 비우는 자리다.
        # 비우지 않으면 파괴된 위젯을 건드려 TclError 가 난다.
        self.on_before_rebuild = on_before_rebuild
        self.panels = {}
        self.order = []
        self.layout = dict((area, []) for area in AREAS)
        # 숨긴 패널. layout 에서는 빼지 않는다 - 다시 보일 때 제자리로 온다.
        self.hidden = []
        # 패널이 자기 영역에서 차지하던 몫, 영역이 차지하던 몫. 숨기거나 순서를
        # 바꿔 다시 지을 때 이 값으로 분할선을 놓아 크기를 유지한다.
        self._share = {}
        self._area_share = {}
        self._built = {}                    # 지금 화면에 지어진 영역 -> 패널들
        self._drop_guide = None
        self._area_frames = {}
        self._area_panes = {}
        self._drag = None
        self._ghost = None
        self._highlight = None
        self._building = False
        self._sash = None                   # 끌고 있는 분할선의 상태

        self.outer = ttk.PanedWindow(master, orient="vertical")
        self.outer.pack(fill="both", expand=True)
        self._bind_sash(self.outer, horizontal=False)
        self.top_row = None
        self.bottom_pane = None

    # ------------------------------------------------------------------ 등록

    def register(self, key, title, factory, save_state=None, restore_state=None,
                 closable=True):
        panel = DockPanel(key, title, factory, save_state, restore_state,
                          closable=closable)
        self.panels[key] = panel
        self.order.append(key)
        return panel

    # ------------------------------------------------------------------ 상태

    def default_layout(self):
        return {
            "left": ["library", "submacros", "project"],
            "center": ["graph"],
            "right": ["variables", "properties"],
            "bottom": ["log"],
        }

    def default_ratios(self):
        """기본 배치일 때의 분할 비율. 노드 그래프가 가장 넓고 로그가 늘 보인다.

        패널을 옮겨 영역의 패널 수가 달라졌으면 그 영역은 고르게 나눈다.
        """
        ratios = {"outer": [0.74], "top": [0.21, 0.73]}
        if self.layout == self.default_layout():
            # 라이브러리 22% / 하위 매크로 34% / 프로젝트 44%. 예전 값(27/20/53)은
            # 하위 매크로 패널이 목록 두 줄만 남고 버튼이 전부 가려졌다.
            ratios["left"] = [0.22, 0.56]
            # 변수 40% / 속성 60%. 변수 패널은 구역이 여럿이라 이만큼은 있어야
            # 구역 머리가 다 보이고, 속성 패널은 칸이 많아 더 넓어야 한다.
            ratios["right"] = [0.4]
        return ratios

    def get_layout(self):
        """저장할 레이아웃 정보."""
        data = {"areas": dict((a, list(self.layout[a])) for a in AREAS)}
        sashes = {}
        ratios = {}
        try:
            def grab(key, pane, horizontal):
                if pane is None:
                    return
                count = len(pane.panes()) - 1
                if count <= 0:
                    return
                values = [pane.sashpos(i) for i in range(count)]
                # 창이 그려지기 전이면 전부 0 으로 읽힌다. 그런 값을 저장하면
                # 다음 실행 때 패널이 다 접힌 채로 뜬다. 그러면 저장하지 않는다.
                if any(v > 1 for v in values):
                    sashes[key] = values
                    limit = pane.winfo_width() if horizontal \
                        else pane.winfo_height()
                    if limit > 1:
                        ratios[key] = [round(float(v) / limit, 4)
                                       for v in values]

            grab("outer", self.outer, False)
            grab("top", self.top_row, True)
            for area, pane in self._area_panes.items():
                grab(area, pane, False)
        except tk.TclError:
            pass
        data["sashes"] = sashes
        # 비율도 함께 적는다. 픽셀만 있으면 창 크기가 달라졌을 때 오른쪽·아래
        # 패널이 구석으로 밀리고, 그 상태가 다시 저장돼 굳어 버린다.
        data["ratios"] = ratios
        # 새 필드. 예전 편집기는 모르고 지나간다 (숨긴 패널이 다시 보일 뿐이다).
        data["hidden"] = list(self.hidden)
        self._capture()
        data["shares"] = dict((k, round(v, 4)) for k, v in self._share.items())
        return data

    def set_layout(self, data):
        """저장해 둔 레이아웃을 적용. 모르는 패널 이름은 버린다."""
        areas = (data or {}).get("areas") or {}
        clean = dict((a, []) for a in AREAS)
        placed = set()
        for area in AREAS:
            for key in areas.get(area) or []:
                if key in self.panels and key not in placed:
                    clean[area].append(key)
                    placed.add(key)
        # 저장본에 없던 패널은 기본 위치로
        # (새로 생긴 패널이 여기 해당한다. 기본 배치에서 바로 아래 있던 패널이
        # 같은 영역에 있으면 그 위에 끼운다 - 맨 아래에 붙이면 자리가 달라진다.)
        defaults = self.default_layout()
        for area in AREAS:
            order = defaults[area]
            for position, key in enumerate(order):
                if key in self.panels and key not in placed:
                    below = [k for k in order[position + 1:] if k in clean[area]]
                    if below:
                        clean[area].insert(clean[area].index(below[0]), key)
                    else:
                        clean[area].append(key)
                    placed.add(key)
        self.layout = clean
        self.hidden = []
        for key in (data or {}).get("hidden") or []:
            if key in self.panels and self.panels[key].closable \
                    and key not in self.hidden:
                self.hidden.append(key)
        shares = (data or {}).get("shares")
        self._share = {}
        if isinstance(shares, dict):
            for key in shares:
                try:
                    if key in self.panels:
                        self._share[key] = max(MIN_SHARE, float(shares[key]))
                except (TypeError, ValueError):
                    pass
        sashes = (data or {}).get("sashes")
        ratios = (data or {}).get("ratios")
        if not sashes and not ratios:
            # 저장된 배치가 없다 (처음 실행). 그대로 두면 왼쪽 패널들의 요구
            # 높이에 밀려 실행 로그가 제목줄만 남는다.
            ratios = self.default_ratios()
        self.rebuild(sashes=sashes, ratios=ratios)

    # ------------------------------------------------------------------ 구축

    def rebuild(self, sashes=None, ratios=None):
        if self._building:
            return
        self._building = True
        keep = not sashes and not ratios
        if keep:
            # 분할선 위치를 따로 받지 않았다 (옮기기, 숨기기, 순서 바꾸기).
            # 지금 크기를 재 뒀다가 다시 지은 뒤 그 몫대로 놓는다.
            self._capture()
        try:
            states = {}
            for key, panel in self.panels.items():
                if panel.save_state:
                    try:
                        states[key] = panel.save_state()
                    except Exception:
                        states[key] = None

            if self.on_before_rebuild:
                self.on_before_rebuild()
            self._sash_cancel()

            for child in self.outer.panes():
                self.outer.forget(child)
            for widget in self.outer.winfo_children():
                widget.destroy()
            self._area_frames.clear()
            self._area_panes.clear()

            self.top_row = ttk.PanedWindow(self.outer, orient="horizontal")
            self._bind_sash(self.top_row, horizontal=True)
            self._built = dict((a, self.visible(a)) for a in AREAS
                               if self.visible(a))
            has_top = any(a in self._built for a in ("left", "center", "right"))
            if has_top:
                self.outer.add(self.top_row, weight=4)

            weights = {"left": 1, "center": 4, "right": 2}
            for area in ("left", "center", "right"):
                if area not in self._built:
                    continue
                pane = ttk.PanedWindow(self.top_row, orient="vertical")
                self._bind_sash(pane, horizontal=False)
                self.top_row.add(pane, weight=weights[area])
                self._area_panes[area] = pane
                self._fill_area(area, pane)

            if "bottom" in self._built:
                pane = ttk.PanedWindow(self.outer, orient="vertical")
                self._bind_sash(pane, horizontal=False)
                self.outer.add(pane, weight=1)
                self._area_panes["bottom"] = pane
                self._fill_area("bottom", pane)

            # 숨긴 패널은 화면에 붙이지 않는 틀 안에 짓는다 (모듈 설명 참고)
            attic = ttk.Frame(self.outer)
            for key in self.order:
                if key in self.hidden:
                    self._build_panel(key, attic)

            if keep:
                ratios = self._ratios_from_shares()

            for key, panel in self.panels.items():
                if panel.restore_state and key in states and states[key] is not None:
                    try:
                        panel.restore_state(states[key])
                    except Exception:
                        pass

            if sashes or ratios:
                self.master.after(
                    60, lambda: self._apply_sashes(sashes, ratios=ratios))
        finally:
            self._building = False
        if self.on_change:
            self.on_change()

    def visible(self, area):
        """그 영역에서 지금 보이는 패널들 (위에서 아래 순서)."""
        return [k for k in self.layout[area] if k not in self.hidden]

    def _fill_area(self, area, pane):
        for key in self._built[area]:
            holder = ttk.Frame(pane)
            pane.add(holder, weight=1)
            self._build_panel(key, holder)
            self._area_frames[key] = holder

    def _build_panel(self, key, holder):
        panel = self.panels[key]
        bar = tk.Frame(holder, bg=theme.BG_DARK, bd=0, highlightthickness=0)
        bar.pack(fill="x")
        header = tk.Label(bar, text=panel.title, anchor="w",
                          bg=theme.BG_DARK, fg=theme.FG_DIM,
                          font=theme.FONT_BOLD, padx=8, pady=5,
                          cursor="fleur")
        panel.header = header
        if panel.closable:
            close = tk.Label(bar, text=u"✕", bg=theme.BG_DARK, fg=theme.FG_DIM,
                             font=theme.FONT, padx=8, pady=5, cursor="hand2")
            close.pack(side="right")
            close.bind("<Button-1>", lambda e, k=key: self.hide_panel(k))
            close.bind("<Enter>", lambda e, w=close: w.configure(fg="#ffffff"))
            close.bind("<Leave>",
                       lambda e, w=close: w.configure(fg=theme.FG_DIM))
            try:
                import widgets
                widgets.tip(close, u"이 패널을 숨깁니다. [보기] 메뉴에서 다시 "
                                   u"보이게 할 수 있습니다.")
            except Exception:
                pass
            panel.close_button = close
        header.pack(side="left", fill="x", expand=True)
        for widget in (header, bar):
            widget.bind("<ButtonPress-1>",
                        lambda e, k=key: self._drag_start(e, k))
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<ButtonRelease-1>", self._drag_end)
            widget.bind("<Button-3>", lambda e, k=key: self._header_menu(e, k))

        body = ttk.Frame(holder)
        body.pack(fill="both", expand=True)
        panel.factory(body)

    # ------------------------------------------------------------ 크기 유지

    @staticmethod
    def _spans(pane, count, horizontal):
        """분할 창 안의 칸마다 차지한 몫. 아직 그려지기 전이면 None."""
        total = pane.winfo_width() if horizontal else pane.winfo_height()
        if total <= 1 or count <= 0:
            return None
        edges = [0] + [pane.sashpos(i) for i in range(count - 1)] + [total]
        if any(b < a for a, b in zip(edges, edges[1:])):
            return None
        return [max(MIN_SHARE, (b - a) / float(total))
                for a, b in zip(edges, edges[1:])]

    def _capture(self):
        """지금 화면의 크기를 몫으로 기억한다. 그려지기 전이면 아무것도 안 한다."""
        try:
            for area, pane in self._area_panes.items():
                keys = self._built.get(area) or []
                spans = self._spans(pane, len(keys), False)
                for key, span in zip(keys, spans or []):
                    self._share[key] = span
            columns = [a for a in ("left", "center", "right")
                       if a in self._area_panes]
            if self.top_row is not None and columns:
                spans = self._spans(self.top_row, len(columns), True)
                for area, span in zip(columns, spans or []):
                    self._area_share[area] = span
            if "bottom" in self._area_panes and columns:
                spans = self._spans(self.outer, 2, False)
                if spans:
                    self._area_share["bottom"] = spans[1]
        except tk.TclError:
            pass

    @staticmethod
    def _cuts(weights):
        """몫 목록을 분할선 위치(0~1)로. 합이 1 이 되게 맞춘다."""
        total = float(sum(weights)) or 1.0
        cuts = []
        run = 0.0
        for weight in weights[:-1]:
            run += weight / total
            cuts.append(round(run, 4))
        return cuts

    def _ratios_from_shares(self):
        """기억해 둔 몫으로 분할 비율을 만든다.

        숨긴 패널의 몫은 남은 패널들이 지금 비율대로 나눠 갖고, 다시 보이면
        기억해 둔 몫을 되찾는다.
        """
        ratios = {}
        for area, keys in self._built.items():
            if len(keys) > 1:
                even = 1.0 / len(keys)
                ratios[area] = self._cuts(
                    [self._share.get(k, even) for k in keys])
        columns = [a for a in ("left", "center", "right") if a in self._built]
        if len(columns) > 1:
            ratios["top"] = self._cuts(
                [self._area_share.get(a, AREA_SHARE[a]) for a in columns])
        if "bottom" in self._built and columns:
            ratios["outer"] = [round(1.0 - self._area_share.get(
                "bottom", AREA_SHARE["bottom"]), 4)]
        return ratios

    def _panes_ready(self):
        """분할선을 놓을 수 있을 만큼 창이 실제로 그려졌는가.

        창이 아직 배치되기 전에는 폭/높이가 1 이하다. 그 상태에서 sashpos 를
        부르면 값이 0 으로 잘려 모든 패널이 접혀 버린다 - 레이아웃이 초기화된
        것처럼 보이는 원인이었다.
        """
        panes = [self.outer, self.top_row] + list(self._area_panes.values())
        for pane in panes:
            if pane is None:
                continue
            try:
                if pane.winfo_width() <= 1 or pane.winfo_height() <= 1:
                    return False
            except tk.TclError:
                return False
        return True

    def _apply_sashes(self, sashes, attempt=0, ratios=None):
        sashes = sashes or {}
        ratios = ratios or {}
        if not sashes and not ratios:
            return
        if not self._panes_ready():
            if attempt < 60:        # 최대 3초 정도 기다린다
                self.master.after(
                    50, lambda: self._apply_sashes(sashes, attempt + 1, ratios))
            return

        def place(key, pane, horizontal):
            if pane is None:
                return
            try:
                limit = pane.winfo_width() if horizontal else pane.winfo_height()
                # 비율이 있으면 그쪽이 우선이다. 창 크기가 달라져도 배치가 유지된다.
                # 비율이 없는 예전 설정 파일은 픽셀 값을 그대로 쓴다.
                if ratios.get(key):
                    values = [float(r) * limit for r in ratios[key]]
                else:
                    values = sashes.get(key)
                if not values:
                    return
                count = len(pane.panes()) - 1
                for index, value in enumerate(values):
                    if index >= count:
                        break
                    # 창이 저장 당시보다 작아졌을 수 있다. 범위 안으로 당겨 준다.
                    value = max(24, min(int(value), max(24, limit - 24)))
                    pane.sashpos(index, value)
            except (tk.TclError, TypeError, ValueError):
                pass

        place("outer", self.outer, horizontal=False)
        place("top", self.top_row, horizontal=True)
        for area, pane in self._area_panes.items():
            place(area, pane, horizontal=False)

    # -------------------------------------------------------------- 분할선 끌기
    #
    # ttk.PanedWindow 는 마우스가 한 칸 움직일 때마다 안의 위젯을 전부 다시
    # 배치한다. 위젯이 100개를 넘으면 한 번에 0.1~0.25초가 걸려서(실측) 움직임
    # 이벤트가 쌓이고 분할선이 커서를 한참 뒤에서 따라온다.
    # 그래서 끄는 동안에는 가는 안내선만 옮기고, 잠깐 멈추거나 놓을 때 배치한다.

    def _bind_sash(self, pane, horizontal):
        pane.bind("<ButtonPress-1>",
                  lambda e, p=pane, h=horizontal: self._sash_press(e, p, h))
        pane.bind("<B1-Motion>", self._sash_motion)
        pane.bind("<ButtonRelease-1>", self._sash_release)

    def _sash_press(self, event, pane, horizontal):
        try:
            index = pane.tk.call(pane, "identify", "sash", event.x, event.y)
        except tk.TclError:
            return None
        if index == "" or index is None:
            return None                     # 분할선이 아닌 곳을 눌렀다
        self._sash_begin(pane, int(index), horizontal,
                         event.x if horizontal else event.y)
        return "break"                      # ttk 의 즉시 배치 동작을 막는다

    def _sash_begin(self, pane, index, horizontal, coord):
        self._sash_cancel()
        start = pane.sashpos(index)
        self._sash = {"pane": pane, "index": index, "horizontal": horizontal,
                      "offset": coord - start, "pos": start, "applied": start,
                      "guide": None, "timer": None}

    def _sash_range(self, state):
        """이 분할선이 움직일 수 있는 범위. 양옆 분할선을 넘지 않는다."""
        pane = state["pane"]
        index = state["index"]
        limit = pane.winfo_width() if state["horizontal"] else pane.winfo_height()
        count = len(pane.panes()) - 1
        low = pane.sashpos(index - 1) if index > 0 else 0
        high = pane.sashpos(index + 1) if index + 1 < count else limit
        return low, max(low, high)

    def _sash_motion(self, event):
        state = self._sash
        if not state:
            return None
        coord = event.x if state["horizontal"] else event.y
        try:
            low, high = self._sash_range(state)
            pos = max(low, min(int(coord - state["offset"]), high))
            if pos != state["pos"]:
                state["pos"] = pos
                self._sash_show_guide(state)
        except tk.TclError:
            self._sash_cancel()
            return "break"
        if state["timer"] is not None:
            self.master.after_cancel(state["timer"])
        state["timer"] = self.master.after(SASH_SETTLE_MS, self._sash_settle)
        return "break"

    def _sash_show_guide(self, state):
        guide = state["guide"]
        if guide is None:
            guide = tk.Frame(state["pane"], bg=theme.ACCENT, bd=0,
                             highlightthickness=0)
            state["guide"] = guide
        if state["horizontal"]:
            guide.place(x=state["pos"], y=0, width=SASH_GUIDE_PX, relheight=1)
        else:
            guide.place(x=0, y=state["pos"], height=SASH_GUIDE_PX, relwidth=1)
        guide.lift()

    def _sash_apply(self, state):
        if state["pos"] == state["applied"]:
            return
        try:
            state["pane"].sashpos(state["index"], state["pos"])
            state["applied"] = state["pos"]
        except tk.TclError:
            pass

    def _sash_settle(self):
        """끌다가 멈췄다. 그 자리로 한 번 배치해 결과를 보여 준다."""
        state = self._sash
        if not state:
            return
        state["timer"] = None
        self._sash_apply(state)

    def _sash_release(self, event):
        state = self._sash
        if not state:
            return None
        self._sash_apply(state)
        self._sash_cancel()
        return None                         # ttk 가 누름 상태·커서를 정리하게 둔다

    def _sash_cancel(self):
        state = self._sash
        self._sash = None
        if not state:
            return
        if state["timer"] is not None:
            try:
                self.master.after_cancel(state["timer"])
            except tk.TclError:
                pass
        if state["guide"] is not None:
            try:
                state["guide"].destroy()
            except tk.TclError:
                pass

    # ------------------------------------------------------------------ 이동

    def _area_at(self, x_root, y_root):
        """화면 좌표가 어느 영역 위인지."""
        for area, pane in self._area_panes.items():
            try:
                px = pane.winfo_rootx()
                py = pane.winfo_rooty()
                pw = pane.winfo_width()
                ph = pane.winfo_height()
            except tk.TclError:
                continue
            if px <= x_root < px + pw and py <= y_root < py + ph:
                return area
        # 빈 영역도 놓을 수 있게 창 가장자리로 판정
        try:
            rx = self.master.winfo_rootx()
            ry = self.master.winfo_rooty()
            rw = self.master.winfo_width()
            rh = self.master.winfo_height()
        except tk.TclError:
            return None
        if not (rx <= x_root < rx + rw and ry <= y_root < ry + rh):
            return None
        if y_root > ry + rh * 0.78:
            return "bottom"
        if x_root < rx + rw * 0.22:
            return "left"
        if x_root > rx + rw * 0.78:
            return "right"
        return "center"

    def _drag_start(self, event, key):
        self._drag = {"key": key, "moved": False}

    def _drag_move(self, event):
        if not self._drag:
            return
        if not self._drag["moved"]:
            self._drag["moved"] = True
            panel = self.panels[self._drag["key"]]
            self._ghost = tk.Toplevel(self.master)
            self._ghost.overrideredirect(True)
            self._ghost.attributes("-topmost", True)
            self._ghost.attributes("-alpha", 0.9)
            self._ghost_label = tk.Label(
                self._ghost, text=panel.title, bg=theme.ACCENT_DARK,
                fg="#ffffff", font=theme.FONT_BOLD, padx=10, pady=5)
            self._ghost_label.pack()
        area = self._area_at(event.x_root, event.y_root)
        panel = self.panels[self._drag["key"]]
        if area:
            self._ghost_label.configure(
                text=u"%s  →  %s" % (panel.title, AREA_LABELS[area]),
                bg=theme.ACCENT_DARK)
        else:
            self._ghost_label.configure(text=u"%s  (창 밖)" % panel.title,
                                        bg="#6b3030")
        self._show_drop_guide(area, self._drop_index(area, event.y_root))
        self._ghost.geometry("+%d+%d" % (event.x_root + 14, event.y_root + 14))

    def _drag_end(self, event):
        drag = self._drag
        self._drag = None
        if self._ghost is not None:
            self._ghost.destroy()
            self._ghost = None
        self._show_drop_guide(None, None)
        if not drag or not drag["moved"]:
            return
        area = self._area_at(event.x_root, event.y_root)
        if area:
            self.move_panel(drag["key"], area,
                            self._drop_index(area, event.y_root))

    def _drop_index(self, area, y_root):
        """그 영역에 놓으면 보이는 패널 가운데 몇 번째 자리에 끼는가.

        패널의 위쪽 절반에 놓으면 그 패널 앞, 아래쪽 절반이면 뒤다.
        """
        if not area or area not in self._built:
            return None
        index = 0
        for key in self._built[area]:
            holder = self._area_frames.get(key)
            try:
                middle = holder.winfo_rooty() + holder.winfo_height() / 2.0
            except (tk.TclError, AttributeError):
                return None
            if y_root > middle:
                index += 1
        return index

    def _show_drop_guide(self, area, index):
        """놓일 자리를 가로선으로 보여 준다. area 가 None 이면 지운다."""
        guide = self._drop_guide
        if guide is not None:
            try:
                guide.destroy()
            except tk.TclError:
                pass
            self._drop_guide = None
        pane = self._area_panes.get(area) if area else None
        if pane is None or index is None:
            return
        keys = self._built.get(area) or []
        try:
            if index < len(keys):
                y = self._area_frames[keys[index]].winfo_y()
            else:
                y = pane.winfo_height() - SASH_GUIDE_PX
            guide = tk.Frame(pane, bg=theme.ACCENT, bd=0, highlightthickness=0)
            guide.place(x=0, y=max(0, y - 1), height=SASH_GUIDE_PX, relwidth=1)
            guide.lift()
            self._drop_guide = guide
        except (tk.TclError, KeyError):
            pass

    def move_panel(self, key, area, index=None):
        """패널을 그 영역으로 옮긴다.

        `index` 는 그 영역에서 **보이는** 패널들 사이의 자리 (옮기는 패널 자신은
        빼고 센다). 주지 않으면 다른 영역으로 갈 때 맨 아래에 붙고, 같은
        영역이면 아무 일도 없다.
        """
        if area not in AREAS or key not in self.panels:
            return
        current = self.area_of(key)
        if current == area and index is None:
            return
        before = list(self.layout[area])
        if index is not None and current == area:
            # 자기 자신 위에 놓은 경우를 가려낸다: 제자리면 순서가 그대로다
            place = self.visible(area).index(key) if key in self.visible(area) \
                else None
            if place is not None and index > place:
                index -= 1
        others = [k for k in self.visible(area) if k != key]
        anchor = others[index] if index is not None and index < len(others) \
            else None
        if current:
            self.layout[current].remove(key)
        if anchor is None:
            self.layout[area].append(key)
        else:
            self.layout[area].insert(self.layout[area].index(anchor), key)
        if current == area and self.layout[area] == before:
            return
        if key in self.hidden:
            self.hidden.remove(key)
        self.rebuild()

    def shift_panel(self, key, delta):
        """같은 영역 안에서 한 칸 위(-1) / 아래(+1)로."""
        area = self.area_of(key)
        if not area or key in self.hidden:
            return False
        shown = self.visible(area)
        place = shown.index(key)
        target = place + delta
        if target < 0 or target >= len(shown):
            return False
        other = shown[target]
        items = self.layout[area]
        a, b = items.index(key), items.index(other)
        items[a], items[b] = items[b], items[a]
        self.rebuild()
        return True

    # ----------------------------------------------------------- 숨기기 / 보이기

    def is_hidden(self, key):
        return key in self.hidden

    def hide_panel(self, key):
        panel = self.panels.get(key)
        if panel is None or not panel.closable or key in self.hidden:
            return False
        self.hidden.append(key)
        self.rebuild()
        return True

    def show_panel(self, key):
        if key not in self.hidden:
            return False
        self.hidden.remove(key)
        self.rebuild()
        return True

    def set_hidden(self, key, hidden):
        return self.hide_panel(key) if hidden else self.show_panel(key)

    def area_of(self, key):
        for area in AREAS:
            if key in self.layout[area]:
                return area
        return None

    def _header_menu(self, event, key):
        menu = tk.Menu(self.master, tearoff=0)
        theme.style_menu(menu)
        current = self.area_of(key)
        for area in AREAS:
            label = u"%s 으로 보내기" % AREA_LABELS[area]
            if area == current:
                menu.add_command(label=u"● %s (현재)" % AREA_LABELS[area],
                                 state="disabled")
            else:
                menu.add_command(label=label,
                                 command=lambda a=area, k=key: self.move_panel(k, a))
        shown = self.visible(current) if current else []
        place = shown.index(key) if key in shown else -1
        menu.add_separator()
        menu.add_command(label=u"위로", state="normal" if place > 0 else "disabled",
                         command=lambda k=key: self.shift_panel(k, -1))
        menu.add_command(label=u"아래로",
                         state="normal" if 0 <= place < len(shown) - 1
                         else "disabled",
                         command=lambda k=key: self.shift_panel(k, 1))
        if self.panels[key].closable:
            menu.add_separator()
            menu.add_command(label=u"숨기기",
                             command=lambda k=key: self.hide_panel(k))
        menu.tk_popup(event.x_root, event.y_root)

    def reset(self):
        self.layout = self.default_layout()
        self.hidden = []
        self._share = {}
        self._area_share = {}
        self.rebuild(ratios=self.default_ratios())
