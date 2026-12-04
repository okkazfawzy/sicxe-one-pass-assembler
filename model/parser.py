"""Reads assembly source text and splits each line into its fields.

The parser only cuts lines into pieces. It does not check whether the
instruction exists or whether the operand makes sense; the assembler does that.
"""

from dataclasses import dataclass
from pathlib import Path

# These never take an operand, so anything after them is a comment.
NO_OPERAND = {"RSUB", "FIX", "FLOAT", "NORM", "LTORG"}


@dataclass
class Statement:   #the record for one line, what every line has
    line_number: int
    label: str | None
    mnemonic: str          # "" if the line has only a label
    operand: str | None
    raw_line: str
    comment: str | None = None


def _read_field(text: str, pos: int) -> tuple[str, int]:
    #pos is short for "position". It's just a number that says where we are in 
    #the line, like a finger pointing at one character
    """Skip spaces, then read one field.

    A field ends at the next space, except that spaces between two
    single quotes (like C'HELLO WORLD') belong to the field.
    Returns the field and the position right after it.
    """
    length = len(text)
    while pos < length and text[pos].isspace():
        pos += 1
    start = pos
    in_quote = False
    while pos < length:
        char = text[pos]
        if char == "'":
            in_quote = not in_quote
        elif char.isspace() and not in_quote:
            break
        pos += 1
    return text[start:pos], pos


def parse_line(line_number: int, raw_line: str) -> Statement | None:
    """Parse one line. Returns None for blank lines and comment lines."""
    raw_line = raw_line.rstrip("\r\n")
    line = raw_line.rstrip()
    stripped = line.lstrip()
    if stripped == "" or stripped.startswith("."):
        return None

    pos = 0
    label = None
    if not line[0].isspace():          # starts in column 1 -> it has a label
        label, pos = _read_field(line, pos)

    mnemonic, pos = _read_field(line, pos)
    mnemonic = mnemonic.upper()        # keep + and & prefixes as they are

    operand = None
    if mnemonic.lstrip("+&") not in NO_OPERAND:
        operand, pos = _read_field(line, pos)
        # Join operands written with a space after the comma: "A, S" -> "A,S"
        while operand != "":
            next_field, next_pos = _read_field(line, pos)
            if next_field != "" and (operand.endswith(",") or next_field.startswith(",")):
                operand += next_field
                pos = next_pos
            else:
                break

    comment = line[pos:].strip() or None
    return Statement(
        line_number=line_number,
        label=label,
        mnemonic=mnemonic,
        operand=operand or None,
        raw_line=raw_line,
        comment=comment,
    )


def parse_source(text: str) -> list[Statement]:
    """Parse a whole program given as text. Line numbers start at 1."""
    statements = []
    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        statement = parse_line(line_number, raw_line)
        if statement is not None:
            statements.append(statement)
    return statements


def parse_file(path: str) -> list[Statement]:
    """Read a source file and parse it."""
    text = Path(path).read_text(encoding="utf-8-sig")
    return parse_source(text)