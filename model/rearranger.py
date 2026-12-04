"""R1: moves variable definitions to just after START.

IMPORTANT RULES 
- A "variable" is a LABELED RESW, RESB, BYTE, or WORD whose operand is a
  decimal number (like  X WORD 5). 
- A WORD whose operand is a LABEL (like  PTR WORD BUFFER) is NEVER moved at
  all, because moving it could turn a backward reference into a forward one.
- Data without a label (like  WORD 7  or  RESB 2) is never moved either.
- A variable also stays in place if moving it would push a format 3
  instruction that was in range out of range (-2048 to 2047).

How it works: for each variable we build a trial layout with the move,
compute addresses with compute_locctr, and check the format 3 instructions.
"""

import re                                   # regular expressions, used to recognise a decimal number
from dataclasses import dataclass, field    # dataclass makes small "record" classes easily

from model.locctr import LocctrResult, compute_locctr   # address counter we already built
from model.optab import OPTAB                            # table of instructions (to know the format)
from model.parser import Statement                       # one parsed source line

DECIMAL = re.compile(r"[+-]?\d+")           # optional + or -, then digits: 5, -3, +12
DISP_MIN, DISP_MAX = -2048, 2047            # the range a format 3 displacement can reach


@dataclass
class MoveReport:                           # one row of the rearrangement report
    label: str                              # the variable's name
    line_number: int                        # its line in the source file
    moved: bool                             # True if it was moved, False if it stayed
    reason: str                             # "moved", or why it stayed


@dataclass
class RearrangeResult:                      # what rearrange() gives back
    statements: list[Statement]             # the program in its new order
    report: list[MoveReport] = field(default_factory=list)   # one MoveReport per variable


def is_variable(statement: Statement) -> bool:
    """Labeled RESW / RESB / BYTE / WORD with a decimal constant."""
    if not statement.label:                 # no label -> not a variable (unlabeled data stays)
        return False
    if statement.mnemonic in ("RESW", "RESB", "BYTE"):      # these are always variables
        return True
    return (statement.mnemonic == "WORD"                    # a WORD is a variable only if...
            and statement.operand is not None               # ...it has an operand...
            and DECIMAL.fullmatch(statement.operand) is not None)   # ...and it is a decimal number
                                                            # (so WORD BUFFER is NOT a variable)


def _target_name(statement: Statement) -> str | None:
    """The symbol or literal a format 3 instruction refers to, or None."""
    instruction = OPTAB.get(statement.mnemonic)             # look the mnemonic up (None if unknown)
    if instruction is None or instruction.format != 3 or not statement.operand:
        return None                         # unknown, not format 3 (+, &, F1, F2, F5), or no operand
    name = statement.operand                # start from the operand text, e.g. "BUFFER,X"
    if name.upper().endswith(",X"):         # indexed addressing...
        name = name[:-2]                    # ...cut off the ",X" -> "BUFFER"
    if name[:1] in ("#", "@"):              # immediate or indirect...
        name = name[1:]                     # ...cut off the # or @ -> "BUFFER"
    return name                             # a label, or a literal that starts with "="


def _displacement(statement: Statement, layout: LocctrResult,
                  addresses: dict[int, int], name: str) -> int | None:
    """PC-relative displacement of the instruction in this layout, or None."""
    if name.startswith("="):                # it is a literal...
        target = next((lit.address for lit in layout.literals if lit.text == name), None)
                                            # ...find its pool address (None if not found)
    else:
        target = layout.symbols.get(name)   # otherwise look the label up in the symbol table
    address = addresses.get(statement.line_number)   # where this instruction sits in this layout
    if target is None or address is None:
        return None                         # unknown target (undefined label) -> cannot measure
    return target - (address + 3)           # displacement = target - next instruction (PC = address + 3)


def _addresses(layout: LocctrResult) -> dict[int, int]:
    """Map each statement's line number to its address in this layout."""
    return {line.statement.line_number: line.address for line in layout.lines}


def _in_range(displacement: int | None) -> bool:
    """True if the displacement exists and fits in 12 bits (-2048..2047)."""
    return displacement is not None and DISP_MIN <= displacement <= DISP_MAX


def _build(statements: list[Statement], moved: list[Statement]) -> list[Statement]:
    """The trial order: START, the moved variables, then everything else."""
    moved_ids = {id(s) for s in moved}      # id() identifies each statement object uniquely
    start = [statements[0]] if statements and statements[0].mnemonic == "START" else []
                                            # keep START first (empty list if there is no START)
    rest = [s for s in statements[len(start):] if id(s) not in moved_ids]
                                            # all other lines, in original order, minus the moved ones
    return start + moved + rest             # START, then moved variables, then the rest (END stays last)


def rearrange(statements: list[Statement]) -> RearrangeResult:
    original = compute_locctr(statements)               # addresses of the original program
    original_addresses = _addresses(original)           # line number -> original address

    # Watch list: format 3 instructions that were IN RANGE originally.
    # If a move pushes one of them out of range, the move is not allowed.
    watched = []
    for s in statements:
        name = _target_name(s)                          # what does this instruction refer to?
        if name is not None and _in_range(_displacement(s, original, original_addresses, name)):
            watched.append((s, name))                   # remember (instruction, its target name)

    accepted: list[Statement] = []                      # variables we decided to move
    report: list[MoveReport] = []                       # the report we will return

    for s in statements:                                # go through the source in original order
        if not s.label or s.mnemonic not in ("RESW", "RESB", "BYTE", "WORD"):
            continue                                    # skip anything that is not labeled data
        if not is_variable(s):                          # e.g. PTR WORD BUFFER (label operand)
            report.append(MoveReport(s.label, s.line_number, False,
                                     "WORD with a label (or non-decimal) operand is never moved"))
            continue                                    # report it and go on; it never moves

        trial = _build(statements, accepted + [s])      # trial layout: already accepted ones + this one
        layout = compute_locctr(trial)                  # addresses in the trial layout
        addresses = _addresses(layout)                  # line number -> trial address
        blocker = next(((i, n) for i, n in watched      # first watched instruction that is now...
                        if not _in_range(_displacement(i, layout, addresses, n))), None)
                                                        # ...out of range (None if there is none)
        if blocker is None:                             # nothing broke -> the move is safe
            accepted.append(s)                          # keep this variable in the moved group
            report.append(MoveReport(s.label, s.line_number, True, "moved"))
        else:                                           # something broke -> the variable stays
            instruction, name = blocker                 # which instruction and which name
            report.append(MoveReport(
                s.label, s.line_number, False,
                f"line {instruction.line_number} ({instruction.mnemonic} "
                f"{instruction.operand}) would go out of range of {name}"))   # say who blocked it

    return RearrangeResult(_build(statements, accepted), report)   # final order + the report


def rearranged_text(statements: list[Statement]) -> str:
    """The rearranged source, one original line per statement."""
    return "".join(s.raw_line.rstrip("\r\n") + "\n" for s in statements)
                                            # each statement's original text, one per line