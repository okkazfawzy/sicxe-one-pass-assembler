"""Pure logic behind the step-by-step trace viewer (no Tkinter here).

The engine already records one :class:`sicxe.trace.Snapshot` per line of the
rearranged source (R7).  This module turns two neighbouring snapshots into a
human explanation of what the one-pass assembler did on that line, and
classifies the object records so the GUI can colour them.

Keeping this file free of Tkinter means the explanations can be unit tested
like any other part of the project.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sicxe.machine import OPCODES

DIRECTIVES = {"START", "END", "LTORG", "RESW", "RESB", "WORD", "BYTE"}


# --------------------------------------------------------------------- records
@dataclass(frozen=True, slots=True)
class RecordView:
    """One H/T/E record as shown in the viewer."""

    kind: str  # "H", "T" or "E"
    text: str  # raw record text, without the "(open)" marker
    is_open: bool = False
    status: str = "old"  # "old", "new", "correction", "open"

    @property
    def start(self) -> int | None:
        if self.kind != "T" or len(self.text) < 7:
            return None
        try:
            return int(self.text[1:7], 16)
        except ValueError:
            return None

    @property
    def mask(self) -> str:
        return self.text[9:12] if self.kind == "T" else ""

    def spaced(self) -> str:
        """``T001003 0B 01F ...`` laid out like the PDF examples."""
        t = self.text
        if self.kind == "T" and len(t) >= 12:
            return f"T {t[1:7]} {t[7:9]} {t[9:12]} {t[12:]}"
        if self.kind == "H" and len(t) >= 19:
            return f"H {t[1:7]} {t[7:13]} {t[13:19]}"
        if self.kind == "E" and len(t) >= 7:
            return f"E {t[1:7]}"
        return t


def _parse_records(raw: list[str]) -> list[RecordView]:
    out = []
    for line in raw:
        is_open = line.rstrip().endswith("(open)")
        text = line.replace("(open)", "").strip()
        out.append(RecordView(kind=text[:1] or "?", text=text, is_open=is_open))
    return out


def classify_records(
    previous: list[str] | None, current: list[str], line_address: int
) -> list[RecordView]:
    """Mark each record of ``current`` as old, new, correction or open.

    T records only grow at the end, so every closed record beyond the ones
    that were already closed in ``previous`` was produced by this line.  A new
    closed record that starts *before* the current line's address rewrites
    earlier bytes, so it is a correction record (R4/R5).
    """
    cur = _parse_records(current)
    prev = _parse_records(previous or [])
    prev_closed = [r for r in prev if r.kind == "T" and not r.is_open]
    prev_open = next((r for r in prev if r.is_open), None)

    result: list[RecordView] = []
    closed_seen = 0
    for record in cur:
        if record.kind != "T":
            status = "new" if previous is not None and record.text not in {
                r.text for r in prev
            } else "old"
            if record.kind == "H":
                status = "old"
            result.append(RecordView(record.kind, record.text, False, status))
            continue
        if record.is_open:
            result.append(RecordView("T", record.text, True, "open"))
            continue
        closed_seen += 1
        if closed_seen <= len(prev_closed) or previous is None:
            result.append(RecordView("T", record.text, False, "old"))
            continue
        start = record.start
        continues_open = (
            prev_open is not None
            and prev_open.start == start
            and record.text[12:].startswith(prev_open.text[12:])
        )
        if start is not None and start < line_address and not continues_open:
            result.append(RecordView("T", record.text, False, "correction"))
        else:
            result.append(RecordView("T", record.text, False, "new"))
    return result


# ------------------------------------------------------------------ format info
def instruction_format(op: str) -> str:
    """Return a short description such as ``Format 4`` or ``Directive``."""
    name = (op or "").strip().upper()
    if name.startswith(("+", "&")):
        prefix = name[0]
        name = name[1:]
        if name in DIRECTIVES:
            return "Directive"
        entry = OPCODES.get(name)
        if entry is None:
            return "Unknown"
        if prefix == "+":
            return "Format 4 (extended, 20-bit address)"
        return "Format 6 (16-bit direct address)"
    if name in DIRECTIVES:
        return "Directive"
    entry = OPCODES.get(name)
    if entry is None:
        return "Unknown"
    return {
        1: "Format 1 (1 byte)",
        2: "Format 2 (registers)",
        3: "Format 3 (PC-relative)",
        4: "Format 4 (extended, 20-bit address)",
        5: "Format 5 (register + constant)",
        6: "Format 6 (16-bit direct address)",
    }.get(entry.form, f"Format {entry.form}")


# ---------------------------------------------------------------- explanations
@dataclass(slots=True)
class Event:
    kind: str  # "info", "define", "forward", "resolve", "literal", "record", "correction", "error"
    text: str


@dataclass(slots=True)
class StepExplanation:
    events: list[Event] = field(default_factory=list)

    def add(self, kind: str, text: str) -> None:
        self.events.append(Event(kind, text))


def _by_key(rows, key):
    return {getattr(row, key): row for row in rows}


def explain_step(previous, current, records: list[RecordView]) -> StepExplanation:
    """Describe in plain words what the assembler did on ``current``'s line.

    Events are listed in the order the one-pass algorithm performs them:
    directive meaning, label definition (and the corrections it triggers),
    encoding of the statement itself, then the T records that were closed.
    """
    directive: list[Event] = []
    labels: list[Event] = []
    fixes: list[Event] = []
    encoding: list[Event] = []
    closing: list[Event] = []
    problems: list[Event] = []

    op = ""
    for token in current.statement.split()[:2]:
        bare = token.lstrip("+&").upper()
        if bare in OPCODES or bare in DIRECTIVES:
            op = token.upper()
            break

    if op == "START":
        directive.append(Event("info", f"START: LOCCTR is set to {current.locctr:06X}; the H record is begun (length filled in at END)."))
    elif op == "LTORG":
        directive.append(Event("literal", "LTORG: every waiting literal is placed in a pool at the current LOCCTR."))
    elif op == "END":
        directive.append(Event("info", "END: the last literal pool is placed, undefined symbols are checked, and the H length and E record are written."))
    elif op in ("RESW", "RESB"):
        directive.append(Event("info", f"{op} only reserves storage: LOCCTR advances, no object code."))

    dummy_targets: list[str] = []

    prev_symbols = _by_key(previous.symbols, "name") if previous else {}
    for row in current.symbols:
        before = prev_symbols.get(row.name)
        address = f"{row.address:06X}" if row.address is not None else "------"
        if before is None:
            if row.defined:
                labels.append(Event("define", f"Label {row.name} entered in SYMTAB at {address}."))
            else:
                dummy_targets.append(row.name)
                encoding.append(Event(
                    "forward",
                    f"{row.name} is not in SYMTAB → forward reference. Added as undefined; "
                    f"reference {', '.join(row.pending)} appended to its list.",
                ))
        elif not before.defined and row.defined:
            count = len(before.pending)
            labels.append(Event(
                "resolve",
                f"{row.name} is now defined at {address}. Before assembling this line the open T record "
                f"is flushed and {count} correction record{'s are' if count != 1 else ' is'} "
                f"written for: {', '.join(before.pending) or '-'}.",
            ))
        elif not row.defined and len(row.pending) > len(before.pending):
            dummy_targets.append(row.name)
            new = row.pending[len(before.pending):]
            encoding.append(Event(
                "forward",
                f"{row.name} is still undefined → forward reference {', '.join(new)} appended to its list.",
            ))

    prev_literals = _by_key(previous.literals, "text") if previous else {}
    for row in current.literals:
        before = prev_literals.get(row.text)
        if row.error and (before is None or not before.error):
            problems.append(Event("error", f"Literal {row.text}: {row.error}"))
        if before is None:
            dummy_targets.append(row.text)
            encoding.append(Event(
                "literal",
                f"Literal {row.text} ({row.length} byte{'s' if row.length != 1 else ''}) added to LITTAB. "
                f"Its first use is a forward reference.",
            ))
        elif not before.placed and row.placed:
            count = len(before.pending)
            fixes.append(Event(
                "literal",
                f"Literal {row.text} placed at {row.address:06X} "
                f"({count} pending reference{'s' if count != 1 else ''} to correct).",
            ))
        elif not row.placed and len(row.pending) > len(before.pending):
            dummy_targets.append(row.text)
            encoding.append(Event("literal", f"{row.text} is not placed yet → reference appended to its list."))
        elif row.placed and before.placed and op not in ("LTORG", "END") and row.text in current.statement:
            encoding.append(Event("literal", f"{row.text} is already placed at {row.address:06X} → backward reference."))

    if current.code and op not in ("LTORG", "END"):
        if dummy_targets:
            encoding.insert(0, Event("forward", f"Encoded with dummy zeros as {group_bytes(current.code)} (relocation bit 0)."))
        else:
            encoding.insert(0, Event("info", f"Encoded as {group_bytes(current.code)}."))
    elif current.code and op in ("LTORG", "END"):
        fixes.insert(0, Event("literal", f"Pool bytes written: {group_bytes(current.code)}."))

    for record in records:
        if record.status == "correction":
            mask = record.mask
            extra = (
                f"mask {mask}: address is final, loader relocates it"
                if mask and mask != "000" else "mask 000"
            )
            fixes.append(Event(
                "correction",
                f"Correction {record.spaced()} → overwrites the bytes at {record.text[1:7]} ({extra}).",
            ))
        elif record.status == "new" and record.kind == "T":
            mask = record.mask
            why = (
                f"mask {mask}: last {bin(int(mask, 16)).count('1')} hex digits are relocated"
                if mask and mask != "000" else "mask 000"
            )
            closing.append(Event("record", f"T record closed: {record.spaced()} ({why})."))
        elif record.kind == "H" and op == "END":
            closing.append(Event("record", f"H record completed: {record.spaced()} (program length {record.text[13:19]})."))
        elif record.status == "new" and record.kind == "E":
            closing.append(Event("record", f"E record written: entry point {record.text[1:7]}."))

    for message in current.errors:
        problems.append(Event("error", message))

    out = StepExplanation()
    out.events = directive + labels + fixes + encoding + closing + problems
    if current.code and not out.events:
        out.add("info", f"Encoded as {group_bytes(current.code)} and appended to the open T record.")
    elif not out.events:
        out.add("info", "Nothing changes in the tables on this line.")
    elif (
        len(out.events) == 1
        and out.events[0].kind == "info"
        and out.events[0].text.startswith("Encoded as")
    ):
        out.events[0].text = out.events[0].text.rstrip(".") + " and appended to the open T record."
    return out


def group_bytes(code: str) -> str:
    return " ".join(code[i : i + 2] for i in range(0, len(code), 2))
