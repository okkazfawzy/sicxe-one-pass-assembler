"""R2-R8: the single assembly pass over the rearranged source.

The flow is the one required by the project:

    source -> parser -> rearranger (R1) -> ONE pass over the rearranged source

During that pass the assembler keeps one LOCCTR, the symbol table, the literal
table and a :class:`~model.records.RecordBuilder`.  A reference to a name that
is not defined yet is written with dummy zeros and remembered; when the name is
finally defined, the open T record is flushed and one correction T record is
written for every pending reference (R4).  Literals behave the same way and are
placed in a pool at ``LTORG`` and at ``END`` (R5).

The result object contains the three deliverable texts (object program, trace,
rearranged source) plus structured data for the GUI.
"""

from dataclasses import dataclass, field

from model.encoder import encode_item
from model.errors import AssemblyError, ErrorLog
from model.literals import place_pool
from model.optab import OPTAB
from model.parser import Statement
from model.rearranger import MoveReport, rearrange, rearranged_text
from model.records import RecordBuilder, TextRecord
from model.sizing import statement_size
from model.tables import LiteralEntry, Symbol, LiteralTable, SymbolTable
from model.trace import (
    TraceEntry,
    format_statement,
    literal_rows,
    render_trace,
    symbol_rows,
)


@dataclass
class AssemblyResult:
    """Everything the assembler produced for one source file."""

    program_name: str = "PROG"
    start_address: int = 0
    program_length: int = 0
    entry_point: int = 0

    statements: list[Statement] = field(default_factory=list)
    rearrangement_report: list[MoveReport] = field(default_factory=list)

    symbols: list[Symbol] = field(default_factory=list)
    literals: list[LiteralEntry] = field(default_factory=list)
    snapshots: list[TraceEntry] = field(default_factory=list)
    errors: list[AssemblyError] = field(default_factory=list)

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


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _parse_hex_address(text: str | None) -> int | None:
    if text is None:
        return None
    try:
        return int(text, 16)
    except (TypeError, ValueError):
        return None


def _entry_point(
    statement: Statement,
    symtab: SymbolTable,
    first_executable: int | None,
    log: ErrorLog,
    program_name: str,
    start_address: int,
) -> int:
    """The E-record entry address (R1.4)."""
    if statement.operand is None:
        return first_executable if first_executable is not None else 0

    operand = statement.operand.strip()
    # ``END COPY`` is common shorthand: the program name means its start.
    if operand.upper() == program_name.upper():
        return start_address

    symbol = symtab.get(operand)
    if symbol is not None and symbol.defined:
        return symbol.address

    # As a convenience, a numeric operand is accepted as a hexadecimal address.
    # Labels must start with a letter, so this cannot hide an undefined label.
    if operand[:1].isdigit():
        try:
            return int(operand, 16)
        except ValueError:
            pass

    log.add(statement.line_number, f"undefined symbol {operand} in END")
    return first_executable if first_executable is not None else 0


def _object_text(h_record: str, t_records: list[TextRecord], e_record: str) -> str:
    lines = [h_record]
    lines.extend(record.to_text() for record in t_records)
    lines.append(e_record)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# The assembler
# ---------------------------------------------------------------------------
def assemble(statements: list[Statement], program_name_hint: str = "PROG") -> AssemblyResult:
    """Assemble an already parsed program (one pass over the rearranged source)."""
    result = AssemblyResult()
    log = ErrorLog()

    if not statements:
        log.add(None, "empty source file")
        result.errors = log.errors
        result.trace_text = render_trace(result)
        return result

    # ---------------------------------------------------------- R1 rearrange
    rearrangement = rearrange(statements)
    ordered = rearrangement.statements
    result.statements = ordered
    result.rearrangement_report = rearrangement.report
    result.rearranged_source = rearranged_text(ordered)

    # -------------------------------------------------------------- START
    first = ordered[0]
    if first.mnemonic == "START":
        result.program_name = first.label or program_name_hint
        start = _parse_hex_address(first.operand)
        if first.operand is not None and start is None:
            log.add(first.line_number, f"bad START address {first.operand}")
            start = 0
        elif first.operand is None:
            start = 0
    else:
        log.add(first.line_number, "the first statement must be START")
        result.program_name = program_name_hint
        start = 0
    result.start_address = start

    symtab = SymbolTable()
    littab = LiteralTable()
    records = RecordBuilder(result.program_name, start)
    locctr = start
    first_executable: int | None = None
    ended = False

    # ---------------------------------------------------------- trace helper
    def snapshot(
        statement: Statement,
        line_address: int,
        code: bytes,
        error_start: int,
        *,
        final: bool = False,
        final_length: int = 0,
        entry: int = 0,
    ) -> None:
        record_lines = [records.h_record(final_length if final else 0)]
        record_lines.extend(records.snapshot(include_open=not final))
        if final:
            record_lines.append(RecordBuilder.e_record(entry))
        result.snapshots.append(
            TraceEntry(
                line_number=statement.line_number,
                locctr=line_address,
                statement=format_statement(statement),
                object_code=code.hex().upper() if code else "",
                symbols=symbol_rows(symtab),
                literals=literal_rows(littab),
                records=record_lines,
                errors=[str(error) for error in log.errors[error_start:]],
            )
        )

    # ------------------------------------------------------ literal pools R5
    def place_literal_pool(at: int) -> bytes:
        """Place waiting literals at ``at``, emit bytes and corrections."""
        nonlocal locctr
        items, new_locctr = place_pool(littab, at)

        pool_data = bytearray()
        for item in items:
            if item.data is None:
                # The use site already reported this malformed literal; only
                # add a pool-time message if nothing else did.
                if item.references:
                    line = item.references[0].statement.line_number
                    log.add(line, f"bad literal {item.text}: {item.error}")
                continue
            records.emit(item.address, item.data, 0)
            pool_data.extend(item.data)

        # R5: flush the T record before the correction records.
        records.flush()
        for item in items:
            if item.data is None:
                continue
            for reference in item.references:
                encoded = encode_item(
                    reference.statement, reference.address, symtab, littab
                )
                if encoded.error:
                    log.add(reference.statement.line_number, encoded.error)
                elif encoded.undefined is not None:
                    log.add(
                        reference.statement.line_number,
                        f"undefined symbol {encoded.undefined}",
                    )
                elif encoded.code:
                    records.correction(
                        reference.address, encoded.code, encoded.mask
                    )

        locctr = new_locctr
        return bytes(pool_data)

    # ---------------------------------------------------------- one pass R2-R8
    for index, statement in enumerate(ordered):
        error_start = len(log)
        line_address = locctr
        mnemonic = statement.mnemonic
        code = b""

        # START was handled above.
        if index == 0 and mnemonic == "START":
            snapshot(statement, line_address, b"", error_start)
            continue
        if mnemonic == "START":
            log.add(statement.line_number, "START must be the first statement")
            snapshot(statement, line_address, b"", error_start)
            continue

        # ---- R4.3: define the label before the labeled statement is assembled
        if statement.label:
            references = symtab.define(statement.label, line_address)
            if references is None:
                log.add(statement.line_number, f"duplicate label {statement.label}")
            elif references:
                records.flush()
                for reference in references:
                    encoded = encode_item(
                        reference.statement, reference.address, symtab, littab
                    )
                    if encoded.error:
                        log.add(reference.statement.line_number, encoded.error)
                    elif encoded.undefined is not None:
                        log.add(
                            reference.statement.line_number,
                            f"undefined symbol {encoded.undefined}",
                        )
                    elif encoded.code:
                        records.correction(
                            reference.address, encoded.code, encoded.mask
                        )

        # ---------------------------------------------------------------- END
        if mnemonic == "END":
            code = place_literal_pool(locctr)
            for symbol in symtab.rows():
                if symbol.defined:
                    continue
                # Point at the first place that used the missing name.
                line = (
                    symbol.references[0].statement.line_number
                    if symbol.references
                    else statement.line_number
                )
                log.add(line, f"undefined symbol {symbol.name}")

            entry = _entry_point(
                statement,
                symtab,
                first_executable,
                log,
                result.program_name,
                start,
            )
            result.entry_point = entry

            records.flush()
            final_length = locctr - start
            result.program_length = final_length
            result.h_record = records.h_record(final_length)
            result.t_records = records.text_records()
            result.e_record = RecordBuilder.e_record(entry)
            result.object_text = _object_text(
                result.h_record, result.t_records, result.e_record
            )

            snapshot(
                statement,
                line_address,
                code,
                error_start,
                final=True,
                final_length=final_length,
                entry=entry,
            )
            ended = True
            break

        # -------------------------------------------------------------- LTORG
        if mnemonic == "LTORG":
            code = place_literal_pool(locctr)
            snapshot(statement, line_address, code, error_start)
            continue

        # ----------------------------------------------- ordinary statement
        size, size_error = statement_size(statement)
        if size_error:
            log.add(statement.line_number, size_error)
            locctr += size
            snapshot(statement, line_address, b"", error_start)
            continue

        if first_executable is None and mnemonic in OPTAB:
            first_executable = line_address

        encoded = encode_item(statement, line_address, symtab, littab)
        if encoded.error:
            log.add(statement.line_number, encoded.error)
        elif encoded.code:
            code = encoded.code
            # R6: cut after a forward-reference dummy; cut after a relocatable
            # item (emit() does that itself when the mask is non-zero).
            records.emit(
                line_address,
                encoded.code,
                encoded.mask,
                cut_after=encoded.undefined is not None,
            )

        locctr += size
        snapshot(statement, line_address, code, error_start)

    # ------------------------------------------------------ missing END (R8)
    if not ended:
        log.add(None, "missing END statement")
        place_literal_pool(locctr)
        result.entry_point = first_executable if first_executable is not None else 0
        final_length = locctr - start
        result.program_length = final_length
        result.h_record = records.h_record(final_length)
        result.t_records = records.text_records()
        result.e_record = RecordBuilder.e_record(result.entry_point)
        result.object_text = _object_text(
            result.h_record, result.t_records, result.e_record
        )

    # ------------------------------------------------------------- final data
    result.symbols = symtab.rows()
    result.literals = littab.rows()
    result.errors = log.errors
    result.trace_text = render_trace(result)
    return result
