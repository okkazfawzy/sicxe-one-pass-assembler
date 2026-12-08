"""One-Pass SIC/XE Assembler - command line and desktop entry point.

Examples
--------
Assemble the sample program and write the three deliverables::

    python main.py input/TESTFW.txt

Assemble another file into a chosen folder and base name::

    python main.py input/TEST_CUSTOM.txt -o output -n demo

Print the object program or the trace as well::

    python main.py input/TEST_CUSTOM.txt --print-object --print-trace

Start the step-by-step studio (open, edit, step through, export)::

    python main.py --gui
    python main.py input/TESTFW.txt --gui
    python main.py --step
    python main.py input/TESTFW.txt --step

The classic workbench is still available with ``--workbench``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.service import (
    DEFAULT_OUTPUT_DIR,
    PROJECT_ROOT,
    AssemblerService,
    base_name_for,
)

DEFAULT_SOURCE = PROJECT_ROOT / "input" / "TESTFW.txt"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sicxe-asm",
        description="One-pass SIC/XE assembler (R1-R8).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "source",
        nargs="?",
        default=str(DEFAULT_SOURCE),
        help=f"assembly source file (default: {DEFAULT_SOURCE})",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help=f"folder for the generated files (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "-n",
        "--name",
        default=None,
        help="base name for the outputs (default: <source>_student)",
    )
    parser.add_argument(
        "--print-trace",
        action="store_true",
        help="also print the trace file to standard output",
    )
    parser.add_argument(
        "--print-object",
        action="store_true",
        help="also print the object program to standard output",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="open the step-by-step studio instead of assembling from the console",
    )
    parser.add_argument(
        "--workbench",
        action="store_true",
        help="open the classic assemble-and-inspect workbench",
    )
    parser.add_argument(
        "--step",
        action="store_true",
        help="open the step-by-step trace viewer instead of assembling from the console",
    )
    return parser


def run_cli(args: argparse.Namespace) -> int:
    source = Path(args.source)
    if not source.is_file():
        print(f"error: source file not found: {source}", file=sys.stderr)
        print(
            "hint: put TESTFW.txt in input/ or pass a path to another source file",
            file=sys.stderr,
        )
        return 2

    service = AssemblerService()
    report, files = service.assemble_and_write(
        source, args.output_dir, args.name or base_name_for(source)
    )

    print(f"program      : {report.program_name}")
    print(f"start        : {report.start_address:06X}")
    print(f"length       : {report.program_length:06X} bytes")
    print(f"entry point  : {report.entry_point:06X}")
    print(
        "status       : "
        + ("OK" if report.ok else f"{report.error_count} problem(s)")
    )
    print()
    for path in files.as_list():
        print(f"wrote {path}")

    if report.errors:
        print()
        print("problems (R8):")
        for error in report.errors:
            print(f"  {error.render()}")

    if args.print_object:
        print()
        print(report.object_text, end="")
    if args.print_trace:
        print()
        print(report.trace_text, end="")

    return 0 if report.ok else 1


def _enable_dpi_awareness() -> None:
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    source = Path(args.source)
    if args.step or args.gui:
        _enable_dpi_awareness()
        from GUI.studio import launch_studio

        launch_studio(source if source.is_file() else None)
        return 0

    if args.workbench:
        _enable_dpi_awareness()
        from GUI.workbench import Workbench

        app = Workbench(initial_source=source if source.is_file() else None)
        app.mainloop()
        return 0

    return run_cli(args)


if __name__ == "__main__":
    raise SystemExit(main())
