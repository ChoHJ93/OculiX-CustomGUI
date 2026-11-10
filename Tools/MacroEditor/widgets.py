# -*- coding: utf-8 -*-
"""편집기 공용 위젯 - 툴팁, 다크 메뉴 막대, 검색 팔레트, 어두운 제목 표시줄.

tkinter 기본 위젯만으로는 안 되는 것들이다.

* Windows 의 메뉴 '막대' 는 OS 가 그려서 어둡게 칠할 수 없다. 그래서 창의
  menu 옵션을 쓰지 않고 `MenuBar` (버튼 줄)를 창 맨 위에 놓는다.
* 제목 표시줄은 DWM 속성으로만 어둡게 된다 (`dark_titlebar`).
* 노드 종류가 30개를 넘어서 계단식 메뉴로는 찾기 어렵다. `SearchPalette` 는
  이름 몇 글자로 고르게 해 준다.
"""

import tkinter as tk
from tkinter import ttk

import theme


# ------------------------------------------------------------------ 툴팁

class Tooltip(object):
    """위젯 위에 잠시 머물면 설명을 띄운다."""

    DELAY_MS = 450

    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self._job = None
        self._window = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None):
        self._cancel()
        if not self.text:
            return
        try:
            self._job = self.widget.after(self.DELAY_MS, self._show)
        except tk.TclError:
            self._job = None

    def _cancel(self):
        if self._job is not None:
            try:
                self.widget.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def _show(self):
        self._job = None
        if self._window is not None:
            return
        try:
            x = self.widget.winfo_rootx() + 8
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
            window = tk.Toplevel(self.widget)
            window.overrideredirect(True)
            window.attributes("-topmost", True)
            tk.Label(window, text=self.text, justify="left",
                     bg=theme.BG_LIGHTER, fg=theme.FG, font=theme.FONT,
                     padx=8, pady=5, wraplength=360,
                     highlightthickness=1,
                     highlightbackground=theme.BORDER).pack()
            window.geometry("+%d+%d" % (x, y))
            self._window = window
        except tk.TclError:
            self._window = None

    def _hide(self, _event=None):
        self._cancel()
        if self._window is not None:
            try:
                self._window.destroy()
            except tk.TclError:
                pass
            self._window = None


def tip(widget, text):
    """`widget` 에 툴팁을 단다. 위젯을 그대로 돌려줘서 이어 쓸 수 있다."""
    Tooltip(widget, text)
    return widget


# ----------------------------------------------------------- 제목 표시줄

def dark_titlebar(window):
    """창의 제목 표시줄을 어둡게 한다. 안 되는 Windows 버전이면 조용히 넘어간다.

    DWMWA_USE_IMMERSIVE_DARK_MODE 는 Windows 10 20H1 부터 20, 그 전 빌드는 19 다.
    """
    try:
        import ctypes
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        value = ctypes.c_int(1)
        for attribute in (20, 19):
            result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))
            if result == 0:
                return True
    except Exception:
        pass
    return False


# -------------------------------------------------------------- 메뉴 막대

class MenuBar(tk.Frame):
    """창 맨 위에 놓는 메뉴 막대. 테마 색을 그대로 따른다."""

    def __init__(self, master):
        tk.Frame.__init__(self, master, bg=theme.BG_DARK)
        self.buttons = {}
        self.menus = {}

    def add(self, label):
        """메뉴 하나를 추가하고, 채워 넣을 tk.Menu 를 돌려준다."""
        button = tk.Menubutton(
            self, text=label, font=theme.FONT,
            bg=theme.BG_DARK, fg=theme.FG,
            activebackground=theme.BG_LIGHTER, activeforeground=theme.FG,
            relief="flat", borderwidth=0, padx=10, pady=4,
            highlightthickness=0)
        menu = tk.Menu(button, tearoff=0)
        theme.style_menu(menu)
        button.configure(menu=menu)
        button.pack(side="left")
        self.buttons[label] = button
        self.menus[label] = menu
        return menu


# ------------------------------------------------------------ 검색 팔레트

def filter_items(items, query):
    """`query` 의 낱말이 전부 들어 있는 항목만 남긴다.

    items 는 [(제목, 보조 설명, 값)]. 띄어 쓴 낱말은 순서와 무관하게 모두
    들어 있어야 한다. 제목이 질의로 시작하는 항목을 앞에 둔다.
    """
    words = [w for w in (query or u"").lower().split() if w]
    if not words:
        return list(items)
    hits = []
    for index, item in enumerate(items):
        title = (item[0] or u"").lower()
        text = title + u" " + (item[1] or u"").lower()
        if all(word in text for word in words):
            rank = 0 if title.startswith(words[0]) else \
                (1 if words[0] in title else 2)
            hits.append((rank, index, item))
    hits.sort(key=lambda entry: (entry[0], entry[1]))
    return [item for _rank, _index, item in hits]


class SearchPalette(object):
    """글자를 쳐서 목록에서 하나 고르는 작은 창.

    Enter 나 클릭으로 고르면 `on_pick(값)` 을 부르고 닫힌다.
    Esc 를 누르거나 다른 곳을 누르면 그냥 닫힌다.
    """

    WIDTH = 380
    ROWS = 12

    def __init__(self, parent, items, on_pick, x_root=None, y_root=None,
                 hint=u"이름으로 검색"):
        self.items = list(items)
        self.shown = []
        self.on_pick = on_pick
        self._closed = False

        window = tk.Toplevel(parent)
        self.window = window
        window.overrideredirect(True)
        window.configure(bg=theme.BORDER)
        window.attributes("-topmost", True)

        frame = tk.Frame(window, bg=theme.BG_LIGHT)
        frame.pack(fill="both", expand=True, padx=1, pady=1)

        tk.Label(frame, text=hint, bg=theme.BG_LIGHT, fg=theme.FG_DIM,
                 font=theme.FONT, anchor="w").pack(fill="x", padx=8, pady=(6, 0))
        self.query = tk.StringVar()
        self.entry = ttk.Entry(frame, textvariable=self.query)
        self.entry.pack(fill="x", padx=8, pady=6)

        self.listbox = tk.Listbox(frame, height=self.ROWS, exportselection=False)
        theme.style_listbox(self.listbox)
        self.listbox.configure(background=theme.BG_DARK)
        self.listbox.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self.query.trace_add("write", lambda *_a: self.refresh())
        self.entry.bind("<Down>", lambda e: self._move(1))
        self.entry.bind("<Up>", lambda e: self._move(-1))
        self.entry.bind("<Return>", lambda e: self._confirm())
        self.entry.bind("<Escape>", lambda e: self.close())
        self.listbox.bind("<ButtonRelease-1>", lambda e: self._confirm())
        self.listbox.bind("<Return>", lambda e: self._confirm())
        self.listbox.bind("<Escape>", lambda e: self.close())
        window.bind("<FocusOut>", self._on_focus_out)

        self.refresh()
        self._place(parent, x_root, y_root)
        window.lift()
        self.entry.focus_force()

    def _place(self, parent, x_root, y_root):
        self.window.update_idletasks()
        height = self.window.winfo_reqheight()
        if x_root is None or y_root is None:
            top = parent.winfo_toplevel()
            x_root = top.winfo_rootx() + (top.winfo_width() - self.WIDTH) // 2
            y_root = top.winfo_rooty() + 90
        screen_w = self.window.winfo_screenwidth()
        screen_h = self.window.winfo_screenheight()
        x_root = max(0, min(int(x_root), screen_w - self.WIDTH - 8))
        y_root = max(0, min(int(y_root), screen_h - height - 48))
        self.window.geometry("%dx%d+%d+%d" % (self.WIDTH, height, x_root, y_root))

    @staticmethod
    def row_text(item):
        title, extra = item[0], item[1]
        return u"%s    %s" % (title, extra) if extra else title

    def refresh(self):
        self.shown = filter_items(self.items, self.query.get())
        self.listbox.delete(0, "end")
        for item in self.shown:
            self.listbox.insert("end", u"  " + self.row_text(item))
        if self.shown:
            self.listbox.selection_set(0)

    def _move(self, delta):
        if not self.shown:
            return "break"
        current = self.listbox.curselection()
        index = (current[0] if current else 0) + delta
        index = max(0, min(len(self.shown) - 1, index))
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(index)
        self.listbox.see(index)
        return "break"

    def _confirm(self):
        current = self.listbox.curselection()
        if not current or current[0] >= len(self.shown):
            return "break"
        value = self.shown[current[0]][2]
        self.close()
        self.on_pick(value)
        return "break"

    def _on_focus_out(self, _event=None):
        # 입력칸에서 목록으로 옮겨 갈 때도 FocusOut 이 온다. 잠시 뒤에
        # 포커스가 정말 이 창 밖으로 나갔는지 보고 닫는다.
        try:
            self.window.after(60, self._close_if_unfocused)
        except tk.TclError:
            pass

    def _close_if_unfocused(self):
        if self._closed:
            return
        try:
            focused = self.window.focus_get()
        except (tk.TclError, KeyError):
            focused = None
        if focused is None or not str(focused).startswith(str(self.window)):
            self.close()

    def close(self):
        if self._closed:
            return "break"
        self._closed = True
        try:
            self.window.destroy()
        except tk.TclError:
            pass
        return "break"
