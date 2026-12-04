"""Gives every statement an address (LOCCTR) and builds the symbol table.

This is only the address counting. It does not make object code.
Literals (=C'EOF') get their addresses when an LTORG or END is reached.
Nothing here ever crashes on bad input: problems are collected as messages.
"""

from dataclasses import dataclass, field

from model.parser import Statement
from model.sizing import literal_size, statement_size


@dataclass
class Line:
    """One statement together with its address and size."""
    statement: Statement
    address: int
    size: int
    error: str | None = None


@dataclass
class Literal:
    """One literal such as =C'EOF', placed in a pool."""
    text: str
    address: int
    size: int


@dataclass
class LocctrResult:
    program_name: str = ""
    start_address: int = 0
    program_length: int = 0
    lines: list[Line] = field(default_factory=list)
    symbols: dict[str, int] = field(default_factory=dict)
    literals: list[Literal] = field(default_factory=list)   # in pool order
    errors: list[str] = field(default_factory=list)


def _parse_hex(text: str | None) -> int | None:
    """Read a hex number such as 1000. None if it is not valid hex."""
    if not text:
        return None
    try:
        return int(text, 16)
    except ValueError:
        return None


def compute_locctr(statements: list[Statement]) -> LocctrResult:
    result = LocctrResult()
    locctr = 0
    seen_start = False
    seen_first_statement = False
    waiting: list[str] = []          # literals used but not placed yet

    def add_error(statement: Statement, message: str) -> None:
        result.errors.append(f"line {statement.line_number}: {message}")

    def place_pool() -> None:
        """Give every waiting literal an address, one after the other."""
        nonlocal locctr
        for text in waiting:
            size, error = literal_size(text)
            result.literals.append(Literal(text, locctr, size))
            locctr += size
            if error:
                result.errors.append(f"literal {text}: {error}")
        waiting.clear()

    for statement in statements:
        mnemonic = statement.mnemonic

        # --- START: sets the starting address (hex) ---
        if mnemonic == "START" and not seen_first_statement:
            seen_start = True
            seen_first_statement = True
            result.program_name = statement.label or ""
            if statement.operand is None:
                address = 0
            else:
                address = _parse_hex(statement.operand)
                if address is None:
                    add_error(statement, f"bad START address {statement.operand}")
                    address = 0
            result.start_address = locctr = address
            result.lines.append(Line(statement, locctr, 0))
            continue
        seen_first_statement = True

        if mnemonic == "START":
            add_error(statement, "START must be the first statement")
            result.lines.append(Line(statement, locctr, 0, "START must be the first statement"))
            continue

        # --- a label gets the current address ---
        if statement.label:
            if statement.label in result.symbols:
                add_error(statement, f"duplicate label {statement.label}")
            else:
                result.symbols[statement.label] = locctr

        # --- END: put the last pool, then stop ---
        if mnemonic == "END":
            result.lines.append(Line(statement, locctr, 0))
            place_pool()
            break

        # --- LTORG: put the pool here ---
        if mnemonic == "LTORG":
            result.lines.append(Line(statement, locctr, 0))
            place_pool()
            continue

        # --- every other statement ---
        size, error = statement_size(statement)
        if error:
            add_error(statement, error)
        result.lines.append(Line(statement, locctr, size, error))
        locctr += size

        # remember a new literal so the next pool can place it
        operand = statement.operand
        if operand and operand.startswith("="):
            known = {lit.text for lit in result.literals}
            if operand not in known and operand not in waiting:
                waiting.append(operand)
    else:
        # the file ended without an END
        if statements:
            result.errors.append("missing END statement")
        place_pool()

    result.program_length = locctr - result.start_address
    return result
