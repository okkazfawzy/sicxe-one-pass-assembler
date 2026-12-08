"""Run the Tkinter front end directly.

Examples::

    python -m GUI                     # step-by-step studio with the sample
    python -m GUI input/TESTFW.txt    # studio with a file loaded
    python -m GUI --workbench         # the classic assemble-and-inspect workbench
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m GUI")
    parser.add_argument("source", nargs="?", help="SIC/XE source file")
    parser.add_argument("--step", action="store_true", help="open the step-by-step studio (default)")
    parser.add_argument("--workbench", action="store_true", help="open the classic workbench instead")
    args = parser.parse_args(argv)

    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    source = Path(args.source) if args.source else None
    if not args.workbench:
        from .studio import launch_studio

        launch_studio(source)
        return 0

    from .workbench import Workbench

    app = Workbench(initial_source=source if source and source.is_file() else None)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
