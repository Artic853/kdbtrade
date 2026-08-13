"""Pure pandas/numpy re-implementation of ``q/analytics.q``.

Why this file exists
--------------------
kdb+ needs a per-user licence and a registered download, so it cannot be
installed on a free web host. The web demo therefore ships a second
implementation of the *same* analytics so the dashboard has numbers to show
when no kdb+ process is reachable. Nothing here replaces or modifies the q
code -- ``q/analytics.q`` remains the reference implementation and is used
whenever a kdb+ process is up (see ``webapp/engine.py``).

Each function below states the q expression it mirrors. Semantics that are
easy to get subtly wrong and are matched deliberately:

* ``vwap``   -- ``size wavg price``: weights are the trade sizes.
* ``twap``   -- q's ``twap`` is a plain ``avg price`` (equal weight per tick),
                not a duration-weighted average. Mirrored as-is.
* ``ohlcv``  -- ``freq xbar time.minute`` floors the *minute of day* to a
                multiple of ``freq``; open/close are first/last in table order,
                and the table is time-sorted.
* ``realizedVol`` -- ``dev`` in q is the *population* standard deviation
                (ddof=0), and ``1 _`` drops the first (null) return.
* ``spread`` -- mean of ``ask - bid``.
* ``topOfBook`` -- rows of the depth snapshot with ``level = 1``.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SESSION_START_MIN = 9 * 60 + 30  # 09:30, the session open used by q/ingest.q


def _minute_of_day(times: pd.Series) -> pd.Series:
    """q's ``time.minute`` -- minutes since midnight, truncated."""
    t = pd.to_datetime(times)
    return t.dt.hour * 60 + t.dt.minute


def vwap(trades: pd.DataFrame, syms) -> pd.DataFrame:
    """q: ``select vwap:size wavg price by sym from t where sym in s``"""
    t = trades[trades["sym"].isin(syms)]
    w = t["size"].astype(float)
    num = (t["price"].astype(float) * w).groupby(t["sym"], sort=True).sum()
    den = w.groupby(t["sym"], sort=True).sum()
    return (num / den).rename("vwap").reset_index()


def twap(trades: pd.DataFrame, syms) -> pd.DataFrame:
    """q: ``select twap:avg price by sym from t where sym in s``"""
    t = trades[trades["sym"].isin(syms)]
    return t.groupby("sym", sort=True)["price"].mean().rename("twap").reset_index()


def ohlcv(trades: pd.DataFrame, syms, freq: int = 1) -> pd.DataFrame:
    """q: ``select open:first price, high:max price, low:min price,
    close:last price, volume:sum size by sym, bar:freq xbar time.minute``

    ``bar`` is returned both as the raw minute-of-day integer (as q would) and
    as an ``HH:MM`` string for display.
    """
    if freq < 1:
        raise ValueError("freq must be >= 1 minute")
    t = trades[trades["sym"].isin(syms)].sort_values("time", kind="stable")
    if t.empty:
        return pd.DataFrame(
            columns=["sym", "bar", "bar_label", "open", "high", "low", "close", "volume"]
        )
    bar = (_minute_of_day(t["time"]) // freq) * freq
    g = t.assign(bar=bar).groupby(["sym", "bar"], sort=True)
    out = g.agg(
        open=("price", "first"),
        high=("price", "max"),
        low=("price", "min"),
        close=("price", "last"),
        volume=("size", "sum"),
    ).reset_index()
    out["bar_label"] = out["bar"].map(lambda m: f"{int(m) // 60:02d}:{int(m) % 60:02d}")
    return out[["sym", "bar", "bar_label", "open", "high", "low", "close", "volume"]]


def realized_vol(trades: pd.DataFrame, syms) -> pd.DataFrame:
    """q: ``select vol:(sqrt 252) * dev 1 _ log price % prev price by sym``

    ``dev`` is population stdev, hence ``ddof=0``. Like the q version this is a
    per-*tick* stdev scaled by sqrt(252); it is not a calendar-time vol.
    """
    t = trades[trades["sym"].isin(syms)].sort_values("time", kind="stable")
    rows = []
    for sym, g in t.groupby("sym", sort=True):
        p = g["price"].to_numpy(dtype=float)
        if len(p) < 2:
            rows.append((sym, float("nan")))
            continue
        r = np.log(p[1:] / p[:-1])
        rows.append((sym, float(np.sqrt(252.0) * np.std(r, ddof=0))))
    return pd.DataFrame(rows, columns=["sym", "vol"])


def spread(quotes: pd.DataFrame, syms) -> pd.DataFrame:
    """q: ``select avgSpread:avg ask - bid by sym from qt where sym in s``"""
    qt = quotes[quotes["sym"].isin(syms)]
    s = (qt["ask"] - qt["bid"]).groupby(qt["sym"], sort=True).mean()
    return s.rename("avgSpread").reset_index()


def top_of_book(orderbook: pd.DataFrame, syms) -> pd.DataFrame:
    """q: ``select from ob where sym in s, level = 1``"""
    ob = orderbook[orderbook["sym"].isin(syms)]
    return ob[ob["level"] == 1].reset_index(drop=True)


def depth(orderbook: pd.DataFrame, syms) -> pd.DataFrame:
    """All depth levels for the given symbols (the full snapshot q keeps in
    ``orderbook``). Not a q function -- the ladder view needs every level."""
    ob = orderbook[orderbook["sym"].isin(syms)]
    return ob.sort_values("level").reset_index(drop=True)


def rolling_vol(bars: pd.DataFrame, window: int = 20, freq: int = 1) -> pd.DataFrame:
    """Rolling volatility of bar closes.

    Mirrors ``QuantAnalytics.volatility_regime`` in ``python/analytics.py``:
    log returns of the OHLCV closes, ``rolling(window).std()`` (pandas default
    ddof=1) annualised by ``sqrt(252 * 390 / freq)``.
    """
    b = bars.sort_values("bar")
    close = b["close"].astype(float)
    ret = np.log(close / close.shift(1))
    rv = ret.rolling(window).std() * np.sqrt(252.0 * 390.0 / freq)
    out = pd.DataFrame({"bar": b["bar"].to_numpy(), "bar_label": b["bar_label"].to_numpy(),
                        "vol": rv.to_numpy()})
    return out.dropna(subset=["vol"]).reset_index(drop=True)
