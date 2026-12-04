"""Singly linked lists of pending forward references (R4).

The assignment asks for linked lists here, so the pending references of a
symbol or a literal live in a small hand-written chain instead of a Python
list.  Appending is O(1) because the chain keeps a tail pointer, and the
references always come out oldest first, which is the order the correction
records must use.

The class behaves like a read-only sequence (iteration, ``len``, ``bool`` and
comparison with a plain list) so the rest of the assembler and the tests can
use it naturally.
"""

from __future__ import annotations

from typing import Any, Iterator, NamedTuple


class Reference(NamedTuple):
    """One pending use of a name: where the item sits and the statement it came from."""

    address: int
    statement: Any


class _Node:
    """One link of the chain."""

    __slots__ = ("reference", "next")

    def __init__(self, reference: Reference, next_node: "_Node | None" = None) -> None:
        self.reference = reference
        self.next = next_node


class ForwardRefs:
    """A FIFO chain of :class:`Reference` objects (oldest first)."""

    __slots__ = ("_head", "_tail", "_count")

    def __init__(self, references: list[Reference] | None = None) -> None:
        self._head: _Node | None = None
        self._tail: _Node | None = None
        self._count = 0
        for reference in references or []:
            self.append(reference)

    # ------------------------------------------------------------- building
    def append(self, reference: Reference) -> None:
        """Add a reference at the end (it is the newest one)."""
        node = _Node(reference)
        if self._tail is None:              # empty chain
            self._head = self._tail = node
        else:                               # link it after the current tail
            self._tail.next = node
            self._tail = node
        self._count += 1

    # -------------------------------------------------------------- reading
    def __iter__(self) -> Iterator[Reference]:
        node = self._head
        while node is not None:
            yield node.reference
            node = node.next

    def __len__(self) -> int:
        return self._count

    def __getitem__(self, index: int | slice):
        """Index or slice the chain (oldest reference is index 0)."""
        if isinstance(index, slice):
            return list(self)[index]
        if index < 0:
            index += self._count
        if not 0 <= index < self._count:
            raise IndexError("forward-reference index out of range")
        node = self._head
        for _ in range(index):
            node = node.next
        return node.reference

    def __bool__(self) -> bool:
        return self._count > 0

    def __repr__(self) -> str:
        return f"ForwardRefs({list(self)!r})"

    def __eq__(self, other: object) -> bool:
        if isinstance(other, ForwardRefs):
            return list(self) == list(other)
        if isinstance(other, (list, tuple)):
            return list(self) == list(other)
        return NotImplemented

    def __ne__(self, other: object) -> bool:
        result = self.__eq__(other)
        if result is NotImplemented:
            return result
        return not result

    # -------------------------------------------------------------- taking
    def to_list(self) -> list[Reference]:
        """A plain list copy, oldest reference first."""
        return list(self)

    def clear(self) -> None:
        """Drop every reference."""
        self._head = self._tail = None
        self._count = 0

    def take_all(self) -> list[Reference]:
        """Return every reference as a list and empty the chain."""
        references = list(self)
        self.clear()
        return references
