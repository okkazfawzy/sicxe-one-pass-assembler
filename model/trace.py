"""R7: the human-readable trace file.

The assembler records one :class:`TraceEntry` after every line of the
rearranged source.  Each entry keeps a snapshot of the symbol table, the
literal table and the object records *as they were at that moment*, so the
trace can show exactly what happened at every line.

This module only formats data.  It never changes the assembler state.
"""

from dataclasses import dataclass, field

from model.parser import Statement


# ---------------------------------------------------------------------------
# Structured rows (also used by the GUI tables)
# ---------------------------------------------------------------------------
@dataclass
class SymbolRow:
    name: str
    address: int | None
    defined: bool
    pending: list[str] = field(default_factory=list)


@dataclass
class LiteralRow:
    text: str
    length: int
    address: int | None
    placed: bool
    pending: list[str] = field(default_factory=list)


@dataclass
class TraceEntry:
    """The state after one rearranged source line."""

    line_number: int
    locctr: int
    statement: str
    object_code: str = ""
    symbols: list[SymbolRow] = field(default_factory=list)
    literals: list[LiteralRow] = field(default_factory=list)
    records: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def format_statement(statement: Statement) -> str:
    """Render a Statement the way it should appear in the trace."""
    label = statement.label or ""
    operand = statement.operand or ""
    return f"{label:<8} {statement.mnemonic:<8} {operand}".rstrip()


def symbol_rows(symtab) -> list[SymbolRow]:
    rows = []
    for symbol in symtab.rows():
        rows.append(
            SymbolRow(
                name=symbol.name,
                address=symbol.address,
                defined=symbol.defined,
                pending=[f"{ref.address:06X}" for ref in symbol.references],
            )
        )
    return rows


def literal_rows(littab) -> list[LiteralRow]:
    rows = []
    for entry in littab.rows():
        rows.append(
            LiteralRow(
                text=entry.text,
                length=entry.length,
                address=entry.address,
                placed=entry.placed,
                pending=[f"{ref.address:06X}" for ref in entry.references],
            )
        )
    return rows


# ---------------------------------------------------------------------------
# Text rendering
# ---------------------------------------------------------------------------
def _format_symbols(rows: list[SymbolRow]) -> list[str]:
    lines = []
    if not rows:
        return ["    (empty)"]
    lines.append(f"    {'NAME':<10} {'ADDR':<7} {'STATUS':<10} PENDING REFERENCES")
    for row in rows:
        address = f"{row.address:06X}" if row.address is not None else "------"
        status = "defined" if row.defined else "UNDEFINED"
        pending = ", ".join(row.pending) if row.pending else "-"
        lines.append(f"    {row.name:<10} {address:<7} {status:<10} {pending}")
    return lines


def _format_literals(rows: list[LiteralRow]) -> list[str]:
    lines = []
    if not rows:
        return ["    (empty)"]
    lines.append(
        f"    {'TEXT':<14} {'LEN':<4} {'ADDR':<7} {'STATUS':<9} PENDING REFERENCES"
    )
    for row in rows:
        address = f"{row.address:06X}" if row.address is not None else "------"
        status = "placed" if row.placed else "waiting"
        pending = ", ".join(row.pending) if row.pending else "-"
        lines.append(
            f"    {row.text:<14} {row.length:<4} {address:<7} {status:<9} {pending}"
        )
    return lines


def _rearrangement_lines(report) -> list[str]:
    if not report:
        return ["  (there are no variables to rearrange)"]
    lines = []
    for item in report:
        status = "MOVED " if item.moved else "STAYED"
        lines.append(
            f"  [{status}] line {item.line_number:>4}  "
            f"{item.label:<10} {item.reason}"
        )
    return lines


def render_trace(result) -> str:
    """Render the complete R7 trace for an AssemblyResult."""
    out: list[str] = []
    bar = "=" * 80

    out.append(bar)
    out.append(" ONE-PASS SIC/XE ASSEMBLER  -  TRACE FILE (R7)")
    out.append(bar)
    out.append(
        f" Program name : {result.program_name:<6}    "
        f"Start address : {result.start_address:06X}"
    )
    out.append(
        f" Entry point  : {result.entry_point:06X}    "
        f"Program length: {result.program_length:06X} bytes"
    )
    out.append(
        f" Result       : {'OK' if result.ok else str(len(result.errors)) + ' error(s)'}"
    )
    out.append("")

    out.append(bar)
    out.append(" SOURCE REARRANGEMENT REPORT (R1)")
    out.append(bar)
    out.extend(_rearrangement_lines(result.rearrangement_report))
    out.append("")

    out.append(bar)
    out.append(" ASSEMBLY TRACE - ONE PASS OVER THE REARRANGED SOURCE (R7)")
    out.append(bar)
    for entry in result.snapshots:
        out.append("")
        out.append(
            f"--- Line {entry.line_number:<4}  LOCCTR {entry.locctr:06X}  "
            f"{'-' * 30}"
        )
        out.append(f"  {entry.statement}")
        out.append(f"  Code      : {entry.object_code or '(none)'}")
        for error in entry.errors:
            out.append(f"  ERROR     : {error}")
        out.append("  SYMTAB    :")
        out.extend(_format_symbols(entry.symbols))
        out.append("  LITTAB    :")
        out.extend(_format_literals(entry.literals))
        out.append("  RECORDS   :")
        if entry.records:
            out.extend(f"    {record}" for record in entry.records)
        else:
            out.append("    (none)")

    out.append("")
    out.append(bar)
    out.append(" FINAL OBJECT PROGRAM (H, T, E)")
    out.append(bar)
    out.append(f"  {result.h_record}")
    for record in result.t_records:
        out.append(f"  {record.to_text()}")
    out.append(f"  {result.e_record}")
    out.append("")

    out.append(bar)
    if result.errors:
        out.append(f" ERRORS (R8) - {len(result.errors)} total")
        out.append(bar)
        for error in result.errors:
            out.append(f"  {error}")
    else:
        out.append(" ERRORS (R8) - none")
        out.append(bar)
    out.append("")

    return "\n".join(out)
