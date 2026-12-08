"""Step-by-step trace viewer: the R7 trace as a graphical interface (bonus).

The assembler engine already stores the full state after every line of the
rearranged source (``report.snapshots``).  This window lets the user walk
through those states one line at a time - forwards, backwards, or playing
automatically - and shows, for the selected line:

* the line number, LOCCTR, statement, instruction format and object code;
* a plain-language explanation of what the one-pass algorithm did;
* SYMTAB and LITTAB, with the rows that changed highlighted;
* every H/T record produced so far (open T record marked, new records and
  correction records coloured) and, at END, the E record;
* the R1 rearrangement report and the final object program.

No assembly logic lives here; see :mod:`GUI.step_model` for the explanations.
"""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .hover import attach, enable_row_hover, hand_cursor
from .step_model import classify_records, explain_step, group_bytes, instruction_format
from .theme import Palette, Theme
from .widgets import DataTable, MetricCard, ScrollText

SPEEDS = [(0.5, 1600), (1.0, 900), (2.0, 450), (4.0, 200)]

EVENT_STYLE = {
    # kind: (bullet, colour)
    "info": ("•", Palette.text_soft),
    "define": ("＋", Palette.label),
    "forward": ("→", Palette.warning),
    "resolve": ("✓", Palette.success),
    "literal": ("=", Palette.literal),
    "correction": ("↺", "#fdba74"),
    "record": ("▤", Palette.info),
    "error": ("✗", Palette.danger),
}

NEW_BG = "#0f3326"
CORRECTION_BG = "#3b2a10"
CHANGED_BG = Palette.accent_soft


METRIC_HELP = {
    "line": "Line number in your source file of the statement being assembled",
    "locctr": "LOCCTR: the address counter - where the next byte will go",
    "symbols": "Labels in SYMTAB (in brackets: how many are still undefined forward references)",
    "literals": "Literals in LITTAB (in brackets: how many wait for the next LTORG or END)",
    "records": "T (text) records already written to the object program",
    "errors": "Errors found up to and including this step",
}


def _window_geometry(widget: tk.Misc) -> str:
    """A large window that still fits the screen the user actually has."""
    width = min(1440, widget.winfo_screenwidth() - 80)
    height = min(900, widget.winfo_screenheight() - 110)
    return f"{max(1100, width)}x{max(700, height)}"


class StepperView(ttk.Frame):
    """The whole step-by-step viewer; can live in any Tk container."""

    def __init__(
        self,
        master: tk.Misc,
        *,
        fonts,
        report=None,
        title: str = "",
        source_name: str = "",
        embedded: bool = False,
        on_step=None,
        on_problem=None,
    ) -> None:
        super().__init__(master, style="Bg.TFrame")
        self.fonts = fonts
        # ``embedded`` means a host window (the studio) owns file handling, so
        # the Open/Sample/Follow controls are not drawn here.
        self.embedded = embedded
        self.on_step = on_step
        self.on_problem = on_problem
        self.on_play_state = None
        self.report = None
        self.index = 0
        self._playing = False
        self._play_job: str | None = None
        self._speed = 1
        self._syncing = False
        self._title = title
        self._source_name = source_name
        self._tooltips = []

        family = fonts.mono.actual("family")
        self.big_mono = tkfont.Font(root=self, family=family, size=15, weight="bold")
        self.code_mono = tkfont.Font(root=self, family=family, size=13)

        self._build()
        if report is not None:
            self.set_report(report)

    # ================================================================ build
    def _build(self) -> None:
        self._build_controls()
        self._build_metrics()
        self._build_hint()

        body = ttk.Frame(self, style="Bg.TFrame", padding=(13, 0, 13, 11))
        body.pack(fill="both", expand=True)
        panes = ttk.Panedwindow(body, orient="horizontal")
        panes.pack(fill="both", expand=True)

        left = ttk.Frame(panes, style="Card.TFrame")
        right = ttk.Frame(panes, style="Bg.TFrame")
        panes.add(left, weight=4)
        panes.add(right, weight=6)

        self._build_program(left)
        self._build_state(right)

    def _build_controls(self) -> None:
        bar = ttk.Frame(self, style="Card.TFrame", padding=(14, 10))
        bar.pack(fill="x")
        ttk.Frame(self, style="Line.TFrame", height=1).pack(fill="x")

        buttons = ttk.Frame(bar, style="Card.TFrame")
        buttons.pack(side="left")

        def button(text, command, style="Ghost.TButton", tip=None, **pack):
            widget = ttk.Button(buttons, text=text, style=style, command=command, takefocus=0, width=0)
            widget.pack(side="left", padx=2, **pack)
            hand_cursor(widget)
            if tip:
                self._tooltips.append(attach(widget, tip))
            return widget

        button("⏮ First", self.first, tip="Jump to the START line")
        button("◀ Prev", self.prev, tip="Previous source line (Left arrow)")
        self.play_button = button(
            "▶ Play", self.toggle_play, style="Accent.TButton",
            tip="Play the assembly automatically (Space)",
        )
        button("Next ▶", self.next, tip="Next source line (Right arrow)")
        button("Last ⏭", self.last, tip="Jump to the END line")
        self.speed_button = button(
            "Speed 1×", self.cycle_speed, tip="Cycle through ½×, 1×, 2× and 4×"
        )

        self.follow_var = tk.BooleanVar(value=True)
        if not self.embedded:
            button(
                "Open…", self.open_file, tip="Open another SIC/XE source file  ·  Ctrl+O"
            )
            button(
                "Sample", self.load_sample, tip="Reload the bundled TESTFW program"
            )
            follow = ttk.Checkbutton(
                buttons, text="Follow live", variable=self.follow_var, takefocus=0
            )
            follow.pack(side="left", padx=(10, 2))
            hand_cursor(follow)
            self._tooltips.append(
                attach(
                    follow,
                    "Refresh this window when the workbench assembles new edits",
                )
            )

        self.step_label = ttk.Label(bar, text="Step 0 / 0", style="Accent.TLabel")
        self.step_label.pack(side="right", padx=(12, 0))

        self.scale_var = tk.DoubleVar(value=0)
        self.scale = ttk.Scale(
            bar, from_=0, to=1, orient="horizontal",
            style="Accent.Horizontal.TScale",
            variable=self.scale_var, command=self._scale_moved,
        )
        self.scale.pack(side="left", fill="x", expand=True, padx=(16, 4))
        self._tooltips.append(
            attach(self.scale, "Drag to scrub through the rearranged program")
        )

    def _build_metrics(self) -> None:
        strip = ttk.Frame(self, style="Bg.TFrame", padding=(13, 10, 13, 10))
        strip.pack(fill="x")
        self.metrics: dict[str, MetricCard] = {}
        captions = [
            ("line", "Source line"),
            ("locctr", "LOCCTR"),
            ("symbols", "Symbols (undef.)"),
            ("literals", "Literals (waiting)"),
            ("records", "T records"),
            ("errors", "Errors so far"),
        ]
        for column, (key, caption) in enumerate(captions):
            card = MetricCard(strip, caption, fonts=self.fonts)
            card.grid(row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 6, 0))
            strip.columnconfigure(column, weight=1, uniform="m")
            self.metrics[key] = card
            self._tooltips.append(attach(card, METRIC_HELP[key]))

    def _build_hint(self) -> None:
        hint = ttk.Frame(self, style="Card.TFrame", padding=(15, 4))
        hint.pack(side="bottom", fill="x")
        ttk.Frame(hint, style="Line.TFrame", height=1).pack(fill="x", pady=(0, 4))
        row = ttk.Frame(hint, style="Card.TFrame")
        row.pack(fill="x")
        ttk.Label(
            row,
            text="← → step   ·   Home / End jump   ·   Space play / pause   ·   Ctrl+O open",
            style="Muted.TLabel",
        ).pack(side="left")
        self.file_note = ttk.Label(
            row, text="R7 trace · one pass over the rearranged source", style="Muted.TLabel"
        )
        self.file_note.pack(side="right")

    def _section(self, parent: tk.Misc, text: str, note: str = "") -> ttk.Frame:
        head = ttk.Frame(parent, style="Card.TFrame", padding=(12, 8, 12, 4))
        head.pack(fill="x")
        ttk.Label(head, text=text, style="Section.TLabel").pack(side="left")
        label = ttk.Label(head, text=note, style="Muted.TLabel")
        label.pack(side="right")
        return label

    # ------------------------------------------------------------ left side
    def _build_program(self, parent: ttk.Frame) -> None:
        notebook = ttk.Notebook(parent)
        notebook.pack(fill="both", expand=True, padx=8, pady=8)
        self.left_notebook = notebook

        # Program listing (one row per trace step)
        tab = ttk.Frame(notebook, style="Card.TFrame")
        columns = [
            ("step", "#", 44, "e"),
            ("line", "Line", 52, "e"),
            ("loc", "LOCCTR", 78, "w"),
            ("stmt", "Statement", 230, "w"),
            ("code", "Object code", 138, "w"),
        ]
        self.listing = ttk.Treeview(
            tab, columns=[c[0] for c in columns], show="headings", selectmode="browse"
        )
        for cid, label, width, anchor in columns:
            self.listing.heading(cid, text=label, anchor=anchor)
            self.listing.column(cid, width=width, minwidth=40, anchor=anchor, stretch=cid == "stmt")
        self.listing.tag_configure("odd", background="#111a24")
        self.listing.tag_configure("err", foreground=Palette.danger)
        self.listing.tag_configure("dir", foreground=Palette.directive)
        self.listing.tag_configure("future", foreground=Palette.muted)
        enable_row_hover(self.listing)
        bar = ttk.Scrollbar(tab, orient="vertical", command=self.listing.yview)
        self.listing.configure(yscrollcommand=bar.set)
        self.listing.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        tab.rowconfigure(0, weight=1)
        tab.columnconfigure(0, weight=1)
        self.listing.bind("<<TreeviewSelect>>", self._listing_selected)
        notebook.add(tab, text="Rearranged")

        # R1 report
        self.r1_table = DataTable(
            notebook,
            columns=[
                ("status", "Result", 80, "w"),
                ("line", "Line", 56, "w"),
                ("label", "Variable", 100, "w"),
                ("reason", "Reason / blocking instruction", 320, "w"),
            ],
            empty_text="No variable definitions to rearrange.",
        )
        self.r1_table.tree.tag_configure("moved", foreground=Palette.success)
        self.r1_table.tree.tag_configure("stayed", foreground=Palette.warning)
        notebook.add(self.r1_table, text="R1")

        # Final object program
        final = ttk.Frame(notebook, style="Card.TFrame")
        self.final_view = ScrollText(final, fonts=self.fonts, color_records=True)
        self.final_view.pack(fill="both", expand=True, padx=6, pady=6)
        notebook.add(final, text="Object")

        # R8 problems
        self.problem_table = DataTable(
            notebook,
            columns=[
                ("line", "Line", 56, "w"),
                ("message", "Problem", 420, "w"),
            ],
            empty_text="No problems: the program assembles cleanly.",
            on_activate=self._problem_activated,
        )
        self.problem_table.tree.tag_configure("bad", foreground=Palette.danger)
        notebook.add(self.problem_table, text="Problems")
        self._problem_tab = self.problem_table

    # ----------------------------------------------------------- right side
    def _build_state(self, parent: ttk.Frame) -> None:
        # Current line card
        card = ttk.Frame(parent, style="Card.TFrame")
        card.pack(fill="x")
        self.where_label = self._section(card, "CURRENT LINE")
        inner = tk.Frame(card, background=Palette.surface, padx=14, pady=4)
        inner.pack(fill="x")
        top = tk.Frame(inner, background=Palette.surface)
        top.pack(fill="x")
        self.badge = tk.Label(
            top, text="", font=self.fonts.small_bold, background=Palette.raised,
            foreground=Palette.text_soft, padx=10, pady=3,
        )
        self.badge.pack(side="right", padx=(8, 0))
        self.statement_label = tk.Label(
            top, text="", font=self.big_mono, background=Palette.surface,
            foreground=Palette.accent, anchor="w",
        )
        self.statement_label.pack(side="left", fill="x", expand=True)
        row = tk.Frame(inner, background=Palette.surface)
        row.pack(fill="x", pady=(0, 4))
        self.code_label = tk.Label(
            row, text="", font=self.code_mono, background=Palette.surface,
            foreground=Palette.text, anchor="w",
        )
        self.code_label.pack(side="left")
        self.next_label = tk.Label(
            row, text="", font=self.fonts.small, background=Palette.surface,
            foreground=Palette.muted, anchor="e",
        )
        self.next_label.pack(side="right")

        self._section(card, "WHAT THE ASSEMBLER DID")
        self.events = tk.Text(
            card, height=7, wrap="word", bd=0, highlightthickness=0,
            background=Palette.editor_bg, foreground=Palette.text,
            font=self.fonts.small, padx=12, pady=8, cursor="arrow",
            spacing1=2, spacing3=2,
        )
        self.events.pack(fill="x", padx=10, pady=(0, 10))
        for kind, (_, colour) in EVENT_STYLE.items():
            self.events.tag_configure(f"b_{kind}", foreground=colour, font=self.fonts.ui_bold)
        self.events.tag_configure("text", lmargin2=22)
        self.events.configure(state="disabled")

        # Tables and records, split vertically
        split = ttk.Panedwindow(parent, orient="vertical")
        split.pack(fill="both", expand=True, pady=(9, 0))

        tables = ttk.Panedwindow(split, orient="horizontal")
        split.add(tables, weight=2)

        sym_frame = ttk.Frame(tables, style="Card.TFrame")
        self.sym_note = self._section(sym_frame, "SYMTAB  ·  labels", "")
        self.sym_table = DataTable(
            sym_frame,
            columns=[
                ("name", "Name", 90, "w"),
                ("address", "Address", 86, "w"),
                ("status", "Status", 96, "w"),
                ("pending", "Pending forward refs", 200, "w"),
            ],
            empty_text="SYMTAB is empty",
        )
        self.sym_table.tree.tag_configure("changed", background=CHANGED_BG)
        self.sym_table.tree.configure(height=4)
        self.sym_table.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        tables.add(sym_frame, weight=1)

        lit_frame = ttk.Frame(tables, style="Card.TFrame")
        self.lit_note = self._section(lit_frame, "LITTAB  ·  literals", "")
        self.lit_table = DataTable(
            lit_frame,
            columns=[
                ("text", "Literal", 80, "w"),
                ("length", "Len", 44, "w"),
                ("address", "Address", 86, "w"),
                ("status", "Status", 88, "w"),
                ("pending", "Pending refs", 160, "w"),
            ],
            empty_text="LITTAB is empty",
        )
        self.lit_table.tree.tag_configure("changed", background=CHANGED_BG)
        self.lit_table.tree.configure(height=4)
        self.lit_table.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        tables.add(lit_frame, weight=1)

        rec_frame = ttk.Frame(split, style="Card.TFrame")
        self.rec_note = self._section(rec_frame, "OBJECT RECORDS SO FAR")
        legend = tk.Frame(rec_frame, background=Palette.surface)
        legend.pack(fill="x", padx=12)
        for text, bg, fg in (
            ("new on this line", NEW_BG, Palette.text),
            ("correction record", CORRECTION_BG, Palette.text),
            ("open (not yet written)", Palette.surface, Palette.muted),
        ):
            tk.Label(
                legend, text=f"  {text}  ", background=bg, foreground=fg,
                font=self.fonts.small,
            ).pack(side="left", padx=(0, 8))
        self.records = tk.Text(
            rec_frame, height=7, wrap="none", bd=0, highlightthickness=0,
            background=Palette.editor_bg, foreground=Palette.text,
            font=self.fonts.mono_small, padx=12, pady=8, cursor="arrow",
        )
        rbar = ttk.Scrollbar(rec_frame, orient="vertical", command=self.records.yview)
        self.records.configure(yscrollcommand=rbar.set)
        rbar.pack(side="right", fill="y", pady=8)
        self.records.pack(fill="both", expand=True, padx=(10, 0), pady=8)
        self.records.tag_configure("H", foreground=Palette.accent)
        self.records.tag_configure("E", foreground=Palette.warning)
        self.records.tag_configure("T", foreground=Palette.info)
        self.records.tag_configure("new", background=NEW_BG)
        self.records.tag_configure("correction", background=CORRECTION_BG)
        self.records.tag_configure("open", foreground=Palette.muted)
        self.records.tag_configure("mark", foreground=Palette.muted, font=self.fonts.small)
        self.records.configure(state="disabled")
        split.add(rec_frame, weight=2)

    # ================================================================== API
    def set_report(self, report, *, preserve: bool = False, source_name: str | None = None) -> None:
        """Load a report.  ``preserve`` keeps the current step when possible.

        The workbench calls this with ``preserve=True`` while the user edits, so
        an open viewer follows the live assembly instead of jumping back to
        START after every keystroke.
        """
        self.stop()
        if source_name:
            self._source_name = source_name
        previous_index = self.index if preserve and self.report is not None else 0
        self.report = report
        snaps = report.snapshots
        self.listing.delete(*self.listing.get_children())
        for i, snap in enumerate(snaps):
            tags = ["odd"] if i % 2 else []
            if snap.errors:
                tags.append("err")
            elif not snap.code:
                tags.append("dir")
            self.listing.insert(
                "", "end", iid=str(i),
                values=(i + 1, snap.line_number, f"{snap.locctr:06X}",
                        snap.statement, group_bytes(snap.code)),
                tags=tags,
            )

        self.r1_table.set_rows(
            (
                ("MOVED" if d.moved else "STAYED", d.line_number, d.label, d.reason),
                ("moved",) if d.moved else ("stayed",),
            )
            for d in report.rearrangement.decisions
        )
        self.final_view.set_text(report.object_text)
        self._paint_problems(report)
        name = self._source_name or report.program_name or "program"
        self.file_note.configure(text=f"{name} · {len(snaps)} steps")
        self._update_window_title()
        self.scale.configure(to=max(0, len(snaps) - 1))
        self.go(previous_index)

    def _paint_problems(self, report) -> None:
        errors = list(report.errors)
        self.problem_table.set_rows(
            (("-" if e.line_number is None else e.line_number, e.message), ("bad",))
            for e in errors
        )
        label = f"Problems ({len(errors)})" if errors else "Problems"
        try:
            self.left_notebook.tab(self._problem_tab, text=label)
        except tk.TclError:  # pragma: no cover
            pass

    def _problem_activated(self, values) -> None:
        if self.on_problem is None:
            return
        try:
            self.on_problem(int(values[0]))
        except ValueError:
            pass

    def _update_window_title(self) -> None:
        """Keep the OS window title in sync when a file is opened here."""
        if self.embedded:
            return  # the host window owns its title
        top = self.winfo_toplevel()
        name = self._source_name or "program"
        try:
            if isinstance(top, tk.Toplevel):
                top.title(f"Step-by-step assembly · {name}")
            else:
                top.title(f"SIC/XE Studio · Step-by-step assembly · {name}")
        except tk.TclError:  # pragma: no cover - window already gone
            pass

    # ============================================================== file menu
    def open_file(self) -> None:
        from .service import PROJECT_ROOT

        chosen = filedialog.askopenfilename(
            parent=self.winfo_toplevel(),
            title="Open SIC/XE source",
            initialdir=str(PROJECT_ROOT / "input"),
            filetypes=[
                ("SIC/XE source", "*.txt *.sic *.asm"),
                ("Text files", "*.txt"),
                ("All files", "*.*"),
            ],
        )
        if chosen:
            self.load_path(chosen)

    def load_path(self, path: str | Path) -> bool:
        """Assemble ``path`` and display it without touching the workbench."""
        try:
            from .service import AssemblerService

            report = AssemblerService().assemble_file(path)
        except OSError as error:
            messagebox.showerror(
                "Open failed", f"Could not read {path}:\n{error}",
                parent=self.winfo_toplevel(),
            )
            return False
        self._source_name = Path(path).name
        # The viewer now shows a file the workbench does not own: stop the live
        # sync so the next keystroke there cannot silently replace it.
        self.follow_var.set(False)
        self.set_report(report, source_name=self._source_name)
        return True

    def load_sample(self) -> None:
        from .service import AssemblerService, load_sample

        text, hint = load_sample()
        self._source_name = "TESTFW.txt"
        self.follow_var.set(False)
        self.set_report(
            AssemblerService().assemble_text(text, hint),
            source_name=self._source_name,
        )

    def go(self, index: int) -> None:
        if self.report is None or not self.report.snapshots:
            self.step_label.configure(text="No trace (empty program)")
            if self.on_step is not None:
                self.on_step(None)
            return
        snaps = self.report.snapshots
        index = max(0, min(index, len(snaps) - 1))
        self.index = index
        current = snaps[index]
        previous = snaps[index - 1] if index > 0 else None

        records = classify_records(
            previous.records if previous else None, current.records, current.locctr
        )
        explanation = explain_step(previous, current, records)

        self._paint_header(current, index, len(snaps))
        self._paint_events(explanation)
        self._paint_badge(current, explanation)
        self._paint_next(snaps, index)
        self._pulse(self.events)
        self._paint_tables(previous, current)
        self._paint_records(records)
        self._paint_metrics(current)
        if self.on_step is not None:
            self.on_step(current)

        self._syncing = True
        try:
            self.scale_var.set(index)
            iid = str(index)
            self.listing.selection_set(iid)
            total = len(snaps)
            if total > 1:
                self.listing.yview_moveto(max(0.0, (index - 8) / total))
            self.listing.see(iid)
        finally:
            self._syncing = False

    def index_for_line(self, line: int) -> int | None:
        """First step whose source line is ``line`` (None when not executed)."""
        if self.report is None:
            return None
        for i, snap in enumerate(self.report.snapshots):
            if snap.line_number == line:
                return i
        return None

    def first(self) -> None:
        self.stop()
        self.go(0)

    def last(self) -> None:
        self.stop()
        if self.report:
            self.go(len(self.report.snapshots) - 1)

    def next(self) -> None:
        self.go(self.index + 1)

    def prev(self) -> None:
        self.stop()
        self.go(self.index - 1)

    def toggle_play(self) -> None:
        if self._playing:
            self.stop()
            return
        if self.report is None:
            return
        if self.index >= len(self.report.snapshots) - 1:
            self.go(0)
        self._playing = True
        self.play_button.configure(text="⏸ Pause")
        if self.on_play_state is not None:
            self.on_play_state(True)
        self._schedule()

    def stop(self) -> None:
        self._playing = False
        if self._play_job is not None:
            try:
                self.after_cancel(self._play_job)
            except tk.TclError:
                pass
            self._play_job = None
        if hasattr(self, "play_button"):
            self.play_button.configure(text="▶ Play")
            if self.on_play_state is not None:
                self.on_play_state(False)

    def cycle_speed(self) -> None:
        self._speed = (self._speed + 1) % len(SPEEDS)
        factor = SPEEDS[self._speed][0]
        label = f"{factor:g}×"
        self.speed_button.configure(text=f"Speed {label}")

    # ============================================================ painting
    def _paint_header(self, snap, index: int, total: int) -> None:
        self.step_label.configure(text=f"Step {index + 1} / {total}")
        line = self._source_line(snap.line_number)
        fmt = instruction_format(line.op) if line is not None else ""
        self.where_label.configure(
            text=f"line {snap.line_number}  ·  LOCCTR {snap.locctr:06X}  ·  {fmt}"
        )
        self.statement_label.configure(text=" ".join(snap.statement.split()) or "(blank)")
        if snap.errors:
            self.code_label.configure(text="no object code (error)", foreground=Palette.danger)
        elif snap.code:
            self.code_label.configure(
                text=f"object code  {group_bytes(snap.code)}", foreground=Palette.text
            )
        else:
            self.code_label.configure(text="no object code", foreground=Palette.muted)

    BADGES = {
        "forward": ("FORWARD REFERENCE", Palette.warning),
        "resolve": ("SYMBOL RESOLVED", Palette.success),
        "correction": ("CORRECTION RECORD", "#fdba74"),
        "literal": ("LITERAL", Palette.literal),
        "error": ("ERROR", Palette.danger),
        "define": ("LABEL DEFINED", Palette.label),
    }

    def _paint_badge(self, snap, explanation) -> None:
        """One coloured word that says what kind of step this is."""
        kinds = [event.kind for event in explanation.events]
        for kind in ("error", "correction", "resolve", "forward", "literal", "define"):
            if kind in kinds:
                text, colour = self.BADGES[kind]
                break
        else:
            line = self._source_line(snap.line_number)
            fmt = instruction_format(line.op) if line is not None else ""
            text = "DIRECTIVE" if fmt == "Directive" else "INSTRUCTION" if snap.code else "STEP"
            colour = Palette.directive if text == "DIRECTIVE" else Palette.accent
        self.badge.configure(text=f"  {text}  ", foreground=colour)

    def _paint_next(self, snaps, index: int) -> None:
        if index + 1 < len(snaps):
            nxt = snaps[index + 1]
            self.next_label.configure(
                text=f"next  ▸  line {nxt.line_number}:  {' '.join(nxt.statement.split())}"
            )
        else:
            self.next_label.configure(text="last step  ·  the object program is complete")

    def _pulse(self, widget: tk.Text, step: int = 0, steps: int = 7) -> None:
        """Flash the explanation box so a step change is visible."""
        from .widgets import blend

        job = getattr(self, "_pulse_job", None)
        if step == 0 and job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        widget.configure(background=blend(Palette.accent_soft, Palette.editor_bg, step / steps))
        if step < steps:
            self._pulse_job = self.after(
                40, lambda: self._pulse(widget, step + 1, steps)
            )
        else:
            self._pulse_job = None

    def _paint_events(self, explanation) -> None:
        text = self.events
        text.configure(state="normal")
        text.delete("1.0", "end")
        for i, event in enumerate(explanation.events):
            bullet, _ = EVENT_STYLE.get(event.kind, EVENT_STYLE["info"])
            if i:
                text.insert("end", "\n")
            text.insert("end", f"{bullet}  ", (f"b_{event.kind}",))
            text.insert("end", event.text, ("text",))
        text.configure(state="disabled")
        text.update_idletasks()
        try:
            lines = text.count("1.0", "end", "displaylines")
            lines = lines[0] if isinstance(lines, tuple) else lines
        except tk.TclError:
            lines = None
        if not lines:
            lines = int(text.index("end-1c").split(".")[0])
        text.configure(height=max(3, min(8, (lines or 3) + 1)))

    def _paint_tables(self, previous, current) -> None:
        prev_syms = {r.name: r for r in previous.symbols} if previous else {}
        rows = []
        for row in current.symbols:
            before = prev_syms.get(row.name)
            changed = (
                before is None
                or before.defined != row.defined
                or before.pending != row.pending
            )
            tags = []
            if not row.defined:
                tags.append("waiting")
            if changed and previous is not None:
                tags.append("changed")
            rows.append((
                (
                    row.name,
                    f"{row.address:06X}" if row.address is not None else "------",
                    "defined" if row.defined else "UNDEFINED",
                    ", ".join(row.pending) or "-",
                ),
                tags,
            ))
        self.sym_table.set_rows(rows)
        undefined = sum(1 for r in current.symbols if not r.defined)
        self.sym_note.configure(text=f"{len(current.symbols)} names · {undefined} undefined")

        prev_lits = {r.text: r for r in previous.literals} if previous else {}
        rows = []
        for row in current.literals:
            before = prev_lits.get(row.text)
            changed = (
                before is None
                or before.placed != row.placed
                or before.pending != row.pending
            )
            status = "bad" if row.error else ("placed" if row.placed else "waiting")
            tags = ["bad" if row.error else ("placed" if row.placed else "waiting")]
            if changed and previous is not None:
                tags.append("changed")
            rows.append((
                (
                    row.text,
                    row.length,
                    f"{row.address:06X}" if row.address is not None else "------",
                    status,
                    row.error or (", ".join(row.pending) or "-"),
                ),
                tags,
            ))
        self.lit_table.set_rows(rows)
        waiting = sum(1 for r in current.literals if not r.placed)
        self.lit_note.configure(text=f"{len(current.literals)} literals · {waiting} waiting")

    def _paint_records(self, records) -> None:
        text = self.records
        text.configure(state="normal")
        text.delete("1.0", "end")
        for i, record in enumerate(records):
            if i:
                text.insert("end", "\n")
            tags = [record.kind]
            if record.status in ("new", "correction"):
                tags.append(record.status)
            if record.is_open:
                tags.append("open")
            text.insert("end", record.spaced(), tuple(tags))
            if record.is_open:
                text.insert("end", "    ◂ open T record", ("mark",))
            elif record.status == "correction":
                text.insert("end", "    ◂ correction", ("mark",))
        text.configure(state="disabled")
        highlighted = [
            i + 1 for i, r in enumerate(records) if r.status in ("new", "correction")
        ]
        text.see("end")
        if highlighted:
            text.see(f"{highlighted[0]}.0")
            text.see(f"{highlighted[-1]}.0")

        t_count = sum(1 for r in records if r.kind == "T" and not r.is_open)
        corrections = sum(1 for r in records if r.status == "correction")
        note = f"{t_count} written"
        if corrections:
            note += f" · {corrections} correction{'s' if corrections != 1 else ''} on this line"
        self.rec_note.configure(text=note)

    def _paint_metrics(self, snap) -> None:
        self.metrics["line"].set_value(str(snap.line_number))
        self.metrics["locctr"].set_value(f"{snap.locctr:06X}", Palette.accent)
        undefined = sum(1 for r in snap.symbols if not r.defined)
        self.metrics["symbols"].set_value(
            f"{len(snap.symbols)} ({undefined})",
            Palette.warning if undefined else None,
        )
        waiting = sum(1 for r in snap.literals if not r.placed)
        self.metrics["literals"].set_value(
            f"{len(snap.literals)} ({waiting})",
            Palette.warning if waiting else None,
        )
        self.metrics["records"].set_value(
            str(sum(1 for r in snap.records if r.startswith("T") and not r.endswith("(open)")))
        )
        errors = 0
        for s in self.report.snapshots[: self.index + 1]:
            errors += len(s.errors)
        self.metrics["errors"].set_value(
            str(errors), Palette.danger if errors else Palette.success
        )

    # ============================================================== helpers
    def _source_line(self, number: int):
        if self.report is None:
            return None
        for line in self.report.lines:
            if line.number == number:
                return line
        return None

    def _schedule(self) -> None:
        if not self._playing:
            return
        self._play_job = self.after(SPEEDS[self._speed][1], self._tick)

    def _tick(self) -> None:
        self._play_job = None
        if not self._playing or self.report is None:
            return
        if self.index >= len(self.report.snapshots) - 1:
            self.stop()
            return
        self.go(self.index + 1)
        self._schedule()

    def _scale_moved(self, value: str) -> None:
        if self._syncing:
            return
        index = int(round(float(value)))
        if index != self.index:
            self.stop()
            self.go(index)

    def _listing_selected(self, _event) -> None:
        if self._syncing:
            return
        selection = self.listing.selection()
        if selection:
            index = int(selection[0])
            if index != self.index:
                self.stop()
                self.go(index)

    def bind_keys(self, window: tk.Misc) -> None:
        def key(handler):
            def run(_event):
                handler()
                return "break"
            return run

        window.bind("<Right>", key(self.next))
        window.bind("<Left>", key(self.prev))
        window.bind("<Home>", key(self.first))
        window.bind("<End>", key(self.last))
        window.bind("<space>", key(self.toggle_play))
        window.bind("<Control-o>", key(self.open_file))


class StepperWindow(tk.Toplevel):
    """A separate window opened from the workbench."""

    def __init__(self, master: tk.Misc, report, *, fonts, title: str = "", source_name: str = "") -> None:
        super().__init__(master)
        self.configure(background=Palette.bg)
        name = getattr(report, "program_name", "") or title or "program"
        self.title(f"Step-by-step assembly · {name}")
        self.geometry(_window_geometry(self))
        self.minsize(1100, 700)
        self.view = StepperView(
            self, fonts=fonts, report=report, source_name=source_name
        )
        self.view.pack(fill="both", expand=True)
        self.view.bind_keys(self)
        self.bind("<Escape>", lambda _event: self._close())
        self.protocol("WM_DELETE_WINDOW", self._close)

    def set_report(self, report, *, preserve: bool = False, source_name: str | None = None) -> None:
        self.view.set_report(report, preserve=preserve, source_name=source_name)

    def _close(self) -> None:
        self.view.stop()
        self.destroy()


def launch_stepper(source: str | Path | None = None) -> None:
    """Open the step-by-step studio (``python main.py --step [FILE]``)."""
    from .studio import launch_studio

    launch_studio(source)
