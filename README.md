# One-Pass SIC/XE Assembler

A complete implementation of the **One-Pass SIC/XE Assembler** project
described in [`docs/Project_ONE_PASS.pdf`](docs/Project_ONE_PASS.pdf), written in
pure Python with a Tkinter GUI as the optional bonus.

The assembler core lives in `sicxe/`; `app/` handles files, `ui/` provides the
optional desktop workbench, and `main.py` provides the command line entry
point. The earlier `model/`, `controller/`, and `view/` folders are a retained
legacy implementation and are not used by the current entry point.

---

## Quick start

Requires **Python 3.10 or newer** (developed and tested on 3.13).  Nothing needs
to be installed: the application and its tests use only the standard library.

```text
python main.py input/TESTFW.txt
```

The assembler prints a summary, writes the three deliverables into `output/`,
and returns exit code `0` when assembly is clean:

```text
program      : TESTFW
start        : 001000
length       : 0000CF bytes
entry point  : 001056
status       : OK

wrote output\TESTFW_student_obj.txt
wrote output\TESTFW_student_trace.txt
wrote output\TESTFW_student_rearranged.txt
```

Open the graphical workbench:

```text
python main.py --gui
```

Run every unit test:

```text
python -m unittest discover -v
```

---

## What the assembler does

```text
source file
   |
   |  sicxe/syntax.py         lines -> SourceLine objects
   v
rearranger (R1)                 moves eligible variables just after START,
   |                           checks every Format 3 PC-relative reference
   v
ONE pass over the rearranged source
   |                           LOCCTR, SYMTAB, LITTAB, encoder, records,
   |                           forward references, literals, errors, trace
   v
TESTFW_student_obj.txt   TESTFW_student_trace.txt   TESTFW_student_rearranged.txt
```

The rearranger uses a preliminary *trial layout* only to decide whether a move
is safe, as R1 requires.  The real assembly is a single pass over the rearranged
source.

### Requirement coverage

| Requirement | Where it is implemented |
| --- | --- |
| **R1** source rearrangement | `sicxe/layout.py` |
| **R2** LOCCTR, SYMTAB, literal table, pending references | `sicxe/tables.py`, `sicxe/engine.py` |
| **R3** formats 1–6 and data directives | `sicxe/encoder.py`, `sicxe/machine.py`, `sicxe/data.py`, `sicxe/operands.py` |
| **R4–R5** forward references and literals | `sicxe/tables.py`, `sicxe/engine.py` |
| **R6** H/T/E records, cutting, half-byte mask | `sicxe/records.py` |
| **R7–R8** trace and errors | `sicxe/trace.py`, `sicxe/engine.py` |
| CLI and file outputs | `main.py`, `app/service.py` |
| Bonus GUI | `ui/` |

---

## Supported language

### Formats

| Format | Size | Written as | Notes |
| --- | --- | --- | --- |
| 1 | 1 byte | `FIX`, `FLOAT`, `NORM`, `RSUB` | full 8-bit opcode |
| 2 | 2 bytes | `CLEAR X`, `ADDR A,S`, `SVC 3` | opcode, `r1`, `r2` |
| 3 | 3 bytes | `LDA BUF` | PC-relative only, displacement −2048…2047 |
| 4 | 4 bytes | `+LDA BUF` | 20-bit direct address |
| 5 | 3 bytes | `ADDK X,5`, `SUBK X,2` | registers A, X, L, B, S, T; constant 0…255 |
| 6 | 3 bytes | `&LDA BUF` | 16-bit direct address; no `,X`, `#` or `@` |

Addressing modes for formats 3, 4 and 6:

- simple: `LDA BUF`
- immediate: `LDA #5` (a number is the operand itself) or `LDA #BUF`
- indirect: `LDA @PTR`
- indexed: `LDA BUF,X`
- a `+` prefix selects format 4, an `&` prefix selects format 6
- a prefix on formats 1, 2 and 5 is an error

### Directives

`START`, `END`, `LTORG`, `RESW`, `RESB`, `WORD`, `BYTE`.

- `START` address is hexadecimal; `RESW`, `RESB`, `WORD` and `#n` are decimal.
- `WORD` accepts a decimal constant or a label; a label produces a relocatable
  3-byte address (mask `03F`).
- `BYTE` accepts `C'...'` and `X'...'`.
- `LTORG` places the waiting literal pool; `END` places the final pool and sets
  the entry point.

As required, `BASE`, `NOBASE`, `EQU`, `ORG`, `USE`, `CSECT`, operand expressions
and SIC compatibility mode are **not** supported.  `SIO`, `HIO` and `TIO` are
excluded; `ADDK` (`F8`) and `SUBK` (`F9`) are included.

### Literals

`=C'...'` and `=X'...'` are deduplicated by exact text.  They are placed in
first-use order at the next `LTORG` or at `END`.  The first reference to a
literal is a forward reference (dummy zeros plus a pending list entry); a
reference after its pool has been placed is a backward reference.

---

## Object program

```text
H  program name (6, space padded)  start (6 hex)  program length (6 hex)
T  start (6 hex)  length in bytes (2 hex)  mask (3 hex)  object code
E  entry address (6 hex)
```

The file order is **H, then T records in the order produced, then E**.

A T record holds at most **30 bytes**.  It is closed:

- when the next item is not contiguous or would make the record longer than 30
  bytes;
- immediately after any item whose relocation bit is 1;
- immediately after an item written with dummy zeros for a forward reference,
  so the record is closed before the correction records.

### Relocation mask (half-bytes, counted from the end of the record)

| Final address inside | Mask |
| --- | --- |
| Format 4 instruction (20 bits) | `01F` |
| Format 6 instruction (16 bits) | `00F` |
| `WORD` holding a label address (24 bits) | `03F` |
| Everything else, including dummy zeros, constants, formats 1/2/3/5, `BYTE`, pool bytes and Format 3 corrections | `000` |

A Format 4/6/`WORD` item that refers to a **forward** symbol is written with
dummy zeros and mask `000`; its later correction record carries the real mask.

---

## Project layout

```text
main.py                  command-line entry point
app/service.py           file handling and output writer
sicxe/                   assembler core from parsing through trace
ui/                      Tkinter workbench (bonus)
input/                   sample programs
tests/                   unit tests
docs/                    assignment PDF
output/                  generated deliverables
model/, controller/, view/ legacy implementation retained
```

---

## Graphical interface (bonus)

`python main.py --gui` opens a workbench with:

- an editable source editor with line numbers and error-line highlighting;
- **Assemble** (`F5` or `Ctrl+Enter`) runs the whole pipeline in memory;
- tabs for **Rearranged**, **Object**, **Trace**, **SYMTAB**, **LITTAB** and
  **Errors**;
- double-click an error to jump to its source line;
- **Open**, **Save source**, **Load sample** and **Save outputs** commands;
- a status bar with program name, start, length, entry point and T-record count.

Keyboard shortcuts: `Ctrl+O` open, `Ctrl+S` save source, `Ctrl+Shift+S` save
outputs, `F5` assemble.

---

## Command line

```text
python main.py [source] [-o OUTPUT_DIR] [-n BASE_NAME]
               [--print-object] [--print-trace] [--gui]
```

| Option | Meaning |
| --- | --- |
| `source` | input file (default `input/TESTFW.txt`) |
| `-o`, `--output-dir` | where the three files are written (default `output`) |
| `-n`, `--name` | output base name (default `<source>_student`) |
| `--print-object` | also print the object program |
| `--print-trace` | also print the trace |
| `--gui` | open the GUI instead |

Exit codes: `0` clean assembly, `1` source errors, `2` missing input file.

---

## Tests

```text
python -m unittest discover -v
```

The checked-in tests cover numeric data, syntax, operands, layout, encoding, tables, and literals. Run the command above to get the current result.

---

## Notes and assumptions

1. **`input/TESTFW.txt` was not present** in the original repository, so this
   project includes a comprehensive reconstruction that exercises every
   required feature.  Replace it with the official file and run
   `python main.py input/TESTFW.txt`; the same three deliverables are
   regenerated.
2. The rearranged source is written from the parsed statements, so comment
   lines are not copied into it.  Instructions, directives and their original
   spelling are preserved.
3. A T record is closed after a forward-reference dummy.  The PDF's R6 sentence
   is ambiguous here; this choice follows R4's requirement that the record is
   flushed before correction records and matches the class examples.
4. When `END` has no operand, the entry point is the first executable
   instruction.  `END <program-name>` is treated as the start address, and a
   numeric `END` operand is accepted as hexadecimal.
5. A statement that fails to encode produces no object code, but LOCCTR still
   advances by the size it would have occupied, so later addresses stay right.
6. The CLI default folder is `output/`.  Copies of the three required files are
   also kept in the project root for convenience.

---

## Deliverables

| File | Description |
| --- | --- |
| source code + `README.md` | this project |
| `TESTFW_student_obj.txt` | object program (H/T/E) for `input/TESTFW.txt` |
| `TESTFW_student_trace.txt` | R7 trace for the same program |
| `TESTFW_student_rearranged.txt` | R1 rearranged source |
| `REPORT.md` | submission report |

The same files are written by the program into `output/`.

---

## Acknowledgements

Base skeleton: [`malaksherifff/SIC-XE-one-pass-assembler`](https://github.com/malaksherifff/SIC-XE-one-pass-assembler).
The assignment specification is the authoritative source: `docs/Project_ONE_PASS.pdf`.


