"""Static descriptions of the modified SIC/XE machine.

This module is deliberately data-only: opcodes, registers, directives and the
limits fixed by the assignment.  It contains no assembly logic, which keeps the
rest of the package easy to test.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Opcode:
    """One entry of the operation table."""

    value: int
    form: int
    size: int


# Formats 1, 2, 3 and 5 are written explicitly.  Formats 4 and 6 are the
# prefixed variants of every Format 3 instruction, so they are generated below.
_BASE_OPCODES: dict[str, Opcode] = {
    # Format 1
    "FIX": Opcode(0xC4, 1, 1),
    "FLOAT": Opcode(0xC0, 1, 1),
    "NORM": Opcode(0xC8, 1, 1),
    # Format 2
    "ADDR": Opcode(0x90, 2, 2),
    "CLEAR": Opcode(0xB4, 2, 2),
    "COMPR": Opcode(0xA0, 2, 2),
    "DIVR": Opcode(0x9C, 2, 2),
    "MULR": Opcode(0x98, 2, 2),
    "RMO": Opcode(0xAC, 2, 2),
    "SHIFTL": Opcode(0xA4, 2, 2),
    "SHIFTR": Opcode(0xA8, 2, 2),
    "SUBR": Opcode(0x94, 2, 2),
    "SVC": Opcode(0xB0, 2, 2),
    "TIXR": Opcode(0xB8, 2, 2),
    # Format 3
    "ADD": Opcode(0x18, 3, 3),
    "ADDF": Opcode(0x58, 3, 3),
    "AND": Opcode(0x40, 3, 3),
    "COMP": Opcode(0x28, 3, 3),
    "COMPF": Opcode(0x88, 3, 3),
    "DIV": Opcode(0x24, 3, 3),
    "DIVF": Opcode(0x64, 3, 3),
    "J": Opcode(0x3C, 3, 3),
    "JEQ": Opcode(0x30, 3, 3),
    "JGT": Opcode(0x34, 3, 3),
    "JLT": Opcode(0x38, 3, 3),
    "JSUB": Opcode(0x48, 3, 3),
    "LDA": Opcode(0x00, 3, 3),
    "LDB": Opcode(0x68, 3, 3),
    "LDCH": Opcode(0x50, 3, 3),
    "LDF": Opcode(0x70, 3, 3),
    "LDL": Opcode(0x08, 3, 3),
    "LDS": Opcode(0x6C, 3, 3),
    "LDT": Opcode(0x74, 3, 3),
    "LDX": Opcode(0x04, 3, 3),
    "LPS": Opcode(0xD0, 3, 3),
    "MUL": Opcode(0x20, 3, 3),
    "MULF": Opcode(0x60, 3, 3),
    "OR": Opcode(0x44, 3, 3),
    "RD": Opcode(0xD8, 3, 3),
    "RSUB": Opcode(0x4C, 3, 3),
    "SSK": Opcode(0xEC, 3, 3),
    "STA": Opcode(0x0C, 3, 3),
    "STB": Opcode(0x78, 3, 3),
    "STCH": Opcode(0x54, 3, 3),
    "STF": Opcode(0x80, 3, 3),
    "STI": Opcode(0xD4, 3, 3),
    "STL": Opcode(0x14, 3, 3),
    "STS": Opcode(0x7C, 3, 3),
    "STSW": Opcode(0xE8, 3, 3),
    "STT": Opcode(0x84, 3, 3),
    "STX": Opcode(0x10, 3, 3),
    "SUB": Opcode(0x1C, 3, 3),
    "SUBF": Opcode(0x5C, 3, 3),
    "TD": Opcode(0xE0, 3, 3),
    "TIX": Opcode(0x2C, 3, 3),
    "WD": Opcode(0xDC, 3, 3),
    # Format 5
    "ADDK": Opcode(0xF8, 5, 3),
    "SUBK": Opcode(0xF9, 5, 3),
}


OPCODES: dict[str, Opcode] = dict(_BASE_OPCODES)
for _name, _opcode in _BASE_OPCODES.items():
    if _opcode.form == 3:
        OPCODES[f"+{_name}"] = Opcode(_opcode.value, 4, 4)
        OPCODES[f"&{_name}"] = Opcode(_opcode.value, 6, 3)


DIRECTIVES = frozenset({"START", "END", "LTORG", "RESW", "RESB", "WORD", "BYTE"})
DATA_DIRECTIVES = frozenset({"WORD", "BYTE"})
RESERVE_DIRECTIVES = frozenset({"RESW", "RESB"})

REGISTERS: dict[str, int] = {
    "A": 0,
    "X": 1,
    "L": 2,
    "B": 3,
    "S": 4,
    "T": 5,
    "F": 6,
    "PC": 8,
    "SW": 9,
}
FORMAT5_REGISTERS = frozenset({"A", "X", "L", "B", "S", "T"})

# Instructions whose operand field is always a comment.
NO_OPERAND = frozenset({"RSUB", "FIX", "FLOAT", "NORM", "LTORG"})

# R6 masks, counted in half-bytes from the end of a T record.
MASK_NONE = 0x000
MASK_FORMAT4 = 0x01F
MASK_FORMAT6 = 0x00F
MASK_WORD = 0x03F

MAX_TEXT_BYTES = 30
DISP_MIN = -2048
DISP_MAX = 2047
FORMAT4_MAX = 0xFFFFF
FORMAT6_MAX = 0xFFFF
WORD_MAX = 0xFFFFFF


def is_instruction(mnemonic: str) -> bool:
    return mnemonic in OPCODES


def is_directive(mnemonic: str) -> bool:
    return mnemonic in DIRECTIVES


def opcode_of(mnemonic: str) -> Opcode | None:
    return OPCODES.get(mnemonic)
