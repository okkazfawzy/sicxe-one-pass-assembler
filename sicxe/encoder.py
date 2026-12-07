"""R3: encoding Formats 1-6, WORD, BYTE and their forward-reference dummies."""

from __future__ import annotations

from dataclasses import dataclass

from .data import constant_bytes, constant_size, parse_decimal
from .machine import (
    DISP_MAX,
    DISP_MIN,
    FORMAT4_MAX,
    FORMAT6_MAX,
    FORMAT5_REGISTERS,
    MASK_FORMAT4,
    MASK_FORMAT6,
    MASK_NONE,
    MASK_WORD,
    OPCODES,
    REGISTERS,
    WORD_MAX,
)
from .operands import MemoryOperand, decode
from .syntax import SourceLine
from .tables import LiteralTable, SymbolTable


@dataclass(slots=True)
class Encoded:
    data: bytes = b""
    error: str | None = None
    mask: int = MASK_NONE
    deferred: bool = False
    pending_name: str | None = None


def _fail(message: str) -> Encoded:
    return Encoded(error=message)


def _ni(mode: str) -> tuple[int, int]:
    if mode == "simple":
        return 1, 1
    if mode == "immediate":
        return 0, 1
    if mode == "indirect":
        return 1, 0
    raise ValueError(mode)


def _format3(opcode: int, n: int, i: int, x: int, p: int, disp: int) -> bytes:
    return bytes(
        [
            (opcode & 0xFC) | ((n & 1) << 1) | (i & 1),
            ((x & 1) << 7) | ((p & 1) << 5) | ((disp >> 8) & 0x0F),
            disp & 0xFF,
        ]
    )


def _format4(opcode: int, n: int, i: int, x: int, address: int) -> bytes:
    return bytes(
        [
            (opcode & 0xFC) | ((n & 1) << 1) | (i & 1),
            ((x & 1) << 7) | 0x10 | ((address >> 16) & 0x0F),
            (address >> 8) & 0xFF,
            address & 0xFF,
        ]
    )


def _format6(opcode: int, address: int) -> bytes:
    return bytes([opcode & 0xFC, (address >> 8) & 0xFF, address & 0xFF])


def _target(
    operand: MemoryOperand,
    address: int,
    line: SourceLine,
    symbols: SymbolTable,
    literals: LiteralTable,
) -> tuple[int | None, str | None, bool]:
    """Resolve an operand, registering a forward reference when necessary."""
    if operand.kind == "symbol":
        target = symbols.reference(operand.name or "", address, line)
        return target, None, target is None

    target, error = literals.use(operand.name or "", address, line)
    if error:
        return None, error, False
    return target, None, target is None


def _format3_line(
    line: SourceLine,
    opcode: int,
    address: int,
    symbols: SymbolTable,
    literals: LiteralTable,
) -> Encoded:
    operand, error = decode(line.arg)
    if error or operand is None:
        return _fail(error or "missing operand")

    n, i = _ni(operand.mode)
    x = int(operand.indexed)

    if operand.kind == "number":
        value = operand.number or 0
        if operand.mode == "immediate":
            if not DISP_MIN <= value <= 0xFFF:
                return _fail(f"immediate constant {value} does not fit in 12 bits")
            return Encoded(_format3(opcode, n, i, x, 0, value))
        displacement = value - (address + 3)
    else:
        target, error, deferred = _target(operand, address, line, symbols, literals)
        if error:
            return _fail(error)
        if deferred:
            return Encoded(
                _format3(opcode, n, i, x, 1, 0),
                deferred=True,
                pending_name=operand.name,
            )
        displacement = target - (address + 3)

    if not DISP_MIN <= displacement <= DISP_MAX:
        return _fail(
            f"format 3 displacement {displacement} is out of range "
            f"({DISP_MIN} to {DISP_MAX})"
        )
    return Encoded(_format3(opcode, n, i, x, 1, displacement))


def _format4_line(
    line: SourceLine,
    opcode: int,
    address: int,
    symbols: SymbolTable,
    literals: LiteralTable,
) -> Encoded:
    operand, error = decode(line.arg)
    if error or operand is None:
        return _fail(error or "missing operand")

    n, i = _ni(operand.mode)
    x = int(operand.indexed)

    if operand.kind == "number":
        value = operand.number or 0
        if not 0 <= value <= FORMAT4_MAX:
            return _fail(f"format 4 address {value} does not fit in 20 bits")
        return Encoded(_format4(opcode, n, i, x, value))

    target, error, deferred = _target(operand, address, line, symbols, literals)
    if error:
        return _fail(error)
    if deferred:
        return Encoded(
            _format4(opcode, n, i, x, 0),
            deferred=True,
            pending_name=operand.name,
        )
    if not 0 <= target <= FORMAT4_MAX:
        return _fail(f"format 4 address {target:X} does not fit in 20 bits")
    return Encoded(
        _format4(opcode, n, i, x, target),
        mask=MASK_FORMAT4,
    )


def _format6_line(
    line: SourceLine,
    opcode: int,
    address: int,
    symbols: SymbolTable,
    literals: LiteralTable,
) -> Encoded:
    operand, error = decode(line.arg)
    if error or operand is None:
        return _fail(error or "missing operand")
    if operand.indexed:
        return _fail("indexed addressing (,X) is not allowed in format 6")
    if operand.mode != "simple":
        return _fail(
            "immediate (#) and indirect (@) addressing are not allowed "
            "in format 6"
        )

    if operand.kind == "number":
        value = operand.number or 0
        if not 0 <= value <= FORMAT6_MAX:
            return _fail(f"format 6 address {value:X} is above FFFF")
        return Encoded(_format6(opcode, value))

    target, error, deferred = _target(operand, address, line, symbols, literals)
    if error:
        return _fail(error)
    if deferred:
        return Encoded(
            _format6(opcode, 0),
            deferred=True,
            pending_name=operand.name,
        )
    if not 0 <= target <= FORMAT6_MAX:
        return _fail(f"format 6 address {target:X} is above FFFF")
    return Encoded(_format6(opcode, target), mask=MASK_FORMAT6)


def _format2_line(line: SourceLine, opcode: int) -> Encoded:
    if line.arg is None:
        return _fail(f"missing operand for {line.op}")
    fields = line.arg.split(",")

    if line.op == "SVC":
        if len(fields) != 1:
            return _fail("SVC needs a number from 0 to 15")
        value = parse_decimal(fields[0])
        if value is None or not 0 <= value <= 15:
            return _fail("SVC needs a number from 0 to 15")
        r1, r2 = value, 0
    elif line.op in ("CLEAR", "TIXR"):
        if len(fields) != 1:
            return _fail(f"{line.op} needs exactly one register")
        r1 = REGISTERS.get(fields[0].upper())
        if r1 is None:
            return _fail(f"bad register {fields[0]}")
        r2 = 0
    elif line.op in ("SHIFTL", "SHIFTR"):
        if len(fields) != 2:
            return _fail(f"{line.op} needs a register and a shift count")
        r1 = REGISTERS.get(fields[0].strip().upper())
        if r1 is None:
            return _fail(f"bad register {fields[0].strip()}")
        count = parse_decimal(fields[1].strip())
        if count is None or not 1 <= count <= 16:
            return _fail(f"{line.op} shift count must be 1 to 16")
        # The low half-byte stores the count minus one, as in the SIC/XE ISA.
        r2 = count - 1
    else:
        if len(fields) != 2:
            return _fail(f"{line.op} needs two registers")
        r1 = REGISTERS.get(fields[0].upper())
        r2 = REGISTERS.get(fields[1].upper())
        if r1 is None or r2 is None:
            return _fail(f"bad register in {line.arg}")

    return Encoded(bytes([opcode, (r1 << 4) | r2]))


def _format5_line(line: SourceLine, opcode: int) -> Encoded:
    if line.arg is None:
        return _fail(f"missing operand for {line.op}")
    fields = line.arg.split(",")
    if len(fields) != 2:
        return _fail(f"{line.op} needs a register and a constant")

    register = fields[0].strip().upper()
    if register not in FORMAT5_REGISTERS:
        return _fail(
            f"register {fields[0]} is not allowed in {line.op} "
            "(use A, X, L, B, S or T)"
        )
    constant = parse_decimal(fields[1].strip())
    if constant is None:
        return _fail(f"bad constant {fields[1]}")
    if not 0 <= constant <= 255:
        return _fail(f"{line.op} constant must be 0 to 255, got {constant}")
    return Encoded(bytes([opcode, REGISTERS[register] << 4, constant]))


def encode_word(
    line: SourceLine,
    address: int,
    symbols: SymbolTable,
    literals: LiteralTable,
) -> Encoded:
    if line.arg is None:
        return _fail("missing operand for WORD")

    value = parse_decimal(line.arg)
    if value is not None:
        if not -0x800000 <= value <= WORD_MAX:
            return _fail(f"WORD value {value} does not fit in 3 bytes")
        return Encoded((value & WORD_MAX).to_bytes(3, "big"))

    operand, error = decode(line.arg)
    if error or operand is None:
        return _fail(error or "bad WORD operand")
    if operand.mode != "simple" or operand.indexed or operand.kind != "symbol":
        return _fail("WORD takes a decimal constant or a label")

    target = symbols.reference(operand.name or "", address, line)
    if target is None:
        return Encoded(b"\x00\x00\x00", deferred=True, pending_name=operand.name)
    if not 0 <= target <= WORD_MAX:
        return _fail(f"WORD address {target:X} does not fit in 3 bytes")
    return Encoded(target.to_bytes(3, "big"), mask=MASK_WORD)


def encode_byte(line: SourceLine) -> Encoded:
    if line.arg is None:
        return _fail("missing operand for BYTE")
    size, error = constant_size(line.arg)
    if error:
        return _fail(error)
    return Encoded(constant_bytes(line.arg))


def encode_line(
    line: SourceLine,
    address: int,
    symbols: SymbolTable,
    literals: LiteralTable,
) -> Encoded:
    """Encode any statement that produces bytes."""
    op = line.op
    if op == "WORD":
        return encode_word(line, address, symbols, literals)
    if op == "BYTE":
        return encode_byte(line)
    if op in ("RESW", "RESB", "START", "END", "LTORG"):
        return Encoded()

    info = OPCODES.get(op)
    if info is None:
        if op[:1] in "+&":
            base = OPCODES.get(op[1:])
            if base is not None and base.form in (1, 2, 5):
                return _fail(f"prefix {op[0]} is not allowed on {op[1:]}")
        return _fail(f"unknown instruction {op}")

    if info.form == 1:
        return Encoded(bytes([info.value]))
    if info.form == 2:
        return _format2_line(line, info.value)
    if info.form == 3:
        if op == "RSUB":
            if line.arg is not None and line.remark is None:
                return _fail("RSUB takes no operand")
            # RSUB is a Format 3 instruction: n = i = 1 with no operand.
            return Encoded(_format3(info.value, 1, 1, 0, 0, 0))
        return _format3_line(line, info.value, address, symbols, literals)
    if info.form == 4:
        return _format4_line(line, info.value, address, symbols, literals)
    if info.form == 5:
        return _format5_line(line, info.value)
    if info.form == 6:
        return _format6_line(line, info.value, address, symbols, literals)
    return _fail(f"format {info.form} is not implemented")
