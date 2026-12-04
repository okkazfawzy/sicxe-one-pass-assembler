"""H, T and E object records, and the half-byte relocation mask (R6).

A T record is ``T`` + start address (6 hex) + length in bytes (2 hex) +
a 12-bit mask (3 hex) + object code.  The mask counts in *half-bytes* (hex
digits) from the end of the record:

    mask 01F  -> last 5 hex digits   (a 20-bit format 4 address)
    mask 00F  -> last 4 hex digits   (a 16-bit format 6 address)
    mask 03F  -> last 6 hex digits   (a 24-bit WORD that holds an address)
    mask 000  -> nothing to relocate

Because the mask always refers to the *end* of the record, a relocatable item
must be the last item in its T record.  ``RecordBuilder.emit`` therefore closes
the record immediately after such an item.

The builder also applies the normal size rule: a T record holds at most 30
bytes of object code (the classic SIC/XE limit), so a long run of instructions
is split into several records.
"""

from dataclasses import dataclass, field

MAX_TEXT_BYTES = 30

MASK_NONE = 0x000
MASK_FORMAT4 = 0x01F
MASK_FORMAT6 = 0x00F
MASK_WORD = 0x03F


@dataclass
class TextRecord:
    """One T record.  ``open`` is True while the record is still being built."""

    start: int
    data: bytes = b""
    mask: int = MASK_NONE
    open: bool = False

    @property
    def length(self) -> int:
        return len(self.data)

    def to_text(self) -> str:
        return (
            f"T{self.start:06X}{self.length:02X}{self.mask:03X}"
            f"{self.data.hex().upper()}"
        )


@dataclass
class RecordBuilder:
    """Collects the T records of one program, in the order they are produced."""

    program_name: str
    start_address: int
    _records: list[TextRecord] = field(default_factory=list)
    _open: TextRecord | None = None

    # ------------------------------------------------------------------ build
    def flush(self) -> None:
        """Close the open T record, if it has any bytes."""
        if self._open is not None and self._open.data:
            self._open.open = False
            self._records.append(self._open)
        self._open = None

    def emit(
        self,
        address: int,
        data: bytes,
        mask: int = MASK_NONE,
        cut_after: bool = False,
    ) -> None:
        """Append bytes to the current T record.

        A new record starts when there is no open record, when the bytes are not
        contiguous with the open record, or when the 30-byte limit would be
        exceeded.  If ``mask`` is non-zero the item is relocatable, so the record
        is closed immediately (the mask points at the end of the record).  If
        ``cut_after`` is true (a forward reference was just written with dummy
        zeros) the record is closed as well, as required by R6.
        """
        data = bytes(data)
        if not data:
            return

        needs_new = (
            self._open is None
            or self._open.start + len(self._open.data) != address
            or len(self._open.data) + len(data) > MAX_TEXT_BYTES
        )
        if needs_new:
            self.flush()
            self._open = TextRecord(start=address, open=True)

        # After the flush above the open record is contiguous by construction.
        self._open.data += data
        if mask:
            self._open.mask |= mask
        if mask or cut_after:
            self.flush()

    def correction(self, address: int, data: bytes, mask: int = MASK_NONE) -> None:
        """Write one complete correction T record (R4/R5).

        Corrections are never merged with the current record: the loader must
        overwrite the old dummy bytes with exactly these bytes.
        """
        self.flush()
        if data:
            self._records.append(
                TextRecord(start=address, data=bytes(data), mask=mask)
            )

    # ----------------------------------------------------------------- output
    def text_records(self) -> list[TextRecord]:
        """Close the open record and return every T record produced."""
        self.flush()
        return list(self._records)

    def snapshot(self, include_open: bool = True) -> list[str]:
        """Formatted records produced so far, without changing the builder.

        The open record is marked with ``(open)`` so the trace can show it.
        """
        lines = [record.to_text() for record in self._records]
        if include_open and self._open is not None and self._open.data:
            lines.append(self._open.to_text() + "  (open)")
        return lines

    # --------------------------------------------------------------- records
    def h_record(self, program_length: int) -> str:
        """H + program name (6 chars, space padded) + start + length."""
        name = (self.program_name or "").upper()[:6].ljust(6)
        return f"H{name}{self.start_address:06X}{program_length & 0xFFFFFF:06X}"

    @staticmethod
    def e_record(entry_point: int) -> str:
        return f"E{entry_point & 0xFFFFFF:06X}"

    def object_text(self, program_length: int, entry_point: int) -> str:
        """The complete object program: H, then T records, then E."""
        lines = [self.h_record(program_length)]
        lines.extend(record.to_text() for record in self.text_records())
        lines.append(self.e_record(entry_point))
        return "\n".join(lines) + "\n"
