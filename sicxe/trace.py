"""R7 trace rendering and the structured rows used by the desktop UI."""

from __future__ import annotations

from dataclasses import dataclass, field

from .tables import LiteralRecord, SymbolRecord


@dataclass(frozen=True, slots=True)
class Diagnostic:
    line_number: int | None
    message: str

    def render(self) -> str:
        if self.line_number is None:
            return self.message
        return f"line {self.line_number}: {self.message}"


@dataclass(slots=True)
class SymbolRow:
    name: str
    address: int | None
    defined: bool
    pending: list[str] = field(default_factory=list)


@dataclass(slots=True)
class LiteralRow:
    text: str
    length: int
    address: int | None
    placed: bool
    pending: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass(slots=True)
class Snapshot:
    line_number: int
    locctr: int
    statement: str
    code: str
    symbols: list[SymbolRow]
    literals: list[LiteralRow]
    records: list[str]
    errors: list[str]


def symbol_snapshot(records: list[SymbolRecord]) -> list[SymbolRow]:
    return [
        SymbolRow(
            name=record.name,
            address=record.address,
            defined=record.defined,
            pending=[
                f"{reference.address:06X} (line {reference.line.number})"
                for reference in record.pending
            ],
        )
        for record in records
    ]


def literal_snapshot(records: list[LiteralRecord]) -> list[LiteralRow]:
    return [
        LiteralRow(
            text=record.text,
            length=record.length,
            address=record.address,
            placed=record.placed,
            pending=[
                f"{reference.address:06X} (line {reference.line.number})"
                for reference in record.pending
            ],
            error=record.error,
        )
        for record in records
    ]


def _symbol_lines(rows: list[SymbolRow]) -> list[str]:
    if not rows:
        return ["    (empty)"]
    lines = [f"    {'NAME':<12} {'ADDR':<8} {'STATUS':<11} PENDING REFERENCES"]
    for row in rows:
        address = f"{row.address:06X}" if row.address is not None else "------"
        status = "defined" if row.defined else "UNDEFINED"
        pending = ", ".join(row.pending) if row.pending else "-"
        lines.append(f"    {row.name:<12} {address:<8} {status:<11} {pending}")
    return lines


def _literal_lines(rows: list[LiteralRow]) -> list[str]:
    if not rows:
        return ["    (empty)"]
    lines = [f"    {'TEXT':<16} {'LEN':<4} {'ADDR':<8} {'STATUS':<9} PENDING"]
    for row in rows:
        address = f"{row.address:06X}" if row.address is not None else "------"
        status = "bad" if row.error else ("placed" if row.placed else "waiting")
        pending = ", ".join(row.pending) if row.pending else "-"
        lines.append(
            f"    {row.text:<16} {row.length:<4} {address:<8} {status:<9} {pending}"
        )
    return lines


def _rearrangement_lines(report: object) -> list[str]:
    rearrangement = getattr(report, "rearrangement", None)
    decisions = getattr(rearrangement, "decisions", None)
    if decisions is None:
        decisions = getattr(report, "decisions", [])
    if not decisions:
        return ["  (no variable definitions to rearrange)"]
    lines = []
    for item in decisions:
        marker = "MOVED " if item.moved else "STAYED"
        lines.append(
            f"  [{marker}] line {item.line_number:>4}  "
            f"{item.label:<10} {item.reason}"
        )
    return lines


def render_trace(result: object) -> str:
    """Render a complete R7 trace from an assembly report."""
    out: list[str] = []
    rule = "=" * 88

    out.extend(
        [
            rule,
            " ONE-PASS SIC/XE ASSEMBLER  -  TRACE FILE (R7)",
            rule,
            f" Program name : {result.program_name:<8}  Start address : {result.start_address:06X}",
            f" Entry point  : {result.entry_point:06X}      Program length: {result.program_length:06X} bytes",
            f" Result       : {'OK' if result.ok else f'{len(result.errors)} error(s)'}",
            "",
            rule,
            " SOURCE REARRANGEMENT REPORT (R1)",
            rule,
        ]
    )
    out.extend(_rearrangement_lines(result))
    out.extend(
        [
            "",
            rule,
            " ASSEMBLY TRACE - ONE PASS OVER THE REARRANGED SOURCE (R7)",
            rule,
        ]
    )

    for entry in result.snapshots:
        out.extend(
            [
                "",
                f"--- Line {entry.line_number:<4}  LOCCTR {entry.locctr:06X}  {'-' * 36}",
                f"  {entry.statement}",
                f"  Code      : {entry.code or '(none)'}",
            ]
        )
        for message in entry.errors:
            out.append(f"  ERROR     : {message}")
        out.append("  SYMTAB    :")
        out.extend(_symbol_lines(entry.symbols))
        out.append("  LITTAB    :")
        out.extend(_literal_lines(entry.literals))
        out.append("  RECORDS   :")
        if entry.records:
            out.extend(f"    {record}" for record in entry.records)
        else:
            out.append("    (none)")

    out.extend(
        [
            "",
            rule,
            " FINAL OBJECT PROGRAM (H, T, E)",
            rule,
            f"  {result.h_record}",
        ]
    )
    out.extend(f"  {record.render()}" for record in result.t_records)
    out.extend(
        [
            f"  {result.e_record}",
            "",
            rule,
        ]
    )
    if result.errors:
        out.append(f" ERRORS (R8) - {len(result.errors)} total")
        out.append(rule)
        if any(error.line_number is not None for error in result.errors):
            out.append("   LINE   MESSAGE")
            for error in result.errors:
                line = f"{error.line_number}" if error.line_number is not None else "-"
                out.append(f"  {line:>5}   {error.message}")
        else:
            out.extend(f"  {error.message}" for error in result.errors)
    else:
        out.append(" ERRORS (R8) - none")
        out.append(rule)
    out.append("")
    return "\n".join(out)
