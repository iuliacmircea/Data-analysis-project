"""Shared code for the analysis notebooks (Requirement 4.9).

Origin: first draft written with Claude, details before each section (no details means drafter with Claude and polished by myself)
"""

from pathlib import Path

import pandas as pd
import numpy as np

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


# Model inputs


# Each row is one day, "y" is log RV on day D (what we forecast)
# Every input uses only what was known at the end of day D-1, except the calendar columns, which are known.

HAR = ["lrv_1", "lrv_w", "lrv_m"]                 # yesterday, past 7 days, past 30 days
CALENDAR = ["sat", "sun", "fomc", "cpi"]          # known in advance for day D
EXTRA = ([f"lrv_{k}" for k in range(2, 8)]        # each of the 6 days before yesterday
         + ["down_share_1", "jump_share_1", "ret_1", "rel_volume_1",
            "other_lrv_1", "fomc_prev", "cpi_prev"])
ALL_INPUTS = HAR + CALENDAR + EXTRA


def build_inputs(daily, events, symbol):
    """Model table for one coin: target y = log RV of day D, inputs known before D."""
    def series(sym):
        return daily[daily["symbol"] == sym].set_index("date").sort_index()

    d = series(symbol)
    other = series([s for s in SYMBOLS if s != symbol][0])
    rv = d["rv"]
    lrv = np.log(rv)

    X = pd.DataFrame(index=d.index)
    X["y"] = lrv                                  # target: log RV of day D
    X["rv"] = rv                                  # same in levels, for QLIKE
    for k in range(1, 8):
        X[f"lrv_{k}"] = lrv.shift(k)              # log RV k days before D
    X["lrv_w"] = np.log(rv.rolling(7).mean().shift(1))
    X["lrv_m"] = np.log(rv.rolling(30).mean().shift(1))
    X["down_share_1"] = (d["rs_neg"] / rv).shift(1)              # share of variance from falls
    X["jump_share_1"] = (d["jump"] / rv).fillna(0).shift(1)      # blank (long-gap) days count as 0
    X["ret_1"] = d["ret"].shift(1)
    X["rel_volume_1"] = np.log(d["quote_volume"] / d["quote_volume"].rolling(30).mean()).shift(1)
    X["other_lrv_1"] = np.log(other["rv"]).shift(1)              # the other coin, yesterday

    X["sat"] = (X.index.dayofweek == 5).astype(int)
    X["sun"] = (X.index.dayofweek == 6).astype(int)
    days = event_days(events)
    X["fomc"] = X.index.isin(days["FOMC (scheduled)"]).astype(int)
    X["cpi"] = X.index.isin(days["CPI"]).astype(int)
    X["fomc_prev"] = X["fomc"].shift(1)
    X["cpi_prev"] = X["cpi"].shift(1)

    X = X.dropna()                                # drops the first 30 days
    X[["fomc_prev", "cpi_prev"]] = X[["fomc_prev", "cpi_prev"]].astype(int)
    return X


# Walk-forward forecasting and scoring (used by every model notebook)
# walk_forward, qlike, level_forecast written by myself, polished with Claude, while scores has been written by Claude

valid_start, valid_end = "2023-01-01", "2023-12-31"   # validation year
test_start = "2024-01-01"                             # test period: 2024 to the end
refit_every = 30                                      # days between re-estimations


def walk_forward(X, inputs, make_model, start = valid_start, end = None, refit_every = refit_every):
    # we forecast y for every day from start to end, every refit_every days the
    # model is re-estimated on all days before that point.
    # In between it stays fixed while its inputs update daily. make_model() returns a fresh, unfitted model
    #with scikit-learn's fit/predict
    
    dates = X.loc[start:end].index
    forecasts = []
    for i in range(0, len(dates), refit_every):
        block = dates[i:i + refit_every]
        train = X[X.index < block[0]]             # only the past
        model = make_model().fit(train[inputs], train["y"])
        forecasts.append(pd.Series(model.predict(X.loc[block, inputs]), index=block))
    return pd.concat(forecasts)


def qlike(rv, f):
    # QLIKE loss of a variance forecast f for realised variance rv (0 if f == rv).
    
    ratio = rv / f
    return ratio - np.log(ratio) - 1


def level_forecast(pred, y):
    #turn a log-RV forecast into an RV forecast: exp(pred + s2 / 2), where s2 is the mean squared log error in the validation year. 
    # Without the s2 / 2 term the forecast would be too low on average, because the mean of exp(x) exceeds exp of the mean.
    
    valid = pred.loc[valid_start:valid_end]
    s2 = ((y.loc[valid.index] - valid) ** 2).mean()
    return np.exp(pred + s2 / 2)

def scores(pred, X):

    test = pred.loc[test_start:].index
    err2 = (X.loc[test, "y"] - pred.loc[test]) ** 2
    q = qlike(X.loc[test, "rv"], level_forecast(pred, X["y"]).loc[test])
    fomc, cpi = X.loc[test, "fomc"] == 1, X.loc[test, "cpi"] == 1
    groups = {"all days": pd.Series(True, index=test), "FOMC days": fomc,
              "CPI days": cpi, "other days": ~(fomc | cpi)}
    out = pd.DataFrame({name: {"days": m.sum(), "log MSE": err2[m].mean(), "QLIKE": q[m].mean()}
                        for name, m in groups.items()}).T
    out["days"] = out["days"].astype(int)
    return out

# helper functions used to save and load forecasts, written with Claude

def save_forecasts(forecasts, name):
    """Save {(symbol, model): forecast series} to data/forecasts/<name>.csv."""
    folder = DATA / "forecasts"
    folder.mkdir(exist_ok=True)
    table = pd.concat(forecasts, names=["symbol", "model", "date"]).rename("forecast").reset_index()
    table.to_csv(folder / f"{name}.csv", index=False)
    return table

def load_forecasts(name):
    """Read data/forecasts/<name>.csv back as {(symbol, model): forecast series}."""
    table = pd.read_csv(DATA / "forecasts" / f"{name}.csv", parse_dates=["date"])
    return {key: g.set_index("date")["forecast"] for key, g in table.groupby(["symbol", "model"])}

# helper function used to compute the scores of a model setting on the 2023 validation year, written by myself

def validation_mse(X, inputs, make_model):
    pred = walk_forward(X, inputs, make_model, start = valid_start, end = valid_end)
    return ((X.loc[pred.index,"y"] - pred) ** 2).mean()