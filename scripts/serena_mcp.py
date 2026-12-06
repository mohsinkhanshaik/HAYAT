"""Start the isolated Serena installation with its own language-server tools on PATH.

Run with data/tools/serena/Scripts/python.exe, never HAYAT's Python environment.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def main() -> None:
    scripts = Path(sys.executable).resolve().parent
    os.environ["PATH"] = str(scripts) + os.pathsep + os.environ.get("PATH", "")
    from serena.cli import top_level

    top_level()


if __name__ == "__main__":
    main()
