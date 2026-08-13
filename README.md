# KDBTrade — Quantitative Tick Database

Tick-data platform on kdb+/q: schema + simulated ingestion, market-microstructure
analytics written in q, date-partitioned persistence, and a Python (PyKX) bridge.
An optional pybind11 module replays ticks through my
[C++ matching engine](../matching-engine) order book.

## Live demo

A browser dashboard over the same analytics: OHLC candles with the session VWAP,
rolling volatility, quoted spread and top-of-book, over simulated ticks you
generate from the page.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/Artic853/kdbtrade)

![KDBTrade dashboard](docs/demo.png)

**kdb+ is not running in that demo, and the page says so.** kdb+ needs a
per-user licence and a registered download, so it cannot be installed on a free
host. The backend therefore probes `$KDB_HOST:$KDB_PORT` at startup: if a q
process answers, every query is executed inside kdb+ by `q/analytics.q`;
otherwise it uses `webapp/analytics_pandas.py`, a pandas/numpy
re-implementation of the same functions, and the header badge reads
`engine: pandas fallback (no kdb+ licence on this host)`. If you have a licence,
point the demo at your own q process and the badge switches to
`engine: kdb+ @ host:port` — see [DEPLOY.md](DEPLOY.md).

```bash
pip install -r requirements-web.txt
python -m uvicorn webapp.server:app --port 8000   # http://localhost:8000
```

The ticks are Brownian-motion simulation from `data/generator.py`, labelled as
such in the UI — not a live feed. The ingest rate shown on the page is measured
on whatever hardware the demo is running on and is not a kdb+ benchmark.

```
Python (PyKX / pandas / matplotlib)
        │ IPC :5000
        ▼
kdb+ process ── q/schema.q      trade, quote, orderbook tables
             ── q/ingest.q      genTicks / genQuotes / CSV load / bench
             ── q/analytics.q   VWAP, TWAP, OHLCV, realized vol, spread
             ── q/persistence.q .Q.dpft partitions, journal replay
        ▲
        └── cpp/bridge (pybind11) — replay ticks through the C++ order book
```

## Prerequisites

- **kdb+** — free personal edition from [kx.com](https://kx.com/kdb-personal-edition-download/)
  (requires registration; the license email takes a few minutes). Put `q` on
  your PATH.
- Python 3.10+ with `pip install -r requirements.txt` (PyKX connects over IPC —
  unlicensed mode is sufficient).

## Quick start

```bash
# 1. start the database (from the repo root)
q q/init.q -p 5000

# inside the q session: generate 1M ticks and benchmark ingestion
genTicks[1000000;`AAPL`MSFT`GOOGL`AMZN]
benchIngest[1000000]          / prints ticks/sec
vwap[trade;`AAPL`MSFT]
ohlcv[trade;`AAPL;5]          / 5-minute bars

# 2. from Python (server still running)
python -c "from python.bridge import KDBBridge; print(KDBBridge().get_vwap(['AAPL']))"

# 3. or the full demo
jupyter notebook python/notebook.ipynb
```

Realistic Brownian-motion ticks (exponential arrivals, ~1000/sec) can be
generated offline and loaded instead:

```bash
python data/generator.py 1000000     # writes data/ticks.csv
# then in q:  loadTicks["data/ticks.csv"]
```

## Analytics (all computed inside kdb+)

- VWAP / TWAP by symbol
- OHLCV bars at any minute frequency (`xbar`)
- Realized volatility of tick-to-tick log returns
- Average bid-ask spread from the quote table
- Top-of-book from depth snapshots

## Persistence

`savePartition["db"; .z.d; `trade]` writes a date partition splayed and parted
by sym via `.Q.dpft`; `loadDb` maps it back; `replayJournal` re-applies a
tickerplant journal with `-11!`.

## C++ matching engine bridge

`cpp/bridge/` wraps the header-only order book from my matching-engine repo
(6.7M ops/sec, p99 554ns in its own benchmarks) with pybind11, so ticks pulled
from kdb+ can be replayed through a real limit order book:

```bash
pip install pybind11
cd cpp/bridge
cmake -S . -B build -Dpybind11_DIR=$(python -m pybind11 --cmakedir)
cmake --build build --config Release
```

Expects the matching-engine repo checked out as a sibling directory.

## Status / honest notes

- The q layer and bridge are written and reviewed but the ingestion/query
  numbers on this machine are **not yet benchmarked** — kdb+ personal edition
  requires a per-user license registration, so run `benchIngest[1000000]` and
  the notebook's VWAP timing cell after installing it, and put *those* numbers
  here. Typical single-core kdb+ bulk inserts of this shape land in the
  millions of ticks/sec and sub-millisecond aggregations at 10M rows, but
  don't quote numbers you haven't measured.
- `python/bridge.py` uses PyKX; the older `pyq` bridge from the original
  design never supported Windows.
