"""Small hover helpers shared by the workbench and the step-by-step viewer.

Two pieces of polish live here:

* :class:`Tooltip` - a dark, borderless label that appears after the pointer
  rests on a widget.  It gives the icon-like toolbar buttons a sentence of
  explanation without adding permanent text to the window.
* :func:`enable_row_hover` - highlights the tree row under the pointer, which
  makes the long symbol/literal/listing tables feel alive.
"""

from __future__ import annotations

import tkinter as tk

from .theme import Palette


class Tooltip:
    """Show ``text`` in a floating label while the pointer rests on ``widget``."""

    def __init__(self, widget: tk.Misc, text: str, *, delay: int = 450) -> None:
        self.widget = widget
        self.text = text
        self.delay = delay
        self._job: str | None = None
        self._window: tk.Toplevel | None = None

        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<Destroy>", self._hide, add="+")

    # ------------------------------------------------------------- internals
    def _schedule(self, _event: tk.Event | None = None) -> None:
        self._cancel()
        self._job = self.widget.after(self.delay, self._show)

    def _cancel(self) -> None:
        if self._job is not None:
            try:
                self.widget.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def _show(self) -> None:
        self._job = None
        if self._window is not None or not self.widget.winfo_exists():
            return
        try:
            x = self.widget.winfo_rootx() + self.widget.winfo_width() // 2
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 8
        except tk.TclError:
            return

        window = tk.Toplevel(self.widget)
        window.wm_overrideredirect(True)
        try:
            window.attributes("-topmost", True)
        except tk.TclError:
            pass
        frame = tk.Frame(
            window,
            background=Palette.raised,
            highlightthickness=1,
            highlightbackground=Palette.accent,
        )
        tk.Label(
            frame,
            text=self.text,
            background=Palette.raised,
            foreground=Palette.text,
            font=("Segoe UI", 9),
            padx=9,
            pady=5,
            justify="left",
        ).pack()
        frame.pack()
        window.update_idletasks()
        width = window.winfo_width()
        window.geometry(f"+{max(0, x - width // 2)}+{y}")
        self._window = window

    def _hide(self, _event: tk.Event | None = None) -> None:
        self._cancel()
        if self._window is not None:
            try:
                self._window.destroy()
            except tk.TclError:
                pass
            self._window = None

    def destroy(self) -> None:
        self._hide()


def attach(widget: tk.Misc, text: str) -> Tooltip:
    """Convenience wrapper used by the window builders."""
    return Tooltip(widget, text)


def hand_cursor(widget: tk.Misc) -> None:
    """Give clickable widgets the pointer that says 'you can click this'."""
    try:
        widget.configure(cursor="hand2")
    except tk.TclError:
        pass


def enable_row_hover(tree, *, background: str = Palette.raised) -> None:
    """Highlight whichever tree row the pointer is over."""
    tree.tag_configure("hover", background=background)
    state: dict[str, str | None] = {"item": None, "tagged": None}

    def clear() -> None:
        item = state["tagged"]
        if item is not None:
            try:
                tree.tag_remove("hover", item)
            except tk.TclError:
                pass
        state["tagged"] = None
        state["item"] = None

    def motion(event: tk.Event) -> None:
        try:
            item = tree.identify_row(event.y)
        except tk.TclError:
            return
        if item == state["item"]:
            return
        clear()
        if item:
            state["item"] = item
            state["tagged"] = item
            try:
                tree.tag_add("hover", item)
            except tk.TclError:
                pass

    tree.bind("<Motion>", motion, add="+")
    tree.bind("<Leave>", lambda _event: clear(), add="+")
