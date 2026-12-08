"""Reusable widgets: read-only code panes and data tables."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable, Iterable, Sequence

from .hover import enable_row_hover, hand_cursor
from .theme import Palette


class ScrollText(tk.Frame):
    """A scrollable read-only text pane with optional record colouring."""

    def __init__(
        self,
        master: tk.Misc,
        *,
        fonts,
        wrap: str = "none",
        color_records: bool = False,
        height: int = 10,
    ) -> None:
        super().__init__(master, bg=Palette.surface_alt, bd=0, highlightthickness=0)
        self.fonts = fonts
        self._last_text = ""
        self._color_records = color_records

        self.text = tk.Text(
            self,
            wrap=wrap,
            height=height,
            width=1,
            bd=0,
            relief="flat",
            highlightthickness=0,
            background=Palette.editor_bg,
            foreground=Palette.text,
            insertbackground=Palette.accent,
            selectbackground=Palette.selection,
            selectforeground=Palette.text,
            font=fonts.mono_small,
            padx=14,
            pady=10,
            spacing1=1,
            spacing3=1,
            cursor="arrow",
            state="disabled",
        )
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=self.vbar.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        self.vbar.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        if color_records:
            self.text.tag_configure("rec_h", foreground=Palette.accent)
            self.text.tag_configure("rec_t", foreground=Palette.info)
            self.text.tag_configure("rec_e", foreground=Palette.warning)

    # ------------------------------------------------------------------ API
    def set_text(self, text: str) -> None:
        if text == self._last_text:
            return
        fraction = self.text.yview()[0] if self._last_text else 0.0
        self._last_text = text
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        if self._color_records:
            self._paint_records()
        self.text.configure(state="disabled")
        if fraction:
            self.text.yview_moveto(fraction)

    def get_text(self) -> str:
        return self._last_text

    def clear(self) -> None:
        self.set_text("")

    def copy_all(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self._last_text)

    def go_to_top(self) -> None:
        self.text.yview_moveto(0.0)

    # -------------------------------------------------------------- internal
    def _paint_records(self) -> None:
        total = int(self.text.index("end-1c").split(".")[0])
        for number in range(1, total + 1):
            prefix = self.text.get(f"{number}.0", f"{number}.1")
            tag = {"H": "rec_h", "T": "rec_t", "E": "rec_e"}.get(prefix)
            if tag:
                self.text.tag_add(tag, f"{number}.0", f"{number}.end")


class DataTable(ttk.Frame):
    """A treeview with a calm empty state and alternating row colours."""

    def __init__(
        self,
        master: tk.Misc,
        *,
        columns: Sequence[tuple[str, str, int, str]],
        empty_text: str,
        on_activate: Callable[[Sequence[str]], None] | None = None,
    ) -> None:
        super().__init__(master, style="Card.TFrame")
        self._columns = columns
        self._on_activate = on_activate
        self._empty_text = empty_text

        ids = [column[0] for column in columns]
        self.tree = ttk.Treeview(
            self,
            columns=ids,
            show="headings",
            selectmode="browse",
            style="Treeview",
        )
        for column_id, label, width, anchor in columns:
            self.tree.heading(column_id, text=label, anchor=anchor)
            self.tree.column(
                column_id,
                width=width,
                minwidth=max(60, width // 2),
                anchor=anchor,
                stretch=column_id not in ("line", "address", "length", "status"),
            )
        self.tree.tag_configure("odd", background="#111a24")
        self.tree.tag_configure("bad", foreground=Palette.danger)
        self.tree.tag_configure("waiting", foreground=Palette.warning)
        self.tree.tag_configure("placed", foreground=Palette.success)
        self.tree.tag_configure("muted", foreground=Palette.muted)

        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=self.vbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.vbar.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        self.empty = ttk.Label(
            self,
            text=empty_text,
            style="Muted.TLabel",
            background=Palette.surface_alt,
            anchor="center",
        )
        self.empty.place(relx=0.5, rely=0.5, anchor="center")

        enable_row_hover(self.tree)
        if on_activate is not None:
            self.tree.bind("<Double-1>", self._activated)
            hand_cursor(self.tree)

    # ------------------------------------------------------------------ API
    def set_rows(self, rows: Iterable[tuple[Sequence[str], Sequence[str]]]) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)
        count = 0
        for values, tags in rows:
            stripe = ("odd",) if count % 2 else ()
            self.tree.insert(
                "", "end", values=tuple(values), tags=tuple(tags) + stripe
            )
            count += 1
        if count:
            self.empty.place_forget()
        else:
            self.empty.configure(text=self._empty_text)
            self.empty.place(relx=0.5, rely=0.5, anchor="center")

    def selected_values(self) -> tuple[str, ...] | None:
        selection = self.tree.selection()
        if not selection:
            return None
        values = self.tree.item(selection[0], "values")
        return tuple(str(value) for value in values)

    def clear(self) -> None:
        self.set_rows([])

    # -------------------------------------------------------------- internal
    def _activated(self, _event: tk.Event) -> None:
        values = self.selected_values()
        if values is not None and self._on_activate is not None:
            self._on_activate(values)


class MetricCard(ttk.Frame):
    """Small caption + value block used in the summary strip."""

    def __init__(self, master: tk.Misc, caption: str, *, fonts) -> None:
        super().__init__(master, style="Raised.TFrame", padding=(12, 8))
        self._caption = ttk.Label(
            self,
            text=caption.upper(),
            style="Muted.TLabel",
            background=Palette.raised,
            font=fonts.small_bold,
        )
        self._value = ttk.Label(
            self,
            text="—",
            style="Metric.TLabel",
            background=Palette.raised,
            font=fonts.metric,
        )
        self._caption.pack(anchor="w")
        self._value.pack(anchor="w", pady=(1, 0))

        self._shown: str | None = None
        self._fade_job: str | None = None
        for widget in (self, self._caption, self._value):
            widget.bind("<Enter>", self._hover_in, add="+")
            widget.bind("<Leave>", self._hover_out, add="+")

    # -------------------------------------------------------------- hover
    def _hover_in(self, _event: tk.Event | None = None) -> None:
        self.configure(style="RaisedHover.TFrame")
        self._caption.configure(background=Palette.raised_hover, foreground=Palette.text_soft)
        self._value.configure(background=Palette.raised_hover)

    def _hover_out(self, _event: tk.Event | None = None) -> None:
        self.configure(style="Raised.TFrame")
        self._caption.configure(background=Palette.raised, foreground=Palette.muted)
        self._value.configure(background=Palette.raised)

    def set_value(self, value: str, color: str | None = None) -> None:
        """Show ``value``; a changed value flashes the accent colour and fades."""
        base = color or Palette.text
        changed = self._shown is not None and value != self._shown
        self._shown = value
        self._value.configure(text=value)
        if self._fade_job is not None:
            try:
                self.after_cancel(self._fade_job)
            except tk.TclError:
                pass
            self._fade_job = None
        if changed:
            self._fade(0, base)
        else:
            self._value.configure(foreground=base)

    def _fade(self, step: int, base: str, steps: int = 8) -> None:
        self._value.configure(foreground=blend(Palette.accent_hover, base, step / steps))
        if step < steps:
            self._fade_job = self.after(45, lambda: self._fade(step + 1, base, steps))
        else:
            self._fade_job = None


def blend(first: str, second: str, amount: float) -> str:
    """Linear mix of two ``#rrggbb`` colours (``amount`` 0 -> first, 1 -> second)."""
    amount = max(0.0, min(1.0, amount))
    a = [int(first[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(second[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(a, b))
