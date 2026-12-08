"""Run the Tkinter front end directly.

Examples::

    python -m ui                     # workbench with the sample loaded
    python -m ui input/TESTFW.txt    # workbench with a file loaded
    python -m ui --step              # step-by-step trace viewer
    python -m ui input/TESTFW.txt --step
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ui")
    parser.add_argument("source", nargs="?", help="SIC/XE source file")
    parser.add_argument("--step", action="store_true", help="open the step-by-step viewer")
    args = parser.parse_args(argv)

    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    source = Path(args.source) if args.source else None
    if args.step:
        from .stepper import launch_stepper

        launch_stepper(source)
        return 0

    from .workbench import Workbench

    app = Workbench(initial_source=source if source and source.is_file() else None)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
