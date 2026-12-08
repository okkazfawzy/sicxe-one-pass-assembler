# Submission Report — One-Pass SIC/XE Assembler

**Project:** One-Pass SIC/XE Assembler
**Specification:** `docs/Project_ONE_PASS.pdf`
**Language:** Python 3 (standard library only)
**Interface:** command line + optional Tkinter GUI
**Tests:** 205 unit and integration tests, all passing
**Delivery:** 6 December 2026 (before the 8 December bonus deadline)

---

## 1. Abstract

This project implements a one-pass assembler for the modified SIC/XE machine
defined in the assignment. The source is first rearranged so that eligible
variable definitions sit immediately after `START` (R1). A single pass over the
rearranged source then maintains one location counter, a symbol table with
pending-reference lists, a literal table, the object-record builder and the
error log (R2–R8). Forward references are assembled with dummy zeros and later
repaired by correction T records; literals are pooled at `LTORG` and `END`.
The output is an H/T/E object program with half-byte relocation masks, a full
per-line trace, and the rearranged source. A Tkinter workbench is provided as
the optional bonus.

The assembler is a clean-room implementation written for this project. It does
not contain code copied from another assembler. The official `TESTFW` input
assembles without errors, and the generated object program matches the
lecturer's supplied `TESTFW_obj.pdf` byte for byte.

---

## 2. Objectives

1. Follow the assignment PDF strictly: formats 1–6, the seven directives,
   literals, forward references, relocation masks, trace and errors.
2. Assemble `TESTFW.txt` in **one pass** over the rearranged source.
3. Produce the three required files:
   `TESTFW_student_obj.txt`, `TESTFW_student_trace.txt` and
   `TESTFW_student_rearranged.txt`, plus the lecturer's
   `TESTFW_obj.txt` / `TESTFW_trace.txt` / `TESTFW_rearranged.txt` names.
4. Keep the assembler independent of the user interface.
5. Add a polished GUI as the bonus deliverable.

---

## 3. Delivered artifacts

| Artifact | Location |
| --- | --- |
| Assembler source | `sicxe/`, `app/`, `main.py` |
| GUI source | `GUI/` |
| Build/run instructions | `README.md` |
| Object program | `TESTFW_student_obj.txt` (also `output/`) |
| Trace file | `TESTFW_student_trace.txt` (also `output/`) |
| Rearranged source | `TESTFW_student_rearranged.txt` (also `output/`) |
| Lecturer-named copies | `TESTFW_obj.txt`, `TESTFW_trace.txt`, `TESTFW_rearranged.txt` |
| Unit and integration tests | `tests/` |
| Assignment specification | `docs/Project_ONE_PASS.pdf` |

---

## 4. Architecture

The project keeps the assembler logic completely separate from the interfaces.

```text
        main.py / GUI/          (view + entry points)
                    |
                    v
        app/service.py         (application service: files, output names)
                    |
                    v
        sicxe/*                (pure assembler logic, no Tkinter, no printing)
```

- **Model** — `sicxe/` has no Tkinter import, no file-dialog code and no
  console printing. Each module has one responsibility: instruction table,
  source parsing, sizing, operands, preliminary layout, rearranger, pending
  references, tables, encoding, records, trace and the one-pass engine.
- **Service** — `app/service.py` converts source text/files into an
  `AssemblyReport` and writes the three output files. It is the only place
  that knows output file names.
- **View** — `main.py` is the command-line view; `GUI/` is the Tkinter view.
  Both call the same `AssemblerService`.

### Module responsibilities

| Module | Responsibility |
| --- | --- |
| `sicxe/machine.py` | Opcode table, registers, directives and machine limits |
| `sicxe/data.py` | Decimal/hex parsing and `C'...'` / `X'...'` constants |
| `sicxe/syntax.py` | Split a physical line into label, mnemonic, operand, comment |
| `sicxe/operands.py` | Decode `#5`, `@BUF`, `BUF,X`, literals and numbers |
| `sicxe/layout.py` | Statement sizes, trial layout, R1 rearrangement and report |
| `sicxe/tables.py` | SYMTAB, LITTAB and ordered pending-reference lists |
| `sicxe/encoder.py` | Formats 1–6, `WORD`, `BYTE`, dummy zeros |
| `sicxe/records.py` | T-record builder, 30-byte cuts, masks, H/E records |
| `sicxe/trace.py` | Per-line snapshots and trace rendering |
| `sicxe/engine.py` | One-pass main loop and `AssemblyReport` |
| `app/service.py` | File I/O, output writer and base-name policy |
| `GUI/workbench.py` | GUI layout, live assembly lifecycle, tabs and export |
| `GUI/editor.py` | Source editor, line numbers, highlighting, error navigation |
| `GUI/widgets.py` / `GUI/theme.py` | Reusable GUI widgets and appearance |

---

## 5. Requirement-by-requirement design

### R1 — Source rearrangement

- `START` stays first, `END` stays last, instructions and `LTORG` keep their
  original order.
- A **variable** is a labeled `RESW`, `RESB`, `BYTE`, or `WORD` with a decimal
  constant. Unlabeled data and `WORD <label>` are never moved.
- For every candidate variable, in original order, the rearranger builds a
  trial order (`START`, already accepted variables, this variable, the rest),
  computes addresses with a preliminary layout, and checks every Format 3
  instruction that was originally in range. If one would leave the
  −2048…2047 range, the variable stays and the report names the blocking
  instruction.
- Earlier accepted moves are re-checked, because a later move can break a
  reference to an earlier one.
- The rearranged source and a report row for every variable are produced.

### R2 — Tables and the single location counter

- One `LOCCTR`, initialized from `START`.
- `SymbolRecord`: name, address, defined flag, and an ordered list of pending
  references.
- `LiteralRecord`: text, length, address, placed flag, error, and pending
  references.
- References keep encounter order (oldest first) because corrections must be
  written in that order. The pending list is a hand-written FIFO with O(1)
  append.

### R3 — Encoding

- Formats 1, 2 and 5 use their full opcodes.
- Format 2 follows the ISA layout: `SHIFTL`/`SHIFTR` store the register in the
  high half-byte and the shift count minus one (1…16) in the low half-byte.
- Format 3: `opcode(6) | n i x b p e`, then a 12-bit displacement. The
  implementation uses `p = 1` and no base register.
- Format 4: `e = 1`, 20-bit address.
- Format 6: opcode with `n = i = 0`, 16-bit address; `,X`, `#` and `@` are
  rejected.
- Immediate numeric operands (`#5`) use the value directly with `p = 0`.
- `RSUB` is a Format 3 instruction. It takes no operand and is encoded as
  `4F 00 00`: the `4C` opcode with implicit `n = i = 1`. This satisfies the
  specification rule that every Format 3 instruction has at least one of n and
  i set, and matches the lecturer's expected object program.
- `WORD` stores a decimal constant or a label address; `BYTE` decodes `C'...'`
  and `X'...'`.

### R4 — Forward references and corrections

1. An unresolved symbol/literal is written with dummy zeros. Format 3 keeps
   `p = 1`; Format 4 keeps `e = 1`; address/displacement bits are zero. Dummy
   items have relocation bit 0.
2. The name is added to its table as undefined, and the reference is appended to
   its ordered list.
3. When the label is reached, before its statement is assembled, the symbol is
   defined. The open T record is flushed and one correction record is written
   for every pending reference, in list order. Each correction contains the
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
  after a relocatable item and before correction records are written.
- Mask counted in half-bytes from the end of the record:

| Item holding a final address | Mask |
| --- | --- |
| Format 4 (20-bit) | `01F` |
| Format 6 (16-bit) | `00F` |
| `WORD` with a label (24-bit) | `03F` |
| Everything else / dummy / Format 3 correction | `000` |

A forward-reference dummy does not close the record by itself; several dummy
items may share the same T record until the referenced symbol is defined or the
30-byte limit is reached.

### R7 — Trace

The trace begins with the rearrangement report. After every rearranged line it
shows the original line number, `LOCCTR`, the statement, the object code
produced, the complete symbol table (address, defined status, pending
references), the complete literal table (length, address, placed status,
pending references), and every H/T record produced so far. The open T record is
marked `(open)`. Until `END` the H length field is `000000`; at `END` the real
length and the E record are shown.

### R8 — Errors

Errors are reported with line numbers in the trace, on the console and in the
GUI. The implemented categories are:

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

## 6. Worked example (official `TESTFW.txt`)

The official program starts at `000000`, is `000028` bytes long, and enters at
`FIRST = 000008`. The rearranger moves the eligible variables `MSG` and
`RESULT` directly after `START`; `PTR WORD RESULT` and `PTR2 WORD DONE` stay in
place because their operands are labels.

The complete object program generated by this assembler is:

```text
HTESTFW000000000028
T000000020004F4B
T0000050303F000002
T0000080701F0100050F100002
T00000F0300F000002
T000012120000C00001B2000332000000000C0B410F81005
T0000120300F0C0024
T00001803000332009
T00001B0303F000024
T000024040004F000001
T000015030001B200F
E000008
```

This matches `TESTFW_obj.pdf` exactly. Reading the records:

- `T000000020004F4B` is `MSG BYTE C'OK'` (`4F 4B` = `OK`).
- `T0000050303F000002` is `PTR WORD RESULT`; `RESULT` is at `0002`, and the
  full three-byte address is relocatable, hence mask `03F`.
- `T0000080701F0100050F100002` packs `LDA #5` (`01 00 05`) and
  `+STA RESULT` (`0F 10 00 02`). The Format 4 address occupies the last five
  hex digits, hence mask `01F`, and the record is cut after it.
- `T00000F0300F000002` is `&LDA RESULT`; the 16-bit Format 6 address is the
  last four hex digits, hence mask `00F`.
- `T000012120000C00001B2000332000000000C0B410F81005` is the main run from
  `&STA DONE` through `ADDK X,5`. It contains the forward-reference dummies for
  `DONE` and for the literal `=X'01'`, followed by `FLOAT`, `CLEAR X` and
  `ADDK X,5`. All of these bytes have relocation bit 0, so the mask is `000`.
- `T0000120300F0C0024` is the correction for `&STA DONE` once `DONE` is known
  to be `0024`.
- `T00001803000332009` corrects `JEQ DONE`; at address `0018` the PC is `001B`,
  so the displacement is `0024 − 001B = 0009`.
- `T00001B0303F000024` corrects `PTR2 WORD DONE` with mask `03F`.
- `T000024040004F000001` contains `RSUB` (`4F 00 00`) followed by the pooled
  literal `=X'01'` (`01`).
- `T000015030001B200F` corrects `ADD =X'01'` after the literal pool is placed
  at `0027`; the PC is `0018`, so the displacement is `0027 − 0018 = 000F`.

The trace contains one block per rearranged line with LOCCTR, code, SYMTAB,
LITTAB and records-so-far, followed by the final object program and the error
summary.

---

## 7. Testing and verification

Command:

```text
python -m unittest discover -s tests -v
```

Result:

```text
Ran 205 tests
OK
```

Coverage by area:

| Test file | Focus |
| --- | --- |
| `test_data.py` | decimal/hex parsing and character/hex constants |
| `test_syntax.py` | field splitting, comments, quoted constants |
| `test_operands.py` | immediate, indirect, indexed, literals, errors |
| `test_layout.py` | statement sizes, preliminary layout, R1 movement and safety |
| `test_encoder.py` | opcode table, Formats 1–6, addressing, prefixes, `WORD`/`BYTE`, `RSUB` |
| `test_tables.py` | SYMTAB, LITTAB, pending-reference order and state transfers |
| `test_records.py` | H/T/E layout, 30-byte cuts, masks, corrections |
| `test_engine.py` | end-to-end one pass, official `TESTFW`, corrections, literals (including invalid ones), errors |
| `test_app_service.py` | output files, naming, paths, CLI/service façade |

The central regression test reads `input/TESTFW.txt`, assembles it, and
asserts that the complete object text equals the expected program shown above.
A second test confirms that the result matches the lecturer's PDF byte for
byte, so the implicit `RSUB` encoding and the record order are both locked in.

Additional manual checks:

- the GUI was started, loaded the sample, assembled it, and populated all six
  tabs; layout and resizing were smoke-tested;
- the step-by-step viewer was opened from `F6`, scrubbed to a forward-reference
  line, played to the end, and refreshed from a live assembly;
- the CLI was run on clean and erroneous programs, returning `0` and `1`
  respectively, and `2` for a missing file;
- every generated T record was inspected for start, length, mask and data.

---

## 8. GUI bonus

`python main.py --gui` opens a Tkinter workbench:

- source editor with line numbers, undo, and error-line highlighting;
- `F5` / `Ctrl+Enter` assembles the editor contents in memory;
- `F6` opens a **Step by step** window that replays the R7 trace: the user can
  play, pause, scrub, use the arrow keys, and watch LOCCTR, SYMTAB, LITTAB and
  the H/T records evolve line by line;
- the step viewer also runs standalone (`python main.py --step`) and has its own
  **Open…** (`Ctrl+O`) and **Sample** buttons, so it does not depend on the
  workbench to load a file;
- tabs: Object, Rearranged, Trace, Symbols, Literals, Problems;
- symbol rows show undefined symbols in red and pending literals in amber;
- double-clicking a problem jumps to that source line;
- Open, Save, Sample and Export commands;
- hover feedback: tooltips on the toolbar, pointer highlight on table rows, and
  a lift effect on the summary cards;
- an open stepper follows live assembly and preserves the current step; the
  **Follow live** switch can freeze it, opening a file inside the viewer freezes
  it too, and `F6` reopens at the editor cursor;
- live assembly is debounced and runs in a worker thread, with stale results
  discarded by sequence number;
- summary cards for program, start, length, entry point, record count and
  problem count, plus a status bar for the latest result.

The GUI performs no assembly itself: every assembly goes through
`app.service.AssemblerService`, and the editor only reuses the keyword tables in
`sicxe.machine` for syntax highlighting. The assembler core therefore remains
fully independent of Tkinter.

---

## 9. Assumptions and limitations

1. **Sample input.** `input/TESTFW.txt` is the lecturer's official program, and
   the generated object code matches the supplied expected output.
2. **Rearranged source and comments.** The rearranged file is written from
   parsed statements, so comment lines are omitted. Labels, mnemonics,
   operands and original spelling are preserved.
3. **Forward-reference records.** A dummy does not close the open T record; the
   record is flushed when the symbol is defined or the literal pool is placed,
   immediately before correction records. This reproduces the official object
   program.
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
python main.py TESTFW_rearranged.txt -n TESTFW   # lecturer's file names
python main.py --gui                     # graphical workbench
python -m unittest discover -s tests -v  # 205 tests
```

The three deliverables are written to `output/` and copies are kept in the
project root.

---

## 11. Conclusion

The assembler satisfies all functional requirements of the assignment: source
rearrangement, one-pass assembly, symbol and literal management, all six
formats, forward-reference corrections, object records with half-byte
relocation masks, a complete trace, and line-numbered error reporting. The
official `TESTFW` program assembles with zero errors, the object output matches
the lecturer's expected file exactly, the 205-test suite passes, and the
Tkinter workbench adds the optional bonus without coupling the GUI to the
assembler core.
