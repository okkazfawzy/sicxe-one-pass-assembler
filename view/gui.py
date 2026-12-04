"""Tkinter GUI for the one-pass SIC/XE assembler (bonus deliverable).

The window is a small workbench:

    +---------------------------------------------------------------+
    |  toolbar: Open  Save  Sample  |  ASSEMBLE (F5)  |  Save outputs |
    +----------------------------+----------------------------------+
    |  source editor             |  Rearranged | Object | Trace      |
    |  (with line numbers,       |  SYMTAB | LITTAB | Errors          |
    |   error lines highlighted) |                                  |
    +----------------------------+----------------------------------+
    |  status bar: program / length / entry / errors                  |
    +---------------------------------------------------------------+

It only talks to :class:`controller.controller.Controller`, so the assembler
stays completely independent of the user interface.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from controller.controller import DEFAULT_OUTPUT_DIR, Controller
from model.assembler import AssemblyResult

APP_TITLE = "One-Pass SIC/XE Assembler"
MONO = ("Consolas", 10)
MONO_BOLD = ("Consolas", 10, "bold")

# A small, calm palette.  Kept here so the whole window is consistent.
BG = "#f4f6f8"
PANEL = "#ffffff"
INK = "#1f2933"
MUTED = "#6b7785"
ACCENT = "#2563eb"
ACCENT_DARK = "#1d4ed8"
HEADER_BG = "#111c2e"
HEADER_INK = "#e8eef7"
ERROR_BG = "#ffe3e3"
CURRENT_LINE = "#eef4ff"

SAMPLE_CANDIDATES = (
    Path("input") / "TESTFW.txt",
    Path("input") / "TEST_CUSTOM.txt",
)


# ---------------------------------------------------------------------------
# Small reusable widgets
# ---------------------------------------------------------------------------
class LineNumbers(tk.Canvas):
    """The gutter with line numbers that follows the editor's scrolling."""

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(
            master,
            width=46,
            background="#eef1f5",
            highlightthickness=0,
            takefocus=0,
        )
        self.editor: tk.Text | None = None

    def attach(self, editor: tk.Text) -> None:
        self.editor = editor
        self.redraw()

    def redraw(self, _event=None) -> None:
        if self.editor is None:
            return
        self.delete("all")
        index = self.editor.index("@0,0")
        while True:
            info = self.editor.dlineinfo(index)
            if info is None:
                break
            y = info[1]
            number = index.split(".")[0]
            self.create_text(
                38,
                y,
                anchor="ne",
                text=number,
                font=MONO,
                fill=MUTED,
            )
            index = self.editor.index(f"{index}+1line")


class ReadOnlyText(ttk.Frame):
    """A scrollable, selectable text pane used for the generated reports."""

    def __init__(self, master: tk.Misc, *, wrap: str = "none") -> None:
        super().__init__(master)
        self.text = tk.Text(
            self,
            wrap=wrap,
            font=MONO,
            background=PANEL,
            foreground=INK,
            relief="flat",
            borderwidth=0,
            padx=12,
            pady=8,
            undo=False,
        )
        ybar = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        xbar = ttk.Scrollbar(self, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=ybar.set, xscrollcommand=xbar.set)

        self.text.grid(row=0, column=0, sticky="nsew")
        ybar.grid(row=0, column=1, sticky="ns")
        xbar.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.set("")

    def set(self, content: str) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        self.text.configure(state="disabled")


class Table(ttk.Frame):
    """A read-only Treeview with a vertical scrollbar."""

    def __init__(self, master: tk.Misc, columns: list[str]) -> None:
        super().__init__(master)
        self.tree = ttk.Treeview(
            self, columns=columns, show="headings", selectmode="browse"
        )
        for column in columns:
            self.tree.heading(column, text=column)
            self.tree.column(
                column,
                width=max(80, 11 * len(column)),
                minwidth=60,
                anchor="w",
                stretch=True,
            )
        ybar = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ybar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ybar.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        self.tree.tag_configure("undefined", foreground="#b42318")
        self.tree.tag_configure("warning", foreground="#b54708")

    def fill(self, rows, tags=None) -> None:
        self.tree.delete(*self.tree.get_children())
        for index, row in enumerate(rows):
            tag = ""
            if tags is not None:
                tag = tags[index] or ""
            self.tree.insert("", "end", values=row, tags=(tag,) if tag else ())


# ---------------------------------------------------------------------------
# The main window
# ---------------------------------------------------------------------------
class AssemblerGUI(tk.Tk):
    def __init__(
        self,
        source_path: Path | None = None,
        output_dir: str = DEFAULT_OUTPUT_DIR,
    ) -> None:
        super().__init__()
        self.controller = Controller()
        self.output_dir = Path(output_dir)
        self.source_path: Path | None = None
        self.result: AssemblyResult | None = None

        self.title(APP_TITLE)
        self.geometry("1280x820")
        self.minsize(980, 620)
        self.configure(background=BG)

        self._build_styles()
        self._build_menu()
        self._build_header()
        self._build_body()
        self._build_status()

        self.bind("<F5>", lambda _e: self.assemble())
        self.bind("<Control-o>", lambda _e: self.open_file())
        self.bind("<Control-s>", lambda _e: self.save_source())
        self.bind("<Control-Shift-S>", lambda _e: self.save_outputs())
        self.bind("<Control-Return>", lambda _e: self.assemble())

        self.after(60, lambda: self._start(source_path))

    # ------------------------------------------------------------- theming
    def _build_styles(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=INK)
        style.configure("Muted.TLabel", background=BG, foreground=MUTED)
        style.configure("Status.TFrame", background="#e7ebf0")

        style.configure(
            "TNotebook",
            background=BG,
            borderwidth=0,
            tabmargins=(8, 6, 8, 0),
        )
        style.configure(
            "TNotebook.Tab",
            padding=(16, 8),
            font=("Segoe UI", 9),
            background="#e2e7ee",
            foreground=INK,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", PANEL)],
            foreground=[("selected", ACCENT_DARK)],
        )

        style.configure(
            "Run.TButton",
            font=("Segoe UI Semibold", 10),
            padding=(20, 9),
            background=ACCENT,
            foreground="white",
            borderwidth=0,
            focusthickness=0,
        )
        style.map(
            "Run.TButton",
            background=[("active", ACCENT_DARK), ("pressed", "#1e40af")],
            foreground=[("disabled", "#c7d2fe")],
        )
        style.configure(
            "Tool.TButton",
            font=("Segoe UI", 9),
            padding=(12, 7),
            background="#22324a",
            foreground=HEADER_INK,
            borderwidth=0,
        )
        style.map(
            "Tool.TButton",
            background=[("active", "#2f4464"), ("pressed", "#3a527a")],
        )
        style.configure(
            "Treeview",
            font=MONO,
            rowheight=24,
            background=PANEL,
            fieldbackground=PANEL,
            borderwidth=0,
        )
        style.configure(
            "Treeview.Heading",
            font=("Segoe UI Semibold", 9),
            background="#e7ebf0",
            foreground=INK,
            relief="flat",
            padding=(6, 6),
        )
        style.map("Treeview", background=[("selected", "#dbeafe")])

    # ---------------------------------------------------------------- menu
    def _build_menu(self) -> None:
        menubar = tk.Menu(self, tearoff=False)

        file_menu = tk.Menu(menubar, tearoff=False)
        file_menu.add_command(label="Open source...", accelerator="Ctrl+O",
                              command=self.open_file)
        file_menu.add_command(label="Save source as...", accelerator="Ctrl+S",
                              command=self.save_source)
        file_menu.add_command(label="Load sample program",
                              command=self.load_sample)
        file_menu.add_separator()
        file_menu.add_command(label="Save outputs...", accelerator="Ctrl+Shift+S",
                              command=self.save_outputs)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.destroy)
        menubar.add_cascade(label="File", menu=file_menu)

        run_menu = tk.Menu(menubar, tearoff=False)
        run_menu.add_command(label="Assemble", accelerator="F5",
                             command=self.assemble)
        run_menu.add_command(label="Clear source", command=self.clear_source)
        menubar.add_cascade(label="Assembly", menu=run_menu)

        help_menu = tk.Menu(menubar, tearoff=False)
        help_menu.add_command(label="About", command=self.show_about)
        menubar.add_cascade(label="Help", menu=help_menu)

        self.config(menu=menubar)

    # -------------------------------------------------------------- header
    def _build_header(self) -> None:
        header = tk.Frame(self, background=HEADER_BG, height=68)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)

        title_box = tk.Frame(header, background=HEADER_BG)
        title_box.pack(side="left", padx=18)
        tk.Label(
            title_box,
            text="SIC/XE  ·  ONE-PASS ASSEMBLER",
            background=HEADER_BG,
            foreground=HEADER_INK,
            font=("Segoe UI Semibold", 14),
        ).pack(anchor="w")
        tk.Label(
            title_box,
            text="rearrange → assemble in one pass → object program, trace and tables",
            background=HEADER_BG,
            foreground="#8fa3bf",
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 0))

        buttons = tk.Frame(header, background=HEADER_BG)
        buttons.pack(side="right", padx=14)

        ttk.Button(buttons, text="Open", style="Tool.TButton",
                   command=self.open_file).pack(side="left", padx=3)
        ttk.Button(buttons, text="Save source", style="Tool.TButton",
                   command=self.save_source).pack(side="left", padx=3)
        ttk.Button(buttons, text="Sample", style="Tool.TButton",
                   command=self.load_sample).pack(side="left", padx=3)
        ttk.Button(buttons, text="Save outputs", style="Tool.TButton",
                   command=self.save_outputs).pack(side="left", padx=3)

        run = ttk.Button(buttons, text="▶  ASSEMBLE", style="Run.TButton",
                         command=self.assemble)
        run.pack(side="left", padx=(14, 2))

    # ---------------------------------------------------------------- body
    def _build_body(self) -> None:
        outer = ttk.Frame(self, padding=(12, 10, 12, 8))
        outer.pack(fill="both", expand=True)

        panes = ttk.Panedwindow(outer, orient="horizontal")
        panes.pack(fill="both", expand=True)

        # ------------------------------------------------------ left: editor
        left = ttk.Frame(panes, style="Panel.TFrame", padding=1)
        panes.add(left, weight=42)

        editor_bar = tk.Frame(left, background=PANEL)
        editor_bar.pack(fill="x", padx=8, pady=(6, 4))
        tk.Label(
            editor_bar, text="SOURCE", background=PANEL, foreground=MUTED,
            font=("Segoe UI Semibold", 9),
        ).pack(side="left")
        self.file_label = tk.Label(
            editor_bar, text="(no file)", background=PANEL, foreground=ACCENT_DARK,
            font=("Segoe UI", 9),
        )
        self.file_label.pack(side="right")

        editor_frame = tk.Frame(left, background=PANEL)
        editor_frame.pack(fill="both", expand=True)
        editor_frame.rowconfigure(0, weight=1)
        editor_frame.columnconfigure(1, weight=1)

        self.gutter = LineNumbers(editor_frame)
        self.gutter.grid(row=0, column=0, sticky="ns")

        self.editor = tk.Text(
            editor_frame,
            wrap="none",
            font=MONO,
            background=PANEL,
            foreground=INK,
            insertbackground=INK,
            selectbackground="#cfe0ff",
            relief="flat",
            borderwidth=0,
            padx=8,
            pady=4,
            undo=True,
            maxundo=-1,
            autoseparators=True,
        )
        self.editor.grid(row=0, column=1, sticky="nsew")

        ybar = ttk.Scrollbar(editor_frame, orient="vertical")
        ybar.grid(row=0, column=2, sticky="ns")
        xbar = ttk.Scrollbar(editor_frame, orient="horizontal")
        xbar.grid(row=1, column=1, sticky="ew")

        def on_scroll(first: str, last: str) -> None:
            ybar.set(first, last)
            self.gutter.redraw()

        self.editor.configure(yscrollcommand=on_scroll, xscrollcommand=xbar.set)
        ybar.configure(command=self.editor.yview)
        xbar.configure(command=self.editor.xview)
        self.gutter.attach(self.editor)

        self.editor.tag_configure("error_line", background=ERROR_BG)
        self.editor.tag_configure("current_line", background=CURRENT_LINE)
        self.editor.bind("<KeyRelease>", lambda _e: self.gutter.redraw())
        self.editor.bind("<ButtonRelease-1>", self._highlight_current_line)
        self.editor.bind("<MouseWheel>", lambda _e: self.after_idle(self.gutter.redraw))

        # ------------------------------------------------- right: result tabs
        right = ttk.Frame(panes, style="Panel.TFrame")
        panes.add(right, weight=58)

        self.notebook = ttk.Notebook(right)
        self.notebook.pack(fill="both", expand=True, padx=2, pady=2)

        self.tab_rearranged = ReadOnlyText(self.notebook)
        self.tab_object = ReadOnlyText(self.notebook)
        self.tab_trace = ReadOnlyText(self.notebook)
        self.tab_symbols = Table(
            self.notebook, ["Name", "Address", "Status", "Pending references"]
        )
        self.tab_literals = Table(
            self.notebook, ["Literal", "Length", "Address", "Status", "Pending references"]
        )
        self.tab_errors = Table(
            self.notebook, ["Line", "Message"]
        )

        self.notebook.add(self.tab_rearranged, text="Rearranged")
        self.notebook.add(self.tab_object, text="Object")
        self.notebook.add(self.tab_trace, text="Trace")
        self.notebook.add(self.tab_symbols, text="SYMTAB")
        self.notebook.add(self.tab_literals, text="LITTAB")
        self.notebook.add(self.tab_errors, text="Errors")

        self.tab_errors.tree.bind("<Double-1>", self._jump_to_error)

    # -------------------------------------------------------------- status
    def _build_status(self) -> None:
        bar = tk.Frame(self, background="#e7ebf0", height=30)
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)

        self.status_left = tk.Label(
            bar, text="Ready.", background="#e7ebf0", foreground=INK,
            font=("Segoe UI", 9), anchor="w",
        )
        self.status_left.pack(side="left", padx=14)

        self.status_right = tk.Label(
            bar, text="", background="#e7ebf0", foreground=MUTED,
            font=("Consolas", 9), anchor="e",
        )
        self.status_right.pack(side="right", padx=14)

    # ------------------------------------------------------------- startup
    def _start(self, source_path: Path | None) -> None:
        if source_path is not None and source_path.is_file():
            self._load_path(source_path)
        else:
            self.load_sample(quiet=True)
        self.assemble()

    # --------------------------------------------------------------- files
    def _load_path(self, path: Path) -> None:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            messagebox.showerror("Open failed", f"Could not read {path}:\n{exc}")
            return
        self.source_path = path
        self.set_source(text)
        self.file_label.configure(text=str(path))
        self.title(f"{APP_TITLE} — {path.name}")

    def open_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Open assembly source",
            filetypes=[("Assembly source", "*.txt"), ("All files", "*.*")],
            initialdir=str(Path("input") if Path("input").is_dir() else Path(".")),
        )
        if not path:
            return
        self._load_path(Path(path))
        self.assemble()

    def load_sample(self, quiet: bool = False) -> None:
        for candidate in SAMPLE_CANDIDATES:
            if candidate.is_file():
                self._load_path(candidate)
                return
        if not quiet:
            messagebox.showinfo(
                "No sample",
                "No sample program was found in input/.\n"
                "You can still type or open a source file.",
            )

    def set_source(self, content: str) -> None:
        self.editor.delete("1.0", "end")
        self.editor.insert("1.0", content)
        self.editor.edit_reset()
        self.editor.mark_set("insert", "1.0")
        self.gutter.redraw()
        self._highlight_current_line()

    def current_source(self) -> str:
        return self.editor.get("1.0", "end-1c")

    def save_source(self) -> None:
        initial = self.source_path.name if self.source_path else "TESTFW.txt"
        path = filedialog.asksaveasfilename(
            title="Save assembly source",
            defaultextension=".txt",
            initialfile=initial,
            filetypes=[("Assembly source", "*.txt"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            Path(path).write_text(self.current_source(), encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Save failed", f"Could not write {path}:\n{exc}")
            return
        self.source_path = Path(path)
        self.file_label.configure(text=path)
        self.status_left.configure(text=f"Source saved to {path}")

    def save_outputs(self) -> None:
        if self.result is None:
            self.assemble()
        if self.result is None:
            return

        if self.source_path is not None:
            base = f"{self.source_path.stem}_student"
        else:
            base = "TESTFW_student"

        directory = filedialog.askdirectory(
            title="Choose the output folder",
            initialdir=str(self.output_dir if self.output_dir.is_dir() else Path(".")),
        )
        if not directory:
            return
        try:
            files = self.controller.write_outputs(self.result, directory, base)
        except OSError as exc:
            messagebox.showerror("Save failed", f"Could not write outputs:\n{exc}")
            return

        messagebox.showinfo(
            "Outputs written",
            "The three deliverable files were written:\n\n"
            + "\n".join(str(path) for path in files.as_list()),
        )
        self.status_left.configure(text=f"Outputs written to {directory}")

    def clear_source(self) -> None:
        if self.current_source().strip() and not messagebox.askyesno(
            "Clear source", "Discard the current source text?"
        ):
            return
        self.set_source("")
        self.source_path = None
        self.file_label.configure(text="(no file)")
        self.title(APP_TITLE)

    # -------------------------------------------------------------- run it
    def assemble(self) -> None:
        text = self.current_source()
        if not text.strip():
            self._clear_results()
            self.status_left.configure(text="Nothing to assemble.")
            self.status_right.configure(text="")
            return

        hint = self.source_path.stem.upper()[:6] if self.source_path else "PROG"
        try:
            result = self.controller.assemble_text(text, hint)
        except Exception as exc:  # never let a bug kill the window
            messagebox.showerror(
                "Assembly crashed",
                f"The assembler raised an unexpected exception:\n\n{exc!r}",
            )
            return

        self.result = result
        self._show_result(result)
        self._show_source_errors(result)

    def _show_result(self, result: AssemblyResult) -> None:
        self.tab_rearranged.set(result.rearranged_source or "(empty)\n")
        self.tab_object.set(result.object_text or "(no object program)\n")
        self.tab_trace.set(result.trace_text or "(no trace)\n")

        symbol_rows = []
        symbol_tags = []
        for symbol in result.symbols:
            address = f"{symbol.address:06X}" if symbol.address is not None else "------"
            pending = ", ".join(
                f"{ref.address:06X}" for ref in symbol.references
            ) or "-"
            symbol_rows.append(
                (
                    symbol.name,
                    address,
                    "defined" if symbol.defined else "UNDEFINED",
                    pending,
                )
            )
            symbol_tags.append("" if symbol.defined else "undefined")
        self.tab_symbols.fill(symbol_rows, symbol_tags)

        literal_rows = []
        literal_tags = []
        for literal in result.literals:
            address = f"{literal.address:06X}" if literal.address is not None else "------"
            pending = ", ".join(
                f"{ref.address:06X}" for ref in literal.references
            ) or "-"
            if literal.error:
                status = "bad"
            elif literal.placed:
                status = "placed"
            else:
                status = "waiting"
            literal_rows.append(
                (literal.text, literal.length, address, status, pending)
            )
            literal_tags.append("undefined" if literal.error else "")
        self.tab_literals.fill(literal_rows, literal_tags)

        error_rows = [
            (error.line_number if error.line_number is not None else "-", error.message)
            for error in result.errors
        ]
        self.tab_errors.fill(error_rows)

        if result.errors:
            self.notebook.tab(self.tab_errors, text=f"Errors ({len(result.errors)})")
        else:
            self.notebook.tab(self.tab_errors, text="Errors")

        self.status_left.configure(
            text=(
                f"{result.program_name}: "
                f"{'assembly OK' if result.ok else f'{result.error_count} error(s)'}"
            )
        )
        self.status_right.configure(
            text=(
                f"start {result.start_address:06X}   "
                f"length {result.program_length:06X}   "
                f"entry {result.entry_point:06X}   "
                f"{len(result.t_records)} T-record(s)"
            )
        )

    def _clear_results(self) -> None:
        self.result = None
        self.tab_rearranged.set("")
        self.tab_object.set("")
        self.tab_trace.set("")
        self.tab_symbols.fill([])
        self.tab_literals.fill([])
        self.tab_errors.fill([])
        self.notebook.tab(self.tab_errors, text="Errors")

    # ------------------------------------------------------ editor niceties
    def _show_source_errors(self, result: AssemblyResult) -> None:
        self.editor.tag_remove("error_line", "1.0", "end")
        for error in result.errors:
            if error.line_number is None:
                continue
            start = f"{error.line_number}.0"
            end = f"{error.line_number}.end"
            self.editor.tag_add("error_line", start, end)
        self._highlight_current_line()

    def _highlight_current_line(self, _event=None) -> None:
        self.editor.tag_remove("current_line", "1.0", "end")
        line = self.editor.index("insert").split(".")[0]
        self.editor.tag_add("current_line", f"{line}.0", f"{line}.end")

    def _jump_to_error(self, _event=None) -> None:
        selected = self.tab_errors.tree.selection()
        if not selected:
            return
        values = self.tab_errors.tree.item(selected[0], "values")
        if not values or values[0] == "-":
            return
        line = values[0]
        self.editor.mark_set("insert", f"{line}.0")
        self.editor.see(f"{line}.0")
        self.editor.focus_set()
        self._highlight_current_line()

    # ----------------------------------------------------------------- help
    def show_about(self) -> None:
        messagebox.showinfo(
            "About",
            "One-Pass SIC/XE Assembler\n\n"
            "Rearranges the source (R1), then assembles it in a single pass:\n"
            "formats 1-6, literals, forward-reference corrections, H/T/E\n"
            "records with relocation masks, trace and error reporting.\n\n"
            "Python standard library only (Tkinter GUI).",
        )


def launch(source: Path | None = None, output_dir: str = DEFAULT_OUTPUT_DIR) -> int:
    """Open the GUI and block until the window closes."""
    app = AssemblerGUI(source, output_dir)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(launch())
