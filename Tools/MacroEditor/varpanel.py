# -*- coding: utf-8 -*-
"""변수 패널 - 지금 열린 매크로가 선언한 값의 목록.

UE 블루프린트의 `My Blueprint` 변수 목록에 해당한다. 구역마다 선언을 줄로
보여 주고, 줄을 고르면 속성 패널이 그 선언을 고치는 칸으로 바뀐다.

여기는 **보여 주는 것과 고르는 것** 만 한다. 선언을 실제로 고치는 일
(추가·삭제·이름 바꾸기와 그 전파)은 편집기(`macro_editor`)의 `*_decl`
메서드가 한다 - 다른 파일을 고치고 저장을 묻는 절차가 거기 있기 때문이다.
"""
from __future__ import unicode_literals

import tkinter as tk
from tkinter import ttk

import graph_model
import theme

# 패널에 보이는 구역과 그 순서. 단계가 올라가면 여기에 더한다.
SECTIONS = (graph_model.VARIABLES, graph_model.PARAMS, graph_model.OUTPUTS,
            graph_model.LOCALS)

SECTION_HINTS = {
    graph_model.VARIABLES: u"실행하는 동안 가족이 함께 쓰는 값",
    graph_model.PARAMS: u"이 매크로를 호출할 때 받는 값",
    graph_model.OUTPUTS: u"호출한 쪽에 돌려주는 값",
    graph_model.LOCALS: u"이 매크로가 한 번 도는 동안만",
}

# 값을 넣을 수 있는 구역. 이 구역의 줄은 캔버스로 끌어 값 넣기 노드를 만든다.
WRITABLE = (graph_model.VARIABLES, graph_model.LOCALS)
# 값을 읽을 수 있는 구역. 캔버스로 끌면 값 읽기 노드가 된다 (출력은 읽는 이름이 아니다).
READABLE = WRITABLE + (graph_model.PARAMS,)


def value_text(value):
    """선언의 기본값을 한 줄 글자로."""
    if value is True:
        return u"참"
    if value is False:
        return u"거짓"
    if value is None:
        return u""
    return u"%s" % (value,)


class VariablePanel(object):

    def __init__(self, app, parent):
        self.app = app
        self.rows = {}              # (구역, 번호) -> 줄 위젯
        self.readonly_rows = []     # 부모의 변수 (하위 매크로를 열었을 때)
        self.parent_button = None
        self.add_buttons = {}       # 구역 -> [+] 버튼
        self.frame = ttk.Frame(parent)
        self.frame.pack(fill="both", expand=True)

        bar = ttk.Frame(self.frame)
        bar.pack(side="bottom", fill="x", pady=(4, 0))
        for column in range(3):
            bar.columnconfigure(column, weight=1, uniform="varpanel")
        self.up_button = ttk.Button(bar, text=u"▲ 위로",
                                    command=lambda: self._move(-1))
        self.up_button.grid(row=0, column=0, sticky="ew", padx=(0, 1))
        self.down_button = ttk.Button(bar, text=u"▼ 아래로",
                                      command=lambda: self._move(1))
        self.down_button.grid(row=0, column=1, sticky="ew", padx=1)
        self.delete_button = ttk.Button(bar, text=u"삭제", command=self._remove)
        self.delete_button.grid(row=0, column=2, sticky="ew", padx=(1, 0))

        canvas = tk.Canvas(self.frame, highlightthickness=0, height=60)
        theme.style_canvas(canvas, theme.BG)
        scroll = ttk.Scrollbar(self.frame, orient="vertical",
                               command=canvas.yview)
        self.body = tk.Frame(canvas, bg=theme.BG)
        self.body.bind("<Configure>", lambda e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        window = canvas.create_window((0, 0), window=self.body, anchor="nw")
        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfig(window, width=e.width))
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.canvas = canvas
        for widget in (canvas, self.body):
            widget.bind("<MouseWheel>", self._on_wheel)
        self.refresh()

    def _on_wheel(self, event):
        # 목록이 패널보다 짧으면 굴리지 않는다 (빈 곳으로 밀려 올라간다)
        if self.body.winfo_height() > self.canvas.winfo_height():
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    # ------------------------------------------------------------ 그리기

    def refresh(self):
        try:
            children = self.body.winfo_children()
        except tk.TclError:
            return
        for child in children:
            child.destroy()
        self.rows = {}
        self.add_buttons = {}
        data = self.app.macro.data
        picked = self.app.decl_selection
        self.readonly_rows = []
        self.parent_button = None
        for key in SECTIONS:
            # 하위 매크로를 열었을 때의 "변수" 는 부모 파일의 것이다. 여기서
            # 고치면 열린 매크로 밖의 파일이 바뀌어 실행 취소가 닿지 않는다.
            # 그래서 보여 주기만 하고, 고치려면 부모를 열게 한다.
            borrowed = key == graph_model.VARIABLES and \
                self.app._family_state()[1]
            head = tk.Frame(self.body, bg=theme.BG)
            head.pack(fill="x", pady=(6, 1))
            tk.Label(head, text=graph_model.DECL_LABELS[key], bg=theme.BG,
                     fg=theme.FG, font=theme.FONT_BOLD).pack(side="left")
            if borrowed:
                button = ttk.Button(head, text=u"부모 열기", width=9,
                                    command=self.app.open_parent_macro)
                self.parent_button = button
                hint = u"부모 매크로의 것 (여기서는 보기만)"
                source = self.app._family_data() or {}
            else:
                button = ttk.Button(head, text=u"+ 추가", width=7,
                                    command=lambda k=key: self.app.add_decl(k))
                self.add_buttons[key] = button
                hint = SECTION_HINTS.get(key, u"")
                source = data
            button.pack(side="right")
            tk.Label(head, text=hint, bg=theme.BG, fg=theme.FG_FAINT,
                     font=theme.FONT).pack(side="left", padx=(6, 0))

            items = source.get(key)
            items = items if isinstance(items, list) else []
            shown = 0
            for index, decl in enumerate(items):
                if not isinstance(decl, dict):
                    continue
                if borrowed:
                    self.readonly_rows.append(self._row(key, None, decl, False))
                else:
                    self._row(key, index, decl, picked == (key, index))
                shown += 1
            if not shown:
                tk.Label(self.body, text=u"    (없음)", bg=theme.BG,
                         fg=theme.FG_FAINT, font=theme.FONT,
                         anchor="w").pack(fill="x")
        self.highlight()

    def highlight(self):
        """고른 줄만 다시 칠한다.

        줄을 다시 짓지 않는 이유: 누른 줄을 그 자리에서 부수면 더블클릭의
        두 번째 클릭이 새 위젯에 떨어져 더블클릭으로 읽히지 않는다.
        """
        picked = self.app.decl_selection
        for where, row in self.rows.items():
            on = where == picked
            back = theme.SELECT_BG if on else theme.BG
            try:
                row.configure(bg=back)
                for label in row.labels:
                    label.configure(bg=back)
                row.labels[1].configure(fg=theme.SELECT_FG if on else theme.FG)
            except tk.TclError:
                pass
        has = self.app.selected_decl() is not None
        for button in (self.up_button, self.down_button, self.delete_button):
            button.state(["!disabled"] if has else ["disabled"])

    def _row(self, key, index, decl, picked):
        back = theme.SELECT_BG if picked else theme.BG
        row = tk.Frame(self.body, bg=back)
        row.pack(fill="x")
        ptype = decl.get("type")
        swatch = tk.Frame(row, width=10, height=10,
                          bg=graph_model.data_type_color(ptype))
        swatch.pack(side="left", padx=(10, 6), pady=4)
        type_label = tk.Label(
            row, text=graph_model.PARAM_TYPE_LABELS.get(ptype, u"?"),
            bg=back, fg=theme.FG_DIM, font=theme.FONT, width=6, anchor="w")
        type_label.pack(side="left")
        name_label = tk.Label(row, text=decl.get("name") or u"(이름 없음)",
                              bg=back, fg=theme.SELECT_FG if picked else theme.FG,
                              font=theme.FONT, anchor="w")
        name_label.pack(side="left", fill="x", expand=True)
        default = u"" if "default" not in decl else value_text(decl["default"])
        value_label = tk.Label(row, text=default, bg=back, fg=theme.FG_DIM,
                               font=theme.FONT, anchor="e")
        value_label.pack(side="right", padx=(4, 8))
        row.texts = (type_label.cget("text"), name_label.cget("text"), default)
        row.swatch = swatch
        row.labels = (type_label, name_label, value_label)
        name = decl.get("name")
        draggable = key in READABLE and bool(name)
        writable = key in WRITABLE
        for widget in (row, swatch, type_label, name_label, value_label):
            if index is None:
                widget.bind("<Button-1>",
                            lambda _e, n=name, d=draggable: self._press_borrowed(n, d))
            else:
                widget.bind("<Button-1>",
                            lambda _e, k=key, i=index, n=name, d=draggable:
                            self._press(k, i, n, d))
                widget.bind("<Double-Button-1>",
                            lambda _e, k=key, i=index: self.app.focus_decl_name(k, i))
            widget.bind("<Button-3>",
                        lambda e, k=key, i=index, n=name, d=draggable,
                        w=writable: self._menu(e, k, i, n, d, w))
            if draggable:
                widget.bind("<B1-Motion>", self.app._on_library_drag)
                widget.bind("<ButtonRelease-1>", self.app._on_library_drop)
            widget.bind("<MouseWheel>", self._on_wheel)
        if index is not None:
            self.rows[(key, index)] = row
        return row

    def _press(self, key, index, name, draggable):
        self.app.select_decl(key, index)
        if draggable:
            self.app.begin_value_drag(name)

    def _press_borrowed(self, name, draggable):
        self.app.status.set(u"부모 매크로의 변수입니다. 고치려면 [부모 열기] 를 "
                            u"누르세요. 캔버스로 끌면 값 읽기 / 값 넣기 노드가 "
                            u"생깁니다.")
        if draggable:
            self.app.begin_value_drag(name)

    # ------------------------------------------------------------ 동작

    def _move(self, delta):
        picked = self.app.decl_selection
        if picked:
            self.app.move_decl(picked[0], picked[1], delta)

    def _remove(self):
        picked = self.app.decl_selection
        if picked:
            self.app.remove_decl(picked[0], picked[1])

    def _menu(self, event, key, index, name=None, draggable=False,
              writable=False):
        menu = tk.Menu(self.frame, tearoff=0)
        theme.style_menu(menu)
        if draggable:
            menu.add_command(label=u"값 읽기 노드 추가",
                             command=lambda: self.app.add_read_node(name))
        if draggable and writable:
            menu.add_command(label=u"값 넣기 노드 추가",
                             command=lambda: self.app.add_value_node(name))
        if index is None:
            menu.add_command(label=u"부모 매크로 열기",
                             command=self.app.open_parent_macro)
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()
            return
        self.app.select_decl(key, index)
        if draggable:
            menu.add_separator()
        menu.add_command(label=u"위로",
                         command=lambda: self.app.move_decl(key, index, -1))
        menu.add_command(label=u"아래로",
                         command=lambda: self.app.move_decl(key, index, 1))
        menu.add_separator()
        menu.add_command(label=u"삭제",
                         command=lambda: self.app.remove_decl(key, index))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
