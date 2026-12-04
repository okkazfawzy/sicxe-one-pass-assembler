"""R3: encode instructions (formats 1-6) and the data directives.

The encoder is the only place that knows the bit layout.  It never moves the
location counter; the main loop in :mod:`model.assembler` does that through
:mod:`model.sizing`.

Bit layout used here (standard SIC/XE)
-------------------------------------
Format 3 (3 bytes)::

    byte 0 : opcode (6) | n | i
    byte 1 : x | b | p | e | disp (high nibble)
    byte 2 : disp (low byte)

Format 4 (4 bytes)::

    byte 0 : opcode (6) | n | i
    byte 1 : x | b | p | e | address bits 19..16
    byte 2 : address bits 15..8
    byte 3 : address bits 7..0

Format 6 (3 bytes)::

    byte 0 : opcode (6) | 0 | 0
    byte 1 : address bits 15..8
    byte 2 : address bits 7..0

The opcodes in :mod:`model.optab` are the full 8-bit values, so ``opcode & 0xFC``
is the 6-bit opcode field.  That is why, for example, ``STL`` (0x14) with
n = i = 1 starts with ``0x17``.
"""

from typing import NamedTuple

from model.operands import parse_memory_operand
from model.optab import OPTAB, REGTAB, Instruction
from model.parser import Statement
from model.sizing import constant_bytes, constant_size, statement_size

# Format 2 instructions that take only one register (the second is zero).
ONE_REGISTER = {"CLEAR", "TIXR"}

# Format 5 allows only these registers.
FORMAT5_REGISTERS = {"A", "X", "L", "B", "S", "T"}

# Relocation masks (R6), in half-byte units from the end of a T record.
MASK_NONE = 0x000
MASK_FORMAT4 = 0x01F
MASK_FORMAT6 = 0x00F
MASK_WORD = 0x03F


class EncodeResult(NamedTuple):
    """The result of encoding one item.

    ``code`` is empty when there is an error.  ``undefined`` is the name of a
    symbol or literal that is not known yet; the caller writes ``code`` (dummy
    zeros) and schedules a correction.  ``mask`` is non-zero only when the item
    holds a final address that the loader must relocate.
    """

    code: bytes
    error: str | None = None
    relocatable: bool = False
    undefined: str | None = None
    mask: int = MASK_NONE


def _fail(message: str) -> EncodeResult:
    return EncodeResult(b"", error=message)


def _to_int(text: str | None) -> int | None:
    """"5" -> 5, "-3" -> -3, anything else -> None."""
    if not text:
        return None
    body = text[1:] if text[:1] in ("+", "-") else text
    if body.isascii() and body.isdigit():
        return int(text)
    return None


def _register(text: str) -> int | None:
    return REGTAB.get(text.upper())


def _ni(mode: str) -> tuple[int, int]:
    if mode == "simple":
        return 1, 1
    if mode == "immediate":
        return 0, 1
    if mode == "indirect":
        return 1, 0
    raise ValueError(f"unknown addressing mode {mode!r}")


# ---------------------------------------------------------------------------
# Resolving a symbol / literal to an address
# ---------------------------------------------------------------------------
def _resolve(
    kind: str,
    name: str,
    address: int,
    statement: Statement,
    symtab,
    littab,
) -> tuple[int | None, str | None, str | None]:
    """Return ``(target, error, undefined)``; exactly one field is meaningful."""
    if kind == "symbol":
        target = symtab.use(name, address, statement)
        if target is None:
            return None, None, name
        return target, None, None

    if kind == "literal":
        entry = littab.get(name)
        if entry is None:
            # Create the entry (so LITTAB can show it) and record the first
            # reference.  A malformed literal is an error, not a pending
            # reference: R8 says such a statement generates no code.
            littab.use(name, address, statement)
            entry = littab.get(name)
            if entry is not None and entry.error:
                entry.references.take_all()
                return None, entry.error, None
            return None, None, name
        if entry.error:
            return None, entry.error, None
        target = littab.use(name, address, statement)
        if target is None:
            return None, None, name
        return target, None, None

    return None, f"unsupported operand kind {kind!r}", None


# ---------------------------------------------------------------------------
# Bit assembly
# ---------------------------------------------------------------------------
def _format3_bytes(opcode: int, n: int, i: int, x: int, p: int, disp: int) -> bytes:
    first = (opcode & 0xFC) | ((n & 1) << 1) | (i & 1)
    second = ((x & 1) << 7) | ((p & 1) << 5) | ((disp >> 8) & 0x0F)
    return bytes([first, second, disp & 0xFF])


def _format4_bytes(opcode: int, n: int, i: int, x: int, address: int) -> bytes:
    first = (opcode & 0xFC) | ((n & 1) << 1) | (i & 1)
    second = ((x & 1) << 7) | 0x10 | ((address >> 16) & 0x0F)  # e = 1
    return bytes([first, second, (address >> 8) & 0xFF, address & 0xFF])


def _format6_bytes(opcode: int, address: int) -> bytes:
    first = opcode & 0xFC                       # n = i = 0 identifies format 6
    return bytes([first, (address >> 8) & 0xFF, address & 0xFF])


# ---------------------------------------------------------------------------
# Instruction formats
# ---------------------------------------------------------------------------
def _format1(instruction: Instruction) -> EncodeResult:
    return EncodeResult(bytes([instruction.opcode]))


def _format2(statement: Statement, instruction: Instruction) -> EncodeResult:
    name = statement.mnemonic
    if statement.operand is None:
        return _fail(f"missing operand for {name}")
    parts = statement.operand.split(",")

    if name == "SVC":                                  # SVC n
        number = _to_int(parts[0]) if len(parts) == 1 else None
        if number is None or not 0 <= number <= 15:
            return _fail("SVC needs a number from 0 to 15")
        r1, r2 = number, 0
    elif name in ONE_REGISTER:                         # CLEAR r1
        if len(parts) != 1:
            return _fail(f"{name} needs exactly one register")
        r1, r2 = _register(parts[0]), 0
        if r1 is None:
            return _fail(f"bad register {parts[0]}")
    else:                                              # ADDR r1,r2 and friends
        if len(parts) != 2:
            return _fail(f"{name} needs two registers")
        r1, r2 = _register(parts[0]), _register(parts[1])
        if r1 is None or r2 is None:
            return _fail(f"bad register in {statement.operand}")

    return EncodeResult(bytes([instruction.opcode, (r1 << 4) | r2]))


def _format3(
    statement: Statement,
    instruction: Instruction,
    address: int,
    symtab,
    littab,
) -> EncodeResult:
    operand, error = parse_memory_operand(statement.operand)
    if error:
        return _fail(error)

    n, i = _ni(operand.mode)
    x = 1 if operand.indexed else 0

    if operand.kind == "number":
        value = operand.number
        if operand.mode == "immediate":
            # The constant itself is the operand; there is no PC-relative
            # address to compute.
            if not -2048 <= value <= 4095:
                return _fail(
                    f"immediate constant {value} does not fit in 12 bits"
                )
            return EncodeResult(
                _format3_bytes(instruction.opcode, n, i, x, 0, value)
            )
        displacement = value - (address + 3)
    else:
        target, error, undefined = _resolve(
            operand.kind, operand.name, address, statement, symtab, littab
        )
        if error:
            return _fail(error)
        if undefined is not None:
            # Dummy zeros: opcode and n/i/x are known, p = 1 (R4).
            return EncodeResult(
                _format3_bytes(instruction.opcode, n, i, x, 1, 0),
                undefined=undefined,
            )
        displacement = target - (address + 3)

    if not -2048 <= displacement <= 2047:
        return _fail(
            f"format 3 displacement {displacement} is out of range "
            "(-2048 to 2047)"
        )
    return EncodeResult(
        _format3_bytes(instruction.opcode, n, i, x, 1, displacement)
    )


def _format4(
    statement: Statement,
    instruction: Instruction,
    address: int,
    symtab,
    littab,
) -> EncodeResult:
    operand, error = parse_memory_operand(statement.operand)
    if error:
        return _fail(error)

    n, i = _ni(operand.mode)
    x = 1 if operand.indexed else 0

    if operand.kind == "number":
        value = operand.number
        if not 0 <= value <= 0xFFFFF:
            return _fail(f"format 4 address {value} does not fit in 20 bits")
        return EncodeResult(_format4_bytes(instruction.opcode, n, i, x, value))

    target, error, undefined = _resolve(
        operand.kind, operand.name, address, statement, symtab, littab
    )
    if error:
        return _fail(error)
    if undefined is not None:
        return EncodeResult(
            _format4_bytes(instruction.opcode, n, i, x, 0),
            undefined=undefined,
        )
    if not 0 <= target <= 0xFFFFF:
        return _fail(f"format 4 address {target:X} does not fit in 20 bits")
    return EncodeResult(
        _format4_bytes(instruction.opcode, n, i, x, target),
        relocatable=True,
        mask=MASK_FORMAT4,
    )


def _format5(statement: Statement, instruction: Instruction) -> EncodeResult:
    name = statement.mnemonic
    if statement.operand is None:
        return _fail(f"missing operand for {name}")
    parts = statement.operand.split(",")
    if len(parts) != 2:
        return _fail(f"{name} needs a register and a constant")
    register = parts[0].upper()
    if register not in FORMAT5_REGISTERS:
        return _fail(
            f"register {parts[0]} is not allowed in {name} "
            "(use A, X, L, B, S or T)"
        )
    constant = _to_int(parts[1])
    if constant is None:
        return _fail(f"bad constant {parts[1]}")
    if not 0 <= constant <= 255:
        return _fail(f"{name} constant must be 0 to 255, got {constant}")
    return EncodeResult(
        bytes([instruction.opcode, REGTAB[register] << 4, constant])
    )


def _format6(
    statement: Statement,
    instruction: Instruction,
    address: int,
    symtab,
    littab,
) -> EncodeResult:
    operand, error = parse_memory_operand(statement.operand)
    if error:
        return _fail(error)
    if operand.indexed:
        return _fail("indexed addressing (,X) is not allowed in format 6")
    if operand.mode != "simple":
        return _fail(
            "immediate (#) and indirect (@) addressing are not allowed "
            "in format 6"
        )

    if operand.kind == "number":
        value = operand.number
        if not 0 <= value <= 0xFFFF:
            return _fail(f"format 6 address {value:X} is above FFFF")
        return EncodeResult(_format6_bytes(instruction.opcode, value))

    target, error, undefined = _resolve(
        operand.kind, operand.name, address, statement, symtab, littab
    )
    if error:
        return _fail(error)
    if undefined is not None:
        return EncodeResult(
            _format6_bytes(instruction.opcode, 0),
            undefined=undefined,
        )
    if not 0 <= target <= 0xFFFF:
        return _fail(f"format 6 address {target:X} is above FFFF")
    return EncodeResult(
        _format6_bytes(instruction.opcode, target),
        relocatable=True,
        mask=MASK_FORMAT6,
    )


# ---------------------------------------------------------------------------
# Data directives
# ---------------------------------------------------------------------------
def encode_word(statement: Statement, address: int, symtab, littab) -> EncodeResult:
    """WORD: a decimal constant or a label, stored as three bytes (R3)."""
    if statement.operand is None:
        return _fail("missing operand for WORD")

    text = statement.operand.strip()
    value = _to_int(text)
    if value is not None:
        if not -0x800000 <= value <= 0xFFFFFF:
            return _fail(f"WORD value {value} does not fit in 3 bytes")
        return EncodeResult((value & 0xFFFFFF).to_bytes(3, "big"))

    operand, error = parse_memory_operand(text)
    if error:
        return _fail(error)
    if operand.mode != "simple" or operand.indexed:
        return _fail("WORD takes a decimal constant or a label")
    if operand.kind != "symbol":
        return _fail("WORD takes a decimal constant or a label")

    target, error, undefined = _resolve(
        "symbol", operand.name, address, statement, symtab, littab
    )
    if error:
        return _fail(error)
    if undefined is not None:
        return EncodeResult(b"\x00\x00\x00", undefined=undefined)
    if not 0 <= target <= 0xFFFFFF:
        return _fail(f"WORD address {target:X} does not fit in 3 bytes")
    return EncodeResult(
        target.to_bytes(3, "big"),
        relocatable=True,
        mask=MASK_WORD,
    )


def encode_byte(statement: Statement) -> EncodeResult:
    """BYTE C'...' / BYTE X'...' (R3)."""
    if statement.operand is None:
        return _fail("missing operand for BYTE")
    size, error = constant_size(statement.operand)
    if error:
        return _fail(error)
    return EncodeResult(constant_bytes(statement.operand))


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------
def encode(statement: Statement, address: int, symtab, littab) -> EncodeResult:
    """Encode one instruction (formats 1-6) located at ``address``."""
    _, error = statement_size(statement)
    if error:
        return _fail(error)

    instruction = OPTAB.get(statement.mnemonic)
    if instruction is None:
        return _fail(f"{statement.mnemonic} is not an instruction")

    # RSUB has no operand and is the one format 3 instruction with n = i = 0.
    if statement.mnemonic == "RSUB":
        return EncodeResult(bytes([instruction.opcode, 0x00, 0x00]))

    if instruction.format == 1:
        return _format1(instruction)
    if instruction.format == 2:
        return _format2(statement, instruction)
    if instruction.format == 3:
        return _format3(statement, instruction, address, symtab, littab)
    if instruction.format == 4:
        return _format4(statement, instruction, address, symtab, littab)
    if instruction.format == 5:
        return _format5(statement, instruction)
    if instruction.format == 6:
        return _format6(statement, instruction, address, symtab, littab)
    return _fail(f"format {instruction.format} is not implemented")


def encode_item(statement: Statement, address: int, symtab, littab) -> EncodeResult:
    """Encode any statement that produces bytes (instructions, WORD, BYTE)."""
    mnemonic = statement.mnemonic
    if mnemonic == "WORD":
        return encode_word(statement, address, symtab, littab)
    if mnemonic == "BYTE":
        return encode_byte(statement)
    if mnemonic in ("RESW", "RESB", "LTORG", "START", "END"):
        return EncodeResult(b"")
    return encode(statement, address, symtab, littab)
