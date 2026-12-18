"""
Stage 1 - obtain the data.

Downloads one-minute spot candles (klines) for BTCUSDT and ETHUSDT from
Binance's public data archive, one zip file per month, and checks every file
against the SHA-256 checksum that Binance publishes next to it.

Run from the repository root:

    python code/01_get_data.py

Options (defaults in brackets):
    --symbols BTCUSDT ETHUSDT   which pairs to download
    --start 2020-01             first month
    --end   2026-11             last month (inclusive)

Output
------
data/raw/binance/<SYMBOL>/<SYMBOL>-1m-<YYYY-MM>.zip (+ .CHECKSUM)   not committed
data/binance_manifest.csv                                           committed

The raw zips are NOT stored in the repository (see .gitignore): Binance's terms
do not allow re-hosting the datasets, and together they are a few hundred MB.
Running this script recreates them exactly - the checksums prove it is the same
data. The manifest records what was downloaded: rows per month, first and last
timestamp, the timestamp unit, and how many minutes are missing.

Re-running is safe: files that are already present and pass their checksum are
skipped, so an interrupted download simply continues where it stopped.

Data source and licence
-----------------------
Binance Vision public data, https://data.binance.vision
Documentation: https://github.com/binance/binance-public-data
Terms: https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md
Non-commercial academic use is permitted. The raw datasets may not be
re-hosted; derived datasets that are shared must credit Binance Vision and be
released under CC BY-NC-SA 4.0.

Note on timestamps: Binance writes spot timestamps in milliseconds up to
2024-12 and in microseconds from 2025-01-01 onwards. The checks below detect the
unit row by row; the cleaning stage must do the same.

Only the Python standard library is used, so this runs before anything else is
installed.

Origin (Requirement 6.6): written by Claude (Anthropic, Claude Opus 5.5), asked
to write a script that downloads Binance one-minute BTC and ETH klines from 2020
onwards and verifies them.
"""

from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import http.client
import io
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

BASE_URL = "https://data.binance.vision"
INTERVAL = "1m"
DEFAULT_SYMBOLS = ["BTCUSDT", "ETHUSDT"]
DEFAULT_START = "2020-01"
DEFAULT_END = "2026-11"  # last complete month when the sample was fixed

# Paths are relative to the repository, wherever it was cloned.
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = REPO_ROOT / "data" / "raw" / "binance"
DEFAULT_MANIFEST = REPO_ROOT / "data" / "binance_manifest.csv"

MANIFEST_FIELDS = [
    "symbol", "month", "status", "file", "sha256", "rows", "ts_unit",
    "first_open_utc", "last_open_utc", "missing_minutes",
    "duplicate_rows", "rows_outside_month",
]


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def months(start: str, end: str) -> list[str]:
    """All months from start to end inclusive, as 'YYYY-MM' strings."""
    y, m = (int(x) for x in start.split("-"))
    end_y, end_m = (int(x) for x in end.split("-"))
    out = []
    while (y, m) <= (end_y, end_m):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def file_name(symbol: str, month: str) -> str:
    return f"{symbol}-{INTERVAL}-{month}.zip"


def zip_url(base_url: str, symbol: str, month: str) -> str:
    return (f"{base_url}/data/spot/monthly/klines/{symbol}/{INTERVAL}/"
            f"{file_name(symbol, month)}")


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def checksum_from_text(text: bytes | str) -> str:
    """A .CHECKSUM file reads '<sha256>  <file name>'; return the hash."""
    if isinstance(text, bytes):
        text = text.decode("utf-8")
    return text.split()[0].lower()


def fetch(url: str, retries: int = 4, timeout: int = 60) -> bytes:
    """Download url into memory, retrying on network errors.

    Raises FileNotFoundError on HTTP 404 (the month does not exist).
    """
    error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as err:
            if err.code == 404:
                raise FileNotFoundError(url) from err
            error = err
        except (OSError, http.client.HTTPException) as err:
            error = err
        if attempt < retries:
            time.sleep(2 ** attempt)  # 2, 4, 8 seconds
    raise RuntimeError(f"gave up after {retries} attempts: {url} ({error})")


# --------------------------------------------------------------------------
# Download and verify one month
# --------------------------------------------------------------------------

def download_month(base_url: str, symbol: str, month: str, out_dir: Path) -> str:
    """Make sure one verified monthly zip is on disk.

    Returns 'cached' (already there and verified), 'downloaded', or
    'not found' (Binance has no file for that month).
    """
    zip_path = out_dir / symbol / file_name(symbol, month)
    sum_path = zip_path.with_name(zip_path.name + ".CHECKSUM")

    if zip_path.exists() and sum_path.exists():
        if sha256_of(zip_path) == checksum_from_text(sum_path.read_bytes()):
            return "cached"

    url = zip_url(base_url, symbol, month)
    try:
        checksum_text = fetch(url + ".CHECKSUM")
    except FileNotFoundError:
        return "not found"
    expected = checksum_from_text(checksum_text)

    for _ in range(3):  # a truncated transfer shows up as a checksum mismatch
        data = fetch(url)
        got = hashlib.sha256(data).hexdigest()
        if got == expected:
            break
    else:
        raise ValueError(f"checksum mismatch: expected {expected}, got {got}")

    zip_path.parent.mkdir(parents=True, exist_ok=True)
    part = zip_path.with_name(zip_path.name + ".part")
    part.write_bytes(data)
    part.replace(zip_path)  # only a complete, verified file gets the real name
    sum_path.write_bytes(checksum_text)
    return "downloaded"


# --------------------------------------------------------------------------
# Check what is inside one monthly file
# --------------------------------------------------------------------------

def to_minutes(ts: int) -> tuple[int, str]:
    """Minutes since 1970-01-01 UTC, and the unit the timestamp was in.

    Millisecond timestamps for 2017-2030 are about 1.5e12-1.9e12;
    microsecond ones are 1000 times larger. 1e14 separates them safely.
    """
    if ts > 10**14:
        return ts // 60_000_000, "us"
    return ts // 60_000, "ms"


def inspect_month(zip_path: Path, month: str) -> dict:
    """Count rows, gaps and duplicates in one monthly kline file."""
    minutes, units = [], set()
    with zipfile.ZipFile(zip_path) as zf:
        csv_names = [n for n in zf.namelist() if n.endswith(".csv")]
        if len(csv_names) != 1:
            raise ValueError(f"{zip_path.name}: expected one CSV, found {csv_names}")
        with zf.open(csv_names[0]) as raw:
            for row in csv.reader(io.TextIOWrapper(raw, encoding="utf-8")):
                if not row or not row[0].strip().isdigit():
                    continue  # skip a header line, if the file has one
                minute, unit = to_minutes(int(row[0]))
                minutes.append(minute)
                units.add(unit)

    y, m = (int(x) for x in month.split("-"))
    month_start = int(datetime(y, m, 1, tzinfo=timezone.utc).timestamp()) // 60
    expected = calendar.monthrange(y, m)[1] * 1440  # minutes in the month
    unique = set(minutes)
    inside = {x for x in unique if month_start <= x < month_start + expected}

    def iso(minute: int) -> str:
        return datetime.fromtimestamp(minute * 60, tz=timezone.utc).strftime(
            "%Y-%m-%d %H:%M")

    return {
        "rows": len(minutes),
        "ts_unit": "/".join(sorted(units)) or "none",
        "first_open_utc": iso(min(minutes)) if minutes else "",
        "last_open_utc": iso(max(minutes)) if minutes else "",
        "missing_minutes": expected - len(inside),
        "duplicate_rows": len(minutes) - len(unique),
        "rows_outside_month": len(unique) - len(inside),
    }


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Download and verify Binance one-minute spot klines.")
    parser.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS)
    parser.add_argument("--start", default=DEFAULT_START, help="first month, YYYY-MM")
    parser.add_argument("--end", default=DEFAULT_END, help="last month, YYYY-MM")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT,
                        help="folder for the raw zips")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--base-url", default=BASE_URL,
                        help="archive address (change only to test against a mirror)")
    args = parser.parse_args(argv)

    for value in (args.start, args.end):
        try:
            datetime.strptime(value, "%Y-%m")
        except ValueError:
            parser.error(f"'{value}' is not a month in the form YYYY-MM")
    if args.start > args.end:
        parser.error("--start is after --end")

    jobs = [(s, mo) for s in args.symbols for mo in months(args.start, args.end)]
    print(f"{len(jobs)} monthly files: {', '.join(args.symbols)}, "
          f"{args.start} to {args.end}")
    print(f"saving to {args.out}\n")

    t0 = time.time()
    records, problems = [], []
    for i, (symbol, month) in enumerate(jobs, 1):
        zip_path = args.out / symbol / file_name(symbol, month)
        try:
            status = download_month(args.base_url, symbol, month, args.out)
        except Exception as err:  # report and carry on with the other months
            status = f"failed: {err}"

        record = {"symbol": symbol, "month": month, "status": status}
        if status in ("cached", "downloaded"):
            record.update(file=zip_path.name, sha256=sha256_of(zip_path),
                          **inspect_month(zip_path, month))
            record["status"] = "ok"
            note = f"{record['rows']:>6} rows, {record['missing_minutes']} min missing"
        else:
            problems.append(f"{symbol} {month}: {status}")
            note = ""
        records.append(record)
        print(f"[{i:3d}/{len(jobs)}] {symbol} {month}  {status:<10} {note}", flush=True)

    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    with open(args.manifest, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS, lineterminator="\n")
        writer.writeheader()
        for rec in records:
            writer.writerow({k: rec.get(k, "") for k in MANIFEST_FIELDS})

    print(f"\nmanifest written to {args.manifest}")
    for symbol in args.symbols:
        ok = [r for r in records if r["symbol"] == symbol and r["status"] == "ok"]
        rows = sum(r["rows"] for r in ok)
        gaps = sum(r["missing_minutes"] for r in ok)
        print(f"  {symbol}: {len(ok)} months, {rows:,} rows, {gaps:,} minutes missing")
    print(f"finished in {time.time() - t0:.0f} s")

    if problems:
        print("\nPROBLEMS - re-run the script to retry these months:")
        for p in problems:
            print("  " + p)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
