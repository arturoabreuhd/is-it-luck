# AGENTS.md

Instructions for any coding agent (Claude Code, Codex, Gemini, Cursor, ...) working with this repo,
either to **use** the tool on a user's backtest or to **change** the tool.

## Using it on a backtest

The full procedure is in [`skills/is-it-luck/SKILL.md`](skills/is-it-luck/SKILL.md). Short version:

```bash
python3 skills/is-it-luck/scripts/is_it_luck.py path/to/backtest.csv --trials N [--json]
```

- Python 3.9+, standard library only. Nothing to install.
- `--trials N` = every variant the user tried before choosing this one. Ask for it. If unknown,
  state an estimate; never silently assume 1.
- Explain the verdict in plain words with the report's numbers. The verdict says whether the result
  cleared a bar for N tries; it is not a probability of luck. Clearing it is necessary, not sufficient.
- Not investment advice: do not tell the user to trade or not trade.

## Changing the tool

- Code: `skills/is-it-luck/scripts/isitluck/` (`stats.py`, `pbo.py`, `loader.py`, `battery.py`, `cli.py`).
  It lives inside the skill folder so the skill works when copied on its own; `pyproject.toml`
  packages the same folder.
- Tests: `python3 -m pytest -q tests` (or `uv run --no-project --with pytest python -m pytest -q tests`).
  They must pass on Python 3.9.
- Calibration: `python3 benchmarks/calibration.py 400 200` (about an hour) simulates zero-edge and real-edge
  worlds and counts verdicts. Re-run it after any change to a check or to the verdict rules, and
  update the table in the README.
- `THRESHOLDS` in `battery.py` are part of the method. Do not tune them to make an example pass.
  A change is a new version, with the reason in `CHANGELOG.md` and a fresh calibration run.
- Keep it dependency-free. Keep examples synthetic (`examples/make_examples.py`, seeded).
- Never add real trading rules, account data or anyone's live strategy to code, tests or examples.
