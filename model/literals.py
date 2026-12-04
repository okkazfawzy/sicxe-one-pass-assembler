"""Literal pool work (R5).

The table itself (LiteralTable) is in tables.py. This file holds the rules
that are specific to literals. The corrections after the pool need the
forward-reference lists, so they will be added with R4.
"""

from dataclasses import dataclass,field

from model.tables import LiteralTable,Reference


def is_literal(operand: str | None) -> bool:
    """True for an operand written like =C'EOF' or =X'05'."""
    return operand is not None and operand.startswith("=")


@dataclass
class PoolItem:
    """One literal as it is written into the pool."""
    text: str
    address: int
    data: bytes | None          # None if the literal has an error (no code written)
    error: str | None = None
    references: list[Reference] = field(default_factory=list)   # to correct, oldest first


def place_pool(table: LiteralTable, locctr: int) -> tuple[list[PoolItem], int]:
    """Place every waiting literal at `locctr` (used at LTORG and at END).

    Returns the pool items (their addresses and bytes, in pool order) and the
    LOCCTR after the pool. A literal with an error gets no bytes but still
    takes its space, so later addresses stay right.
    """
    entries, new_locctr = table.place_pool(locctr)
    items = []
    for e in entries:
        refs = e.references.take_all()            # hand over the list and empty it
        items.append(PoolItem(e.text, e.address,
                              None if e.error else e.data(), e.error, refs))
    return items, new_locctr
