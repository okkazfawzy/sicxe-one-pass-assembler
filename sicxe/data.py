"""Helpers for numeric fields, character constants and literals."""

from __future__ import annotations

HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def parse_decimal(text: str | None) -> int | None:
    """Return a signed decimal integer, or ``None`` if the text is not one."""
    if not text:
        return None
    body = text[1:] if text[:1] in "+-" else text
    if body.isascii() and body.isdigit():
        return int(text, 10)
    return None


def parse_hex(text: str | None) -> int | None:
    """Return a non-negative hexadecimal integer, or ``None``."""
    if not text:
        return None
    try:
        value = int(text, 16)
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def split_constant(text: str | None) -> tuple[str, str] | None:
    """Split ``C'EOF'`` / ``X'F1'`` into ``("C", "EOF")`` / ``("X", "F1")``."""
    if text is not None and len(text) >= 3 and text[0] in "CcXx" and text[1] == "'" and text[-1] == "'":
        return text[0].upper(), text[2:-1]
    return None


def constant_size(text: str) -> tuple[int, str | None]:
    """Byte size of a character or hexadecimal constant, plus an error if any."""
    parts = split_constant(text)
    if parts is None:
        return 0, f"bad constant {text}"

    kind, content = parts
    if not content:
        return 0, f"empty constant {text}"

    if kind == "C":
        if not content.isascii():
            return len(content), f"only ASCII characters are allowed in {text}"
        return len(content), None

    size = (len(content) + 1) // 2
    if any(char not in HEX_DIGITS for char in content):
        return size, f"bad hex digit in {text}"
    if len(content) % 2:
        return size, f"odd number of hex digits in {text}"
    return size, None


def constant_bytes(text: str) -> bytes:
    """Decode a *valid* ``C'...'`` or ``X'...'`` constant."""
    parts = split_constant(text)
    if parts is None:
        raise ValueError(f"bad constant {text}")
    kind, content = parts
    return content.encode("ascii") if kind == "C" else bytes.fromhex(content)


def literal_size(text: str) -> tuple[int, str | None]:
    """Size and validation error of a literal such as ``=C'EOF'``."""
    if not text.startswith("="):
        return 0, f"bad literal {text}"
    return constant_size(text[1:])


def literal_bytes(text: str) -> bytes:
    """The bytes stored in a literal pool for a valid literal."""
    if not text.startswith("="):
        raise ValueError(f"bad literal {text}")
    return constant_bytes(text[1:])


def fits_unsigned(value: int, bits: int) -> bool:
    return 0 <= value < (1 << bits)
