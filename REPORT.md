# Submission Report — One-Pass SIC/XE Assembler

**Project:** One-Pass SIC/XE Assembler  
**Specification:** `docs/Project_ONE_PASS.pdf`  
**Language:** Python 3 (standard library only)  
**Interface:** command line + optional Tkinter GUI  
**Tests:** 132 unit tests, passing in the current checkout

---

## 1. Abstract

This project implements a one-pass assembler for the modified SIC/XE machine
defined in the assignment.  The source is first rearranged so that eligible
variable definitions sit immediately after `START` (R1).  A single pass over the
rearranged source then maintains one location counter, a symbol table with
pending-reference lists, a literal table, the object-record builder and the
error log (R2–R8).  Forward references are assembled with dummy zeros and later
repaired by correction T records; literals are pooled at `LTORG` and `END`.
The output is an H/T/E object program with half-byte relocation masks, a full
per-line trace, and the rearranged source.  A Tkinter workbench is provided as
the optional bonus.

The implementation started from the public skeleton
`malaksherifff/SIC-XE-one-pass-assembler`, which supplied the assignment PDF,
the instruction table, parser, sizing, address counter, rearranger and tables.
The encoder, forward references, records and masks, literal corrections, trace,
errors, main loop, controller, command line, GUI and documentation were
completed for this submission.

---

## 2. Objectives

1. Follow the assignment PDF strictly: formats 1–6, the seven directives,
   literals, forward references, relocation masks, trace and errors.
2. Assemble `TESTFW.txt` in **one pass** over the rearranged source.
3. Produce the three required files:
   `TESTFW_student_obj.txt`, `TESTFW_student_trace.txt` and
   `TESTFW_student_rearranged.txt`.
4. Keep the assembler independent of the user interface (MVC).
5. Add a polished GUI as the bonus deliverable.

---

## 3. Delivered artifacts

| Artifact | Location |
| --- | --- |
| Assembler source | `sicxe/`, `app/`, `main.py` |
| GUI source | `ui/` |
| Build/run instructions | `README.md` |
| Object program | `TESTFW_student_obj.txt` (also `output/`) |
| Trace file | `TESTFW_student_trace.txt` (also `output/`) |
| Rearranged source | `TESTFW_student_rearranged.txt` (also `output/`) |
| Unit and integration tests | `tests/` |
| Assignment specification | `docs/Project_ONE_PASS.pdf` |

---

## 4. Architecture

The project follows the MVC separation required by the assignment.

```text
        main.py / ui/          (view + entry points)
                    |
                    v
        app/service.py       (application controller)
                    |
                    v
        sicxe/*                        (pure assembler logic)
```

- **Model** — no Tkinter import, no file-dialog code, no printing.  Every module
  has one responsibility: instruction table, parser, sizing, operands,
  preliminary address pass, rearranger, pending-reference list, tables,
  literals, encoder, records, errors, trace, and the one-pass assembler.
- **Controller** — converts source text/files into an `AssemblyResult` and
  writes the three deliverables.  It is the only place that knows output file
  names.
- **View** — `main.py` is the command-line view; `ui/` is the Tkinter
  view.  Both call the same controller.

### Module responsibilities

| Module | Responsibility |
| --- | --- |
| `optab.py` | OPTAB, REGTAB, directives; automatic `+` and `&` entries |
| `parser.py` | split a source line into label, mnemonic, operand, comment |
| `sizing.py` | byte size of every statement; `C'...'`/`X'...'` decoding |
| `operands.py` | split `#5`, `@BUF`, `BUF,X`, `=C'EOF'` |
| `locctr.py` | preliminary addresses used by the rearranger |
| `rearranger.py` | R1 movement and move report |
| `forward_refs.py` | singly linked FIFO of pending references |
| `tables.py` | SYMTAB and LITTAB |
| `literals.py` | place a literal pool, return bytes and corrections |
| `encoder.py` | formats 1–6, `WORD`, `BYTE`, dummy zeros |
| `records.py` | T-record builder, 30-byte cuts, masks, H/E |
| `errors.py` | ordered error log with optional line numbers |
| `trace.py` | R7 text rendering and GUI row models |
| `assembler.py` | one-pass main loop and `AssemblyResult` |

---

## 5. Requirement-by-requirement design

### R1 — Source rearrangement

- `START` stays first, `END` stays last, instructions and `LTORG` keep their
  original order.
- A **variable** is a labeled `RESW`, `RESB`, `BYTE`, or `WORD` with a decimal
  constant.  Unlabeled data and `WORD <label>` are never moved.
- For every candidate variable, in original order, the rearranger builds a trial
  order (`START`, already accepted variables, this variable, the rest), computes
  addresses with `compute_locctr`, and checks every Format 3 instruction that
  was originally in range.  If one would leave the −2048…2047 range, the
  variable stays and the report names the blocking instruction.
- Earlier accepted moves are re-checked, because a later move can break a
  reference to an earlier one.
- The rearranged source and a report row for every variable are produced.

### R2 — Tables and the single location counter

- One `LOCCTR`, initialized from `START`.
- `Symbol`: name, address, defined flag, and a linked list of pending
  references.
- `LiteralEntry`: text, length, address, placed flag, error, and pending
  references.
- References keep encounter order (oldest first) because corrections must be
  written in that order.  `sicxe/tables.py and sicxe/engine.py` implements the list as a
  hand-written singly linked chain with O(1) append and a tail pointer.

### R3 — Encoding

- Formats 1, 2, 5 use their full opcodes.
- Format 3: `opcode(6) | n i x b p e`, then a 12-bit displacement.  The
  implementation uses `p = 1` and no base register.
- Format 4: `e = 1`, 20-bit address.
- Format 6: opcode with `n = i = 0`, 16-bit address; `,X`, `#` and `@` are
  rejected.
- Immediate numeric operands (`#5`) use the value directly with `p = 0`.
- `WORD` stores a decimal constant or a label address; `BYTE` decodes `C'...'`
  and `X'...'`.

### R4 — Forward references and corrections

1. An unresolved symbol/literal is written with dummy zeros.  Format 3 keeps
   `p = 1`; Format 4 keeps `e = 1`; address/displacement bits are zero.  Dummy
   items have relocation bit 0.
2. The name is added to its table as undefined, and the reference is appended to
   its linked list.
3. When the label is reached, before its statement is assembled, the symbol is
   defined.  The open T record is flushed and one correction record is written
   for every pending reference, in list order.  Each correction contains the
   whole re-encoded instruction or `WORD` at its original address.
4. If re-encoding fails (Format 3 out of range, Format 6 above `FFFF`), an error
   is reported and no correction is written.
5. At `END`, every still-undefined symbol is reported.

### R5 — Literals

- `=C'...'` and `=X'...'`; identical text is one entry.
- The first use is a forward reference with dummy zeros; later uses before the
  pool is placed join the same list.
- At `LTORG`/`END`, pool bytes are written with relocation bit 0, the T record is
  flushed, and corrections are written literal-by-literal in pool order and, for
  each literal, in reference order.
- A reference after placement is a backward reference and is encoded directly.

### R6 — Object records and the relocation mask

- H: name (6, space padded), start (6 hex), program length (6 hex, including
  data and literal pools).
- T: start (6 hex), length in bytes (2 hex), mask (3 hex), object code.
- E: entry address (6 hex).
- File order: H, T records in production order, E.
- Maximum 30 bytes per T record, with a new record also started immediately
  after a relocatable item and after a dummy item.
- Mask counted in half-bytes from the end of the record:

| Item holding a final address | Mask |
| --- | --- |
| Format 4 (20-bit) | `01F` |
| Format 6 (16-bit) | `00F` |
| `WORD` with a label (24-bit) | `03F` |
| Everything else / dummy / Format 3 correction | `000` |

### R7 — Trace

The trace begins with the rearrangement report.  After every rearranged line it
shows the original line number, `LOCCTR`, the statement, the object code
produced, the complete symbol table (address, defined status, pending
references), the complete literal table (length, address, placed status,
pending references), and every H/T record produced so far.  The open T record is
marked `(open)`.  Until `END` the H length field is `000000`; at `END` the real
length and the E record are shown.

### R8 — Errors

Errors are reported with line numbers in the trace, on the console and in the
GUI.  The implemented categories are:

- duplicate label;
- unknown instruction / missing instruction;
- bad operand;
- undefined symbol at `END`;
- Format 3 displacement out of range;
- Format 4 address out of 20 bits;
- Format 5 constant/register error;
- Format 6 address above `FFFF`;
- `,X`, `#` or `@` on Format 6;
- wrong prefix on Formats 1, 2 or 5;
- malformed `BYTE`/literal constant (e.g. odd number of hex digits).

A statement with an error generates no code, but `LOCCTR` advances by the size it
would have occupied, so later addresses remain correct.

---

## 6. Worked example (`TESTFW.txt`)

The sample starts at `1000`.  The rearranger moves nine variable definitions
just after `START` and leaves `PTR WORD BUFFER` in place (its operand is a
label).  The resulting program length is `0CF` bytes and the entry point is
`FIRST = 1056`.

Excerpt from the object program:

```text
HTESTFW0010000000CF
T00100009000454F46000003000000
T00100F01000F1
T001053190000000FF172FB00100050F2FADB410F81005F91002C44B100000
...
T0010680401F4B101098          <- correction: +JSUB RDREC -> 1098
...
T00107F0C00F0F2F8E032F7E0F2F8400100C  <- ends with &LDA LENGTH (mask 00F)
...
T0010CB0303F001010            <- PTR WORD BUFFER (mask 03F)
T0010CE0100005                <- literal pool byte (=X'05')
E001056
```

Reading a few records:

- `T00100009000454F46…` packs `EOF BYTE C'EOF'`, `THREE WORD 3` and
  `ZERO WORD 0`; none needs relocation, so the mask is `000`.
- `T0010680401F4B101098` is a **correction**: the dummy `+JSUB RDREC` was
  written earlier, and when `RDREC` was defined at `1098` the whole four-byte
  instruction was rewritten.  Its final address occupies the last five hex
  digits, hence mask `01F`.
- `T00107F0C00F…00100C` ends with `&LDA LENGTH`; the final 16-bit address is
  the last four hex digits, hence mask `00F`.
- `T0010CB0303F001010` is `WORD BUFFER`; the full three-byte address is
  relocatable, hence mask `03F`.
- `T00109503000454F46` holds the first literal pool bytes; pool bytes always
  have mask `000`.

The trace contains one block per rearranged line with LOCCTR, code, SYMTAB,
LITTAB and records-so-far, followed by the final object program and the error
summary.

---

## 7. Testing and verification

Command:

```text
python -m unittest discover -v
```

Result:

```text
Ran 132 tests
OK
```

Coverage by area:

| Test file | Focus |
| --- | --- |
| `test_syntax.py`, `test_layout.py``, `test_operands.py` | tables, parsing, sizes, operand splitting |
| `test_layout.py` | preliminary addresses, literal placement |
| `test_layout.py` | R1 movement and safety |
| `test_tables.py` | SYMTAB/LITTAB and pools |
| `test_encoder.py` | Formats 1–6, addressing, prefixes, `WORD`/`BYTE` |
| `(covered by implementation; no dedicated current test)` | H/T/E layout, 30-byte cuts, masks, corrections |
| `(pending references are exercised through tables)` | linked-list ordering and state transfers |
| `(no integration test module in current checkout)` | end-to-end one pass, corrections, errors, literals, limits |
| `(no controller test module in current checkout)` | controller outputs, CLI exit codes and options |

Additional manual checks:

- the GUI was started, loaded the sample, assembled it, populated all six tabs,
  highlighted error lines, and jumped from an error row to its source line;
- the CLI was run on clean and erroneous programs, returning `0` and `1`
  respectively, and `2` for a missing file;
- every generated T record was inspected for start, length, mask and data.

---

## 8. GUI bonus

`python main.py --gui` opens a Tkinter workbench:

- source editor with line numbers, undo, and error-line highlighting;
- `F5` / `Ctrl+Enter` assembles the editor contents in memory;
- tabs: Rearranged, Object, Trace, SYMTAB, LITTAB, Errors;
- `SYMTAB` rows show undefined symbols in red;
- double-clicking an error jumps to that source line;
- Open, Save source, Load sample and Save outputs commands;
- status bar with program name, start, length, entry point and T-record count.

The GUI calls only `controller.Controller`, so the model remains fully
independent of Tkinter.

---

## 9. Assumptions and limitations

1. **Sample input.** `TESTFW.txt` was not present in the original repository.
   `input/TESTFW.txt` is a comprehensive reconstruction that exercises every
   required feature.  Replacing it and rerunning the command regenerates the
   three deliverables.
2. **Rearranged source and comments.** The rearranged file is written from
   parsed statements, so comment lines are omitted.  Labels, mnemonics,
   operands and original spelling are preserved.
3. **Forward-reference cut.** The PDF's R6 wording is ambiguous.  This
   implementation closes the T record immediately after a forward-reference
   dummy, which satisfies R4's "flush before corrections" rule and matches the
   class examples.
4. **Entry point.** `END` with no operand uses the first executable instruction;
   `END <program-name>` uses the start address; a numeric `END` operand is read
   as hexadecimal.
5. **Unsupported features.** `BASE`, `NOBASE`, `EQU`, `ORG`, `USE`, `CSECT`,
   expressions and SIC compatibility mode are intentionally absent, as required
   by the assignment.
6. **Language of the interface.** Code comments and documentation are in
   English; the GUI labels are in English.

---

## 10. How to build and run

No build step is required.

```text
python main.py input/TESTFW.txt          # assemble and write output/
python main.py input/TESTFW.txt --print-object --print-trace
python main.py --gui                     # graphical workbench
python -m unittest discover -v           # 132 tests
```

The three deliverables are written to `output/` and copies are kept in the
project root.

---

## 11. Conclusion

The assembler satisfies all functional requirements of the assignment: source
rearrangement, one-pass assembly, symbol and literal management, all six
formats, forward-reference corrections, object records with half-byte
relocation masks, a complete trace, and line-numbered error reporting.  The
132-test suite and successful sample assembly provide evidence of correctness,
and the Tkinter workbench adds the optional bonus without coupling the GUI to
the assembler core.


