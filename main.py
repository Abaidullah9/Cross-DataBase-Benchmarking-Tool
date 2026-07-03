#!/usr/bin/env python3
"""Entry point for the DB Benchmark Tool.

Run with no arguments for the interactive menu, or pass CLI flags for
scripted use — see `python main.py --help`.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from db_benchmark.cli import main  # noqa: E402

if __name__ == "__main__":
    main()
