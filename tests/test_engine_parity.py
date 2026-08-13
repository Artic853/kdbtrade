"""Agreement between the q engine and the pandas engine, plus sanity checks.

READ THIS BEFORE TRUSTING ``test_kdb_matches_pandas``
-----------------------------------------------------
kdb+ requires a per-user licence and a registered download. It could not be
installed in the environment where this demo and this test were written, so the
kdb+ half of the parity test **has never been executed** -- it is written
against PyKX and ``q/analytics.q`` but is unverified. It skips automatically
when no kdb+ process answers on ``$KDB_HOST:$KDB_PORT`` (default
localhost:5000), which is what happens on the deployed demo and in CI.

If you have a licence, run::

    q q/init.q -p 5000        # in one shell
    pip install pykx pytest
    pytest tests/ -v          # in another

and the parity test will actually compare the two engines. If it fails, the
pandas implementation is what is wrong -- ``q/analytics.q`` is the reference.

Everything else in this file runs anywhere and does exercise the pandas path.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from webapp import analytics_pandas as ap  # noqa: E402
from webapp import engine as engine_mod  # noqa: E402
from webapp import ticks as ticks_mod  # noqa: E402

SYMS = ("AAPL", "MSFT")
FREQ = 5


@pytest.fixture(scope="module")
def ts():
    return ticks_mod.build(n_ticks=20_000, symbols=SYMS, seed=11)


# ---------------------------------------------------------------- sanity ---
def test_vwap_lies_inside_the_traded_range(ts):
    for sym in SYMS:
        t = ts.trades[ts.trades["sym"] == sym]
        v = ap.vwap(ts.trades, [sym])["vwap"].iloc[0]
        assert t["price"].min() <= v <= t["price"].max()


def test_twap_matches_a_plain_mean(ts):
    # q's twap is `avg price`, deliberately not duration-weighted
    got = ap.twap(ts.trades, ["AAPL"])["twap"].iloc[0]
    want = ts.trades[ts.trades["sym"] == "AAPL"]["price"].mean()
    assert got == pytest.approx(want, rel=1e-12)


def test_ohlcv_bars_are_internally_consistent(ts):
    bars = ap.ohlcv(ts.trades, ["AAPL"], FREQ)
    assert len(bars) > 10
    assert (bars["high"] >= bars["low"]).all()
    assert (bars["high"] >= bars[["open", "close"]].max(axis=1)).all()
    assert (bars["low"] <= bars[["open", "close"]].min(axis=1)).all()
    assert (bars["volume"] > 0).all()
    # bar keys are multiples of the interval, inside the 09:30-16:00 session
    assert (bars["bar"] % FREQ == 0).all()
    assert bars["bar"].min() >= 9 * 60 + 30
    # every tick landed in exactly one bar
    t = ts.trades[ts.trades["sym"] == "AAPL"]
    assert bars["volume"].sum() == t["size"].sum()


def test_ohlcv_open_and_close_are_first_and_last_by_time(ts):
    bars = ap.ohlcv(ts.trades, ["AAPL"], FREQ)
    t = ts.trades[ts.trades["sym"] == "AAPL"].sort_values("time")
    minute = t["time"].dt.hour * 60 + t["time"].dt.minute
    for _, b in bars.head(5).iterrows():
        g = t[(minute >= b["bar"]) & (minute < b["bar"] + FREQ)]
        assert g["price"].iloc[0] == b["open"]
        assert g["price"].iloc[-1] == b["close"]


def test_realized_vol_is_positive_and_uses_population_stdev(ts):
    got = ap.realized_vol(ts.trades, ["AAPL"])["vol"].iloc[0]
    assert got > 0
    p = ts.trades[ts.trades["sym"] == "AAPL"].sort_values("time")["price"].to_numpy()
    r = np.log(p[1:] / p[:-1])
    assert got == pytest.approx(np.sqrt(252) * r.std(ddof=0), rel=1e-12)
    # ddof matters: the ddof=1 answer must be a different number
    assert got != pytest.approx(np.sqrt(252) * r.std(ddof=1), rel=1e-12)


def test_spread_and_top_of_book_are_positive_and_crossed_correctly(ts):
    s = ap.spread(ts.quotes, SYMS)
    assert (s["avgSpread"] > 0).all()
    top = ap.top_of_book(ts.orderbook, SYMS)
    assert len(top) == len(SYMS)
    assert (top["level"] == 1).all()
    assert (top["ask"] > top["bid"]).all()
    # level 1 is the tightest level of the ladder
    for sym in SYMS:
        book = ap.depth(ts.orderbook, [sym])
        assert (book["ask"] - book["bid"]).idxmin() == book.index[0]


def test_ingest_rate_is_measured_not_invented(ts):
    assert ts.ingest_ms > 0
    assert ts.ingest_ticks_per_sec == pytest.approx(len(ts.trades) / (ts.ingest_ms / 1000.0))


def test_tick_cap_is_enforced():
    assert ticks_mod.MAX_TICKS == 500_000
    big = ticks_mod.build(n_ticks=10_000_000, symbols=("AAPL",), seed=1)
    assert len(big.trades) <= ticks_mod.MAX_TICKS


# ------------------------------------------------------------ kdb+ parity ---
def _kdb_engine():
    eng = engine_mod.detect()
    if not isinstance(eng, engine_mod.KdbEngine):
        return None
    return eng


@pytest.mark.skipif(
    _kdb_engine() is None,
    reason="no kdb+ process reachable (it needs a licence); pandas path is used instead",
)
def test_kdb_matches_pandas(ts):
    """Same ticks through both engines; the numbers must agree.

    NEVER EXECUTED BY THE AUTHOR -- see the module docstring.
    """
    kdb = _kdb_engine()
    pdz = engine_mod.PandasEngine()
    kdb.load(ts)
    pdz.load(ts)

    for sym in SYMS:
        assert kdb.vwap([sym])["vwap"].iloc[0] == pytest.approx(
            pdz.vwap([sym])["vwap"].iloc[0], rel=1e-9
        )
        assert kdb.realized_vol([sym])["vol"].iloc[0] == pytest.approx(
            pdz.realized_vol([sym])["vol"].iloc[0], rel=1e-9
        )
        assert kdb.spread([sym])["avgSpread"].iloc[0] == pytest.approx(
            pdz.spread([sym])["avgSpread"].iloc[0], rel=1e-9
        )

        kb = kdb.ohlcv([sym], FREQ).sort_values("bar").reset_index(drop=True)
        pb = pdz.ohlcv([sym], FREQ).sort_values("bar").reset_index(drop=True)
        assert list(kb["bar"]) == list(pb["bar"])
        for col in ("open", "high", "low", "close"):
            np.testing.assert_allclose(kb[col], pb[col], rtol=1e-9)
        np.testing.assert_array_equal(kb["volume"].to_numpy(), pb["volume"].to_numpy())
