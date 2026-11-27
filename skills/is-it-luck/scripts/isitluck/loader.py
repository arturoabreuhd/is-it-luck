"""Read a backtest CSV into a series of periods (or a matrix of variant series).

THE READING RULE. tools/render_docs.py copies it into the README word for word.

The tool reads a file only when the file settles these things by itself, or an option settles them:

1. **Which column holds the results**: `--value-col`; else the single numeric column of the file
   (date, row-index and cumulative-total columns aside). Two or more numeric columns stop the run.
   A column named like a result whose values cannot be read as numbers stops the run, and so does a
   picked column named like a benchmark or a position (size, quantity, signal). With `--kind wide`,
   each numeric column is a variant you tried, and a column named like a benchmark stops the run
   unless `--strategy` names your variant.
2. **What one row is**: an equity level if the column is named like equity (`equity`, `balance`,
   `nav`...) or `--kind equity`; a trade if a `Type` column marks exits or `--kind trades`; otherwise
   one period's return or P&L. Repeated dates outside a trade export stop the run. In a `Type`
   column, rows typed exactly as a cash movement (balance, deposit, withdrawal, transfer) are
   dropped; any other cell that reads like a cash movement (deposit, transfer, funding, credit,
   bonus, interest...) stops the run.
3. **Dates and numbers**: when several columns hold dates, the one named like an exit is used, and
   the run stops if that is not clear. The order of `a/b/yyyy` dates is decided once for the whole
   column; dates with a two-digit year always need `--date-format`. The decimal style is decided once
   per column (`0,5` and `1.234,5` are decimal commas; currency signs and codes, apostrophes and
   narrow spaces are dropped); a column that reads both ways, such as `1,250` or `1.250`, stops the
   run unless `--decimal` settles it.
4. **The spacing of the rows**: daily, weekly (a median gap of 5 to 9 days), monthly (26 to 35),
   quarterly (85 to 95) or yearly (355 to 370), from the dates; any other spacing stops the run;
   `--periods-per-year` when there is no date column.

When one of them is not settled, the run stops with a one-line error that names the option that
settles it. Nothing is guessed. Then the result column must look like results per period: a column
that wanders like a level (a price, an equity curve or a running total) or, outside trade lists,
holds 10 distinct values or fewer (a position or signal, such as -1/0/1 or 0/100) is refused by
``battery.py``. That last check is statistical; the rows
"running total", "price column" and "position column" of the calibration give its rates.

Sharpe, t-stats and signs do not change if every value is multiplied by the same
constant, so P&L in currency works as long as position size is constant.
"""
from __future__ import annotations

import csv
import datetime as dt
import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

DATE_EXACT = ["date", "datetime", "date/time", "date time", "time", "timestamp", "day",
              "exit_time", "exit time", "exit_date", "exit date", "close_time", "close time",
              "close_date", "closed_at", "close date", "close datetime", "exit datetime"]
VALUE_EXACT = ["return", "returns", "ret", "daily_return", "daily return", "strategy_return",
               "pnl", "p&l", "net_pnl", "net pnl", "net p&l", "profit", "net profit",
               "net_profit", "profit usd", "net p&l usd", "pl", "r"]
VALUE_HINTS = ["return", "pnl", "p&l", "profit"]
VALUE_EXCLUDE = ["cum", "run-up", "runup", "drawdown", "max ", "mae", "mfe", "price", "commission"]
EQUITY_NAMES = ["equity", "balance", "nav", "account_value", "account value",
                "portfolio_value", "portfolio value", "equity_curve"]
DATE_FORMATS = ("auto", "ymd", "mdy", "dmy")
MIN_AUTO_PICK = 10  # a variants file with fewer columns needs --strategy
CUMULATIVE = re.compile(r"(?i)cum|running|accum|acumulad|kumul")
BENCHMARK = re.compile(r"(?i)bench|buy.?(and.?)?hold|\bspy|index|[ií]ndice|market|mercado|referencia|\bb&h\b|"
                       r"\bhodl\b|s&?p.?500|\bqqq\b|nasdaq|\bbtc|passive|pasiv|\bibex\b|\bdax\b|\bmsci\b|"
                       r"\betf\b|asset|underlying|subyacente")
STRATEGY = re.compile(r"(?i)strat|estrateg|system|sistema")
COSTS = re.compile(r"(?i)commission|comisi|\bfees?\b|swap|funding|\btax|taxes|slippage")
PRICES = {"open", "high", "low", "close", "adj close", "adj_close", "price", "last"}
CASH_TYPES = {"balance", "deposit", "withdraw", "withdrawal", "transfer", "depósito", "deposito", "retiro",
              "saldo", "dépôt", "einzahlung", "auszahlung"}
AMBIGUOUS_TYPES = {"credit", "bonus", "funding", "adjustment", "correction"}
EXIT_WORDS = re.compile(r"(?i)exit|clos|ausstieg|salida|cierre|sortie")
ENTRY_WORDS = re.compile(r"(?i)entry|entrada|open|einstieg|apertura|entr[ée]e")
CASH_WORDS = re.compile(r"(?i)deposit|withdraw|transfer|einzahl|auszahl|dep[oó]sit|retiro|retrait|\bcash\b|bonus|"
                        r"funding|\bbalance\b|saldo|\bcredit\b(?!\s*spread)|adjustment|correction|dividend|interest")
POSITION = re.compile(r"(?i)position|posici|signal|se[ñn]al|\bqty\b|quantity|cantidad|\bsize\b|lots?\b|contracts?|"
                      r"weight|exposure|shares|units|volume")
DATEISH = re.compile(r"(?i)date|time|fecha|datum|\bday\b|\bdia\b|\btag\b|jour")
EXITISH = re.compile(r"(?i)exit|clos|sell|salida|cierre|venta|\bend|fin\b|ausstieg|verkauf|sortie")


class LoadError(ValueError):
    pass


@dataclass
class Series:
    values: List[float]
    dates: Optional[List[dt.date]]
    label: str
    kind: str
    periods_per_year: float
    notes: List[str] = field(default_factory=list)
    # Present only for wide files: every variant aligned on the same rows.
    variants: Optional[Dict[str, List[float]]] = None
    unit: str = "day"            # what one row is: day, week, month, quarter, year, period
    named_pick: bool = False     # True when the user chose the variant with --strategy
    trades_per_period: Optional[List[int]] = None   # trade lists only: trades that closed on each row

    @property
    def n_trades(self) -> Optional[int]:
        return sum(self.trades_per_period) if self.trades_per_period is not None else None


def _show(cols: Sequence[str], k: int = 8) -> str:
    cols = list(cols)
    return ", ".join(repr(c) for c in cols[:k]) + (f" ... ({len(cols)} columns)" if len(cols) > k else "")


def _norm(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lower())


_THOUSANDS = re.compile(r"^[-+(]?\$?\d{1,3}(,\d{3})+(\.\d+)?\)?%?$")
_DEC_COMMA = re.compile(r"^[-+(]?\$?\d+,\d+([eE][-+]?\d+)?\)?%?$")
_EU = re.compile(r"^[-+(]?\$?\d{1,3}(\.\d{3})+(,\d+)?\)?%?$")
_NUMERICISH = re.compile(r"^[-(]?[\d.,]+([eE][-+]?\d+)?\)?%?$")
DECIMALS = ("auto", "point", "comma")


_UNITS = re.compile(r"(?i)^\s*(usd|eur|gbp|chf|jpy|mxn|cad|aud|usdt|btc)\s*|\s*(usd|eur|gbp|chf|jpy|mxn|cad|aud|usdt|btc)\s*$")


def _strip_units(t: str) -> str:
    """Drop currency signs and codes, apostrophe and narrow-space thousands, and a leading '+'."""
    t = _UNITS.sub("", t.strip()).replace("\u2212", "-")
    t = re.sub(r"[$€£¥₹'’\u00a0\u202f\u2009 ]", "", t)
    return t[1:] if t.startswith("+") else t


def detect_decimal_style(texts: Sequence[str]) -> str:
    """'point' (1,234.5 or 0.5), 'comma' (0,5 or 1.234,5), or 'unclear'.

    'unclear' when a column could be read both ways (every comma value has exactly three digits
    after it and no value has a '.', e.g. 1,250) or matches neither style."""
    clean = [_strip_units(t) for t in texts]
    clean = [t for t in clean if t]
    with_comma = [t for t in clean if "," in t]
    if not with_comma:
        dotted = [t for t in clean if "." in t]
        if any(re.match(r"^[-(]?\d{1,3}(\.\d{3}){2,}\)?%?$", t) for t in dotted):
            return "comma"                                    # 1.234.567: dots group thousands
        if dotted and all(re.match(r"^[-(]?[1-9]\d{0,2}\.\d{3}\)?%?$", t) for t in dotted):
            return "unclear"                                  # 1.234 is 1234 or 1.234
        return "point"
    lead0 = any(re.match(r"^[-+(]?\$?0,", t) for t in with_comma)
    thousands = not lead0 and all(_THOUSANDS.match(t) for t in with_comma)
    decimal = not any("." in t for t in clean) and all(_DEC_COMMA.match(t) for t in with_comma)
    eu = all(_EU.match(t) or _DEC_COMMA.match(t) for t in with_comma) and \
        all(_EU.match(t) for t in clean if "." in t)
    if thousands and decimal:
        return "unclear"
    if thousands:
        return "point"
    if decimal or eu:
        return "comma"
    return "unclear"


def parse_number(text: str, decimal: str = "point") -> Optional[float]:
    s = _strip_units(text).replace("%", "")
    s = s.replace(".", "").replace(",", ".") if decimal == "comma" else s.replace(",", "")
    if s in ("", "-", "nan", "NaN", "null", "None", "NA", "N/A"):
        return None
    if s.startswith("(") and s.endswith(")"):  # accounting negative
        s = "-" + s[1:-1]
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


_SLASH = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})(?!\d)")
_ISO = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})")
_COMPACT = re.compile(r"(\d{4})(\d{2})(\d{2})(?:[ T]|$)")
SUPPORTED_DATES = ("YYYY-MM-DD (time optional), YYYYMMDD, DD/MM/YYYY or MM/DD/YYYY (also with '.' or '-', "
                   "and 2-digit years), or epoch seconds/milliseconds")


def _year(y: int) -> int:
    return y if y >= 100 else (2000 + y if y < 70 else 1900 + y)


def detect_date_format(texts: Sequence[str]) -> str:
    """Decide once, for the whole column, how ambiguous a/b/yyyy dates are ordered.

    Returns 'ymd' if dates start with the year, 'dmy' if some first field is > 12,
    'mdy' if some second field is > 12. Raises LoadError if both happen or if no
    row settles it.
    """
    first_big = second_big = slashed = False
    for t in texts:
        m = _SLASH.match(t.strip())
        if not m:
            continue
        if len(m.group(3)) == 2:
            raise LoadError(f"Dates like '{t.strip()}' have a two-digit year, so they could be year-month-day, "
                            "day-month-year or month-day-year. Pass --date-format ymd, dmy or mdy.")
        slashed = True
        a, b = int(m.group(1)), int(m.group(2))
        first_big |= a > 12
        second_big |= b > 12
    if not slashed:
        return "ymd"
    if first_big and second_big:
        raise LoadError("The date column mixes day/month and month/day orders. Fix the file or pass --date-format.")
    if first_big:
        return "dmy"
    if second_big:
        return "mdy"
    raise LoadError("Dates like 03/04/2024 are ambiguous (day/month or month/day?) and no row settles it. "
                    "Pass --date-format dmy or --date-format mdy.")


def parse_date(text: str, fmt: str = "auto") -> Optional[dt.date]:
    """Parse one date. With fmt='auto', a/b/yyyy is read month-first; use
    ``detect_date_format`` on the whole column to decide instead."""
    s = text.strip()
    if not s:
        return None
    if re.fullmatch(r"\d{9,13}(\.\d+)?", s) and not _COMPACT.match(s):  # epoch seconds or milliseconds
        v = float(s)
        if v > 1e11:
            v /= 1000.0
        return dt.datetime.fromtimestamp(v, tz=dt.timezone.utc).date()
    m = _ISO.match(s) or _COMPACT.match(s)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = _SLASH.match(s)
    if m and fmt == "ymd" and len(m.group(3)) == 2:        # yy-mm-dd
        try:
            return dt.date(_year(int(m.group(1))), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), _year(int(m.group(3)))
        mo, d = (b, a) if fmt == "dmy" else (a, b)
        try:
            return dt.date(y, mo, d)
        except ValueError:
            return None
    return None


def _looks_like_date(text: str) -> bool:
    t = text.strip()
    return bool(_ISO.match(t) or _SLASH.match(t) or re.fullmatch(r"(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])", t))


def _date_column_by_content(rows, headers) -> Optional[str]:
    """The date-like column; with several (entry and exit), the one named like an exit, else the last."""
    sample = rows[:50]
    found = []
    for h in headers:
        if not h:
            continue
        vals = [str(r.get(h) or "") for r in sample]
        if vals and sum(_looks_like_date(v) for v in vals) >= 0.8 * len(vals):
            found.append(h)
    if not found:
        return None
    for h in found:
        if re.search(r"(?i)exit|salida|close|cierre|sortie|ausstieg|fin\b|end", h):
            return h
    return found[-1]


def _is_index_column(name: Optional[str], values: Sequence[str]) -> bool:
    """An unnamed column, or one holding 0, 1, 2, ... (a saved row index)."""
    n = _norm(name or "")
    if n in ("", "index", "unnamed: 0", "#", "row", "trade #", "trade") or n.startswith("unnamed:"):
        return True
    try:
        ints = [int(float(v)) for v in values]
        return len(ints) > 2 and all(b - a == 1 for a, b in zip(ints, ints[1:])) and \
            all(float(v) == int(float(v)) for v in values)
    except (ValueError, OverflowError):
        return False


def _find_column(headers: Sequence[str], exact: Sequence[str], hints: Sequence[str] = (),
                 exclude: Sequence[str] = ()) -> Optional[str]:
    normed = {h: _norm(h) for h in headers}
    for want in exact:
        for h, n in normed.items():
            if n == want:
                return h
    for hint in hints:
        for h, n in normed.items():
            if hint in n and not any(x in n for x in exclude):
                return h
    return None


FREQUENCIES = [  # (min and max median gap in days, periods per year, unit); other gaps stop the run
    (0, 1.5, None, "day"),
    (5, 9, 52.0, "week"),
    (26, 35, 12.0, "month"),
    (85, 95, 4.0, "quarter"),
    (355, 370, 1.0, "year"),
]


def _irregular(dates: List[dt.date]) -> bool:
    gaps = sorted((b - a).days for a, b in zip(dates, dates[1:]) if (b - a).days > 0)
    if len(gaps) < 10:
        return False
    med = gaps[len(gaps) // 2]
    if med <= 1:
        return False
    near = sum(1 for g in gaps if abs(g - med) <= max(1, 0.25 * med))
    return near < 0.8 * len(gaps)


def infer_frequency(dates: List[dt.date], notes: List[str]) -> Tuple[float, str]:
    """Periods per year and unit name, from the median gap between consecutive dates.
    Raises LoadError when the spacing is not one of the regular frequencies."""
    gaps = sorted((b - a).days for a, b in zip(dates, dates[1:]) if (b - a).days > 0)
    if not gaps:
        raise LoadError("Every row has the same date, so the spacing of the rows is unknown.")
    med = gaps[len(gaps) // 2]
    band = next((f for f in FREQUENCIES if f[0] <= med <= f[1]), None)
    if _irregular(dates) or band is None:
        raise LoadError(f"The dates are irregular (median gap {med} days, no steady daily, weekly or monthly "
                        "spacing). If each row is a trade, pass --kind trades. If each row is a period's "
                        "return, pass --kind returns --periods-per-year N.")
    for lo, hi, ppy, unit in FREQUENCIES:
        if lo <= med <= hi:
            if ppy is None:
                ppy = 365.0 if any(d.weekday() >= 5 for d in dates) else 252.0
                notes.append("Daily rows " + ("with weekends: 365 periods per year." if ppy == 365.0 else
                             "without weekends: 252 periods per year. For a market that trades every day, "
                             "pass --periods-per-year 365."))
            else:
                notes.append(f"Rows are {unit}ly (median gap {med} days): {ppy:g} periods per year.")
            return ppy, unit
    raise AssertionError("unreachable")


def _fill_days(by_day: Dict[dt.date, float], weekends: bool) -> Tuple[List[dt.date], List[float]]:
    start, end = min(by_day), max(by_day)
    dates, vals = [], []
    d = start
    while d <= end:
        if weekends or d.weekday() < 5:
            dates.append(d)
            vals.append(by_day.get(d, 0.0))
        d += dt.timedelta(days=1)
    return dates, vals


def _read_rows(path: str):
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            text = fh.read()
    except UnicodeDecodeError:
        raise LoadError(f"{path}: not a UTF-8 text file. Save it as CSV (UTF-8) and try again.") from None
    if "\x00" in text:
        raise LoadError(f"{path}: not a text CSV file (it contains NUL bytes).")
    try:
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        lines = text.splitlines(True)
        header = next(csv.reader(lines, dialect=dialect), [])
        rows = list(csv.DictReader(lines, dialect=dialect))
    except csv.Error as exc:
        raise LoadError(f"{path}: not a readable CSV file ({exc}).") from None
    return header, rows


def load_csv(path: str, kind: str = "auto", date_col: Optional[str] = None,
             value_col: Optional[str] = None, strategy: Optional[str] = None,
             periods_per_year: Optional[float] = None, date_format: str = "auto",
             equity_as_pnl: bool = False, decimal: str = "auto") -> Series:
    if decimal not in DECIMALS:
        raise LoadError(f"--decimal must be one of {DECIMALS}.")
    if date_format not in DATE_FORMATS:
        raise LoadError(f"--date-format must be one of {DATE_FORMATS}.")
    if kind not in ("auto", "returns", "trades", "equity", "wide"):
        raise LoadError("--kind must be auto, returns, trades, equity or wide.")
    if strategy and kind != "wide":
        raise LoadError("--strategy only applies to a file of variants (--kind wide). To choose a column, "
                        "use --value-col.")
    header, rows = _read_rows(path)
    if not rows:
        raise LoadError(f"{path}: no data rows.")
    named = [h.strip() for h in header if h and h.strip()]
    dups = sorted({h for h in named if named.count(h) > 1})
    if dups:
        raise LoadError(f"Duplicate column names {dups}: rename them so each column can be told apart.")
    headers = [h for h in rows[0].keys() if h is not None]
    for h in (date_col, value_col):
        if h and h not in headers:
            raise LoadError(f"Column '{h}' is not in the file (columns: {_show(headers)}).")
    notes: List[str] = []

    # Trade-list exports: drop cash movements, keep only exit rows.
    type_col = _find_column(headers, ["type"])
    exact_cash = set()
    if type_col:
        exact_cash = {i for i, r in enumerate(rows) if str(r.get(type_col) or "").strip().lower() in CASH_TYPES}
    # Any other cell that reads like a cash movement or a non-trading item stops the run.
    for h in headers:
        hit = next((str(r.get(h)) for i, r in enumerate(rows) if i not in exact_cash and r.get(h)
                    and CASH_WORDS.search(str(r.get(h))) and parse_number(str(r.get(h))) is None), None)
        if hit:
            raise LoadError(f"Column '{h}' has rows like '{hit.strip()[:40]}', which may be a cash movement (deposit, "
                            "withdrawal, transfer, funding, credit, bonus, interest...) rather than a trading result. "
                            "Remove those rows from the file, or retype them as the trade they belong to.")
    trade_export = False
    if type_col:
        types = [str(r.get(type_col) or "").strip().lower() for r in rows]
        cash = [r for r, t in zip(rows, types) if t in CASH_TYPES]
        if cash:
            notes.append(f"Dropped {len(cash)} rows whose '{type_col}' is a cash movement (balance, deposit, "
                         "withdrawal, transfer): they are not trading results.")
            rows = [r for r, t in zip(rows, types) if t not in CASH_TYPES]
            types = [t for t in types if t not in CASH_TYPES]
        exits = [r for r, t in zip(rows, types) if EXIT_WORDS.search(t)]
        entries = [t for t in types if ENTRY_WORDS.search(t)]
        if entries and not exits:
            raise LoadError(f"Column '{type_col}' marks entry rows but no row reads as an exit (exit, close). "
                            "Keep one row per trade, with its exit date and P&L.")
        if exits:
            notes.append(f"Kept {len(exits)} exit rows from the '{type_col}' column (entry rows ignored).")
            rows = exits
            trade_export = True
            if kind == "auto":
                kind = "trades"
        if not rows:
            raise LoadError(f"{path}: no rows left after dropping cash movements.")

    lowered = {_norm(h) for h in headers}
    has_result_name = bool(value_col) or any(any(k in n for k in VALUE_HINTS + EQUITY_NAMES) for n in lowered)
    if not has_result_name and len(lowered & {"open", "high", "low", "close", "adj close", "volume", "price"}) >= 2:
        raise LoadError("This looks like a file of market prices (open/high/low/close), not the results of a "
                        "strategy. The checks need the strategy's returns, P&L, trades or equity curve. "
                        "If a column really holds strategy returns, pass --value-col.")

    # Rule 3: the date column and its order.
    dcol = date_col
    if not dcol:
        by_name = [h for h in headers if _norm(h) in DATE_EXACT or DATEISH.search(h)]
        named = [h for h in by_name if sum(_looks_like_date(str(r.get(h) or "")) or
                                         bool(re.fullmatch(r"\d{9,13}(\.\d+)?", str(r.get(h) or "").strip()))
                                         for r in rows[:50]) >= 0.8 * min(50, len(rows))]
        if len(named) > 1:
            exitish = [h for h in named if EXITISH.search(h)]
            if len(exitish) != 1:
                raise LoadError(f"Several date columns ({_show(named)}). Pass --date-col with the exit (closing) "
                                "date of each trade, or the date of each period.")
            dcol = exitish[0]
            notes.append(f"Used '{dcol}' as the date (the exit date among {_show(named)}).")
        elif named:
            dcol = named[0]
        elif by_name and _norm(by_name[0]) in DATE_EXACT:
            example = next((str(r.get(by_name[0])) for r in rows if r.get(by_name[0])), "")
            raise LoadError(f"Could not read the dates in column '{by_name[0]}' (e.g. '{example}'). Supported: "
                            f"{SUPPORTED_DATES}.")
    if not dcol:
        dcol = _date_column_by_content(rows, headers)
        if dcol:
            notes.append(f"Used column '{dcol}' as the date: its values read as dates.")
    fmt = date_format
    if dcol:
        if fmt == "auto":
            fmt = detect_date_format([str(r.get(dcol) or "") for r in rows])
        if fmt in ("dmy", "mdy"):
            notes.append(f"Dates read as {'day/month/year' if fmt == 'dmy' else 'month/day/year'} "
                         "for the whole column.")
    elif not periods_per_year:
        raise LoadError("No date column, so the spacing of the rows is unknown. Pass --date-col COL, or "
                        "--periods-per-year N (252 daily, 52 weekly, 12 monthly...).")

    dec: Dict[str, str] = {}
    for h in headers:
        if h == dcol:
            continue
        texts = [str(r.get(h) or "") for r in rows]
        dec[h] = decimal if decimal != "auto" else detect_decimal_style(texts)
        filled = [t.strip() for t in texts if t.strip()]
        if dec[h] == "unclear" and filled and sum(bool(_NUMERICISH.match(_strip_units(t))) for t in filled) \
                >= 0.8 * len(filled) and h != date_col:
            raise LoadError(f"Column '{h}' holds numbers whose decimal style is unclear (e.g. '{filled[0]}': is the "
                            "comma a decimal or a thousands separator?). Pass --decimal point or --decimal comma.")
    numeric_cols = []
    for h in headers:
        if h == dcol or dec.get(h) == "unclear":
            continue
        if h != value_col and _is_index_column(h, [str(r.get(h) or "").strip() for r in rows[:200]]):
            notes.append(f"Ignored column '{h}': it looks like a row number or index, not results.")
            continue
        vals = [_num(r, h, dec) for r in rows[:50]]
        if sum(v is not None for v in vals) >= max(1, int(0.8 * len(vals))):
            numeric_cols.append(h)

    if kind == "wide":
        if value_col:
            raise LoadError("--value-col and --kind wide do not go together: --kind wide reads every numeric "
                            "column as a variant; use --strategy to name the one you chose.")
        return _load_wide(rows, dcol, fmt, numeric_cols, strategy, notes, periods_per_year, dec)

    # Rule 1: the result column.
    vcol = value_col
    if not vcol:
        named_like = [h for h in headers if h != dcol and h not in numeric_cols and not CUMULATIVE.search(h) and (
            _norm(h) in VALUE_EXACT or _norm(h) in EQUITY_NAMES or any(k in _norm(h) for k in VALUE_HINTS))]
        unread = [h for h in named_like if any(re.search(r"\d", str(r.get(h) or "")) for r in rows[:50])]
        if unread:
            ex = next(str(r.get(unread[0])) for r in rows if re.search(r"\d", str(r.get(unread[0]) or "")))
            raise LoadError(f"Column '{unread[0]}' is named like a result but its values cannot be read as numbers "
                            f"(e.g. '{ex.strip()[:30]}'). Save it as plain numbers, or pass --value-col.")
        usable = [h for h in numeric_cols if not CUMULATIVE.search(h)]
        if len(usable) == 1:
            vcol = usable[0]
        elif not usable and numeric_cols:
            raise LoadError(f"Column '{numeric_cols[0]}' is named like a cumulative total. Give the result "
                            "of each period or trade (the differences of that column), not the running total.")
        elif not usable:
            raise LoadError(f"No numeric column found among {_show(headers)}.")
        else:
            raise LoadError(f"The file has {len(usable)} numeric columns ({_show(usable)}). The tool picks a column "
                            "by itself only when there is one. Pass --value-col with your strategy's result "
                            "column, or --kind wide if each column is a variant you tried.")
        if BENCHMARK.search(vcol):
            raise LoadError(f"Column '{vcol}' is named like a benchmark or the market, not a strategy. Pass "
                            "--value-col with your strategy's result column.")
        if POSITION.search(vcol):
            raise LoadError(f"Column '{vcol}' is named like a position, size or signal, not a result. Give the "
                            "strategy's returns or P&L, or pass --value-col to insist.")
        if _norm(vcol) in EQUITY_NAMES and kind == "auto":
            kind = "equity"
    if CUMULATIVE.search(vcol) and not value_col:
        raise LoadError(f"Column '{vcol}' is named like a cumulative total. Give the result of each period or "
                        "trade, not the running total.")
    if kind == "auto" and _norm(vcol) in EQUITY_NAMES:
        kind = "equity"
    ignored = [h for h in numeric_cols if h != vcol]
    if ignored:
        notes.append(f"Used column '{vcol}'; ignored the other numeric columns: "
                     f"{', '.join(repr(h) for h in ignored[:8])}{' ...' if len(ignored) > 8 else ''}.")
    dates, vals = _column(rows, dcol, fmt, vcol, notes, dec)

    if kind == "equity":
        if not equity_as_pnl and not all(v > 0 for v in vals):
            raise LoadError(f"Equity column '{vcol}' has values that are 0 or negative, so it cannot be turned "
                            "into percent returns. Pass --equity-as-pnl to use currency changes instead.")
        if equity_as_pnl:
            out = [vals[i] - vals[i - 1] for i in range(1, len(vals))]
            notes.append(f"Converted equity column '{vcol}' to currency changes (--equity-as-pnl). If the "
                         "account compounds, these overweight the later periods.")
        else:
            out = [vals[i] / vals[i - 1] - 1 for i in range(1, len(vals))]
            notes.append(f"Converted equity column '{vcol}' to period returns (e[t] / e[t-1] - 1).")
        dates = dates[1:] if dates else None
        if dates is not None and len(set(dates)) < len(dates):
            raise LoadError(f"Equity column '{vcol}' has repeated dates: one row per period is needed.")
        ppy, unit = _frequency(dates, periods_per_year, notes)
        return Series(out, dates, vcol, "equity", ppy, notes, unit=unit)

    repeats = dates is not None and len(set(dates)) < len(dates)
    if kind == "auto" and repeats and not trade_export:
        raise LoadError("Dates repeat, so the rows are not one per period. If each row is a trade, pass --kind "
                        "trades. If the rows hold several assets or strategies, give one series.")
    if kind == "trades" or (kind == "auto" and repeats):
        if dates is None:
            raise LoadError("A trade list needs a date column (the exit date of each trade).")
        by_day: Dict[dt.date, float] = {}
        count: Dict[dt.date, int] = {}
        for d, v in zip(dates, vals):
            by_day[d] = by_day.get(d, 0.0) + v
            count[d] = count.get(d, 0) + 1
        weekends = any(d.weekday() >= 5 for d in by_day)
        n_rows = len(vals)
        dates, vals = _fill_days(by_day, weekends)
        notes.append(f"Read as a trade list: {n_rows} rows summed by exit day; days without trades count as 0 "
                     f"({'all calendar days' if weekends else 'weekdays only'}).")
        if periods_per_year:
            ppy = periods_per_year
        else:
            ppy = 365.0 if weekends else 252.0
            if not weekends:
                notes.append("No trade closed on a weekend, so weekends were left out (252 per year). "
                             "For a market that trades every day, pass --periods-per-year 365.")
        return Series(vals, dates, vcol, "trades", ppy, notes, unit="day",
                      trades_per_period=[count.get(d, 0) for d in dates])

    if repeats:
        raise LoadError("Dates repeat, so the rows are not one per period. If each row is a trade, pass "
                        "--kind trades.")
    ppy, unit = _frequency(dates, periods_per_year, notes)
    return Series(vals, dates, vcol, "returns", ppy, notes, unit=unit)


def _frequency(dates, periods_per_year, notes) -> Tuple[float, str]:
    if periods_per_year:
        notes.append(f"Periods per year set to {periods_per_year:g} (--periods-per-year).")
        return periods_per_year, "period"
    return infer_frequency(dates, notes)


def _num(row, col, dec) -> Optional[float]:
    style = dec.get(col, "point")
    if style == "unclear":
        raise LoadError(f"Column '{col}' uses a comma that is neither a thousands separator nor a decimal "
                        "comma. Save the file with '.' as the decimal point.")
    return parse_number(str(row.get(col) or ""), style)


def _comma_note(cols, dec, notes):
    for c in cols:
        if dec.get(c) == "comma":
            notes.append(f"Column '{c}' read with a decimal comma (0,5 = 0.5).")


def _column(rows, dcol, fmt, vcol, notes, dec):
    dates: Optional[List[dt.date]] = [] if dcol else None
    vals: List[float] = []
    skipped = 0
    for r in rows:
        v = _num(r, vcol, dec)
        d = parse_date(str(r.get(dcol) or ""), fmt) if dcol else None
        if v is None or (dcol and d is None):
            skipped += 1
            continue
        vals.append(v)
        if dates is not None:
            dates.append(d)
    if skipped:
        notes.append(f"Skipped {skipped} rows with a missing or unreadable value/date.")
    if dates is not None:
        order = sorted(range(len(vals)), key=lambda i: dates[i])
        dates = [dates[i] for i in order]
        vals = [vals[i] for i in order]
    _comma_note([vcol], dec, notes)
    if dcol and len(vals) < 2:
        bad_dates = sum(1 for r in rows if parse_date(str(r.get(dcol) or ""), fmt) is None)
        if bad_dates >= len(rows) - 1:
            example = next((str(r.get(dcol)) for r in rows if r.get(dcol)), "")
            raise LoadError(f"Could not read the dates in column '{dcol}' (e.g. '{example}'). Supported: "
                            f"{SUPPORTED_DATES}.")
    if len(vals) < 2:
        raise LoadError(f"Only {len(vals)} usable rows in column '{vcol}': {skipped} rows had a value or "
                        "date that could not be read.")
    return dates, vals


def _load_wide(rows, dcol, fmt, numeric_cols, strategy, notes, periods_per_year, dec) -> Series:
    if len(numeric_cols) < 2:
        raise LoadError("A file of variants needs at least two numeric columns.")
    dates: Optional[List[dt.date]] = [] if dcol else None
    cols: Dict[str, List[float]] = {c: [] for c in numeric_cols}
    skipped = 0
    for r in rows:
        vals = [_num(r, c, dec) for c in numeric_cols]
        d = parse_date(str(r.get(dcol) or ""), fmt) if dcol else None
        if any(v is None for v in vals) or (dcol and d is None):
            skipped += 1
            continue
        for c, v in zip(numeric_cols, vals):
            cols[c].append(v)
        if dates is not None:
            dates.append(d)
    if skipped:
        notes.append(f"Skipped {skipped} rows where some variant had no value.")
    _comma_note(numeric_cols, dec, notes)
    n = len(next(iter(cols.values())))
    if n < 2:
        raise LoadError("Not enough complete rows in the variants file.")
    if dates is not None:
        order = sorted(range(n), key=lambda i: dates[i])
        dates = [dates[i] for i in order]
        cols = {c: [v[i] for i in order] for c, v in cols.items()}

    from .stats import sharpe
    notes.append(f"Read {len(cols)} numeric columns as variants you tried: {', '.join(list(cols)[:6])}"
                 f"{' ...' if len(cols) > 6 else ''}.")
    bench = [c for c in cols if BENCHMARK.search(c)]
    if bench and not strategy:
        raise LoadError(f"Column(s) {_show(bench)} look like a benchmark, not a variant you tried. Remove them "
                        "from the file of variants, or name your variant with --strategy.")
    if bench:
        notes.append(f"Column(s) {', '.join(repr(c) for c in bench)} look like a benchmark, not a variant you "
                     "tried. To test your strategy against it, pass your strategy minus the benchmark as a "
                     "single column.")
    if not strategy and len(cols) < MIN_AUTO_PICK:
        raise LoadError(
            f"This file has {len(cols)} variant columns ({_show(cols)}). With fewer than "
            f"{MIN_AUTO_PICK}, the tool will not choose one for you: pass --strategy COL to name the variant you "
            "chose. If a column is a benchmark rather than a variant, drop --kind wide and test your strategy "
            "column alone with --value-col.")
    if strategy:
        if strategy not in cols:
            raise LoadError(f"--strategy '{strategy}' is not one of the columns ({_show(cols)}).")
        pick = strategy
        notes.append(f"Testing the variant you named: '{pick}'.")
    else:
        pick = max(cols, key=lambda c: sharpe(cols[c]))
        notes.append(f"Testing '{pick}', the variant with the highest Sharpe of {len(cols)} "
                     "- exactly the pick-the-best step these tests correct for.")
    if dates is not None and len(set(dates)) < len(dates):
        raise LoadError("A file of variants needs one row per period; its dates repeat.")
    ppy, unit = _frequency(dates, periods_per_year, notes)
    return Series(cols[pick], dates, pick, "wide", ppy, notes, variants=cols, unit=unit,
                  named_pick=bool(strategy))
