"""The one-pass engine (R2-R8).

The source is rearranged first (R1), then this module makes exactly one pass
over the result.  Forward references are written as dummies and repaired by
correction T records when the name is defined.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .data import parse_hex
from .encoder import Encoded, encode_line
from .layout import MoveDecision, Rearrangement, rearrange, rearranged_text, statement_size
from .machine import MASK_NONE, OPCODES
from .records import RecordWriter, TextRecord
from .syntax import SourceLine, parse_source
from .tables import LiteralRecord, LiteralTable, PendingReference, SymbolRecord, SymbolTable
from .trace import (
    Diagnostic,
    Snapshot,
    literal_snapshot,
    render_trace,
    symbol_snapshot,
)


@dataclass
class AssemblyReport:
    program_name: str = "PROG"
    start_address: int = 0
    program_length: int = 0
    entry_point: int = 0

    lines: list[SourceLine] = field(default_factory=list)
    rearrangement: Rearrangement = field(default_factory=Rearrangement)
    symbols: list[SymbolRecord] = field(default_factory=list)
    literals: list[LiteralRecord] = field(default_factory=list)
    snapshots: list[Snapshot] = field(default_factory=list)
    errors: list[Diagnostic] = field(default_factory=list)

    h_record: str = ""
    t_records: list[TextRecord] = field(default_factory=list)
    e_record: str = ""
    object_text: str = ""
    trace_text: str = ""
    rearranged_source: str = ""

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def error_count(self) -> int:
        return len(self.errors)


def _entry_point(
    line: SourceLine,
    symbols: SymbolTable,
    first_executable: int | None,
    program_name: str,
    start_address: int,
) -> tuple[int, str | None]:
    if line.arg is None:
        return (first_executable if first_executable is not None else 0), None

    operand = line.arg.strip()
    if operand.upper() == program_name.upper():
        return start_address, None

    record = symbols.get(operand)
    if record is not None and record.defined and record.address is not None:
        return record.address, None

    if operand[:1].isdigit():
        value = parse_hex(operand)
        if value is not None:
            return value, None

    return (
        first_executable if first_executable is not None else 0,
        f"undefined symbol {operand} in END",
    )


def _object_text(h_record: str, records: list[TextRecord], e_record: str) -> str:
    lines = [h_record]
    lines.extend(record.render() for record in records)
    lines.append(e_record)
    return "\n".join(lines) + "\n"


def assemble_lines(lines: list[SourceLine], hint: str = "PROG") -> AssemblyReport:
    """Assemble already parsed source lines."""
    report = AssemblyReport()
    errors: list[Diagnostic] = []

    def error(line: SourceLine | None, message: str) -> None:
        errors.append(Diagnostic(line.number if line is not None else None, message))

    if not lines:
        error(None, "empty source file")
        report.errors = errors
        report.h_record = RecordWriter(hint, 0).h_record(0)
        report.e_record = RecordWriter.e_record(0)
        report.object_text = _object_text(report.h_record, [], report.e_record)
        report.trace_text = render_trace(report)
        return report

    rearrangement = rearrange(lines)
    ordered = rearrangement.lines
    report.lines = ordered
    report.rearrangement = rearrangement
    report.rearranged_source = rearranged_text(ordered)

    # ---------------------------------------------------------------- START
    first = ordered[0]
    if first.op == "START":
        report.program_name = first.label or hint
        start = parse_hex(first.arg) if first.arg is not None else 0
        if start is None:
            error(first, f"bad START address {first.arg}")
            start = 0
    else:
        error(first, "the first statement must be START")
        report.program_name = hint
        start = 0
    report.start_address = start

    symbols = SymbolTable()
    literals = LiteralTable()
    writer = RecordWriter(report.program_name, start)
    locctr = start
    first_executable: int | None = None
    ended = False

    def snapshot(
        line: SourceLine,
        address: int,
        code: bytes,
        error_start: int,
        *,
        final: bool = False,
        length: int = 0,
        entry: int = 0,
    ) -> None:
        records = [writer.h_record(length if final else 0)]
        records.extend(writer.snapshot(include_open=not final))
        if final:
            records.append(RecordWriter.e_record(entry))
        report.snapshots.append(
            Snapshot(
                line_number=line.number,
                locctr=address,
                statement=line.statement(),
                code=code.hex().upper() if code else "",
                symbols=symbol_snapshot(symbols.records()),
                literals=literal_snapshot(literals.records()),
                records=records,
                errors=[message.render() for message in errors[error_start:]],
            )
        )

    def write_correction(reference: PendingReference) -> None:
        encoded = encode_line(reference.line, reference.address, symbols, literals)
        if encoded.error:
            error(reference.line, encoded.error)
        elif encoded.deferred:
            error(reference.line, f"undefined symbol {encoded.pending_name}")
        elif encoded.data:
            writer.correction(reference.address, encoded.data, encoded.mask)

    def place_literal_pool(at: int) -> bytes:
        """Place the waiting literals, then emit their correction records."""
        nonlocal locctr
        placed, new_locctr = literals.place(at)
        pool = bytearray()

        for record in placed:
            data = record.data()
            if data is None:
                continue
            writer.write(record.address, data, MASK_NONE)
            pool.extend(data)

        # R5: the pool must be a finished record before the corrections.
        writer.flush()
        for record in placed:
            if record.error:
                continue
            references = record.pending.drain()
            for reference in references:
                write_correction(reference)

        locctr = new_locctr
        return bytes(pool)

    # ------------------------------------------------------------ one pass
    for index, line in enumerate(ordered):
        error_start = len(errors)
        address = locctr
        code = b""

        if index == 0 and line.op == "START":
            snapshot(line, address, b"", error_start)
            continue
        if line.op == "START":
            error(line, "START must be the first statement")
            snapshot(line, address, b"", error_start)
            continue

        # R4: define the label before assembling its own statement.
        if line.label:
            duplicate, references = symbols.declare(line.label, address)
            if duplicate:
                error(line, f"duplicate label {line.label}")
            elif references:
                writer.flush()
                for reference in references:
                    write_correction(reference)

        if line.op == "END":
            code = place_literal_pool(locctr)
            for record in symbols.undefined():
                first_pending = record.pending.first()
                line_number = (
                    first_pending.line.number
                    if first_pending is not None
                    else line.number
                )
                errors.append(
                    Diagnostic(line_number, f"undefined symbol {record.name}")
                )

            entry, entry_error = _entry_point(
                line, symbols, first_executable, report.program_name, start
            )
            if entry_error:
                error(line, entry_error)
            report.entry_point = entry

            writer.flush()
            report.program_length = locctr - start
            report.t_records = writer.text_records()
            report.h_record = writer.h_record(report.program_length)
            report.e_record = RecordWriter.e_record(entry)
            report.object_text = _object_text(
                report.h_record, report.t_records, report.e_record
            )

            snapshot(
                line,
                address,
                code,
                error_start,
                final=True,
                length=report.program_length,
                entry=entry,
            )
            ended = True
            break

        if line.op == "LTORG":
            code = place_literal_pool(locctr)
            snapshot(line, address, code, error_start)
            continue

        size, size_error = statement_size(line)
        if size_error:
            error(line, size_error)
            locctr += size
            snapshot(line, address, b"", error_start)
            continue

        if first_executable is None and line.op in OPCODES:
            first_executable = address

        encoded = encode_line(line, address, symbols, literals)
        if encoded.error:
            error(line, encoded.error)
        elif encoded.data:
            code = encoded.data
            writer.write(
                address,
                encoded.data,
                encoded.mask,
                cut_after=encoded.deferred,
            )

        locctr += size
        snapshot(line, address, code, error_start)

    if not ended:
        error(None, "missing END statement")
        place_literal_pool(locctr)
        report.entry_point = first_executable if first_executable is not None else 0
        report.program_length = locctr - start
        report.t_records = writer.text_records()
        report.h_record = writer.h_record(report.program_length)
        report.e_record = RecordWriter.e_record(report.entry_point)
        report.object_text = _object_text(
            report.h_record, report.t_records, report.e_record
        )

    report.symbols = symbols.records()
    report.literals = literals.records()
    report.errors = errors
    report.trace_text = render_trace(report)
    return report


def assemble_text(text: str, hint: str = "PROG") -> AssemblyReport:
    return assemble_lines(parse_source(text), hint)


def assemble_path(path: str | Path) -> AssemblyReport:
    source = Path(path)
    hint = source.stem.upper()[:6] or "PROG"
    return assemble_text(source.read_text(encoding="utf-8-sig"), hint)
