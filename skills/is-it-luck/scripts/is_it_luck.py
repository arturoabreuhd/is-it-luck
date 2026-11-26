#!/usr/bin/env python3
"""Run is-it-luck straight from the skill folder, no install needed.

    python3 is_it_luck.py backtest.csv --trials 40
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from isitluck.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
