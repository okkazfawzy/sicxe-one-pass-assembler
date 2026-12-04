"""Decode memory operands used by Formats 3, 4 and 6."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MemoryOperand:
    mode: str
    indexed: bool
    kind: str
    number: int | None = None
    name: str | None = None


def _is_number(text: str) -> bool:
    body = text[1:] if text[:1] in "+-" else text
    return bool(body) and body.isascii() and body.isdigit()


def _is_symbol(text: str) -> bool:
    return (
        bool(text)
        and text.isascii()
        and (text[0].isalpha() or text[0] == "_")
        and all(char.isalnum() or char == "_" for char in text)
    )


def decode(text: str | None) -> tuple[MemoryOperand | None, str | None]:
    """Return ``(operand, error)``; exactly one side is ``None``."""
    if not text:
        return None, "missing operand"

    body = text
    indexed = False
    if body.upper().endswith(",X"):
        indexed = True
        body = body[:-2]

    mode = "simple"
    if body[:1] == "#":
        mode, body = "immediate", body[1:]
    elif body[:1] == "@":
        mode, body = "indirect", body[1:]

    if not body:
        return None, "missing operand"
    if indexed and mode != "simple":
        return None, "indexing (,X) cannot be used with # or @"

    if body.startswith("="):
        if mode != "simple":
            return None, f"a literal cannot be used with # or @: {body}"
        return MemoryOperand(mode, indexed, "literal", name=body), None
    if _is_number(body):
        return MemoryOperand(mode, indexed, "number", number=int(body)), None
    if _is_symbol(body):
        return MemoryOperand(mode, indexed, "symbol", name=body), None
    return None, f"bad operand {body}"
