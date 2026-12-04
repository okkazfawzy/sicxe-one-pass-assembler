"""SYMTAB and the literal table (R2).

Pending forward references are kept in a linked list
(:class:`model.forward_refs.ForwardRefs`), as the assignment requires.
"""

from dataclasses import dataclass,field
from typing import Any

from model.forward_refs import ForwardRefs, Reference   # re-exported for convenience
from model.sizing import constant_bytes, literal_size   # literal length and its bytes

@dataclass
class Symbol:
    """One row of SYMTAB: name, address, defined or not."""
    name: str
    address: int | None = None      # None until the label is reached
    defined: bool = False
    references: ForwardRefs = field(default_factory=ForwardRefs)   # oldest first


class SymbolTable:
    def __init__(self) -> None:
        self._symbols: dict[str, Symbol] = {}   # name -> Symbol, in order of first appearance

    def get(self, name: str) -> Symbol | None:
        """The row for `name`, or None if the name was never seen."""
        return self._symbols.get(name)

    def is_defined(self, name: str) -> bool:
        symbol = self._symbols.get(name)
        return symbol is not None and symbol.defined

    def use(self, name: str, address: int, statement: Any) -> int | None:
        """A statement uses `name`.

        Defined: return its address.
        Not defined (a forward reference): add it to the table as undefined if
        it is new, and return None.
        """
        symbol = self._symbols.get(name)
        if symbol is None:                       # first time we see this name
            symbol = self._symbols[name] = Symbol(name)
        if symbol.defined:
            return symbol.address
        symbol.references.append(Reference(address, statement))   # forward reference
        return None

    def define(self, name: str, address: int) -> list[Reference] | None:
        """The label `name` is reached at `address`.
        Returns the references to correct (oldest first), or None for a duplicate label.
        Returns False if the name was already defined (duplicate label).
        """
        symbol = self._symbols.get(name)
        if symbol is None:
            symbol = self._symbols[name] = Symbol(name)
        if symbol.defined:
            return None                      # duplicate label
        symbol.address = address
        symbol.defined = True
        return symbol.references.take_all()

    def undefined_names(self) -> list[str]:
        """Names still undefined (the error at END)."""
        return [s.name for s in self._symbols.values() if not s.defined]

    def rows(self) -> list[Symbol]:
        """All symbols in the order they first appeared (for the trace)."""
        return list(self._symbols.values())


@dataclass
class LiteralEntry:
    """One row of the literal table: text, length, address, placed."""
    text: str                                # e.g. =C'EOF'
    length: int                              # bytes in the pool
    address: int | None = None               # None until the pool is placed
    placed: bool = False
    error: str | None = None                 # e.g. odd number of hex digits
    references: ForwardRefs = field(default_factory=ForwardRefs)

    def data(self) -> bytes:
        """The bytes written into the pool (only call if there is no error)."""
        return constant_bytes(self.text[1:])  # drop the "=" and decode C'..' or X'..'


class LiteralTable:
    def __init__(self) -> None:
        self._entries: dict[str, LiteralEntry] = {}   # text -> entry, in first-use order

    def get(self, text: str) -> LiteralEntry | None:
        return self._entries.get(text)

    def use(self, text: str, address: int, statement: Any) -> int | None:
        """A statement uses the literal `text`.

        The same text is always one entry. If the pool is already placed
        (a backward reference) return its address, otherwise return None.
        """
        entry = self._entries.get(text)
        if entry is None:
            length, error = literal_size(text)
            entry = self._entries[text] = LiteralEntry(text, length, error=error)
        if entry.placed:
            return entry.address             # backward reference
        entry.references.append(Reference(address, statement))
        return None

    def place_pool(self, locctr: int) -> tuple[list[LiteralEntry], int]:
        """Place every waiting literal, starting at `locctr`.

        Returns the placed entries (pool order = first-use order) and the
        new LOCCTR.
        """
        placed = []
        for entry in self._entries.values():     # dict keeps first-use order
            if entry.placed:
                continue                         # already in an earlier pool
            entry.address = locctr
            entry.placed = True
            locctr += entry.length               # next literal goes right after
            placed.append(entry)
        return placed, locctr

    def rows(self) -> list[LiteralEntry]:
        """All literals in first-use order (for the trace)."""
        return list(self._entries.values())
