"""Application service: file handling around the assembler core.

The desktop window and the command line both talk to this module, so neither
one has to know where outputs go or how a program name is derived.  The core
package (:mod:`sicxe`) stays completely free of file-system policy.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sicxe import AssemblyReport, assemble_path, assemble_text

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "output"
SAMPLE_SOURCE = PROJECT_ROOT / "input" / "TESTFW.txt"


@dataclass(frozen=True, slots=True)
class OutputFiles:
    """The three files required by the assignment."""

    object_path: Path
    trace_path: Path
    rearranged_path: Path

    def as_list(self) -> list[Path]:
        return [self.object_path, self.trace_path, self.rearranged_path]


def base_name_for(source: str | Path) -> str:
    """``input/TESTFW.txt`` becomes ``TESTFW_student``."""
    stem = Path(source).stem.strip() or "program"
    return f"{stem}_student"


class AssemblerService:
    """One small façade for assembling source and writing deliverables."""

    def assemble_text(self, text: str, hint: str = "PROG") -> AssemblyReport:
        return assemble_text(text, hint)

    def assemble_file(self, source: str | Path) -> AssemblyReport:
        return assemble_path(source)

    def write_outputs(
        self,
        report: AssemblyReport,
        base_name: str,
        output_dir: str | Path = DEFAULT_OUTPUT_DIR,
    ) -> OutputFiles:
        directory = Path(output_dir)
        directory.mkdir(parents=True, exist_ok=True)
        files = OutputFiles(
            object_path=directory / f"{base_name}_obj.txt",
            trace_path=directory / f"{base_name}_trace.txt",
            rearranged_path=directory / f"{base_name}_rearranged.txt",
        )
        files.object_path.write_text(report.object_text, encoding="utf-8")
        files.trace_path.write_text(report.trace_text, encoding="utf-8")
        files.rearranged_path.write_text(report.rearranged_source, encoding="utf-8")
        return files

    def assemble_and_write(
        self,
        source: str | Path,
        output_dir: str | Path = DEFAULT_OUTPUT_DIR,
        base_name: str | None = None,
    ) -> tuple[AssemblyReport, OutputFiles]:
        source_path = Path(source)
        report = self.assemble_file(source_path)
        files = self.write_outputs(
            report, base_name or base_name_for(source_path), output_dir
        )
        return report, files


def load_sample() -> tuple[str, str]:
    """Return ``(text, hint)`` for the bundled demonstration program."""
    if SAMPLE_SOURCE.exists():
        return SAMPLE_SOURCE.read_text(encoding="utf-8-sig"), "TESTFW"
    return (
        "SAMPLE  START   1000\n"
        "        LDA     #5\n"
        "        RSUB\n"
        "        END     SAMPLE\n",
        "SAMPLE",
    )
