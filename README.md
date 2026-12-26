# Forecasting realised volatility around macro events: can ML beat HAR?

Project for Advanced Data Analysis, HEC Lausanne, autumn 2026. Iulia-Cristina Mircea.

The project forecasts the daily realised variance of Bitcoin and Ether one day
ahead and compares ridge, lasso, gradient boosting, an LSTM and a Gaussian process
with the HAR model. It asks whether machine learning beats HAR in general, and on
the days of US macro announcements (FOMC decisions and CPI releases) in particular.

- Paper: `paper.pdf`
- Recording: [recording.mp4](https://github.com/iuliacmircea/Data-analysis-project/releases/download/recording/recording.mp4)

## Install

Python 3.12 or newer, then:

    pip install -r requirements.txt

The notebooks also need JupyterLab, which the Nuvolos workspace already has. If
Jupyter asks for a kernel, choose the standard Python 3 kernel.

## Run, in this order

| Step | What it does | Time |
|---|---|---|
| `code/01_get_data.py` | downloads the one-minute prices from Binance and checks them | 10 min |
| `code/02_build_events.py` | checks the event tables and converts all times to UTC | seconds |
| `code/03_clean.ipynb` | builds the daily realised variance | 1 min |
| `code/04_event_study.ipynb` | volatility around FOMC, CPI and crypto shocks | seconds |
| `code/05_har.ipynb` | HAR benchmark, with and without calendar inputs | seconds |
| `code/06_linear_trees.ipynb` | ridge, lasso and gradient boosting | 5 min |
| `code/07_lstm.ipynb` | LSTM | 90 min |
| `code/08_gp.ipynb` | Gaussian process | 10 min |
| `code/09_compare.ipynb` | significance tests, trading test and main figure | seconds |

`code/helpers.py` holds the functions that several notebooks share. Run the two
scripts from the repository folder, for example `python code/01_get_data.py`. You can open the notebooks in JupyterLab and run all cells. They find the project folder themselves, also in Nuvolos.

The times are approximate and were measured on a Windows laptop without a GPU.

**Shortcut:** the daily data set and all saved forecasts are in the repository, so
steps 1 to 3 can be skipped, and `09_compare.ipynb` runs without refitting any model.

## Output

- `data/processed/rv_daily.csv`: daily realised variance and related measures
- `data/events/events_utc.csv`: the event calendar in UTC
- `data/forecasts/`: the daily forecasts of log realised variance of every model
- `figures/`: the figures in the paper

## Data and licence

- **Prices:** one-minute BTCUSDT and ETHUSDT spot candles, January 2020 to November
  2026, from Binance Vision (https://data.binance.vision). Their terms allow
  non-commercial academic use but not re-hosting the raw files, so step 1 downloads
  them. `data/binance_manifest.csv` lists every file with its checksum. The derived
  data in `data/processed/` and `data/forecasts/` credit Binance Vision and are
  shared under CC BY-NC-SA 4.0.
- **Events:** FOMC statements from the Federal Reserve, CPI releases from the Bureau
  of Labor Statistics, and crypto shocks dated by hand, with a source link for every
  row. See `data/events/README.md`.

## Use of AI

The code was in part written with Claude (Anthropic). Each file states its origin, and the
appendix of the paper lists all tools used.
