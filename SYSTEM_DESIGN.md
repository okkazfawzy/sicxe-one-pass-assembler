# SIC/XE Studio — System Design

## 1. Purpose and scope

SIC/XE Studio is a local desktop and command-line application for assembling a
modified SIC/XE assembly language. It rearranges eligible data definitions,
performs one assembly pass over the rearranged program, resolves forward
references and literals, and produces an object program, a trace, and the
rearranged source.

The assembler core is shared by both interfaces. It has no network service,
database, account system, or machine-code execution engine. The GUI displays
assembly results; it does not run the generated object code.

## 2. System context

```mermaid
flowchart LR
    User[User]
    Source[Assembly source file or editor text]
    CLI[CLI: main.py]
    GUI[Desktop workbench: GUI/]
    Service[Application service: app/service.py]
    Core[Assembler core: sicxe/]
    Outputs[(Object, trace, rearranged source)]

    User -->|selects file / edits text| GUI
    User -->|passes path and options| CLI
    CLI --> Service
    GUI -->|text and program-name hint| Service
    Service --> Core
    Core -->|AssemblyReport| Service
    Service -->|writes files for CLI/export| Outputs
    Service -->|returns report for display| GUI
```

The UI-to-service call can assemble editor text entirely in memory. File output
is a separate service operation used by the CLI and GUI export action.

## 3. Components

```mermaid
flowchart TB
    subgraph Interfaces
        Main[main.py<br/>argument parsing and CLI]
        Editor[GUI/editor.py<br/>editing, syntax colors, line gutter]
        Workbench[GUI/workbench.py<br/>window, tabs, actions, async job handling]
        Widgets[GUI/widgets.py<br/>tables, metrics, scrollable views]
        Theme[GUI/theme.py<br/>palette, fonts, ttk styles]
        Stepper[GUI/stepper.py + step_model.py<br/>step-by-step R7 viewer]
        Hover[GUI/hover.py<br/>tooltips and row highlighting]
    end

    Service[app/service.py<br/>file I/O facade]

    subgraph Core[sicxe assembler core]
        Syntax[syntax.py<br/>source text → SourceLine]
        Layout[layout.py<br/>size, trial layout, R1 rearrangement]
        Engine[engine.py<br/>one-pass assembly and report]
        Tables[tables.py<br/>SYMTAB, LITTAB, pending references]
        Encoder[encoder.py<br/>formats 1–6 and data]
        Records[records.py<br/>H/T/E and relocation masks]
        Trace[trace.py<br/>snapshots and diagnostics rendering]
        Machine[machine.py<br/>opcodes, directives, limits]
        Data[data.py / operands.py<br/>constants and operand decoding]
    end

    Main --> Service
    Workbench --> Service
    Workbench --> Editor
    Workbench --> Widgets
    Workbench --> Theme
    Workbench --> Stepper
    Workbench --> Hover
    Stepper --> Widgets
    Stepper --> Theme
    Service --> Syntax
    Syntax --> Engine
    Engine --> Layout
    Engine --> Tables
    Engine --> Encoder
    Engine --> Records
    Engine --> Trace
    Encoder --> Tables
    Encoder --> Data
    Encoder --> Machine
```

`main.py`, `app/`, `sicxe/`, and `GUI/` are the complete implementation; the
working tree contains no legacy or third-party assembler code.

## 4. Assembly and data flow

```mermaid
flowchart TD
    Input[Text or UTF-8 source file]
    Parse[Parse physical lines<br/>preserve source line numbers]
    Rearrange[R1: trial layouts move safe labeled data<br/>keep valid format-3 PC-relative references]
    Start[Read START and initialize LOCCTR]
    Pass[One pass over rearranged statements]
    Define[Define a label before its statement<br/>find waiting references]
    Encode[Validate and encode instruction or directive]
    Emit[Append contiguous bytes to T records<br/>cut at 30 bytes, gaps, relocation items]
    Pending[Unresolved symbol or literal?<br/>emit dummy bytes and queue reference]
    Correct[At definition/pool placement:<br/>flush and emit correction records]
    Pool[LTORG / END: emit literal pool bytes<br/>then literal corrections]
    Finish[END: unresolved-symbol checks,<br/>entry point, H/T/E records]
    Report[AssemblyReport]
    Files[Write object, trace, rearranged source]
    Display[GUI metrics, tabs, tables, errors]

    Input --> Parse --> Rearrange --> Start --> Pass
    Pass --> Define --> Encode
    Encode -->|encodable bytes| Emit --> Pass
    Encode -->|unresolved reference| Pending --> Pass
    Define -->|queued references| Correct --> Pass
    Pass -->|LTORG or END| Pool
    Pool --> Correct
    Pool --> Finish --> Report
    Report --> Files
    Report --> Display
```

### Detailed pass behavior

1. `parse_source` turns each nonblank, noncomment physical line into a
   `SourceLine`. Original line numbers remain attached for diagnostics.
2. `rearrange` builds preliminary layouts to decide which labeled data
   definitions can move after `START` without invalidating a format-3
   PC-relative reference. This planning is separate from the real assembly
   pass.
3. `assemble_lines` initializes `LOCCTR`, the symbol and literal tables, and
   the text-record writer. It then visits the rearranged statements in order.
4. A label is declared before its statement is encoded. If that label has
   pending forward references, the current text record is flushed and each
   reference is re-encoded into a correction record at its original address.
5. An unresolved reference creates a zero-filled placeholder and an ordered
   pending entry. `LTORG` and `END` place literals in first-use order, then
   produce corrections for their earlier references.
6. `END` reports undefined symbols, resolves the entry point, calculates the
   program length, closes text records, and finalizes the H/T/E object text.
7. The returned `AssemblyReport` carries source lines, layout decisions,
   symbols, literals, per-line snapshots, diagnostics, records, and rendered
   output strings.

### Outputs

| Output | Contents | Default location |
| --- | --- | --- |
| Object file | H record, produced T records, E record | `output/<name>_obj.txt` |
| Trace file | Rearrangement report and line-by-line state snapshots | `output/<name>_trace.txt` |
| Rearranged source | Source statements in R1 order | `output/<name>_rearranged.txt` |

The CLI defaults to `TESTFW_student` as the base name for `input/TESTFW.txt`.
Passing `-n TESTFW` writes the lecturer's `TESTFW_obj.txt`,
`TESTFW_trace.txt`, and `TESTFW_rearranged.txt` instead. The GUI keeps assembly
results in memory until the user chooses Export.

## 5. GUI responsiveness and interaction flow

```mermaid
sequenceDiagram
    actor User
    participant Editor as CodeEditor
    participant UI as Workbench (Tk main thread)
    participant Worker as Assembly worker
    participant Core as AssemblerService / sicxe

    User->>Editor: edit source
    Editor-->>UI: changed callback
    UI->>UI: debounce live assembly (420 ms)
    UI->>UI: increment job sequence; mark busy
    UI->>Worker: start daemon worker with immutable text snapshot
    Worker->>Core: assemble_text(text, hint)
    Core-->>Worker: AssemblyReport
    Worker-->>UI: enqueue (sequence, report, elapsed time, text)
    UI->>UI: poll queue every 50 ms
    UI->>UI: discard stale sequence results
    UI->>Editor: mark error lines
    UI->>UI: update metrics, tables, tabs and status
```

The sequence number prevents an older, slower assembly from replacing the
result for newer source text. The Tk widgets are updated by the main thread;
the worker only computes and enqueues results. Live assembly is debounced so
typing does not start a full job on every keystroke.

## 6. Security and privacy

### Controls present in this codebase

| Area | Implemented behavior | Security value / limit |
| --- | --- | --- |
| Dependencies | Python standard library; no runtime package installer needed | Reduces third-party runtime and supply-chain surface; does not remove Python/OS risks. |
| Execution | Source is parsed and encoded; no `eval`, `exec`, shell command, or object-code execution in the assembly path | Assembly input does not become Python code or get executed as a program. |
| Network | Assembler, GUI, and service contain no network client/server path | Source and reports stay local during normal use; GitHub publishing is a separate user action. |
| File input | GUI file picker and CLI path select the source; files are read as text | No macro include/import mechanism is implemented. CLI can still read any path available to the launching user. |
| Output | Generated files are plain UTF-8 text in a selected/default directory | No database or external transmission; output files can overwrite same-named files. |
| GUI threading | Assembly uses a worker thread and sends results through a queue | Keeps UI responsive and avoids updating Tk widgets from the worker. This is reliability, not an isolation boundary. |
| Diagnostics | Invalid statements create diagnostics rather than executing | Input validation is for assembly correctness; it is not a sandbox for hostile or extremely large input. |
| Repository visibility | Repository is currently public | Anyone can read, clone, fork, and redistribute repository contents. Do not commit secrets or private source data. |

### Trust boundaries and flow

```mermaid
flowchart LR
    UserInput[User-controlled source and paths]
    Parser[Parser and validators]
    Core[In-process assembler]
    Disk[(Local files and output directory)]
    PublicGitHub[Public GitHub repository]

    UserInput -->|untrusted text| Parser --> Core
    Core -->|generated plain text| Disk
    UserInput -. no execution .-> Core
    Disk -->|only when committed and pushed| PublicGitHub
```

The parser/compiler boundary validates syntax and sizes but does not impose a
maximum source length, CPU time limit, memory limit, or output quota. A very
large or adversarial input may consume local resources. The program uses the
permissions of the current Windows user; there is no process sandbox, access
control layer, authentication, or encryption layer in the application.

### Security properties not implemented

- No authentication, user roles, authorization checks, or multi-user service.
- No server-side isolation, sandbox, antivirus scan, or resource quotas.
- No encrypted local storage; file confidentiality and access depend on Windows
  account and disk protections.
- No atomic multi-file output transaction or automatic backup before replacing
  existing outputs.
- No secrets scanner or repository policy; the current public repository makes
  every committed file and its history public.
- No automated dependency audit or signed release pipeline is included.

The generated object records are text output only. Loading or executing them in
another emulator is outside this application's security boundary.

## 7. What is different about this design

- It is a **one-pass assembler** after R1 rearrangement, not the conventional
  two-pass assembler pipeline.
- It handles forward references with dummy fields and later correction T
  records, rather than waiting to generate all code in a second pass.
- It supports the assignment's modified formats 5 and 6 in addition to formats
  1–4, with explicit relocation masks.
- It has both CLI and GUI front ends over one shared core, so encoding behavior
  is not duplicated in the UI.
- The preliminary layout exists only to decide safe rearrangement; the actual
  encoding pass remains one pass.

## 8. Main code map

| File | Responsibility |
| --- | --- |
| `main.py` | CLI options and GUI startup |
| `app/service.py` | File reading/writing facade shared by front ends |
| `sicxe/syntax.py` | Source parsing and line model |
| `sicxe/layout.py` | Statement sizing, trial layout, source rearrangement |
| `sicxe/engine.py` | Pass state, forward-reference handling, report assembly |
| `sicxe/tables.py` | Symbols, literals, pending reference lists |
| `sicxe/encoder.py` | Instruction and data encoding |
| `sicxe/records.py` | H/T/E records, text cutting, relocation masks |
| `sicxe/trace.py` | Diagnostics and trace rendering |
| `GUI/workbench.py` | GUI layout, live assembly lifecycle, output display/export |
| `GUI/editor.py` | Source editor, highlighting, error navigation |
| `GUI/widgets.py` / `GUI/theme.py` | Reusable GUI widgets and appearance |
| `GUI/stepper.py` | Step-by-step R7 viewer window and playback controls |
| `GUI/step_model.py` | Tkinter-free trace explanations and record classification |
| `GUI/hover.py` | Tooltips, pointer cursors and tree-row highlighting |

