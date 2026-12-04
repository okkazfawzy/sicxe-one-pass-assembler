"""Instruction table (OPTAB), register table (REGTAB) and directives."""

from dataclasses import dataclass


@dataclass(frozen=True)  #frozen="true" means no one can change it later om by accident
class Instruction:
    opcode: int  
    format: int  # 1, 2, 3, 4, 5 or 6
    size: int    # how many bytes the instruction takes


# Only formats 1, 2, 3 and 5 are written by hand.
# Formats 4 and 6 are added automatically by the loop below.
OPTAB: dict[str, Instruction] = {
    # ---- Format 1 (1 byte) ----
    "FIX":   Instruction(0xC4, 1, 1),
    "FLOAT": Instruction(0xC0, 1, 1),
    "NORM":  Instruction(0xC8, 1, 1),

    # ---- Format 2 (2 bytes) ----
    "ADDR":  Instruction(0x90, 2, 2),
    "CLEAR": Instruction(0xB4, 2, 2),
    "COMPR": Instruction(0xA0, 2, 2),
    "DIVR":  Instruction(0x9C, 2, 2),
    "MULR":  Instruction(0x98, 2, 2),
    "RMO":   Instruction(0xAC, 2, 2),
    "SUBR":  Instruction(0x94, 2, 2),
    "SVC":   Instruction(0xB0, 2, 2),
    "TIXR":  Instruction(0xB8, 2, 2),

    # ---- Format 3 (3 bytes) ----
    "ADD":   Instruction(0x18, 3, 3),
    "ADDF":  Instruction(0x58, 3, 3),
    "AND":   Instruction(0x40, 3, 3),
    "COMP":  Instruction(0x28, 3, 3),
    "COMPF": Instruction(0x88, 3, 3),
    "DIV":   Instruction(0x24, 3, 3),
    "DIVF":  Instruction(0x64, 3, 3),
    "J":     Instruction(0x3C, 3, 3),
    "JEQ":   Instruction(0x30, 3, 3),
    "JGT":   Instruction(0x34, 3, 3),
    "JLT":   Instruction(0x38, 3, 3),
    "JSUB":  Instruction(0x48, 3, 3),
    "LDA":   Instruction(0x00, 3, 3),
    "LDB":   Instruction(0x68, 3, 3),
    "LDCH":  Instruction(0x50, 3, 3),
    "LDF":   Instruction(0x70, 3, 3),
    "LDL":   Instruction(0x08, 3, 3),
    "LDS":   Instruction(0x6C, 3, 3),
    "LDT":   Instruction(0x74, 3, 3),
    "LDX":   Instruction(0x04, 3, 3),
    "LPS":   Instruction(0xD0, 3, 3),
    "MUL":   Instruction(0x20, 3, 3),
    "MULF":  Instruction(0x60, 3, 3),
    "OR":    Instruction(0x44, 3, 3),
    "RD":    Instruction(0xD8, 3, 3),
    "RSUB":  Instruction(0x4C, 3, 3),
    "STA":   Instruction(0x0C, 3, 3),
    "STB":   Instruction(0x78, 3, 3),
    "STCH":  Instruction(0x54, 3, 3),
    "STF":   Instruction(0x80, 3, 3),
    "STI":   Instruction(0xD4, 3, 3),
    "STL":   Instruction(0x14, 3, 3),
    "STS":   Instruction(0x7C, 3, 3),
    "STSW":  Instruction(0xE8, 3, 3),
    "STT":   Instruction(0x84, 3, 3),
    "STX":   Instruction(0x10, 3, 3),
    "SUB":   Instruction(0x1C, 3, 3),
    "SUBF":  Instruction(0x5C, 3, 3),
    "TD":    Instruction(0xE0, 3, 3),
    "TIX":   Instruction(0x2C, 3, 3),
    "WD":    Instruction(0xDC, 3, 3),

    # ---- Format 5 (3 bytes, new in this project) ----
    "ADDK":  Instruction(0xF8, 5, 3),
    "SUBK":  Instruction(0xF9, 5, 3),
}

# For every format 3 instruction, add "+NAME" (format 4) and "&NAME" (format 6).
# list(...) makes a frozen copy to loop over, because Python does not allow
# adding to a dictionary while looping over that same dictionary.
for mnemonic, instruction in list(OPTAB.items()):
    if instruction.format == 3:
        OPTAB["+" + mnemonic] = Instruction(instruction.opcode, 4, 4)
        OPTAB["&" + mnemonic] = Instruction(instruction.opcode, 6, 3)


REGTAB: dict[str, int] = {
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

DIRECTIVES: set[str] = {"START", "END", "WORD", "BYTE", "RESW", "RESB", "LTORG"}