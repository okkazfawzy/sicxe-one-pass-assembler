"""Visual language for the desktop workbench.

Everything visual lives here: the palette, the font families and the ttk
styles.  Keeping it in one module makes the window code shorter and lets the
theme be replaced without touching the behaviour.
"""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk


class Palette:
    bg = "#080d13"
    surface = "#0e151e"
    surface_alt = "#0b121a"
    raised = "#16212e"
    raised_hover = "#1e2d3e"
    border = "#1d2a38"
    border_soft = "#16212d"
    text = "#dce6f2"
    text_soft = "#aebccd"
    muted = "#73869b"
    accent = "#2dd4bf"
    accent_hover = "#5eead4"
    accent_press = "#14b8a6"
    accent_ink = "#04211d"
    accent_soft = "#123a37"
    danger = "#fb7185"
    danger_soft = "#3a1420"
    warning = "#fbbf24"
    success = "#34d399"
    info = "#7dd3fc"
    selection = "#1d3a5f"

    editor_bg = "#080e15"
    gutter_bg = "#0a1118"
    current_line = "#101b27"
    comment = "#5d7387"
    label = "#93c5fd"
    opcode = "#67e8f9"
    directive = "#c4b5fd"
    register = "#fcd34d"
    literal = "#86efac"
    number = "#f9a8d4"


def _pick_family(root: tk.Misc, candidates: tuple[str, ...]) -> str:
    available = set(tkfont.families(root))
    for family in candidates:
        if family in available:
            return family
    return "TkDefaultFont"


class Fonts:
    def __init__(self, root: tk.Misc) -> None:
        ui_family = _pick_family(root, ("Segoe UI Variable Text", "Segoe UI", "Inter", "Helvetica"))
        mono_family = _pick_family(
            root,
            ("Cascadia Code", "Cascadia Mono", "JetBrains Mono", "Consolas", "Courier New"),
        )
        self.ui = tkfont.Font(root=root, family=ui_family, size=10)
        self.ui_bold = tkfont.Font(root=root, family=ui_family, size=10, weight="bold")
        self.small = tkfont.Font(root=root, family=ui_family, size=9)
        self.small_bold = tkfont.Font(root=root, family=ui_family, size=9, weight="bold")
        self.brand = tkfont.Font(root=root, family=ui_family, size=15, weight="bold")
        self.title = tkfont.Font(root=root, family=ui_family, size=12, weight="bold")
        self.metric = tkfont.Font(root=root, family=mono_family, size=13, weight="bold")
        self.mono = tkfont.Font(root=root, family=mono_family, size=11)
        self.mono_small = tkfont.Font(root=root, family=mono_family, size=10)
        self.mono_italic = tkfont.Font(
            root=root, family=mono_family, size=11, slant="italic"
        )


class Theme:
    """Applies the workbench look to a Tk root and exposes the fonts."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.palette = Palette
        self.fonts = Fonts(root)
        self.style = ttk.Style(root)
        self._apply()

    # ------------------------------------------------------------------ ttk
    def _apply(self) -> None:
        p = self.palette
        f = self.fonts
        style = self.style
        style.theme_use("clam")

        self.root.configure(background=p.bg)
        try:
            # Tk has no per-style cursor for ttk, so use the option database.
            self.root.option_add("*TButton.cursor", "hand2")
            self.root.option_add("*TCheckbutton.cursor", "hand2")
        except tk.TclError:
            pass

        style.configure(
            ".",
            background=p.surface,
            foreground=p.text,
            fieldbackground=p.surface_alt,
            bordercolor=p.border,
            darkcolor=p.surface,
            lightcolor=p.surface,
            troughcolor=p.surface_alt,
            focuscolor=p.accent,
            selectbackground=p.selection,
            selectforeground=p.text,
            font=f.ui,
        )
        style.configure("TFrame", background=p.surface)
        style.configure("Bg.TFrame", background=p.bg)
        style.configure("Card.TFrame", background=p.surface)
        style.configure("Raised.TFrame", background=p.raised)
        style.configure("RaisedHover.TFrame", background=p.raised_hover)
        style.configure("Line.TFrame", background=p.border)
        style.configure("TLabel", background=p.surface, foreground=p.text)
        style.configure("Muted.TLabel", background=p.surface, foreground=p.muted)
        style.configure("Soft.TLabel", background=p.surface, foreground=p.text_soft)
        style.configure("Section.TLabel", background=p.surface, foreground=p.muted, font=f.small_bold)
        style.configure("Title.TLabel", background=p.surface, foreground=p.text, font=f.title)
        style.configure("Brand.TLabel", background=p.surface, foreground=p.text, font=f.brand)
        style.configure("Accent.TLabel", background=p.surface, foreground=p.accent, font=f.small_bold)
        style.configure("Metric.TLabel", background=p.raised, foreground=p.text, font=f.metric)

        style.configure(
            "TButton",
            background=p.raised,
            foreground=p.text,
            borderwidth=0,
            focusthickness=0,
            padding=(13, 7),
            font=f.ui,
        )
        style.map(
            "TButton",
            background=[("pressed", p.raised_hover), ("active", p.raised_hover)],
            foreground=[("disabled", p.muted)],
        )
        style.configure(
            "Accent.TButton",
            background=p.accent,
            foreground=p.accent_ink,
            font=f.ui_bold,
            padding=(17, 8),
        )
        style.map(
            "Accent.TButton",
            background=[
                ("disabled", p.accent_soft),
                ("pressed", p.accent_press),
                ("active", p.accent_hover),
            ],
            foreground=[("disabled", p.muted)],
        )
        style.configure(
            "Ghost.TButton",
            background=p.surface,
            foreground=p.text_soft,
            padding=(11, 7),
        )
        style.map(
            "Ghost.TButton",
            background=[("active", p.raised)],
            foreground=[("active", p.text), ("disabled", p.muted)],
        )
        style.configure(
            "Icon.TButton",
            background=p.surface,
            foreground=p.muted,
            padding=(8, 7),
            font=f.ui_bold,
        )
        style.map(
            "Icon.TButton",
            background=[("active", p.raised)],
            foreground=[("active", p.text)],
        )

        style.configure("TCheckbutton", background=p.surface, foreground=p.muted, font=f.small)
        style.map(
            "TCheckbutton",
            background=[("active", p.surface)],
            foreground=[("active", p.text_soft)],
            indicatorcolor=[("selected", p.accent), ("!selected", p.raised)],
        )

        style.configure(
            "TEntry",
            fieldbackground=p.raised,
            foreground=p.text,
            insertcolor=p.accent,
            bordercolor=p.border,
            lightcolor=p.border,
            darkcolor=p.border,
            padding=(7, 5),
        )
        style.map(
            "TEntry",
            fieldbackground=[("focus", p.surface_alt)],
            bordercolor=[("focus", p.accent)],
        )

        style.configure("TNotebook", background=p.surface, borderwidth=0, tabmargins=(0, 0, 0, 0))
        style.configure(
            "TNotebook.Tab",
            background=p.surface,
            foreground=p.muted,
            padding=(14, 8),
            borderwidth=0,
            font=f.small_bold,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", p.surface_alt), ("active", p.raised)],
            foreground=[("selected", p.accent), ("active", p.text)],
            expand=[("selected", (0, 0, 0, 0))],
        )

        style.configure(
            "Treeview",
            background=p.surface_alt,
            fieldbackground=p.surface_alt,
            foreground=p.text,
            borderwidth=0,
            rowheight=27,
            font=f.mono_small,
        )
        style.map(
            "Treeview",
            background=[("selected", p.selection)],
            foreground=[("selected", p.text)],
        )
        style.configure(
            "Treeview.Heading",
            background=p.surface,
            foreground=p.muted,
            borderwidth=0,
            relief="flat",
            padding=(10, 7),
            font=f.small_bold,
        )
        style.map(
            "Treeview.Heading",
            background=[("active", p.raised)],
            foreground=[("active", p.text_soft)],
        )

        style.configure("TPanedwindow", background=p.bg)
        style.configure("Sash", sashthickness=9, gripcount=0, background=p.bg)
        style.configure(
            "Vertical.TScrollbar",
            background=p.raised,
            troughcolor=p.surface,
            bordercolor=p.surface,
            arrowcolor=p.muted,
            borderwidth=0,
            width=10,
        )
        style.map(
            "Vertical.TScrollbar",
            background=[("active", p.raised_hover)],
            arrowcolor=[("active", p.text_soft)],
        )
        style.configure(
            "Horizontal.TScrollbar",
            background=p.raised,
            troughcolor=p.surface,
            bordercolor=p.surface,
            arrowcolor=p.muted,
            borderwidth=0,
        )
        style.map(
            "Horizontal.TScrollbar",
            background=[("active", p.raised_hover)],
        )
        style.configure(
            "Accent.Horizontal.TProgressbar",
            background=p.accent,
            troughcolor=p.surface_alt,
            bordercolor=p.surface_alt,
            lightcolor=p.accent,
            darkcolor=p.accent,
            thickness=3,
        )
        style.configure(
            "Accent.Horizontal.TScale",
            background=p.surface,
            troughcolor=p.raised,
            bordercolor=p.border,
            lightcolor=p.accent,
            darkcolor=p.accent,
        )
