"""Source parsing: one physical line becomes one :class:`SourceLine`."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .machine import NO_OPERAND


@dataclass(slots=True)
class SourceLine:
    """A parsed source line.  Indices correspond to the original file."""

    number: int
    raw: str
    label: str | None
    op: str
    arg: str | None
    remark: str | None = None

    def statement(self) -> str:
        """Compact form used by the trace and the editor."""
        label = self.label or ""
        arg = self.arg or ""
        return f"{label:<8} {self.op:<8} {arg}".rstrip()


def read_field(text: str, start: int) -> tuple[str, int]:
    """Read one whitespace-delimited field, respecting quoted strings."""
    size = len(text)
    index = start
    while index < size and text[index].isspace():
        index += 1
    begin = index
    quoted = False
    while index < size:
        char = text[index]
        if char == "'":
            quoted = not quoted
        elif char.isspace() and not quoted:
            break
        index += 1
    return text[begin:index], index


def parse_line(number: int, raw: str) -> SourceLine | None:
    """Parse one line, returning ``None`` for blank and comment-only lines."""
    raw = raw.rstrip("\r\n")
    visible = raw.rstrip()
    stripped = visible.lstrip()
    if not stripped or stripped.startswith("."):
        return None

    cursor = 0
    label: str | None = None
    if visible[0] and not visible[0].isspace():
        first, cursor = read_field(visible, cursor)
        if first.upper() in {"START", "END", "LTORG"}:
            op = first.upper()
            arg, cursor = read_field(visible, cursor)
            return SourceLine(number, raw, None, op, arg or None, visible[cursor:].strip() or None)
        label = first

    op, cursor = read_field(visible, cursor)
    op = op.upper()

    arg: str | None = None
    if op.lstrip("+&") not in NO_OPERAND:
        arg, cursor = read_field(visible, cursor)
        # Accept both "A,X" and "A, X" without swallowing a trailing comment.
        while arg:
            extra, next_cursor = read_field(visible, cursor)
            if not extra or not (arg.endswith(",") or extra.startswith(",")):
                break
            arg += extra
            cursor = next_cursor

    remark = visible[cursor:].strip() or None
    return SourceLine(
        number=number,
        raw=raw,
        label=label,
        op=op,
        arg=arg or None,
        remark=remark,
    )


def parse_source(text: str) -> list[SourceLine]:
    """Parse a program held in memory.  Line numbering starts at one."""
    lines: list[SourceLine] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = parse_line(number, raw)
        if line is not None:
            lines.append(line)
    return lines


def read_source(path: str | Path) -> list[SourceLine]:
    return parse_source(Path(path).read_text(encoding="utf-8-sig"))


def source_text(lines: list[SourceLine]) -> str:
    """Rebuild the textual source from parsed lines."""
    if not lines:
        return ""
    return "".join(line.raw.rstrip("\r\n") + "\n" for line in lines)
