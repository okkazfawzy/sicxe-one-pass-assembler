"""The source editor: gutter, syntax colours, error marks and navigation."""

from __future__ import annotations

import re
import tkinter as tk
from tkinter import ttk
from typing import Callable, Iterable

from sicxe.machine import DIRECTIVES, OPCODES, REGISTERS

from .theme import Palette

_TOKEN = re.compile(r"'[^']*'|=[CcXx]?'[^']*'|[^\s]+")
_NUMBER = re.compile(r"^[+-]?\d+$")
_HEX = re.compile(r"^[0-9A-Fa-f]+$")


class CodeEditor(tk.Frame):
    """A Text widget that behaves like a small code editor."""

    def __init__(
        self,
        master: tk.Misc,
        *,
        fonts,
        on_change: Callable[[], None] | None = None,
        on_cursor: Callable[[int, int], None] | None = None,
        on_line_click: Callable[[int], None] | None = None,
    ) -> None:
        super().__init__(
            master,
            bg=Palette.surface,
            bd=0,
            highlightthickness=1,
            highlightbackground=Palette.border,
            highlightcolor=Palette.border,
        )
        self.fonts = fonts
        self._on_change = on_change
        self._on_cursor = on_cursor
        self._on_line_click = on_line_click
        self._silent = False
        self._highlight_job: str | None = None
        self._flash_job: str | None = None
        self._error_lines: set[int] = set()

        self.gutter = tk.Text(
            self,
            width=5,
            padx=8,
            pady=9,
            takefocus=0,
            bd=0,
            relief="flat",
            highlightthickness=0,
            background=Palette.gutter_bg,
            foreground=Palette.muted,
            font=fonts.mono,
            state="disabled",
            wrap="none",
            cursor="arrow",
            spacing1=1,
            spacing3=1,
        )
        self.text = tk.Text(
            self,
            wrap="none",
            width=1,
            height=1,
            undo=True,
            maxundo=-1,
            autoseparators=True,
            bd=0,
            relief="flat",
            highlightthickness=0,
            background=Palette.editor_bg,
            foreground=Palette.text,
            insertbackground=Palette.accent,
            insertwidth=2,
            selectbackground=Palette.selection,
            selectforeground=Palette.text,
            font=fonts.mono,
            padx=12,
            pady=8,
            tabs=(fonts.mono.measure(" ") * 8,),
            spacing1=1,
            spacing3=1,
        )
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        self.hbar = ttk.Scrollbar(self, orient="horizontal", command=self.text.xview)
        self.text.configure(
            yscrollcommand=self._on_yscroll,
            xscrollcommand=self.hbar.set,
        )

        self.gutter.grid(row=0, column=0, sticky="ns")
        self.text.grid(row=0, column=1, sticky="nsew")
        self.vbar.grid(row=0, column=2, sticky="ns")
        self.hbar.grid(row=1, column=1, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(1, weight=1)

        self._configure_tags()
        self._bind()

    # ------------------------------------------------------------------ API
    def get_text(self) -> str:
        return self.text.get("1.0", "end-1c")

    def set_text(self, text: str) -> None:
        self._silent = True
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        self.text.edit_reset()
        self.text.edit_modified(False)
        self._silent = False
        self._refresh_gutter()
        self._highlight_all()
        self._paint_current_line()

    def line_count(self) -> int:
        return int(self.text.index("end-1c").split(".")[0])

    def cursor_position(self) -> tuple[int, int]:
        line, column = self.text.index("insert").split(".")
        return int(line), int(column) + 1

    def set_errors(self, lines: Iterable[int]) -> None:
        self._error_lines = {int(line) for line in lines if line}
        self.text.tag_remove("error_line", "1.0", "end")
        for line in self._error_lines:
            if 1 <= line <= self.line_count():
                self.text.tag_add("error_line", f"{line}.0", f"{line}.end+1c")
        self.text.tag_lower("error_line")
        self.text.tag_lower("current_line")
        self._paint_gutter()

    def goto_line(self, line: int, *, flash: bool = True) -> None:
        line = max(1, min(line, self.line_count()))
        self.text.mark_set("insert", f"{line}.0")
        self.text.see(f"{line}.0")
        self.text.focus_set()
        self._paint_current_line()
        if flash:
            self.text.tag_add("flash", f"{line}.0", f"{line}.end+1c")
            if self._flash_job is not None:
                self.after_cancel(self._flash_job)
            self._flash_job = self.after(700, self._clear_flash)

    def set_done_lines(self, lines) -> None:
        """Mark lines that have already been assembled (green line numbers)."""
        self.gutter.configure(state="normal")
        self.gutter.tag_remove("done", "1.0", "end")
        count = self.line_count()
        for line in lines:
            if 1 <= line <= count:
                self.gutter.tag_add("done", f"{line}.0", f"{line}.end")
        self.gutter.tag_raise("step")
        self.gutter.configure(state="disabled")

    def set_step_line(self, line: int | None, *, done_upto: int = 0) -> None:
        """Mark the line the step viewer is on (and keep it in view)."""
        text = self.text
        text.tag_remove("step_line", "1.0", "end")
        self.gutter.configure(state="normal")
        self.gutter.tag_remove("step", "1.0", "end")
        if line and 1 <= line <= self.line_count():
            text.tag_add("step_line", f"{line}.0", f"{line}.end+1c")
            text.tag_lower("step_line")
            text.see(f"{line}.0")
            self.gutter.tag_add("step", f"{line}.0", f"{line}.end")
        self.gutter.configure(state="disabled")

    def focus_editor(self) -> None:
        self.text.focus_set()

    def toggle_comment(self) -> None:
        """Comment or uncomment the selected lines with a leading dot."""
        try:
            first = int(self.text.index("sel.first").split(".")[0])
            last = int(self.text.index("sel.last").split(".")[0])
        except tk.TclError:
            first = last = int(self.text.index("insert").split(".")[0])

        lines = list(range(first, last + 1))
        contents = [self.text.get(f"{line}.0", f"{line}.end") for line in lines]
        visible = [text for text in contents if text.strip()]
        uncomment = bool(visible) and all(text.lstrip().startswith(".") for text in visible)

        self.text.edit_separator()
        for line, content in zip(lines, contents):
            if uncomment:
                dot = content.find(".")
                if dot >= 0:
                    self.text.delete(f"{line}.{dot}", f"{line}.{dot + 1}")
            else:
                self.text.insert(f"{line}.0", ".")
        self.text.edit_separator()
        self._refresh_gutter()
        self._highlight_all()

    # -------------------------------------------------------------- internals
    def _configure_tags(self) -> None:
        text = self.text
        text.tag_configure("comment", foreground=Palette.comment, font=self.fonts.mono_italic)
        text.tag_configure("label", foreground=Palette.label)
        text.tag_configure("opcode", foreground=Palette.opcode)
        text.tag_configure("directive", foreground=Palette.directive)
        text.tag_configure("register", foreground=Palette.register)
        text.tag_configure("literal", foreground=Palette.literal)
        text.tag_configure("number", foreground=Palette.number)
        text.tag_configure("error_line", background=Palette.danger_soft)
        text.tag_configure("current_line", background=Palette.current_line)
        text.tag_configure("flash", background=Palette.accent_soft)
        text.tag_configure("step_line", background="#12413d")
        text.tag_configure("match", background="#3c3413")

        self.gutter.tag_configure("cur", foreground=Palette.accent)
        self.gutter.tag_configure("err", foreground=Palette.danger)
        self.gutter.tag_configure("done", foreground=Palette.success)
        self.gutter.tag_configure("step", foreground=Palette.accent_ink, background=Palette.accent)

    def _bind(self) -> None:
        text = self.text
        text.bind("<<Modified>>", self._modified)
        text.bind("<KeyRelease>", self._cursor_moved)
        text.bind("<ButtonRelease-1>", self._cursor_moved)
        text.bind("<FocusIn>", self._focus_in)
        text.bind("<FocusOut>", self._focus_out)
        text.bind("<Tab>", self._tab)
        text.bind("<Shift-Tab>", self._shift_tab)
        text.bind("<Return>", self._return)
        for widget in (text, self.gutter):
            widget.bind("<MouseWheel>", self._wheel)
        self.gutter.bind("<Button-1>", self._gutter_click)

    def _focus_in(self, _event: tk.Event) -> None:
        self.configure(highlightbackground=Palette.accent)

    def _focus_out(self, _event: tk.Event) -> None:
        self.configure(highlightbackground=Palette.border)

    def _on_yscroll(self, first: str, last: str) -> None:
        self.vbar.set(first, last)
        self.gutter.yview_moveto(first)

    def _wheel(self, event: tk.Event) -> str:
        if event.state & 0x0001:
            self.text.xview_scroll(-1 if event.delta > 0 else 1, "units")
        else:
            self.text.yview_scroll(-3 if event.delta > 0 else 3, "units")
        return "break"

    def _tab(self, _event: tk.Event) -> str:
        self.text.insert("insert", " " * 8)
        return "break"

    def _shift_tab(self, _event: tk.Event) -> str:
        line = self.text.index("insert").split(".")[0]
        start = f"{line}.0"
        before = self.text.get(start, "insert")
        remove = min(8, len(before) - len(before.rstrip(" ")))
        if remove:
            self.text.delete(f"insert-{remove}c", "insert")
        return "break"

    def _return(self, _event: tk.Event) -> str:
        line_start = self.text.index("insert linestart")
        prefix = self.text.get(line_start, "insert")
        indent = prefix[: len(prefix) - len(prefix.lstrip())]
        self.text.insert("insert", "\n" + indent)
        return "break"

    def _modified(self, _event: tk.Event) -> None:
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)
        if self._silent:
            return
        self._refresh_gutter()
        if self._highlight_job is not None:
            self.after_cancel(self._highlight_job)
        self._highlight_job = self.after(40, self._highlight_all)
        if self._on_change is not None:
            self._on_change()

    def _cursor_moved(self, _event: tk.Event | None = None) -> None:
        self._paint_current_line()
        if self._on_cursor is not None:
            line, column = self.cursor_position()
            self._on_cursor(line, column)

    # ----------------------------------------------------------------- gutter
    def _refresh_gutter(self) -> None:
        self._paint_gutter()

    def _paint_gutter(self) -> None:
        count = self.line_count()
        width = max(5, len(str(count)) + 2)
        fraction = self.gutter.yview()[0]
        self.gutter.configure(state="normal", width=width)
        self.gutter.delete("1.0", "end")
        self.gutter.insert("1.0", "\n".join(f"{number:>4}" for number in range(1, count + 1)))
        for line in self._error_lines:
            if 1 <= line <= count:
                self.gutter.tag_add("err", f"{line}.0", f"{line}.end")
        line = self.text.index("insert").split(".")[0]
        self.gutter.tag_add("cur", f"{line}.0", f"{line}.end")
        self.gutter.configure(state="disabled")
        self.gutter.yview_moveto(fraction)

    def _gutter_click(self, event: tk.Event) -> str:
        index = self.gutter.index(f"@{event.x},{event.y}")
        line = int(str(index).split(".")[0])
        self.goto_line(line, flash=False)
        if self._on_line_click is not None:
            self._on_line_click(line)
        return "break"

    def _paint_current_line(self) -> None:
        self.text.tag_remove("current_line", "1.0", "end")
        line = self.text.index("insert").split(".")[0]
        self.text.tag_add("current_line", f"{line}.0", f"{line}.end+1c")
        self.text.tag_lower("current_line")
        self.gutter.tag_remove("cur", "1.0", "end")
        self.gutter.tag_add("cur", f"{line}.0", f"{line}.end")

    def _clear_flash(self) -> None:
        self.text.tag_remove("flash", "1.0", "end")
        self._flash_job = None

    # -------------------------------------------------------------- syntax
    def _highlight_all(self) -> None:
        """Re-colour the whole buffer.  Fast enough for assignment programs."""
        self._highlight_job = None
        text = self.text
        for tag in ("comment", "label", "opcode", "directive", "register", "literal", "number"):
            text.tag_remove(tag, "1.0", "end")

        count = self.line_count()
        for number in range(1, count + 1):
            raw = text.get(f"{number}.0", f"{number}.end")
            if not raw:
                continue
            self._highlight_line(number, raw)

    def _highlight_line(self, number: int, raw: str) -> None:
        text = self.text
        stripped = raw.lstrip()
        if not stripped:
            return
        indent = len(raw) - len(stripped)
        if stripped.startswith("."):
            text.tag_add("comment", f"{number}.0", f"{number}.end")
            return

        tokens = [(match.group(0), match.start()) for match in _TOKEN.finditer(raw)]
        field = -1
        for token, offset in tokens:
            start = f"{number}.{offset}"
            end = f"{number}.{offset + len(token)}"
            if token.startswith("."):
                text.tag_add("comment", start, f"{number}.end")
                break

            field += 1
            is_first_field = offset == indent and indent == 0

            base = token
            while base[:1] in "#@":
                base = base[1:]
            indexed = base.endswith(",X") or base.endswith(",x")
            core = base[:-2] if indexed else base
            register_part = token.split(",")[-1].strip().upper() if "," in token else ""

            if "'" in token and token[:1] in "=CcxX" or (token[:1] in "CcxX" and token[1:2] == "'"):
                text.tag_add("literal", start, end)
            elif core in DIRECTIVES or token in DIRECTIVES:
                text.tag_add("directive", start, end)
            elif token in OPCODES or core in OPCODES or token.lstrip("+&") in OPCODES:
                if is_first_field:
                    text.tag_add("label", start, end)
                else:
                    text.tag_add("opcode", start, end)
            elif is_first_field:
                text.tag_add("label", start, end)
            elif register_part in REGISTERS or token.upper() in REGISTERS:
                text.tag_add("register", start, end)
            elif _NUMBER.match(token):
                text.tag_add("number", start, end)
            elif _HEX.match(token) and any(ch.isdigit() for ch in token) and len(token) >= 4:
                text.tag_add("number", start, end)
