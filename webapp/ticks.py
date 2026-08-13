"""Dataset construction for the web demo.

Trades come from ``data/generator.py`` -- the same Brownian-motion model the
repo already ships (exponential inter-arrival times, log-normal price steps,
prices rounded to the cent). Nothing in that file is modified; it is imported
and called.

Two things are added on top, because the generator only produces trades:

* **quotes** -- built around each trade price as ``mid -/+ spread/2`` with
  ``spread = 0.01 + U(0, 0.05)``, the same spread distribution ``genQuotes``
  uses in ``q/ingest.q``. Deriving them from the trade path (rather than an
  independent random walk, as genQuotes does) keeps the quoted spread and the
  traded price consistent for the dashboard.
* **orderbook** -- a depth snapshot matching the ``orderbook`` schema in
  ``q/schema.q`` (sym, level, bid, bsize, ask, asize), built off the last
  quote of each symbol with one cent between levels.

All of it is simulated. It is not, and must not be presented as, a live feed.
"""

from __future__ import annotations

import importlib.util
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
SESSION_SECONDS = 6.5 * 3600  # 09:30-16:00, the session q/ingest.q generates over
DEPTH_LEVELS = 5

_spec = importlib.util.spec_from_file_location(
    "kdbtrade_generator", REPO_ROOT / "data" / "generator.py"
)
_generator = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_generator)
generate_ticks = _generator.generate_ticks

DEFAULT_SYMBOLS = ("AAPL", "MSFT", "GOOGL", "AMZN")
# Free-tier hosts have ~0.1 shared vCPU and 512 MB. The generator is a pure
# Python loop, so this cap is about wall-clock patience, not correctness.
MAX_TICKS = 500_000
DEFAULT_TICKS = 50_000


@dataclass
class TickSet:
    trades: pd.DataFrame
    quotes: pd.DataFrame
    orderbook: pd.DataFrame
    symbols: tuple
    n_ticks: int
    seed: int
    generate_ms: float = 0.0
    ingest_ms: float = 0.0
    ingest_ticks_per_sec: float = 0.0
    ingest_target: str = "pandas DataFrame (in-process)"
    created_at: float = field(default_factory=time.time)

    def as_meta(self) -> dict:
        t = self.trades
        return {
            "n_ticks": int(len(t)),
            "symbols": list(self.symbols),
            "seed": self.seed,
            "generate_ms": round(self.generate_ms, 1),
            "ingest_ms": round(self.ingest_ms, 1),
            "ingest_ticks_per_sec": int(self.ingest_ticks_per_sec),
            "ingest_target": self.ingest_target,
            "first_tick": str(t["time"].iloc[0]) if len(t) else None,
            "last_tick": str(t["time"].iloc[-1]) if len(t) else None,
        }


def _quotes_from_trades(trades: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    n = len(trades)
    spreads = 0.01 + rng.random(n) * 0.05  # q/ingest.q genQuotes: 0.01 + n?0.05
    mid = trades["price"].to_numpy(dtype=float)
    return pd.DataFrame(
        {
            "time": trades["time"].to_numpy(),
            "sym": trades["sym"].to_numpy(),
            "bid": mid - spreads / 2.0,
            "ask": mid + spreads / 2.0,
            "bsize": 1 + rng.integers(0, 500, n),
            "asize": 1 + rng.integers(0, 500, n),
        }
    )


def _orderbook_from_quotes(quotes: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for sym, g in quotes.groupby("sym", sort=True):
        last = g.iloc[-1]
        for lvl in range(1, DEPTH_LEVELS + 1):
            step = 0.01 * (lvl - 1)
            rows.append(
                {
                    "sym": sym,
                    "level": lvl,
                    "bid": float(last["bid"]) - step,
                    "bsize": int(1 + rng.integers(0, 500) * lvl),
                    "ask": float(last["ask"]) + step,
                    "asize": int(1 + rng.integers(0, 500) * lvl),
                }
            )
    return pd.DataFrame(rows)


def build(n_ticks: int = DEFAULT_TICKS, symbols=DEFAULT_SYMBOLS, seed: int = 7) -> TickSet:
    """Generate ``n_ticks`` ticks split evenly across ``symbols``.

    ``ticks_per_second`` is set to ``ticks_per_symbol / 23400`` so the
    generator's volatility scaling (``annual_vol / sqrt(252 * 23400 * rate)``)
    produces one realistic trading day's move regardless of how many ticks the
    viewer asks for -- the arrival rate really is that, since the ticks span
    the 6.5-hour session.
    """
    n_ticks = max(1_000, min(int(n_ticks), MAX_TICKS))
    symbols = tuple(symbols)
    per_sym = max(1, n_ticks // len(symbols))
    rate = per_sym / SESSION_SECONDS

    t0 = time.perf_counter()
    raw = []
    for i, sym in enumerate(symbols):
        raw.extend(
            generate_ticks(
                sym,
                n=per_sym,
                start_price=100.0,
                annual_vol=0.20,
                ticks_per_second=rate,
                seed=seed + i * 101,
            )
        )
    generate_ms = (time.perf_counter() - t0) * 1000.0

    # "Ingestion" = turning the generated rows into the queryable in-memory
    # table, which is the pandas equivalent of q's `trade insert`. Timed on its
    # own so the reported rate is ingestion, not generation.
    t1 = time.perf_counter()
    trades = pd.DataFrame(raw, columns=["time", "sym", "price", "size", "side"])
    trades["price"] = trades["price"].astype(float)
    trades["size"] = trades["size"].astype("int64")
    trades = trades.sort_values("time", kind="stable").reset_index(drop=True)
    ingest_ms = (time.perf_counter() - t1) * 1000.0
    del raw  # the tuple list is the biggest allocation; free it before deriving quotes

    rng = np.random.default_rng(seed)
    quotes = _quotes_from_trades(trades, rng)
    orderbook = _orderbook_from_quotes(quotes, rng)

    return TickSet(
        trades=trades,
        quotes=quotes,
        orderbook=orderbook,
        symbols=symbols,
        n_ticks=len(trades),
        seed=seed,
        generate_ms=generate_ms,
        ingest_ms=ingest_ms,
        ingest_ticks_per_sec=(len(trades) / (ingest_ms / 1000.0)) if ingest_ms > 0 else 0.0,
    )
