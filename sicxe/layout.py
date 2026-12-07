"""Address planning (R1/R2) and source rearrangement (R1).

The real assembly is one pass over the rearranged source.  This module performs
the small preliminary layout that R1 needs in order to decide whether moving a
variable would push a Format 3 instruction out of PC-relative range.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .data import parse_decimal, parse_hex, constant_size
from .machine import (
    DATA_DIRECTIVES,
    DIRECTIVES,
    DISP_MAX,
    DISP_MIN,
    OPCODES,
    RESERVE_DIRECTIVES,
)
from .operands import decode
from .syntax import SourceLine, source_text


@dataclass(slots=True)
class Layout:
    program_name: str = ""
    start: int = 0
    length: int = 0
    line_addresses: dict[int, int] = field(default_factory=dict)
    symbols: dict[str, int] = field(default_factory=dict)
    literals: dict[str, int] = field(default_factory=dict)
    errors: list[tuple[int | None, str]] = field(default_factory=list)


def statement_size(line: SourceLine) -> tuple[int, str | None]:
    """Return the byte size a statement would occupy, plus a validation error."""
    op = line.op

    if not op:
        return 0, "missing instruction"
    if op in DIRECTIVES:
        if op in ("START", "END", "LTORG"):
            return 0, None
        if op == "WORD":
            return 3, None
        if op in RESERVE_DIRECTIVES:
            count = parse_decimal(line.arg)
            if count is None or count < 0:
                return 0, f"bad operand for {op}: {line.arg}"
            return (3 * count if op == "RESW" else count), None
        # BYTE
        if line.arg is None:
            return 0, "missing operand for BYTE"
        return constant_size(line.arg)

    info = OPCODES.get(op)
    if info is not None:
        return info.size, None

    if op[:1] in "+&":
        base = op[1:]
        info = OPCODES.get(base)
        if info is not None and info.form in (1, 2, 5):
            return info.size, f"prefix {op[0]} is not allowed on {base}"

    return 0, f"unknown instruction {op}"


def compute_layout(lines: list[SourceLine]) -> Layout:
    """Walk the source once and give every line / literal an address."""
    layout = Layout()
    if not lines:
        layout.errors.append((None, "empty source file"))
        return layout

    if lines[0].op != "START":
        layout.errors.append((lines[0].number, "the first statement must be START"))

    locctr = 0
    started = False
    waiting: list[str] = []
    placed_literals: set[str] = set()
    started_first = False

    def place_pool() -> None:
        nonlocal locctr
        for text in waiting:
            length, error = _literal_size(text)
            if error:
                # Match the engine: an invalid literal occupies no pool space.
                continue
            layout.literals[text] = locctr
            locctr += length
            placed_literals.add(text)
        waiting.clear()

    for index, line in enumerate(lines):
        if index == 0 and line.op == "START":
            started = True
            started_first = True
            layout.program_name = line.label or ""
            start = parse_hex(line.arg) if line.arg is not None else 0
            if start is None:
                layout.errors.append((line.number, f"bad START address {line.arg}"))
                start = 0
            layout.start = locctr = start
            layout.line_addresses[line.number] = start
            continue

        if not started_first:
            started_first = True

        if line.op == "START":
            layout.errors.append((line.number, "START must be the first statement"))
            layout.line_addresses[line.number] = locctr
            continue

        if line.label:
            layout.symbols.setdefault(line.label, locctr)

        if line.op == "END":
            layout.line_addresses[line.number] = locctr
            place_pool()
            break

        if line.op == "LTORG":
            layout.line_addresses[line.number] = locctr
            place_pool()
            continue

        size, error = statement_size(line)
        layout.line_addresses[line.number] = locctr
        if error:
            layout.errors.append((line.number, error))
        locctr += size

        if line.op in OPCODES:
            operand, _error = decode(line.arg)
            if operand is not None and operand.kind == "literal":
                name = operand.name or ""
                if name and name not in placed_literals and name not in waiting:
                    waiting.append(name)
    else:
        if started or lines:
            layout.errors.append((None, "missing END statement"))
        place_pool()

    layout.length = locctr - layout.start
    return layout


def _literal_size(text: str) -> tuple[int, str | None]:
    from .data import literal_size

    return literal_size(text)


# ---------------------------------------------------------------------------
# R1: rearrangement
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class MoveDecision:
    label: str
    line_number: int
    moved: bool
    reason: str


@dataclass(slots=True)
class Rearrangement:
    lines: list[SourceLine] = field(default_factory=list)
    decisions: list[MoveDecision] = field(default_factory=list)


def _is_decimal(text: str | None) -> bool:
    return parse_decimal(text) is not None


def is_movable(line: SourceLine) -> bool:
    """A labeled RESW/RESB/BYTE, or a labeled WORD with a decimal constant."""
    if not line.label:
        return False
    if line.op == "BYTE":
        return True
    if line.op == "WORD":
        return _is_decimal(line.arg)
    if line.op in RESERVE_DIRECTIVES:
        count = parse_decimal(line.arg)
        return count is not None and count >= 0
    return False


def _stay_reason(line: SourceLine) -> str:
    """Explain why a labeled statement is not treated as a movable variable."""
    if line.op == "WORD":
        operand, error = decode(line.arg)
        if error is None and operand is not None and operand.kind == "symbol":
            return "WORD whose operand is a label is not moved (R1.2)"
        return "WORD operand is not a decimal constant, so it is not a variable"
    if line.op in RESERVE_DIRECTIVES:
        return f"{line.op} count is not a non-negative decimal constant"
    return "not a variable definition"


def _target_name(line: SourceLine) -> str | None:
    info = OPCODES.get(line.op)
    if info is None or info.form != 3:
        return None
    operand, error = decode(line.arg)
    if error or operand is None:
        return None
    if operand.kind in ("symbol", "literal"):
        return operand.name
    return None


def _address_of(layout: Layout, name: str) -> int | None:
    if name.startswith("="):
        return layout.literals.get(name)
    return layout.symbols.get(name)


def _displacement(line: SourceLine, layout: Layout, name: str) -> int | None:
    here = layout.line_addresses.get(line.number)
    target = _address_of(layout, name)
    if here is None or target is None:
        return None
    return target - (here + 3)


def _in_range(value: int | None) -> bool:
    return value is not None and DISP_MIN <= value <= DISP_MAX


def _compose(lines: list[SourceLine], moved: list[SourceLine]) -> list[SourceLine]:
    """START first, moved variables next, END last, everything else in order."""
    start: list[SourceLine] = []
    body = list(lines)
    if body and body[0].op == "START":
        start = [body.pop(0)]

    moved_numbers = {line.number for line in moved}
    rest = [line for line in body if line.number not in moved_numbers]

    end_line: SourceLine | None = None
    for index, line in enumerate(rest):
        if line.op == "END":
            end_line = rest.pop(index)
            break

    ordered = start + moved + rest
    if end_line is not None:
        ordered.append(end_line)
    return ordered


def rearrange(lines: list[SourceLine]) -> Rearrangement:
    """Move safe variable definitions directly after START (R1)."""
    if not lines:
        return Rearrangement([], [])

    original = compute_layout(lines)
    watched: list[tuple[SourceLine, str]] = []
    watched_numeric: list[tuple[SourceLine, int]] = []
    for line in lines:
        name = _target_name(line)
        if name is not None and _in_range(_displacement(line, original, name)):
            watched.append((line, name))
            continue

        info = OPCODES.get(line.op)
        if info is None or info.form != 3:
            continue
        operand, error = decode(line.arg)
        if error or operand is None or operand.kind != "number":
            continue
        if operand.mode == "immediate":
            # An immediate number is encoded as a constant, not PC-relative.
            continue
        here = original.line_addresses.get(line.number)
        value = operand.number or 0
        if here is not None and _in_range(value - (here + 3)):
            watched_numeric.append((line, value))

    accepted: list[SourceLine] = []
    decisions: list[MoveDecision] = []

    for line in lines:
        if not line.label or line.op not in ("RESW", "RESB", "BYTE", "WORD"):
            continue

        if not is_movable(line):
            decisions.append(
                MoveDecision(
                    line.label,
                    line.number,
                    False,
                    _stay_reason(line),
                )
            )
            continue

        trial = compute_layout(_compose(lines, accepted + [line]))
        blocker: tuple[SourceLine, str] | None = None
        for instruction, name in watched:
            if not _in_range(_displacement(instruction, trial, name)):
                blocker = instruction, name
                break
        if blocker is None:
            for instruction, value in watched_numeric:
                here = trial.line_addresses.get(instruction.number)
                if here is None or not _in_range(value - (here + 3)):
                    blocker = instruction, f"absolute address {value:X}"
                    break

        if blocker is None:
            accepted.append(line)
            decisions.append(MoveDecision(line.label, line.number, True, "moved"))
        else:
            instruction, name = blocker
            decisions.append(
                MoveDecision(
                    line.label,
                    line.number,
                    False,
                    f"line {instruction.number} ({instruction.op} "
                    f"{instruction.arg}) would go out of range of {name}",
                )
            )

    return Rearrangement(_compose(lines, accepted), decisions)


def rearranged_text(lines: list[SourceLine]) -> str:
    return source_text(lines)
