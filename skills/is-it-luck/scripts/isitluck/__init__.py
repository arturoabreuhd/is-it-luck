"""is-it-luck: tell, in plain words, whether a backtest result is luck."""
from .battery import THRESHOLDS, run_battery
from .loader import LoadError, Series, load_csv

__version__ = "0.1.0"
__all__ = ["THRESHOLDS", "run_battery", "load_csv", "LoadError", "Series", "__version__"]
