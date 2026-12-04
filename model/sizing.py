"""Works out how many bytes a statement takes.

This module does not create object code and does not touch any symbol table.
Each function returns (size, error_message). error_message is None when the
statement is fine. When there is an error we still return the size the
statement would have had, if we can know it, so later addresses stay correct.
"""

from model.optab import DIRECTIVES, OPTAB
from model.parser import Statement

HEX_DIGITS = set("0123456789abcdefABCDEF")


def split_constant(text: str) -> tuple[str, str] | None:
    """Split C'EOF' into ("C", "EOF") and X'F1' into ("X", "F1").

    Returns None if the text is not written like C'...' or X'...'.
    """
    if len(text) >= 3 and text[0] in "CcXx" and text[1] == "'" and text[-1] == "'":
        return text[0].upper(), text[2:-1]
    return None


def constant_size(text: str) -> tuple[int, str | None]:
    """Size in bytes of a constant such as C'EOF' or X'F1'."""
    parts = split_constant(text)
    if parts is None:
        return 0, f"bad constant {text}"
    kind, content = parts
    if content == "":
        return 0, f"empty constant {text}"
    if kind == "C":
        if not content.isascii():
            return len(content), f"only ASCII characters are allowed in {text}"
        return len(content), None
    size = (len(content) + 1) // 2          # two hex digits make one byte
    if any(digit not in HEX_DIGITS for digit in content):
        return size, f"bad hex digit in {text}"
    if len(content) % 2 == 1:
        return size, f"odd number of hex digits in {text}"
    return size, None


def constant_bytes(text: str) -> bytes:
    """The actual bytes of a valid constant: C'EOF' -> 45 4F 46.

    Only call this after constant_size reported no error.
    """
    parts = split_constant(text)
    if parts is None:
        raise ValueError(f"bad constant {text}")
    kind, content = parts
    if kind == "C":
        return content.encode("ascii")
    return bytes.fromhex(content)


def literal_size(text: str) -> tuple[int, str | None]:
    """Size of a literal such as =C'EOF' or =X'05'."""
    if not text.startswith("="):
        return 0, f"bad literal {text}"
    return constant_size(text[1:])


def _whole_number(operand: str | None) -> int | None:
    """Turn an operand like "64" into 64. None if it is not a plain number."""
    if operand is not None and operand.isascii() and operand.isdigit():
        return int(operand)
    return None


def _directive_size(mnemonic: str, operand: str | None) -> tuple[int, str | None]:
    if mnemonic in ("START", "END", "LTORG"):
        return 0, None
    if mnemonic == "WORD":
        return 3, None
    if mnemonic in ("RESW", "RESB"):
        count = _whole_number(operand)
        if count is None:
            return 0, f"bad operand for {mnemonic}: {operand}"
        return (3 * count if mnemonic == "RESW" else count), None
    # BYTE
    if operand is None:
        return 0, "missing operand for BYTE"
    return constant_size(operand)


def statement_size(statement: Statement) -> tuple[int, str | None]:
    """Size in bytes of one statement, and an error message or None."""
    mnemonic = statement.mnemonic

    if mnemonic == "":
        return 0, "missing instruction"
    if mnemonic in DIRECTIVES:
        return _directive_size(mnemonic, statement.operand)
    if mnemonic in OPTAB:
        return OPTAB[mnemonic].size, None

    # A + or & in front of an instruction that does not allow it
    if mnemonic[0] in "+&":
        base = mnemonic[1:]
        if base in OPTAB and OPTAB[base].format in (1, 2, 5):
            return OPTAB[base].size, f"prefix {mnemonic[0]} is not allowed on {base}"

    return 0, f"unknown instruction {mnemonic}"