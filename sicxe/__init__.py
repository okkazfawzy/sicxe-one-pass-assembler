"""Clean-room one-pass SIC/XE assembler core."""

from .engine import AssemblyReport, assemble_lines, assemble_path, assemble_text
from .syntax import SourceLine, parse_source, read_source

__all__ = [
    "AssemblyReport",
    "SourceLine",
    "assemble_lines",
    "assemble_path",
    "assemble_text",
    "parse_source",
    "read_source",
]
