# Event tables

Hand-compiled from official pages; every row links the page it was taken from.
`code/02_build_events.py` checks the three input tables, converts New York times
to UTC and writes `events_utc.csv`. Tables first compiled with Claude (Anthropic)
on 19 December 2026.

| File | What it holds | Source |
|---|---|---|
| `fomc_statements.csv` | Every FOMC policy statement, 2020–2026, plus the one cancelled meeting | Federal Reserve: [meeting calendars](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm), [2020 history](https://www.federalreserve.gov/monetarypolicy/fomchistorical2020.htm), [target range changes](https://www.federalreserve.gov/monetarypolicy/openmarket.htm), and each statement |
| `cpi_releases.csv` | Every CPI news release for reference months 2019-12 to 2026-10 | BLS: [CPI release archive](https://www.bls.gov/bls/news-release/cpi.htm), [revised release dates](https://www.bls.gov/bls/2025-lapse-revised-release-dates.htm) |
| `crypto_shocks.csv` | Crypto-specific shocks, dated by hand; used only when `verified` is `yes` | One source link per row |
| `events_utc.csv` | Output: all events in the sample with New York time, UTC time and UTC date | Built by `code/02_build_events.py` |

## Columns

`fomc_statements.csv`: `decision_date` (day the statement was released), `time_et`
(New York time), `meeting`, `scheduled` (on the published calendar), `status`
(`held` / `cancelled`), `change_bp` (change in the target range, basis points),
`target_upper_after` (upper bound of the range afterwards, percent), `source_url`, `note`.

`cpi_releases.csv`: `reference_month`, `release_date`, `time_et`, `status`
(`released` / `not published`), `originally_scheduled` (filled only when the
date moved), `source_url`, `note`.

`crypto_shocks.csv`: `date_utc`, `time_utc` (blank if only the day is known),
`name`, `assets`, `known_in_advance` (`yes` / `no`), `verified` (`yes` / `no`),
`source_url`, `note`.

## Cases worth knowing

- **March 2020.** Two emergency rate cuts (3 March at 10:00, and Sunday 15 March at
  17:00 New York time) and a statement on 23 March at 08:00 announcing open-ended
  asset purchases. The scheduled 17–18 March meeting was cancelled. None of these
  was known in advance, so they are marked unscheduled.
- **Thursday decisions.** November 2020 and November 2024: meetings were moved
  after the US elections.
- **Left out on purpose.** The 19 and 31 March 2020 notation votes (swap lines and
  the foreign repo facility) issued press releases but no policy statement. The
  Statements on Longer-Run Goals (27 August 2020, 22 August 2025) revised the
  framework and did not decide policy.
- **2025 funding lapse.** September 2025 CPI moved from 15 to 24 October;
  October 2025 CPI was never published; November 2025 CPI moved from 10 to
  18 December.
- **2026 funding lapse.** January 2026 CPI moved from 11 to 13 February.
- **Same-day events.** CPI and an FOMC statement fell on the same day on
  10 June 2020 and 12 June 2024.

## Rules the build script checks

- Eight scheduled FOMC meetings per year; scheduled statements at 14:00 New York
  time on a Wednesday, or a Thursday when the note says why.
- Rate changes add up to the target range stated in each row.
- One CPI row per reference month with no gaps; each release on a weekday in the
  following month at 08:30; a moved release comes after its original date and has a note.
- After conversion, scheduled FOMC statements fall at 18:00 or 19:00 UTC and CPI
  releases at 12:30 or 13:30 UTC (the two New York offsets).
- Verified crypto rows have a source link and a valid date.
