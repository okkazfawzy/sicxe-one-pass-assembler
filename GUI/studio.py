"""SIC/XE Step Studio: the step-by-step assembler as one focused window.

The window combines everything needed to learn how the one-pass assembler
works on a real program:

* an editable **Source** tab - open a file, fix it, save it;
* the **step viewer** (play, pause, scrub) that re-assembles automatically as
  the source changes and highlights the current line in the editor;
* **Export** of the three deliverables (object, trace, rearranged source).

No assembly logic lives here.  Text goes to :class:`app.service.AssemblerService`
and the report that comes back is handed to :class:`GUI.stepper.StepperView`.
"""

from __future__ import annotations

import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .service import (
    DEFAULT_OUTPUT_DIR,
    PROJECT_ROOT,
    AssemblerService,
    base_name_for,
    load_sample,
)

from .editor import CodeEditor
from .hover import attach, hand_cursor
from .stepper import StepperView, _window_geometry
from .theme import Palette, Theme

LIVE_DELAY_MS = 380
SOURCE_TYPES = [
    ("SIC/XE source", "*.txt *.sic *.asm"),
    ("Text files", "*.txt"),
    ("All files", "*.*"),
]

GUIDE = [
    ("What is this?", [
        "A one-pass SIC/XE assembler that you can watch work. Every line of your "
        "program is processed exactly once, from top to bottom, and the window "
        "shows what changed after each line.",
    ]),
    ("How to use it", [
        "1.  Open a file (Ctrl+O) or press Sample, or just type in the Source tab.",
        "2.  Edit freely - the trace is rebuilt as you type and keeps your place.",
        "3.  Step with Next / Prev, press Play, or drag the slider.",
        "4.  Pick the output folder (📁 button), then press Export (Ctrl+E) to write "
        "the object program, trace and rearranged source there.",
    ]),
    ("What you see on each step", [
        "CURRENT LINE - the statement being assembled, its LOCCTR (address "
        "counter) and its object code.",
        "WHAT THE ASSEMBLER DID - the one-pass decisions in plain words.",
        "SYMTAB - labels. UNDEFINED means a forward reference is waiting for it.",
        "LITTAB - literals (=C'..', =X'..') waiting for the next LTORG or END.",
        "OBJECT RECORDS - H header, T text records (max 30 bytes) and the E "
        "record. Green = created on this line, orange = a correction record "
        "that patches an earlier forward reference.",
    ]),
    ("Left tabs", [
        "Source - your editable program; the current step is highlighted. "
        "Click a line number to jump to its step.",
        "Rearranged - the order actually assembled (R1 moves safe "
        "variable definitions up under START).",
        "R1 - which variables moved and why others stayed.",
        "Object - the finished H/T/E object program.",
        "Problems - errors found so far; double-click to jump to the line.",
    ]),
    ("Keyboard", [
        "← →  step (when the editor is not focused)    Alt+← Alt+→  step from anywhere",
        "F5  play / pause    Alt+Home / Alt+End  first / last step",
        "Ctrl+O open    Ctrl+S save    Ctrl+Shift+S save as    Ctrl+E export    Ctrl+Shift+E choose export folder    F1 this guide",
        "Esc  leave the editor so the arrow keys step again",
    ]),
]


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        return path.read_text(encoding="latin-1")


class StepStudio(tk.Tk):
    """Main window: editable source + step-by-step trace + export."""

    def __init__(self, initial_source: Path | None = None, service: AssemblerService | None = None) -> None:
        super().__init__()
        self.service = service or AssemblerService()
        self.theme = Theme(self)
        self.fonts = self.theme.fonts

        self.current_path: Path | None = None
        self.display_name = "TESTFW.txt"
        self.source_hint = "PROG"
        self.report = None
        self._dirty = False
        self._live_job: str | None = None
        self._toast_widget: tk.Frame | None = None
        self._toast_job: str | None = None
        self._closing = False
        self.output_dir: Path = DEFAULT_OUTPUT_DIR
        self._folder_chosen = False
        self._tooltips: list = []

        self.title("SIC/XE Step Studio")
        self.configure(background=Palette.bg)
        self.geometry(_window_geometry(self))
        self.minsize(1100, 700)

        self._build()
        self._bind_shortcuts()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._load_initial(initial_source)

    # ================================================================ build
    def _build(self) -> None:
        self._build_header()
        self._build_status()

        self.view = StepperView(
            self,
            fonts=self.fonts,
            embedded=True,
            on_step=self._step_changed,
            on_problem=self._jump_to_line,
        )
        self.view.on_play_state = self._play_state_changed
        self.view.pack(fill="both", expand=True)

        self.editor = CodeEditor(
            self.view.left_notebook,
            fonts=self.fonts,
            on_change=self._source_changed,
            on_cursor=self._cursor_changed,
            on_line_click=self._line_clicked,
        )
        self.view.left_notebook.insert(0, self.editor, text="Source")
        self.view.left_notebook.select(0)

    def _build_header(self) -> None:
        bar = ttk.Frame(self, style="Card.TFrame", padding=(16, 11))
        bar.pack(fill="x")
        self.progress = tk.Canvas(self, height=3, highlightthickness=0, background=Palette.border)
        self.progress.pack(fill="x")
        self._progress_bar = self.progress.create_rectangle(0, 0, 0, 3, fill=Palette.accent, outline="")
        self._progress_now = 0.0
        self._progress_goal = 0.0
        self._progress_job: str | None = None

        brand = ttk.Frame(bar, style="Card.TFrame")
        brand.pack(side="left")
        mark = tk.Canvas(brand, width=30, height=30, highlightthickness=0, background=Palette.surface)
        mark.create_rectangle(1, 1, 29, 29, fill=Palette.accent, outline="")
        mark.create_text(15, 15, text="▶", fill=Palette.accent_ink, font=self.fonts.ui_bold)
        mark.pack(side="left", padx=(0, 10))
        titles = ttk.Frame(brand, style="Card.TFrame")
        titles.pack(side="left")
        ttk.Label(titles, text="SIC/XE Step Studio", style="Brand.TLabel").pack(anchor="w")
        ttk.Label(
            titles, text="Watch a one-pass assembler work, line by line", style="Muted.TLabel"
        ).pack(anchor="w")

        # file chip
        chip = tk.Frame(
            bar, background=Palette.raised, highlightthickness=1, highlightbackground=Palette.border
        )
        chip.pack(side="left", padx=(26, 0))
        self.file_label = tk.Label(
            chip, text="", background=Palette.raised, foreground=Palette.text,
            font=self.fonts.ui_bold, padx=12, pady=6,
        )
        self.file_label.pack(side="left")
        self.dirty_label = tk.Label(
            chip, text="", background=Palette.raised, foreground=Palette.warning,
            font=self.fonts.small_bold, padx=0,
        )
        self.dirty_label.pack(side="left", padx=(0, 12))

        right = ttk.Frame(bar, style="Card.TFrame")
        right.pack(side="right")

        def button(text, command, style="Ghost.TButton", tip=None):
            widget = ttk.Button(right, text=text, style=style, command=command, takefocus=0, width=0)
            widget.pack(side="left", padx=2)
            hand_cursor(widget)
            if tip:
                self._tooltips.append(attach(widget, tip))
            return widget

        button("Open…", self.open_file, tip="Open a SIC/XE source file  ·  Ctrl+O")
        button("Sample", self.load_demo, tip="Load the bundled TESTFW program")
        button("Save", self.save_file, tip="Save the source  ·  Ctrl+S")
        button("Guide", self.show_guide, tip="How this tool works  ·  F1")
        self.folder_button = button(
            "", self.choose_folder,
            tip="Choose the folder the exported files are written to  ·  Ctrl+Shift+E",
        )
        self._refresh_folder_button()
        button("Export", self.export_outputs, style="Accent.TButton",
               tip="Write the object program, trace and rearranged source "
                   "to the chosen folder  ·  Ctrl+E")

    def _build_status(self) -> None:
        bar = ttk.Frame(self, style="Card.TFrame", padding=(14, 5))
        bar.pack(side="bottom", fill="x")
        ttk.Frame(self, style="Line.TFrame", height=1).pack(side="bottom", fill="x")

        self.status_dot = tk.Canvas(bar, width=12, height=12, highlightthickness=0, background=Palette.surface)
        self._dot = self.status_dot.create_oval(2, 2, 10, 10, fill=Palette.muted, outline="")
        self.status_dot.pack(side="left", padx=(0, 7))
        self.status_label = ttk.Label(bar, text="Ready", style="Soft.TLabel")
        self.status_label.pack(side="left")

        self.cursor_label = ttk.Label(bar, text="Ln 1, Col 1", style="Muted.TLabel")
        self.cursor_label.pack(side="right")
        self.lines_label = ttk.Label(bar, text="", style="Muted.TLabel")
        self.lines_label.pack(side="right", padx=(0, 18))
        self.state_label = ttk.Label(bar, text="", style="Accent.TLabel")
        self.state_label.pack(side="right", padx=(0, 18))

    def _bind_shortcuts(self) -> None:
        def always(handler):
            def run(_event=None):
                handler()
                return "break"
            return run

        def outside_editor(handler):
            """Plain keys step only when the editor is not capturing them."""
            def run(_event=None):
                if self.focus_get() is self.editor.text:
                    return None
                handler()
                return "break"
            return run

        # Tk's Text class binds Ctrl+O / Ctrl+E itself, so these are also
        # bound on the editor, where "break" stops the built-in behaviour.
        for widget in (self, self.editor.text):
            widget.bind("<Control-o>", always(self.open_file))
            widget.bind("<Control-s>", always(self.save_file))
            widget.bind("<Control-S>", always(lambda: self.save_file(force_dialog=True)))
            widget.bind("<Control-e>", always(self.export_outputs))
            widget.bind("<Control-E>", always(lambda: self.export_outputs(choose=True)))
        self.bind("<F1>", always(self.show_guide))
        self.bind("<F5>", always(self.view.toggle_play))
        self.bind("<F9>", always(self.view.prev))
        self.bind("<F10>", always(self.view.next))
        self.bind("<Alt-Right>", always(self.view.next))
        self.bind("<Alt-Left>", always(self.view.prev))
        self.bind("<Alt-Home>", always(self.view.first))
        self.bind("<Alt-End>", always(self.view.last))
        self.bind("<Right>", outside_editor(self.view.next))
        self.bind("<Left>", outside_editor(self.view.prev))
        self.bind("<Home>", outside_editor(self.view.first))
        self.bind("<End>", outside_editor(self.view.last))
        self.bind("<space>", outside_editor(self.view.toggle_play))
        self.bind("<Escape>", always(self._leave_editor))

    # ============================================================== callbacks
    def _leave_editor(self) -> None:
        self.view.listing.focus_set()

    def _source_changed(self) -> None:
        if not self._dirty:
            self._dirty = True
            self._refresh_title()
        self.lines_label.configure(text=f"{self.editor.line_count()} lines")
        self._set_status("Editing…", "warn")
        if self._live_job is not None:
            self.after_cancel(self._live_job)
        self._live_job = self.after(LIVE_DELAY_MS, self._assemble_live)

    def _cursor_changed(self, line: int, column: int) -> None:
        self.cursor_label.configure(text=f"Ln {line}, Col {column}")

    def _line_clicked(self, line: int) -> None:
        index = self.view.index_for_line(line)
        if index is None:
            self._set_status(f"Line {line} is not executed (comment, blank or after END)", "info")
            return
        self.view.stop()
        self.view.go(index)

    def _jump_to_line(self, line: int) -> None:
        self.view.left_notebook.select(self.editor)
        self.editor.goto_line(line)

    def _step_changed(self, snap) -> None:
        if snap is None:
            self.editor.set_step_line(None)
            self._set_progress(0.0)
            return
        self.editor.set_step_line(snap.line_number)
        if self.view.report is not None:
            done = {x.line_number for x in self.view.report.snapshots[: self.view.index]}
            self.editor.set_done_lines(done)
        total = len(self.view.report.snapshots) if self.view.report else 0
        self._set_progress((self.view.index + 1) / total if total else 0.0)

    def _set_progress(self, goal: float) -> None:
        """Glide the thin progress bar to ``goal`` (0..1)."""
        self._progress_goal = goal
        if self._progress_job is None:
            self._glide()

    def _glide(self) -> None:
        self._progress_job = None
        if self._closing:
            return
        delta = self._progress_goal - self._progress_now
        if abs(delta) < 0.002:
            self._progress_now = self._progress_goal
        else:
            self._progress_now += delta * 0.3
            self._progress_job = self.after(16, self._glide)
        width = self.progress.winfo_width()
        self.progress.coords(self._progress_bar, 0, 0, width * self._progress_now, 3)

    def _play_state_changed(self, playing: bool) -> None:
        self.state_label.configure(text="● PLAYING" if playing else "")

    # ================================================================ assembly
    def _assemble_live(self) -> None:
        self._live_job = None
        self._assemble(preserve=True)

    def _assemble(self, *, preserve: bool) -> None:
        text = self.editor.get_text()
        try:
            report = self.service.assemble_text(text, self.source_hint or "PROG")
        except Exception as error:  # pragma: no cover - defensive
            self._set_status(f"Could not assemble: {error}", "error")
            return
        self.report = report
        self.view.set_report(report, preserve=preserve, source_name=self.display_name)
        self.editor.set_errors(e.line_number for e in report.errors if e.line_number)
        self._step_changed(
            report.snapshots[self.view.index] if report.snapshots else None
        )
        self.lines_label.configure(text=f"{self.editor.line_count()} lines")
        if report.errors:
            n = len(report.errors)
            self._set_status(
                f"{n} problem{'s' if n != 1 else ''} - see the Problems tab", "error"
            )
        else:
            self._set_status(
                f"Assembled cleanly · {len(report.snapshots)} steps · "
                f"length {report.program_length:06X}", "ok",
            )

    # ================================================================== files
    def _load_initial(self, source: Path | None) -> None:
        if source is not None and source.is_file():
            try:
                self._load_text(_read_text(source), source)
                return
            except OSError:
                pass
        self._load_sample()

    def _load_text(self, text: str, path: Path | None) -> None:
        self.current_path = path
        if path is not None:
            self.display_name = path.name
            self.source_hint = path.stem.upper()[:6] or "PROG"
        self.editor.set_text(text)
        self._dirty = False
        self._refresh_title()
        self._assemble(preserve=False)
        self.view.left_notebook.select(self.editor)

    def _load_sample(self) -> None:
        text, hint = load_sample()
        self.display_name = "TESTFW.txt"
        self.source_hint = hint
        self._load_text(text, None)

    def load_demo(self) -> None:
        if not self._confirm_discard():
            return
        self._load_sample()
        self._toast("Loaded the sample program")

    def open_file(self) -> None:
        if not self._confirm_discard():
            return
        chosen = filedialog.askopenfilename(
            parent=self,
            title="Open SIC/XE source",
            initialdir=str(
                self.current_path.parent if self.current_path else PROJECT_ROOT / "input"
            ),
            filetypes=SOURCE_TYPES,
        )
        if not chosen:
            return
        path = Path(chosen)
        try:
            text = _read_text(path)
        except OSError as error:
            self._toast(f"Could not open the file: {error}", "error")
            return
        self._load_text(text, path)
        self._toast(f"Opened {path.name}")

    def save_file(self, *, force_dialog: bool = False) -> None:
        path = self.current_path
        if path is None or force_dialog:
            chosen = filedialog.asksaveasfilename(
                parent=self,
                title="Save SIC/XE source",
                initialdir=str(path.parent if path else PROJECT_ROOT / "input"),
                initialfile=path.name if path else "PROGRAM.txt",
                defaultextension=".txt",
                filetypes=SOURCE_TYPES,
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
        self.display_name = path.name
        self.source_hint = path.stem.upper()[:6] or "PROG"
        self._dirty = False
        self._refresh_title()
        self._toast(f"Saved {path.name}")

    def _refresh_folder_button(self) -> None:
        name = self.output_dir.name or str(self.output_dir)
        self.folder_button.configure(text=f"📁 {name}")

    def choose_folder(self) -> bool:
        """Let the user pick the export folder; returns False when cancelled."""
        start = self.output_dir if self.output_dir.exists() else PROJECT_ROOT
        directory = filedialog.askdirectory(
            parent=self,
            title="Choose the folder for the object, trace and rearranged files",
            initialdir=str(start),
            mustexist=False,
        )
        if not directory:
            return False
        self.output_dir = Path(directory)
        self._refresh_folder_button()
        self._set_status(f"Export folder: {self.output_dir}", "info")
        return True

    def export_outputs(self, choose: bool = False) -> None:
        """Write the three files into the chosen folder.

        The folder is asked for the first time (or when ``choose`` is set) and
        then remembered, so repeated exports go straight to it.
        """
        if self._live_job is not None:
            self.after_cancel(self._live_job)
            self._live_job = None
            self._assemble(preserve=True)
        report = self.report
        if report is None:
            return
        if (choose or not self._folder_chosen) and not self.choose_folder():
            return
        self._folder_chosen = True
        try:
            files = self.service.write_outputs(report, self._output_base(report), self.output_dir)
        except OSError as error:
            self._toast(f"Could not write the outputs: {error}", "error")
            return
        note = (
            f" ({report.error_count} problem{'s' if report.error_count != 1 else ''} in source)"
            if report.errors else ""
        )
        self._set_status(f"Exported 3 files to {self.output_dir}", "ok")
        self._toast(
            f"Exported {files.object_path.name} + 2 more to {self.output_dir.name}{note}",
            "warn" if report.errors else "ok",
            action=("Open folder", lambda: self._open_folder(self.output_dir)),
        )

    def _open_folder(self, folder: Path) -> None:
        import os
        import subprocess
        import sys

        try:
            if sys.platform.startswith("win"):
                os.startfile(str(folder))  # noqa: S606 - user's own export folder
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(folder)])
            else:
                subprocess.Popen(["xdg-open", str(folder)])
        except OSError as error:
            self._toast(f"Could not open the folder: {error}", "error")

    def _output_base(self, report) -> str:
        if self.current_path is not None:
            return base_name_for(self.current_path)
        name = re.sub(r"[^A-Za-z0-9_]", "", report.program_name or "") or "PROGRAM"
        return f"{name.upper()}_student"

    # ================================================================ helpers
    def _refresh_title(self) -> None:
        name = self.display_name
        self.title(f"{name}{' •' if self._dirty else ''}  ·  SIC/XE Step Studio")
        suffix = "" if self.current_path else "  ·  sample" if name == "TESTFW.txt" else ""
        self.file_label.configure(text=f"{name}{suffix}")
        self.dirty_label.configure(text="● unsaved" if self._dirty else "")

    def _confirm_discard(self) -> bool:
        if not self._dirty:
            return True
        return messagebox.askyesno(
            "Discard changes?",
            "This program has unsaved edits. Continue without saving?",
            parent=self,
        )

    def _set_status(self, message: str, kind: str = "info") -> None:
        colors = {
            "ok": Palette.success, "error": Palette.danger,
            "warn": Palette.warning, "info": Palette.info,
        }
        self.status_dot.itemconfigure(self._dot, fill=colors.get(kind, Palette.muted))
        self.status_label.configure(
            text=message, foreground=Palette.danger if kind == "error" else Palette.text_soft
        )

    def _toast(self, message: str, kind: str = "ok", action=None) -> None:
        if self._closing:
            return
        self._hide_toast()
        color = {"ok": Palette.success, "warn": Palette.warning}.get(kind, Palette.danger)
        frame = tk.Frame(self, background=Palette.raised, highlightthickness=1, highlightbackground=color)
        tk.Frame(frame, background=color, width=3).pack(side="left", fill="y")
        tk.Label(
            frame, text=message, background=Palette.raised, foreground=Palette.text,
            font=self.fonts.small, padx=13, pady=9,
        ).pack(side="left")
        if action is not None:
            label, command = action
            link = tk.Label(
                frame, text=label, background=Palette.raised, foreground=Palette.accent,
                font=self.fonts.small_bold, padx=13, cursor="hand2",
            )
            link.pack(side="left")
            link.bind("<Button-1>", lambda _e: (self._hide_toast(), command()))
        self._toast_widget = frame
        self._slide_toast(frame, -10)
        self._toast_job = self.after(5000 if action else 3000, self._hide_toast)

    def _slide_toast(self, frame: tk.Widget, y: int) -> None:
        if not frame.winfo_exists():
            return
        frame.place(relx=1.0, rely=1.0, x=-22, y=y, anchor="se")
        if y > -64:
            self.after(14, lambda: self._slide_toast(frame, y - 6))

    def _hide_toast(self) -> None:
        if self._toast_job is not None:
            try:
                self.after_cancel(self._toast_job)
            except tk.TclError:
                pass
            self._toast_job = None
        if self._toast_widget is not None:
            try:
                self._toast_widget.destroy()
            except tk.TclError:
                pass
            self._toast_widget = None

    def show_guide(self) -> None:
        window = tk.Toplevel(self)
        window.title("Guide · SIC/XE Step Studio")
        window.configure(background=Palette.bg)
        window.transient(self)
        window.geometry("720x640")
        window.bind("<Escape>", lambda _e: window.destroy())

        text = tk.Text(
            window, wrap="word", bd=0, highlightthickness=0, padx=28, pady=22,
            background=Palette.surface, foreground=Palette.text, font=self.fonts.ui,
            cursor="arrow", spacing1=2, spacing3=3,
        )
        bar = ttk.Scrollbar(window, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        text.pack(fill="both", expand=True)
        text.tag_configure("h", font=self.fonts.title, foreground=Palette.accent, spacing1=14, spacing3=4)
        text.tag_configure("p", lmargin1=0, lmargin2=18, foreground=Palette.text_soft)
        for heading, lines in GUIDE:
            text.insert("end", heading + "\n", "h")
            for line in lines:
                text.insert("end", line + "\n", "p")
        text.configure(state="disabled")
        window.focus_set()

    def _on_close(self) -> None:
        if not self._confirm_discard():
            return
        self._closing = True
        self.view.stop()
        self.destroy()


def launch_studio(source: str | Path | None = None) -> None:
    """Open the studio (``python main.py --step [FILE]``)."""
    path = Path(source) if source is not None else None
    app = StepStudio(initial_source=path if path is not None and path.is_file() else None)
    app.mainloop()
