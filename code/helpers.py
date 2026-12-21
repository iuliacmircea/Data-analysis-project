"""Shared code for the analysis notebooks (Requirement 4.9).

Origin: first draft written with Claude (Anthropic).
"""

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent   # the repository folder
DATA = ROOT / "data"
FIGURES = ROOT / "figures"
SYMBOLS = ["BTCUSDT", "ETHUSDT"]


def load_daily():
    """Daily measures from stage 3: one row per coin per UTC day."""
    return pd.read_csv(DATA / "processed" / "rv_daily.csv", parse_dates=["date"])


def wide(daily, column):
    """One column per coin, one row per day, e.g. wide(daily, "rv")."""
    return daily.pivot(index="date", columns="symbol", values=column)


def load_events():
    """Event calendar from stage 2, with the UTC day as a date."""
    return pd.read_csv(DATA / "events" / "events_utc.csv", parse_dates=["date_utc"])


def event_days(events):
    """UTC days of each event group, as {group name: dates}."""
    fomc = events["event_type"] == "FOMC"
    groups = {
        "FOMC (scheduled)": events[fomc & events["scheduled"]],
        "FOMC (emergency)": events[fomc & ~events["scheduled"]],
        "CPI": events[events["event_type"] == "CPI"],
        "Crypto shocks": events[events["event_type"] == "CRYPTO"],
    }
    return {name: pd.DatetimeIndex(g["date_utc"].unique()) for name, g in groups.items()}
