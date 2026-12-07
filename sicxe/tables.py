"""SYMTAB, LITTAB and the linked lists of pending references (R2/R4/R5)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterator

from .data import literal_bytes, literal_size
from .syntax import SourceLine


@dataclass(frozen=True, slots=True)
class PendingReference:
    """One place that must be rewritten once a name becomes defined."""

    address: int
    line: SourceLine


class _Link:
    __slots__ = ("reference", "next")

    def __init__(self, reference: PendingReference) -> None:
        self.reference = reference
        self.next: _Link | None = None


class PendingList:
    """A small singly linked FIFO, oldest reference first.

    The assignment explicitly asks for forward-reference lists.  A linked list
    is used here instead of a Python list so the data structure is visible and
    can be explained during the discussion.
    """

    __slots__ = ("_head", "_tail", "_size")

    def __init__(self) -> None:
        self._head: _Link | None = None
        self._tail: _Link | None = None
        self._size = 0

    def add(self, address: int, line: SourceLine) -> None:
        node = _Link(PendingReference(address, line))
        if self._tail is None:
            self._head = self._tail = node
        else:
            self._tail.next = node
            self._tail = node
        self._size += 1

    def drain(self) -> list[PendingReference]:
        items = list(self)
        self._head = self._tail = None
        self._size = 0
        return items

    def first(self) -> PendingReference | None:
        return self._head.reference if self._head is not None else None

    def __iter__(self) -> Iterator[PendingReference]:
        node = self._head
        while node is not None:
            yield node.reference
            node = node.next

    def __len__(self) -> int:
        return self._size

    def __bool__(self) -> bool:
        return self._size > 0

    def __eq__(self, other: object) -> bool:
        if isinstance(other, PendingList):
            return list(self) == list(other)
        if isinstance(other, (list, tuple)):
            return list(self) == list(other)
        return NotImplemented

    def __repr__(self) -> str:
        return f"PendingList({list(self)!r})"


@dataclass(slots=True)
class SymbolRecord:
    name: str
    address: int | None = None
    defined: bool = False
    pending: PendingList = field(default_factory=PendingList)

    def status(self) -> str:
        return "defined" if self.defined else "undefined"


class SymbolTable:
    """Symbols in first-appearance order, with their pending references."""

    def __init__(self) -> None:
        self._records: dict[str, SymbolRecord] = {}

    def get(self, name: str) -> SymbolRecord | None:
        return self._records.get(name)

    def reference(self, name: str, address: int, line: SourceLine) -> int | None:
        record = self._records.get(name)
        if record is None:
            record = self._records[name] = SymbolRecord(name)
        if record.defined:
            return record.address
        record.pending.add(address, line)
        return None

    def declare(self, name: str, address: int) -> tuple[bool, list[PendingReference]]:
        """Define a label.  Returns ``(duplicate, references_to_fix)``."""
        record = self._records.get(name)
        if record is None:
            record = self._records[name] = SymbolRecord(name)
        if record.defined:
            return True, []
        record.address = address
        record.defined = True
        return False, record.pending.drain()

    def records(self) -> list[SymbolRecord]:
        return list(self._records.values())

    def undefined(self) -> list[SymbolRecord]:
        return [record for record in self._records.values() if not record.defined]


@dataclass(slots=True)
class LiteralRecord:
    text: str
    length: int
    address: int | None = None
    placed: bool = False
    error: str | None = None
    pending: PendingList = field(default_factory=PendingList)
    first_line: int | None = None

    def data(self) -> bytes | None:
        if self.error:
            return None
        return literal_bytes(self.text)

    def status(self) -> str:
        if self.error:
            return "bad"
        return "placed" if self.placed else "waiting"


class LiteralTable:
    """Literals in order of first use, deduplicated by exact text."""

    def __init__(self) -> None:
        self._records: dict[str, LiteralRecord] = {}

    def get(self, text: str) -> LiteralRecord | None:
        return self._records.get(text)

    def use(
        self, text: str, address: int, line: SourceLine
    ) -> tuple[int | None, str | None]:
        record = self._records.get(text)
        if record is None:
            length, error = literal_size(text)
            record = self._records[text] = LiteralRecord(
                text=text,
                length=length,
                error=error,
                first_line=line.number,
            )
        if record.error:
            return None, record.error
        if record.placed:
            return record.address, None
        record.pending.add(address, line)
        return None, None

    def place(self, locctr: int) -> tuple[list[LiteralRecord], int]:
        placed: list[LiteralRecord] = []
        for record in self._records.values():
            if record.placed or record.error:
                # An invalid literal cannot be placed: reserving bytes for it
                # would shift every later address without producing data.
                continue
            record.address = locctr
            record.placed = True
            locctr += record.length
            placed.append(record)
        return placed, locctr

    def records(self) -> list[LiteralRecord]:
        return list(self._records.values())


def drain_literal_references(record: LiteralRecord) -> list[PendingReference]:
    """Take the references of one literal entry, oldest first."""
    return record.pending.drain()
