"""Splits a memory operand such as #5, @BUF, BUF,X or =C'EOF' into its parts (R3).

Used for formats 3, 4 and 6. Register operands (formats 2 and 5) are handled
separately. This file only cuts the text apart; it never touches a table.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class MemoryOperand:
    mode: str                  # "simple", "immediate" or "indirect"
    indexed: bool
    kind: str                  # "number", "symbol" or "literal"
    number: int | None = None  # the value when kind == "number"
    name: str | None = None    # the label, or the literal text such as =C'EOF'


def _is_number(text: str) -> bool:
    body = text[1:] if text[:1] == "-" else text
    return body.isascii() and body.isdigit()


def _is_symbol(text: str) -> bool:
    return (text.isascii() and (text[0].isalpha() or text[0] == "_")
            and all(c.isalnum() or c == "_" for c in text))


def parse_memory_operand(text: str | None) -> tuple[MemoryOperand | None, str | None]:
    """Returns (operand, error). Exactly one of the two is None."""
    if text is None or text == "":
        return None, "missing operand"

    indexed = False
    if text.upper().endswith(",X"):
        indexed = True
        text = text[:-2]

    mode = "simple"
    if text[:1] == "#":
        mode, text = "immediate", text[1:]
    elif text[:1] == "@":
        mode, text = "indirect", text[1:]

    if text == "":
        return None, "missing operand"
    if indexed and mode != "simple":
        return None, "indexing (,X) cannot be used with # or @"

    if text.startswith("="):
        if mode != "simple":
            return None, f"a literal cannot be used with # or @: {text}"
        return MemoryOperand(mode, indexed, "literal", name=text), None
    if _is_number(text):
        return MemoryOperand(mode, indexed, "number", number=int(text)), None
    if _is_symbol(text):
        return MemoryOperand(mode, indexed, "symbol", name=text), None
    return None, f"bad operand {text}"