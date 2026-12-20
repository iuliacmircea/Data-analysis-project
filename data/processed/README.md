# Processed data

`rv_daily.csv`: one row per coin (BTCUSDT, ETHUSDT) per UTC day, from
2020-01-01 to 2026-11-30 (5,052 rows). Built by `code/03_clean.ipynb` from the
Binance one-minute candles downloaded by `code/01_get_data.py`.

| Column | Meaning |
|---|---|
| `date` | UTC day (00:00–24:00) |
| `symbol` | `BTCUSDT` or `ETHUSDT` |
| `rv` | realised variance: sum of the day's 288 squared 5-minute log returns |
| `rs_pos`, `rs_neg` | realised semivariances: the part of `rv` from positive and from negative 5-minute returns (`rs_pos + rs_neg = rv`) |
| `bv` | bipower variation: jump-robust variance from products of neighbouring absolute returns, scaled by π/2 and n/(n−1); blank on `long_gap` days |
| `jump` | jump part, `max(rv − bv, 0)`; blank on `long_gap` days |
| `close` | last one-minute closing price of the day, in USDT |
| `quote_volume` | traded volume, in USDT |
| `trades` | number of trades |
| `gap_minutes` | minutes with no data; filled with the previous price (previous-tick) |
| `ret` | daily log return, UTC close to UTC close (blank on the first day) |
| `long_gap` | `True` when more than 60 minutes of the day are missing |

## Source and licence

Derived from Binance Vision public data (https://data.binance.vision).
Credit: Binance Vision. As Binance's terms require for derived datasets, this
file is shared under the Creative Commons Attribution-NonCommercial-ShareAlike
4.0 licence (CC BY-NC-SA 4.0, https://creativecommons.org/licenses/by-nc-sa/4.0/).
The raw one-minute files are not included in this repository; run
`code/01_get_data.py` to download them.

_Drafted with Claude (Anthropic)._
