"""The desktop workbench: a live one-pass assembler IDE.

The window owns no assembly logic.  It collects text, hands it to
:class:`app.service.AssemblerService` on a worker thread and paints the report
that comes back.  That separation is what makes the GUI an optional extra
rather than a second implementation.
"""

from __future__ import annotations

import queue
import re
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from app.service import (
    DEFAULT_OUTPUT_DIR,
    PROJECT_ROOT,
    AssemblerService,
    base_name_for,
    load_sample,
)

from .editor import CodeEditor
from .hover import attach, hand_cursor
from .theme import Palette, Theme
from .widgets import DataTable, MetricCard, ScrollText

VERSION = "1.0"


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return path.read_text(encoding="latin-1")


class Workbench(tk.Tk):
    """The main application window."""

    def __init__(
        self,
        service: AssemblerService | None = None,
        initial_source: Path | None = None,
    ) -> None:
        super().__init__()
        self.service = service or AssemblerService()
        self._initial_source = initial_source
        self.theme = Theme(self)
        self.fonts = self.theme.fonts

        self.current_path: Path | None = None
        self.source_hint = "PROG"
        self.report = None
        self._assembled_text = ""
        self._dirty = False
        self._busy = False
        self._closing = False

        self._sequence = 0
        self._results: queue.Queue = queue.Queue()
        self._live_job: str | None = None
        self._find_job: str | None = None
        self._toast_widget: tk.Widget | None = None
        self._toast_job: str | None = None
        self._stepper = None

        self.title("SIC/XE Studio")
        self.geometry("1360x880")
        self.minsize(1060, 680)
        self.configure(background=Palette.bg)

        self._build()
        self._bind_shortcuts()
        self.bind("<Configure>", self._on_resize)
        self.after(50, self._poll_results)
        self.after(60, self._set_initial_sash)
        self.after(150, self._guard_sash)
        self.after(120, self._load_initial)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ================================================================== build
    def _build(self) -> None:
        self._build_header()
        self._build_status()
        self._build_body()
        self._update_title()

    def _build_header(self) -> None:
        header = ttk.Frame(self, style="Card.TFrame", padding=(18, 11))
        header.pack(fill="x")
        ttk.Frame(self, style="Line.TFrame", height=1).pack(fill="x")

        left = ttk.Frame(header, style="Card.TFrame")
        left.pack(side="left")

        mark = tk.Canvas(
            left,
            width=36,
            height=36,
            background=Palette.surface,
            highlightthickness=0,
        )
        mark.create_rectangle(2, 2, 34, 34, fill=Palette.accent, outline="")
        mark.create_text(
            18,
            18,
            text="S",
            fill=Palette.accent_ink,
            font=self.fonts.brand,
        )
        mark.pack(side="left", padx=(0, 11))

        titles = ttk.Frame(left, style="Card.TFrame")
        titles.pack(side="left")
        ttk.Label(titles, text="SIC/XE Studio", style="Brand.TLabel").pack(anchor="w")
        ttk.Label(
            titles,
            text="ONE-PASS ASSEMBLER  ·  FORMATS 1–6",
            style="Section.TLabel",
        ).pack(anchor="w")

        self.file_label = ttk.Label(
            header, text="untitled.sic", style="Soft.TLabel"
        )
        self.file_label.pack(side="left", padx=(22, 0))

        actions = ttk.Frame(header, style="Card.TFrame")
        actions.pack(side="right")
        self.header_actions = actions

        open_button = ttk.Button(
            actions, text="Open", style="Ghost.TButton", command=self.open_file
        )
        open_button.pack(side="left", padx=(0, 4))
        hand_cursor(open_button)
        attach(open_button, "Open a SIC/XE source file  ·  Ctrl+O")

        save_button = ttk.Button(
            actions, text="Save", style="Ghost.TButton", command=self.save_file
        )
        save_button.pack(side="left", padx=4)
        hand_cursor(save_button)
        attach(save_button, "Save the editor contents  ·  Ctrl+S")

        self.sample_button = ttk.Button(
            actions, text="Sample", style="Ghost.TButton", command=self.load_demo
        )
        self.sample_button.pack(side="left", padx=4)
        hand_cursor(self.sample_button)
        attach(self.sample_button, "Reload the official TESTFW demonstration program")
        self.header_separator = ttk.Frame(actions, style="Line.TFrame", width=1, height=22)
        self.header_separator.pack(side="left", padx=9)

        self.live_var = tk.BooleanVar(value=True)
        live = ttk.Checkbutton(
            actions,
            text="Live",
            variable=self.live_var,
            command=self._live_toggled,
            takefocus=0,
        )
        live.pack(side="left", padx=(0, 10))
        hand_cursor(live)
        attach(live, "Assemble automatically while you type")

        self.assemble_button = ttk.Button(
            actions,
            text="Assemble   F5",
            style="Accent.TButton",
            command=self.assemble_now,
        )
        self.assemble_button.pack(side="left", padx=4)
        hand_cursor(self.assemble_button)
        attach(self.assemble_button, "Run one pass over the source now  ·  F5")

        self.step_button = ttk.Button(
            actions,
            text="Step by step   F6",
            style="Ghost.TButton",
            command=self.open_stepper,
        )
        self.step_button.pack(side="left", padx=4)
        hand_cursor(self.step_button)
        attach(self.step_button, "Walk through the R7 trace line by line  ·  F6")

        export_button = ttk.Button(
            actions, text="Export", style="Ghost.TButton", command=self.export_outputs
        )
        export_button.pack(side="left", padx=(4, 4))
        hand_cursor(export_button)
        attach(export_button, "Write the object, trace and rearranged files  ·  Ctrl+E")

        about_button = ttk.Button(
            actions, text="?", style="Icon.TButton", command=self.show_about
        )
        about_button.pack(side="left", padx=(2, 0))
        hand_cursor(about_button)
        attach(about_button, "How the one-pass rules R1–R8 are implemented")

    def _build_status(self) -> None:
        bar = tk.Frame(self, background=Palette.surface, height=30)
        bar.pack(side="bottom", fill="x")
        tk.Frame(self, background=Palette.border, height=1).pack(side="bottom", fill="x")

        self.status_dot = tk.Canvas(
            bar,
            width=12,
            height=12,
            background=Palette.surface,
            highlightthickness=0,
        )
        self.status_dot.pack(side="left", padx=(16, 7), pady=8)
        self._status_dot = self.status_dot.create_oval(
            3, 3, 9, 9, fill=Palette.muted, outline=""
        )

        self.status_label = tk.Label(
            bar,
            text="Ready",
            background=Palette.surface,
            foreground=Palette.muted,
            font=self.fonts.small,
            anchor="w",
        )
        self.status_label.pack(side="left", pady=6)

        self.progress = ttk.Progressbar(
            bar,
            mode="indeterminate",
            length=90,
            style="Accent.Horizontal.TProgressbar",
        )

        self.cursor_label = tk.Label(
            bar,
            text="Ln 1, Col 1",
            background=Palette.surface,
            foreground=Palette.muted,
            font=self.fonts.mono_small,
        )
        self.cursor_label.pack(side="left", padx=18, pady=6)

        self.mode_label = tk.Label(
            bar,
            text="● LIVE",
            background=Palette.surface,
            foreground=Palette.accent,
            font=self.fonts.small_bold,
        )
        self.mode_label.pack(side="right", padx=(0, 16), pady=6)

        tk.Label(
            bar,
            text=f"SIC/XE · v{VERSION}",
            background=Palette.surface,
            foreground=Palette.muted,
            font=self.fonts.small,
        ).pack(side="right", padx=(0, 18), pady=6)

        self._set_status("Ready", "ready")

    def _build_body(self) -> None:
        body = ttk.Frame(self, style="Bg.TFrame", padding=(13, 11, 13, 9))
        body.pack(fill="both", expand=True)

        self.panes = ttk.Panedwindow(body, orient="horizontal")
        self.panes.pack(fill="both", expand=True)

        left = ttk.Frame(self.panes, style="Card.TFrame")
        right = ttk.Frame(self.panes, style="Card.TFrame")
        try:
            self.panes.add(left, weight=5)
            self.panes.add(right, weight=6)
        except tk.TclError:
            self.panes.add(left)
            self.panes.add(right)

        self._build_editor(left)
        self._build_results(right)

    # ---------------------------------------------------------------- editor
    def _build_editor(self, parent: ttk.Frame) -> None:
        head = ttk.Frame(parent, style="Card.TFrame", padding=(14, 10))
        head.pack(fill="x")

        ttk.Label(head, text="SOURCE", style="Section.TLabel").pack(side="left")
        self.line_label = ttk.Label(head, text="0 lines", style="Muted.TLabel")
        self.line_label.pack(side="right")
        self.dirty_label = ttk.Label(head, text="", style="Accent.TLabel")
        self.dirty_label.pack(side="right", padx=(0, 10))

        self.find_bar = tk.Frame(
            parent,
            background=Palette.raised,
            highlightthickness=1,
            highlightbackground=Palette.border,
        )
        self.find_entry = ttk.Entry(self.find_bar, width=26)
        self.find_entry.pack(side="left", padx=(9, 6), pady=6)
        self.find_entry.bind("<Return>", lambda _e: self._find_next())
        self.find_entry.bind("<Shift-Return>", lambda _e: self._find_next(True))
        self.find_entry.bind("<KeyRelease>", self._find_edited)
        self.find_count = tk.Label(
            self.find_bar,
            text="",
            background=Palette.raised,
            foreground=Palette.muted,
            font=self.fonts.small,
        )
        self.find_count.pack(side="left", padx=(2, 8))
        ttk.Button(
            self.find_bar, text="↑", style="Icon.TButton", command=lambda: self._find_next(True)
        ).pack(side="right", padx=(0, 2), pady=3)
        ttk.Button(
            self.find_bar, text="↓", style="Icon.TButton", command=self._find_next
        ).pack(side="right", padx=(0, 2), pady=3)
        ttk.Button(
            self.find_bar, text="×", style="Icon.TButton", command=self._hide_find
        ).pack(side="right", padx=(0, 2), pady=3)

        self.editor = CodeEditor(
            parent,
            fonts=self.fonts,
            on_change=self._source_changed,
            on_cursor=self._cursor_changed,
        )
        self.editor.pack(fill="both", expand=True, padx=12, pady=(0, 8))

        foot = ttk.Frame(parent, style="Card.TFrame", padding=(14, 0, 14, 9))
        foot.pack(fill="x")
        ttk.Label(
            foot,
            text="Tab indents   ·   Ctrl+/ comments   ·   Ctrl+F finds   ·   F5 assembles",
            style="Muted.TLabel",
        ).pack(side="left")
        ttk.Label(foot, text="UTF-8", style="Muted.TLabel").pack(side="right")

    # --------------------------------------------------------------- results
    def _build_results(self, parent: ttk.Frame) -> None:
        summary = ttk.Frame(parent, style="Card.TFrame", padding=(11, 10))
        summary.pack(fill="x")
        self.metrics: dict[str, MetricCard] = {}
        captions = [
            ("program", "Program"),
            ("start", "Start"),
            ("length", "Length"),
            ("entry", "Entry"),
            ("records", "Records"),
            ("problems", "Problems"),
        ]
        for column, (key, caption) in enumerate(captions):
            card = MetricCard(summary, caption, fonts=self.fonts)
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 6, 0))
            summary.columnconfigure(column, weight=1, uniform="metrics")
            self.metrics[key] = card

        self.notebook = ttk.Notebook(parent, style="TNotebook")
        self.notebook.pack(fill="both", expand=True, padx=11, pady=(0, 10))

        self.object_view = self._text_tab("Object", "H, T and E records", color_records=True)
        self.rearranged_view = self._text_tab("Rearranged", "R1 order, START first and END last")
        self.trace_view = self._text_tab("Trace", "Register, symbol and record state per line")

        self.symbol_table = DataTable(
            self.notebook,
            columns=[
                ("name", "Symbol", 150, "w"),
                ("address", "Address", 90, "w"),
                ("status", "Status", 100, "w"),
                ("pending", "Pending references", 260, "w"),
            ],
            empty_text="No symbols yet — assemble a program to fill the table.",
        )
        self.literal_table = DataTable(
            self.notebook,
            columns=[
                ("text", "Literal", 150, "w"),
                ("length", "Size", 70, "w"),
                ("address", "Address", 90, "w"),
                ("status", "Status", 100, "w"),
                ("pending", "Pending references / error", 260, "w"),
            ],
            empty_text="No literals in this program.",
        )
        self.problem_table = DataTable(
            self.notebook,
            columns=[("line", "Line", 70, "w"), ("message", "Message", 520, "w")],
            empty_text="No problems — the assembly is clean.",
            on_activate=self._problem_activated,
        )

        self.notebook.add(self.object_view.master, text="Object")
        self.notebook.add(self.rearranged_view.master, text="Rearranged")
        self.notebook.add(self.trace_view.master, text="Trace")
        self.notebook.add(self.symbol_table, text="Symbols")
        self.notebook.add(self.literal_table, text="Literals")
        self.notebook.add(self.problem_table, text="Problems")

    def _text_tab(
        self, title: str, caption: str, *, color_records: bool = False
    ) -> ScrollText:
        tab = ttk.Frame(self.notebook, style="Card.TFrame")
        bar = ttk.Frame(tab, style="Card.TFrame", padding=(11, 6))
        bar.pack(fill="x")
        ttk.Label(bar, text=caption.upper(), style="Muted.TLabel").pack(side="left")
        view = ScrollText(tab, fonts=self.fonts, color_records=color_records)
        ttk.Button(
            bar,
            text="Copy",
            style="Ghost.TButton",
            command=lambda: self._copy_view(view, title),
        ).pack(side="right")
        view.pack(fill="both", expand=True, padx=11, pady=(0, 11))
        view.master._title = title  # type: ignore[attr-defined]
        return view

    # ================================================================= events
    def _bind_shortcuts(self) -> None:
        self.bind("<Control-o>", lambda _e: self.open_file())
        self.bind("<Control-s>", lambda _e: self.save_file())
        self.bind("<Control-Shift-S>", lambda _e: self.save_file(force_dialog=True))
        self.bind("<Control-e>", lambda _e: self.export_outputs())
        self.bind("<Control-f>", lambda _e: self._show_find())
        self.bind("<Control-slash>", lambda _e: self.editor.toggle_comment())
        self.bind("<F5>", lambda _e: self.assemble_now())
        self.bind("<F6>", lambda _e: self.open_stepper())
        self.bind("<Control-Return>", lambda _e: self.assemble_now())
        self.bind("<Escape>", lambda _e: self._hide_find())

    def _source_changed(self) -> None:
        if self._closing:
            return
        self._dirty = True
        self.line_label.configure(text=f"{self.editor.line_count()} lines")
        self._update_title()
        if self.find_bar.winfo_ismapped():
            if self._find_job is not None:
                self.after_cancel(self._find_job)
            self._find_job = self.after(140, self._refresh_matches)
        if self.live_var.get():
            self._schedule_live()

    def _cursor_changed(self, line: int, column: int) -> None:
        self.cursor_label.configure(text=f"Ln {line}, Col {column}")

    def _live_toggled(self) -> None:
        if self.live_var.get():
            self.mode_label.configure(text="● LIVE", foreground=Palette.accent)
            self._schedule_live(120)
        else:
            self.mode_label.configure(text="○ MANUAL", foreground=Palette.muted)
            if self._live_job is not None:
                self.after_cancel(self._live_job)
                self._live_job = None

    def _schedule_live(self, delay: int = 420) -> None:
        if self._live_job is not None:
            self.after_cancel(self._live_job)
        self._live_job = self.after(delay, self._start_assembly)

    # ============================================================== assembly
    def assemble_now(self) -> None:
        if self._live_job is not None:
            self.after_cancel(self._live_job)
            self._live_job = None
        self._start_assembly()

    def _start_assembly(self) -> None:
        self._live_job = None
        if self._closing:
            return
        text = self.editor.get_text()
        self._sequence += 1
        sequence = self._sequence
        self._set_busy(True)
        hint = self.source_hint or "PROG"
        threading.Thread(
            target=self._assemble_worker,
            args=(sequence, text, hint),
            daemon=True,
        ).start()

    def _assemble_worker(self, sequence: int, text: str, hint: str) -> None:
        started = time.perf_counter()
        try:
            report = self.service.assemble_text(text, hint)
            self._results.put((sequence, report, None, time.perf_counter() - started, text))
        except Exception as error:  # pragma: no cover - defensive for the GUI
            self._results.put((sequence, None, error, 0.0, text))

    def _poll_results(self) -> None:
        if self._closing:
            return
        try:
            while True:
                sequence, report, error, elapsed, text = self._results.get_nowait()
                if sequence != self._sequence:
                    continue
                self._set_busy(False)
                if error is not None:
                    self._set_status(f"Internal error: {error}", "error")
                    self._toast(f"Assembly failed: {error}", "error")
                    continue
                self._apply_report(report, elapsed, text)
        except queue.Empty:
            pass
        self.after(50, self._poll_results)

    def _apply_report(self, report, elapsed: float, text: str) -> None:
        self.report = report
        self._assembled_text = text

        self.metrics["program"].set_value(report.program_name or "—")
        self.metrics["start"].set_value(f"{report.start_address:06X}")
        self.metrics["length"].set_value(f"{report.program_length:06X}")
        self.metrics["entry"].set_value(f"{report.entry_point:06X}")
        self.metrics["records"].set_value(str(len(report.t_records)))
        problems = len(report.errors)
        self.metrics["problems"].set_value(
            str(problems), Palette.success if problems == 0 else Palette.danger
        )

        self.object_view.set_text(report.object_text)
        self.rearranged_view.set_text(report.rearranged_source)
        self.trace_view.set_text(report.trace_text)

        self.symbol_table.set_rows(self._symbol_rows(report))
        self.literal_table.set_rows(self._literal_rows(report))
        self.problem_table.set_rows(self._problem_rows(report))

        self.editor.set_errors(
            error.line_number
            for error in report.errors
            if error.line_number is not None
        )

        self._update_tab_counts(report)
        self._sync_stepper(report)
        if problems == 0:
            self._set_status(f"Clean assembly · {elapsed * 1000:.0f} ms", "ok")
        else:
            first = next(
                (error for error in report.errors if error.line_number is not None),
                None,
            )
            where = f" · first at line {first.line_number}" if first else ""
            self._set_status(
                f"{problems} problem{'s' if problems != 1 else ''}{where}", "error"
            )

    def _symbol_rows(self, report):
        rows = []
        for record in report.symbols:
            address = f"{record.address:06X}" if record.address is not None else "—"
            status = "defined" if record.defined else "undefined"
            pending = ", ".join(
                f"{reference.address:06X} (L{reference.line.number})"
                for reference in record.pending
            )
            tags = ("bad",) if not record.defined else ()
            rows.append(((record.name, address, status, pending or "—"), tags))
        return rows

    def _literal_rows(self, report):
        rows = []
        for record in report.literals:
            address = f"{record.address:06X}" if record.address is not None else "—"
            if record.error:
                status, detail, tags = "invalid", record.error, ("bad",)
            elif record.placed:
                status, tags = "placed", ("placed",)
                detail = ", ".join(
                    f"{reference.address:06X} (L{reference.line.number})"
                    for reference in record.pending
                )
            else:
                status, tags = "waiting", ("waiting",)
                detail = ", ".join(
                    f"{reference.address:06X} (L{reference.line.number})"
                    for reference in record.pending
                )
            rows.append(
                (
                    (record.text, str(record.length), address, status, detail or "—"),
                    tags,
                )
            )
        return rows

    def _problem_rows(self, report):
        rows = []
        for error in report.errors:
            line = str(error.line_number) if error.line_number is not None else "—"
            rows.append(((line, error.message), ("bad",)))
        return rows

    def _problem_activated(self, values: tuple[str, ...]) -> None:
        line = values[0] if values else ""
        if line.isdigit():
            self.editor.goto_line(int(line))
            self._set_status(f"Jumped to line {line}", "info")

    def _update_tab_counts(self, report) -> None:
        titles = [
            f"Object · {len(report.t_records)}",
            "Rearranged",
            "Trace",
            f"Symbols · {len(report.symbols)}",
            f"Literals · {len(report.literals)}",
            f"Problems · {len(report.errors)}",
        ]
        for index, title in enumerate(titles):
            self.notebook.tab(index, text=title)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        if busy:
            self.assemble_button.configure(state="disabled")
            if not self.progress.winfo_ismapped():
                self.progress.pack(side="left", padx=14, pady=9)
                self.progress.start(14)
            self._set_status("Assembling…", "busy")
        else:
            self.assemble_button.configure(state="normal")
            if self.progress.winfo_ismapped():
                self.progress.stop()
                self.progress.pack_forget()

    def _set_status(self, message: str, kind: str) -> None:
        colors = {
            "ready": Palette.muted,
            "info": Palette.info,
            "busy": Palette.info,
            "ok": Palette.success,
            "error": Palette.danger,
            "warn": Palette.warning,
        }
        color = colors.get(kind, Palette.muted)
        self.status_dot.itemconfigure(self._status_dot, fill=color)
        self.status_label.configure(text=message, foreground=Palette.text_soft if kind != "error" else Palette.danger)

    # ================================================================== files
    def _load_initial(self) -> None:
        if self._initial_source is not None and self._initial_source.is_file():
            try:
                text = _read_text(self._initial_source)
            except OSError:
                text = ""
            self.editor.set_text(text)
            self.current_path = self._initial_source
            self.source_hint = self._initial_source.stem.upper()[:6] or "PROG"
            self._dirty = False
            self.line_label.configure(text=f"{self.editor.line_count()} lines")
            self.file_label.configure(text=self._initial_source.name)
            self._update_title()
            self._start_assembly()
            return

        text, hint = load_sample()
        self.editor.set_text(text)
        self.source_hint = hint
        self.current_path = None
        self._dirty = False
        self.line_label.configure(text=f"{self.editor.line_count()} lines")
        self.file_label.configure(text="TESTFW.txt  ·  sample")
        self._update_title()
        self._start_assembly()

    def load_demo(self) -> None:
        if not self._confirm_discard():
            return
        text, hint = load_sample()
        self.editor.set_text(text)
        self.source_hint = hint
        self.current_path = None
        self._dirty = False
        self.line_label.configure(text=f"{self.editor.line_count()} lines")
        self.file_label.configure(text="TESTFW.txt  ·  sample")
        self._update_title()
        self._start_assembly()
        self._toast("Loaded the demonstration program")

    def open_file(self) -> None:
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(
            title="Open SIC/XE source",
            initialdir=str(PROJECT_ROOT / "input"),
            filetypes=[
                ("SIC/XE source", "*.txt *.sic *.asm"),
                ("Text files", "*.txt"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        source = Path(path)
        try:
            text = _read_text(source)
        except OSError as error:
            self._toast(f"Could not open the file: {error}", "error")
            return
        self.editor.set_text(text)
        self.current_path = source
        self.source_hint = source.stem.upper()[:6] or "PROG"
        self._dirty = False
        self.line_label.configure(text=f"{self.editor.line_count()} lines")
        self.file_label.configure(text=source.name)
        self._update_title()
        self._start_assembly()
        self._toast(f"Opened {source.name}")

    def save_file(self, *, force_dialog: bool = False) -> None:
        path = self.current_path
        if path is None or force_dialog:
            chosen = filedialog.asksaveasfilename(
                title="Save SIC/XE source",
                initialdir=str(path.parent if path else PROJECT_ROOT / "input"),
                initialfile=path.name if path else "PROGRAM.sic",
                defaultextension=".sic",
                filetypes=[("SIC/XE source", "*.sic"), ("Text files", "*.txt"), ("All files", "*.*")],
            )
            if not chosen:
                return
            path = Path(chosen)
        try:
            path.write_text(self.editor.get_text(), encoding="utf-8")
        except OSError as error:
            self._toast(f"Could not save the file: {error}", "error")
            return
        self.current_path = path
        self.source_hint = path.stem.upper()[:6] or "PROG"
        self._dirty = False
        self.file_label.configure(text=path.name)
        self._update_title()
        self._set_status(f"Saved {path.name}", "ok")
        self._toast(f"Saved {path.name}")

    def open_stepper(self) -> None:
        """Open the step-by-step trace viewer for the latest assembly."""
        text = self.editor.get_text()
        report = self.report
        if report is None or text != self._assembled_text:
            # Assemble synchronously so the stepper always matches the editor.
            report = self.service.assemble_text(text, self.source_hint or "PROG")
            self._apply_report(report, 0.0, text)
        if not report.snapshots:
            messagebox.showinfo(
                "Step by step",
                "There is nothing to step through yet - write or open a program first.",
                parent=self,
            )
            return
        from .stepper import StepperWindow

        source_name = self.current_path.name if self.current_path else "TESTFW.txt"
        window = getattr(self, "_stepper", None)
        if window is not None and window.winfo_exists():
            window.view.follow_var.set(True)
            window.set_report(report, preserve=True, source_name=source_name)
            window.view.go(self._step_for_line(report))
            window.deiconify()
            window.lift()
            window.focus_force()
            return
        self._stepper = StepperWindow(
            self, report, fonts=self.fonts, source_name=source_name
        )
        self._stepper.view.go(self._step_for_line(report))

    def _step_for_line(self, report) -> int:
        """Pick the trace step closest to the editor's cursor line."""
        try:
            line = int(self.editor.text.index("insert").split(".")[0])
        except (tk.TclError, ValueError):
            return 0
        if not report.snapshots:
            return 0
        return min(
            range(len(report.snapshots)),
            key=lambda index: abs(report.snapshots[index].line_number - line),
        )

    def _sync_stepper(self, report) -> None:
        """Keep an already-open stepper window in step with the live editor."""
        window = getattr(self, "_stepper", None)
        if window is None:
            return
        try:
            if (
                window.winfo_exists()
                and window.view.report is not None
                and window.view.follow_var.get()
            ):
                source_name = self.current_path.name if self.current_path else "TESTFW.txt"
                window.set_report(report, preserve=True, source_name=source_name)
        except tk.TclError:
            self._stepper = None

    def export_outputs(self) -> None:
        text = self.editor.get_text()
        report = self.report
        if report is None or text != self._assembled_text:
            try:
                report = self.service.assemble_text(text, self.source_hint or "PROG")
            except Exception as error:  # pragma: no cover - defensive
                self._toast(f"Could not assemble: {error}", "error")
                return
            self._apply_report(report, 0.0, text)

        initial = DEFAULT_OUTPUT_DIR if DEFAULT_OUTPUT_DIR.exists() else PROJECT_ROOT
        directory = filedialog.askdirectory(
            title="Choose a folder for the three output files",
            initialdir=str(initial),
            mustexist=True,
        )
        if not directory:
            return

        base = self._output_base(report)
        try:
            files = self.service.write_outputs(report, base, directory)
        except OSError as error:
            self._toast(f"Could not write the outputs: {error}", "error")
            return

        self._set_status(f"Exported 3 files to {Path(directory).name}", "ok")
        self._toast(f"Exported {files.object_path.name} and 2 more files")
        self.notebook.select(0)

    def _output_base(self, report) -> str:
        if self.current_path is not None:
            return base_name_for(self.current_path)
        name = re.sub(r"[^A-Za-z0-9_]", "", report.program_name or "") or "PROGRAM"
        return f"{name.upper()}_student"

    def _copy_view(self, view: ScrollText, title: str) -> None:
        view.copy_all()
        self._set_status(f"Copied the {title.lower()} view", "info")
        self._toast(f"{title} copied to the clipboard")

    # ================================================================== find
    def _show_find(self) -> None:
        if not self.find_bar.winfo_ismapped():
            self.find_bar.pack(
                fill="x",
                padx=12,
                pady=(0, 6),
                before=self.editor,
            )
        try:
            selection = self.editor.text.get("sel.first", "sel.last")
        except tk.TclError:
            selection = ""
        if selection and "\n" not in selection:
            self.find_entry.delete(0, "end")
            self.find_entry.insert(0, selection)
        self.find_entry.focus_set()
        self.find_entry.selection_range(0, "end")
        self._refresh_matches()

    def _hide_find(self) -> None:
        if self.find_bar.winfo_ismapped():
            self.find_bar.pack_forget()
        self.editor.text.tag_remove("match", "1.0", "end")
        self.find_count.configure(text="")
        self.editor.focus_editor()

    def _find_edited(self, _event: tk.Event) -> None:
        if self._find_job is not None:
            self.after_cancel(self._find_job)
        self._find_job = self.after(120, self._refresh_matches)

    def _refresh_matches(self) -> None:
        self._find_job = None
        text = self.editor.text
        text.tag_remove("match", "1.0", "end")
        needle = self.find_entry.get()
        if not needle:
            self.find_count.configure(text="")
            return
        self._matches: list[tuple[str, str]] = []
        index = "1.0"
        while len(self._matches) < 500:
            found = text.search(needle, index, stopindex="end", nocase=True)
            if not found:
                break
            end = f"{found}+{len(needle)}c"
            self._matches.append((found, end))
            text.tag_add("match", found, end)
            index = end
        text.tag_lower("match")
        count = len(self._matches)
        self.find_count.configure(
            text=f"{count} match{'es' if count != 1 else ''}" if count else "no matches"
        )

    def _find_next(self, reverse: bool = False) -> None:
        self._refresh_matches()
        if not getattr(self, "_matches", None):
            return
        current = self.editor.text.index("insert")
        if reverse:
            candidates = [match for match in self._matches if match[0] < current]
            target = candidates[-1] if candidates else self._matches[-1]
        else:
            candidates = [match for match in self._matches if match[0] > current]
            target = candidates[0] if candidates else self._matches[0]
        self.editor.text.mark_set("insert", target[0])
        self.editor.text.see(target[0])
        self.editor.text.tag_add("flash", target[0], target[1])
        self.editor.after(650, lambda: self.editor.text.tag_remove("flash", "1.0", "end"))
        self.editor._paint_current_line()
        line = target[0].split(".")[0]
        self._set_status(f"Match at line {line}", "info")

    # ================================================================= chrome
    def _set_initial_sash(self) -> None:
        if self._closing:
            return
        try:
            width = self.panes.winfo_width()
            self.panes.sashpos(0, max(430, int(width * 0.47)))
        except tk.TclError:
            pass

    def _guard_sash(self, attempt: int = 0) -> None:
        """Recover a sash that the window manager collapsed during start-up."""
        if self._closing:
            return
        try:
            width = self.panes.winfo_width()
            if width > 700 and self.panes.sashpos(0) <= 1:
                self.panes.sashpos(0, max(430, int(width * 0.47)))
        except tk.TclError:
            pass
        if attempt < 5:
            self.after(240, lambda: self._guard_sash(attempt + 1))

    def _on_resize(self, event: tk.Event) -> None:
        if event.widget is not self:
            return
        compact = event.width < 1245
        if compact and self.file_label.winfo_ismapped():
            self.file_label.pack_forget()
        elif not compact and not self.file_label.winfo_ismapped():
            self.file_label.pack(
                side="left", padx=(22, 0), before=self.header_actions
            )
        tight = event.width < 1120
        if tight and self.sample_button.winfo_ismapped():
            self.sample_button.pack_forget()
        elif not tight and not self.sample_button.winfo_ismapped():
            self.sample_button.pack(side="left", padx=4, before=self.header_separator)

    def _update_title(self) -> None:
        name = self.current_path.name if self.current_path else "TESTFW.txt"
        marker = " •" if self._dirty else ""
        self.title(f"{name}{marker}  ·  SIC/XE Studio")
        self.dirty_label.configure(text="unsaved" if self._dirty else "")

    def _confirm_discard(self) -> bool:
        if not self._dirty:
            return True
        return messagebox.askyesno(
            "Discard changes?",
            "This program has unsaved edits. Continue without saving?",
            parent=self,
        )

    def _toast(self, message: str, kind: str = "ok") -> None:
        if self._closing:
            return
        if self._toast_widget is not None:
            try:
                self._toast_widget.destroy()
            except tk.TclError:
                pass
        if self._toast_job is not None:
            self.after_cancel(self._toast_job)

        color = Palette.success if kind == "ok" else Palette.danger
        frame = tk.Frame(
            self,
            background=Palette.raised,
            highlightthickness=1,
            highlightbackground=color,
        )
        tk.Frame(frame, background=color, width=3).pack(side="left", fill="y")
        tk.Label(
            frame,
            text=message,
            background=Palette.raised,
            foreground=Palette.text,
            font=self.fonts.small,
            padx=13,
            pady=9,
        ).pack(side="left")
        self._toast_widget = frame
        self._animate_toast(frame, -34, -62)

        self._toast_job = self.after(2800, self._hide_toast)

    def _animate_toast(self, frame: tk.Widget, y: int, target: int) -> None:
        if not frame.winfo_exists():
            return
        frame.place(relx=1.0, rely=1.0, x=-22, y=y, anchor="se")
        if y > target:
            self.after(14, lambda: self._animate_toast(frame, y - 4, target))

    def _hide_toast(self) -> None:
        self._toast_job = None
        if self._toast_widget is not None:
            try:
                self._toast_widget.destroy()
            except tk.TclError:
                pass
            self._toast_widget = None

    def show_about(self) -> None:
        window = tk.Toplevel(self)
        window.title("About SIC/XE Studio")
        window.configure(background=Palette.bg)
        window.resizable(False, False)
        window.transient(self)
        window.grab_set()

        card = tk.Frame(window, background=Palette.surface, padx=24, pady=20)
        card.pack(padx=1, pady=1)
        tk.Label(
            card,
            text="SIC/XE Studio",
            background=Palette.surface,
            foreground=Palette.text,
            font=self.fonts.brand,
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            card,
            text=f"One-pass assembler · Formats 1–6 · v{VERSION}",
            background=Palette.surface,
            foreground=Palette.accent,
            font=self.fonts.small_bold,
            anchor="w",
        ).pack(anchor="w", pady=(2, 14))

        facts = [
            ("R1", "Rearranges movable data definitions after START."),
            ("R4", "Writes dummy zeros, then correction T records."),
            ("R5", "Places literal pools at LTORG and at END."),
            ("R6", "Relocates with 01F, 00F and 03F half-byte masks."),
            ("R7", "Traces symbols, literals and records line by line."),
            ("R8", "Reports errors with source line numbers."),
        ]
        grid = tk.Frame(card, background=Palette.surface)
        grid.pack(fill="x")
        for row, (tag, text) in enumerate(facts):
            tk.Label(
                grid,
                text=tag,
                background=Palette.surface,
                foreground=Palette.accent,
                font=self.fonts.mono_small,
                width=3,
                anchor="w",
            ).grid(row=row, column=0, sticky="w", pady=2)
            tk.Label(
                grid,
                text=text,
                background=Palette.surface,
                foreground=Palette.text_soft,
                font=self.fonts.small,
                anchor="w",
            ).grid(row=row, column=1, sticky="w", pady=2)

        tk.Frame(card, background=Palette.border, height=1).pack(fill="x", pady=14)
        tk.Label(
            card,
            text="Shortcuts:  F5 assemble  ·  Ctrl+O open  ·  Ctrl+S save  ·  Ctrl+F find",
            background=Palette.surface,
            foreground=Palette.muted,
            font=self.fonts.small,
            anchor="w",
        ).pack(anchor="w")
        ttk.Button(card, text="Close", style="Accent.TButton", command=window.destroy).pack(
            anchor="e", pady=(16, 0)
        )

        window.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - window.winfo_width()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - window.winfo_height()) // 2
        window.geometry(f"+{max(0, x)}+{max(0, y)}")

    def _on_close(self) -> None:
        if not self._confirm_discard():
            return
        self._closing = True
        if self._live_job is not None:
            try:
                self.after_cancel(self._live_job)
            except tk.TclError:
                pass
        self.destroy()


def launch() -> None:
    app = Workbench()
    app.mainloop()
