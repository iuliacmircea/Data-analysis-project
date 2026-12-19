"""
Stage 2 - build the event calendar.

Reads three hand-compiled tables in data/events/, checks them against rules
they must satisfy, converts every event from New York time to UTC, and writes
one combined calendar: data/events/events_utc.csv.

Run from the repository root:

    python code/02_build_events.py

Inputs (every row links to the official page it was taken from)
------
fomc_statements.csv   FOMC policy statements, 2020-2026 (Federal Reserve)
cpi_releases.csv      CPI news releases for reference months 2019-12 to 2026-10 (BLS)
crypto_shocks.csv     crypto-specific shocks, dated by hand; only rows marked
                      verified=yes are used

Output
------
events_utc.csv        one row per event inside the sample period, with its
                      New York time, its UTC time and its UTC date

Why UTC: crypto trades around the clock, so the volatility series uses UTC
days (00:00-24:00). New York times are converted with the IANA time-zone
database (America/New_York), which applies daylight-saving time date by date:
08:30 in New York is 12:30 UTC in summer and 13:30 UTC in winter.

'scheduled' marks events whose date and time were public before the day
itself. Only those may be used as forecasting inputs. The rest (emergency FOMC
actions, most crypto shocks) are for the event study and the error analysis.
Delayed CPI releases count as scheduled: each new date was announced days in
advance (see the BLS notices linked in cpi_releases.csv).

Origin: first draft written with Claude (Anthropic).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
EVENTS_DIR = REPO_ROOT / "data" / "events"
NEW_YORK = "America/New_York"

# Same sample period as code/01_get_data.py (January 2020 to November 2026).
SAMPLE_START = "2020-01-01"
SAMPLE_END = "2026-11-30"

# Upper bound of the federal funds target range before the first 2020 meeting
# (set on 30 October 2019: range 1.50-1.75 percent).
UPPER_BOUND_START = 1.75

problems: list[str] = []


def check(ok: bool, message: str) -> None:
    """Record a failed check; all failures are reported together at the end."""
    if not ok:
        problems.append(message)


def read_table(path: Path) -> pd.DataFrame:
    """Read a CSV keeping every cell as text, with empty cells as ''."""
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def new_york_to_utc(dates: pd.Series, times: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Turn New York dates ('2020-03-15') and times ('17:00') into
    timezone-aware New York and UTC timestamps."""
    naive = pd.to_datetime(dates + " " + times, format="%Y-%m-%d %H:%M")
    local = naive.dt.tz_localize(NEW_YORK, ambiguous="raise", nonexistent="raise")
    return local, local.dt.tz_convert("UTC")


# --------------------------------------------------------------------------
# FOMC
# --------------------------------------------------------------------------

def fomc_events(path: Path) -> pd.DataFrame:
    df = read_table(path)
    check(set(df["status"]) <= {"held", "cancelled"}, "FOMC: unknown status value")
    check(set(df["scheduled"]) <= {"yes", "no"}, "FOMC: 'scheduled' must be yes or no")
    df["date"] = pd.to_datetime(df["decision_date"], format="%Y-%m-%d")
    check(df["decision_date"].is_unique, "FOMC: a decision date appears twice")

    # Eight scheduled meetings a year. A cancelled meeting still counts:
    # it was on the published calendar.
    per_year = df[df["scheduled"] == "yes"].groupby(df["date"].dt.year).size()
    for year, n in per_year.items():
        check(n == 8, f"FOMC {year}: {n} scheduled meetings, expected 8")

    held = df[df["status"] == "held"].sort_values("date").copy()
    sched = held[held["scheduled"] == "yes"]

    # Scheduled statements come at 14:00 New York time, on the meeting's second
    # day: a Wednesday, or a Thursday when the note explains why.
    for _, r in sched.iterrows():
        check(r["time_et"] == "14:00",
              f"FOMC {r['decision_date']}: scheduled statement at {r['time_et']}, expected 14:00")
        day = r["date"].day_name()
        check(day == "Wednesday" or (day == "Thursday" and "Thursday" in r["note"]),
              f"FOMC {r['decision_date']}: decision on a {day} without an explanation")

    # The rate changes must add up to the target range stated in the table.
    # After a mismatch, continue from the table's value so that one wrong row
    # is reported once rather than on every row after it.
    upper = UPPER_BOUND_START
    for _, r in held.iterrows():
        upper = round(upper + int(r["change_bp"]) / 100, 2)
        stated = float(r["target_upper_after"])
        check(abs(upper - stated) < 1e-9,
              f"FOMC {r['decision_date']}: previous level plus {r['change_bp']} bp "
              f"gives {upper:.2f}, table says {stated:.2f}")
        upper = stated

    for _, r in held.iterrows():
        check(r["time_et"] != "", f"FOMC {r['decision_date']}: missing time")
        check(r["source_url"].startswith("https://www.federalreserve.gov/"),
              f"FOMC {r['decision_date']}: missing or non-Fed source")

    local, utc = new_york_to_utc(held["decision_date"], held["time_et"])
    change = held["change_bp"].astype(int)
    detail = change.map(lambda bp: "hold" if bp == 0
                        else f"{'hike' if bp > 0 else 'cut'} {abs(bp)} bp")
    return pd.DataFrame({
        "event_id": "FOMC-" + held["decision_date"],
        "event_type": "FOMC",
        "scheduled": held["scheduled"].eq("yes"),
        "time_new_york": local.dt.strftime("%Y-%m-%d %H:%M %Z"),
        "time_utc": utc.dt.strftime("%Y-%m-%d %H:%M"),
        "date_utc": utc.dt.strftime("%Y-%m-%d"),
        "detail": detail,
        "note": held["note"],
        "source_url": held["source_url"],
    })


# --------------------------------------------------------------------------
# CPI
# --------------------------------------------------------------------------

def cpi_events(path: Path) -> pd.DataFrame:
    df = read_table(path)
    check(set(df["status"]) <= {"released", "not published"}, "CPI: unknown status value")

    # One row per reference month, with no gaps and no repeats.
    months = pd.PeriodIndex(df["reference_month"], freq="M")
    expected = pd.period_range(months.min(), months.max(), freq="M")
    check(list(months) == list(expected),
          "CPI: reference months are not consecutive and unique")

    for _, r in df[df["status"] == "not published"].iterrows():
        check(r["release_date"] == "" and r["note"] != "",
              f"CPI {r['reference_month']}: not published, so it needs a note and no date")

    rel = df[df["status"] == "released"].copy()
    rel["date"] = pd.to_datetime(rel["release_date"], format="%Y-%m-%d")
    for _, r in rel.iterrows():
        ref = pd.Period(r["reference_month"], freq="M")
        check(r["date"].weekday() < 5,
              f"CPI {r['reference_month']}: released on a {r['date'].day_name()}")
        check(r["date"].to_period("M") == ref + 1,
              f"CPI {r['reference_month']}: released {r['release_date']}, "
              "not in the following month")
        check(r["time_et"] == "08:30",
              f"CPI {r['reference_month']}: released at {r['time_et']}, expected 08:30")
        check(r["source_url"].startswith("https://www.bls.gov/"),
              f"CPI {r['reference_month']}: missing or non-BLS source")
        if r["originally_scheduled"]:
            check(r["release_date"] > r["originally_scheduled"] and r["note"] != "",
                  f"CPI {r['reference_month']}: a delayed release needs a later date and a note")

    local, utc = new_york_to_utc(rel["release_date"], rel["time_et"])
    detail = "CPI for " + rel["reference_month"]
    delayed = rel["originally_scheduled"] != ""
    detail[delayed] += " (delayed from " + rel.loc[delayed, "originally_scheduled"] + ")"
    return pd.DataFrame({
        "event_id": "CPI-" + rel["release_date"],
        "event_type": "CPI",
        "scheduled": True,
        "time_new_york": local.dt.strftime("%Y-%m-%d %H:%M %Z"),
        "time_utc": utc.dt.strftime("%Y-%m-%d %H:%M"),
        "date_utc": utc.dt.strftime("%Y-%m-%d"),
        "detail": detail,
        "note": rel["note"],
        "source_url": rel["source_url"],
    })


# --------------------------------------------------------------------------
# Crypto shocks
# --------------------------------------------------------------------------

def crypto_events(path: Path) -> pd.DataFrame:
    df = read_table(path)
    check(set(df["verified"]) <= {"yes", "no"}, "crypto: 'verified' must be yes or no")
    unverified = (df["verified"] != "yes").sum()
    if unverified:
        print(f"note: {unverified} crypto shock(s) not yet verified - left out")

    ok = df[df["verified"] == "yes"].copy()
    for _, r in ok.iterrows():
        name = f"crypto '{r['name']}'"
        check(r["source_url"].startswith("http"), f"{name}: verified rows need a source link")
        check(r["known_in_advance"] in {"yes", "no"}, f"{name}: known_in_advance must be yes or no")
        try:
            pd.to_datetime(r["date_utc"], format="%Y-%m-%d")
            if r["time_utc"]:
                pd.to_datetime(r["time_utc"], format="%H:%M")
        except ValueError:
            check(False, f"{name}: date must be YYYY-MM-DD and time HH:MM (UTC)")

    time_utc = ok["date_utc"].where(ok["time_utc"] == "", ok["date_utc"] + " " + ok["time_utc"])
    return pd.DataFrame({
        "event_id": "CRYPTO-" + ok["date_utc"] + "-" + ok.index.astype(str),
        "event_type": "CRYPTO",
        "scheduled": ok["known_in_advance"].eq("yes"),
        "time_new_york": "",
        "time_utc": time_utc,  # date only when the exact time is not known
        "date_utc": ok["date_utc"],
        "detail": ok["name"],
        "note": ok["note"],
        "source_url": ok["source_url"],
    })


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the UTC event calendar.")
    parser.add_argument("--start", default=SAMPLE_START, help="first day, YYYY-MM-DD")
    parser.add_argument("--end", default=SAMPLE_END, help="last day, YYYY-MM-DD")
    parser.add_argument("--events-dir", type=Path, default=EVENTS_DIR)
    args = parser.parse_args(argv)

    folder = args.events_dir
    events = pd.concat([
        fomc_events(folder / "fomc_statements.csv"),
        cpi_events(folder / "cpi_releases.csv"),
        crypto_events(folder / "crypto_shocks.csv"),
    ], ignore_index=True)

    # The conversion must give the two UTC offsets New York uses, nothing else.
    fomc_sched = events[(events["event_type"] == "FOMC") & events["scheduled"]]
    cpi = events[events["event_type"] == "CPI"]
    check(set(fomc_sched["time_utc"].str[-5:]) <= {"18:00", "19:00"},
          "FOMC: scheduled statements should be at 18:00 or 19:00 UTC")
    check(set(cpi["time_utc"].str[-5:]) <= {"12:30", "13:30"},
          "CPI: releases should be at 12:30 or 13:30 UTC")

    inside = events["date_utc"].between(args.start, args.end)
    events = (events[inside]
              .sort_values(["time_utc", "event_type"])
              .reset_index(drop=True))
    check(events["event_id"].is_unique, "an event id appears twice")

    if problems:
        print("\nCHECKS FAILED - nothing written:")
        for p in problems:
            print("  " + p)
        return 1

    out = folder / "events_utc.csv"
    events.to_csv(out, index=False, lineterminator="\n")

    print(f"all checks passed; {len(events)} events from {args.start} to {args.end}")
    print(f"written to {out}\n")
    years = events["date_utc"].str[:4]
    table = pd.crosstab(years, [events["event_type"], events["scheduled"]])
    table.columns = [f"{t} {'sched' if s else 'unsched'}" for t, s in table.columns]
    print(table.to_string(), "\n")

    unsched = events[~events["scheduled"]]
    if len(unsched):
        print("unscheduled events (event study only, not forecasting inputs):")
        for _, r in unsched.iterrows():
            print(f"  {r['time_utc']} UTC  {r['event_type']:<6} {r['detail']}: {r['note']}")

    both = events[events["event_type"].isin(["FOMC", "CPI"])]
    shared = both.groupby("date_utc")["event_type"].nunique()
    shared = shared[shared > 1].index.tolist()
    if shared:
        print("\ndays with both an FOMC statement and a CPI release:", ", ".join(shared))
    return 0


if __name__ == "__main__":
    sys.exit(main())
