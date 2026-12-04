"""Controller: the only bridge between the assembler model and a front end.

Both the command line (``main.py``) and the Tkinter GUI (``view/gui.py``) call
this module.  It knows about files and output naming, but nothing about
widgets, and the model knows nothing about either.

Output files use the names required by the assignment::

    <base>_obj.txt          the H/T/E object program
    <base>_trace.txt        the R7 trace
    <base>_rearranged.txt   the R1 rearranged source
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from model.assembler import AssemblyResult, assemble
from model.parser import parse_file, parse_source

DEFAULT_OUTPUT_DIR = "output"


@dataclass
class OutputFiles:
    """The three files written for one source program."""

    object_path: Path
    trace_path: Path
    rearranged_path: Path

    def as_list(self) -> list[Path]:
        return [self.object_path, self.trace_path, self.rearranged_path]


class Controller:
    """High-level API used by every front end."""

    # ------------------------------------------------------------------ run
    def assemble_text(self, text: str, program_name: str = "PROG") -> AssemblyResult:
        """Assemble source held in memory (the GUI editor uses this)."""
        return assemble(parse_source(text), program_name)

    def assemble_file(self, path: str | Path) -> AssemblyResult:
        """Assemble a source file from disk."""
        source = Path(path)
        hint = source.stem.upper()[:6] or "PROG"
        return assemble(parse_file(source), hint)

    # --------------------------------------------------------------- output
    def write_outputs(
        self,
        result: AssemblyResult,
        output_dir: str | Path = DEFAULT_OUTPUT_DIR,
        base_name: str = "TESTFW_student",
    ) -> OutputFiles:
        """Write the object, trace and rearranged files and return their paths."""
        directory = Path(output_dir)
        directory.mkdir(parents=True, exist_ok=True)

        files = OutputFiles(
            object_path=directory / f"{base_name}_obj.txt",
            trace_path=directory / f"{base_name}_trace.txt",
            rearranged_path=directory / f"{base_name}_rearranged.txt",
        )
        files.object_path.write_text(result.object_text, encoding="utf-8")
        files.trace_path.write_text(result.trace_text, encoding="utf-8")
        files.rearranged_path.write_text(result.rearranged_source, encoding="utf-8")
        return files

    # ---------------------------------------------------------- convenience
    def assemble_and_write(
        self,
        source_path: str | Path,
        output_dir: str | Path = DEFAULT_OUTPUT_DIR,
        base_name: str | None = None,
    ) -> tuple[AssemblyResult, OutputFiles]:
        """Assemble a file and write the three deliverables in one call."""
        source = Path(source_path)
        result = self.assemble_file(source)
        name = base_name or f"{source.stem}_student"
        files = self.write_outputs(result, output_dir, name)
        return result, files
