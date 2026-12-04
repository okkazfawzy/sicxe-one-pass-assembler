"""H/T/E records, 30-byte cutting and half-byte relocation masks (R6)."""

from __future__ import annotations

from dataclasses import dataclass, field

from .machine import MAX_TEXT_BYTES, MASK_NONE


@dataclass(slots=True)
class TextRecord:
    start: int
    data: bytes = b""
    mask: int = MASK_NONE
    open: bool = False

    @property
    def length(self) -> int:
        return len(self.data)

    def render(self) -> str:
        return (
            f"T{self.start:06X}{self.length:02X}{self.mask:03X}"
            f"{self.data.hex().upper()}"
        )


@dataclass
class RecordWriter:
    program_name: str
    start_address: int
    _records: list[TextRecord] = field(default_factory=list)
    _current: TextRecord | None = None

    def flush(self) -> None:
        if self._current is not None and self._current.data:
            self._current.open = False
            self._records.append(self._current)
        self._current = None

    def _open_at(self, address: int) -> None:
        self.flush()
        self._current = TextRecord(start=address, open=True)

    def write(
        self,
        address: int,
        data: bytes,
        mask: int = MASK_NONE,
        *,
        cut_after: bool = False,
    ) -> None:
        """Append bytes, splitting at 30 bytes and at a relocatable item."""
        data = bytes(data)
        if not data:
            return

        # A relocatable item is small (3 or 4 bytes), so keeping it together
        # makes the mask calculation exact and easy to explain.
        if mask and len(data) <= MAX_TEXT_BYTES:
            if (
                self._current is None
                or self._current.start + len(self._current.data) != address
                or len(self._current.data) + len(data) > MAX_TEXT_BYTES
            ):
                self._open_at(address)
            self._current.data += data
            self._current.mask |= mask
            self.flush()
            return

        cursor = 0
        cursor_address = address
        while cursor < len(data):
            if (
                self._current is None
                or self._current.start + len(self._current.data) != cursor_address
                or len(self._current.data) >= MAX_TEXT_BYTES
            ):
                self._open_at(cursor_address)

            room = MAX_TEXT_BYTES - len(self._current.data)
            chunk = data[cursor : cursor + room]
            self._current.data += chunk
            cursor += len(chunk)
            cursor_address += len(chunk)

            if len(self._current.data) >= MAX_TEXT_BYTES:
                self.flush()

        if cut_after:
            self.flush()

    def correction(self, address: int, data: bytes, mask: int = MASK_NONE) -> None:
        """Write a complete correction T record for one earlier item."""
        if not data:
            return
        self.flush()
        self._records.append(TextRecord(start=address, data=bytes(data), mask=mask))

    def text_records(self) -> list[TextRecord]:
        self.flush()
        return list(self._records)

    def snapshot(self, include_open: bool = True) -> list[str]:
        lines = [record.render() for record in self._records]
        if include_open and self._current is not None and self._current.data:
            lines.append(self._current.render() + "  (open)")
        return lines

    def h_record(self, program_length: int) -> str:
        name = (self.program_name or "").upper()[:6].ljust(6)
        return f"H{name}{self.start_address:06X}{program_length & 0xFFFFFF:06X}"

    @staticmethod
    def e_record(entry_point: int) -> str:
        return f"E{entry_point & 0xFFFFFF:06X}"

    def object_text(self, program_length: int, entry_point: int) -> str:
        records = self.text_records()
        lines = [self.h_record(program_length)]
        lines.extend(record.render() for record in records)
        lines.append(self.e_record(entry_point))
        return "\n".join(lines) + "\n"
