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
- If it stops with `error:`, the message names the option that settles what the file left open. Pick
  it from what the user told you, or ask; do not pick one only to get past the error.
- Explain the verdict in plain words with the report's numbers. Only NOT DISTINGUISHABLE FROM LUCK is
  a strong answer. DID NOT FAIL THESE CHECKS means exactly that: read the report's "Not tested" list
  to the user. No verdict is a probability of luck.
- Not investment advice: do not tell the user to trade or not trade.

## Changing the tool

- Code: `skills/is-it-luck/scripts/isitluck/` (`stats.py`, `pbo.py`, `loader.py`, `battery.py`, `cli.py`).
  It lives inside the skill folder so the skill works when copied on its own; `pyproject.toml`
  packages the same folder.
- `bash check.sh` runs the tests (they must pass on Python 3.9), checks the generated parts of the
  README and `ATTACKS.md`, regenerates the examples, and installs from a clean clone with the README's
  commands. It must pass before a commit.
- `tests/test_claims.py` holds one test per universal sentence (never, always, every, only, refuses,
  stops) of README.md, SKILL.md and ATTACKS.md, run on generated files. A new such sentence needs an
  entry there, or the suite fails.
- Calibration: `python3 benchmarks/calibration.py 400 200` (a few minutes on 8+ cores) simulates
  zero-edge and real-edge worlds and writes `benchmarks/calibration-result.json`. Re-run it after any
  change to a check, the reader or the verdict rules, then `python3 tools/render_docs.py`. Never type
  a rate into the README by hand.
- New attacks go in `benchmarks/attacks.py` with their calibration rows and tests.
- `THRESHOLDS` in `battery.py` are part of the method. Do not tune them to make an example pass.
  A change is a new version, with the reason in `CHANGELOG.md` and a fresh calibration run.
- Keep it dependency-free. Keep examples synthetic (`examples/make_examples.py`, seeded).
- Never add real trading rules, account data or anyone's live strategy to code, tests or examples.
