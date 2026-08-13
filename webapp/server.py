"""FastAPI backend for the KDBTrade web demo.

Run locally::

    pip install -r requirements-web.txt
    python -m uvicorn webapp.server:app --host 0.0.0.0 --port 8000

The server picks its analytics engine at startup: a real kdb+ process over IPC
if one answers on ``$KDB_HOST:$KDB_PORT``, otherwise the pandas re-implementation
in ``webapp/analytics_pandas.py``. Which one served a response is always
visible: in ``GET /api/engine``, in the ``engine`` field of every payload, and
in the badge at the top of the page.

Nothing under ``q/`` or ``python/`` is modified by this module.
"""

from __future__ import annotations

import math
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import engine as engine_mod
from . import ticks as ticks_mod
from .usage import _db, _lock as _usage_lock, _now, router as usage_router

STATIC_DIR = Path(__file__).resolve().parent / "static"

_state_lock = threading.Lock()
_engine = None
_ticks: ticks_mod.TickSet | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _engine, _ticks
    _engine = engine_mod.detect()
    n = int(os.environ.get("STARTUP_TICKS", ticks_mod.DEFAULT_TICKS))
    _ticks = _engine.load(ticks_mod.build(n_ticks=n))
    yield


app = FastAPI(
    title="KDBTrade demo",
    description="Tick-database analytics demo. kdb+ when available, pandas otherwise.",
    version="1.0.0",
    lifespan=lifespan,
)
app.include_router(usage_router)


def _record_event(name: str) -> None:
    """Server-side usage event (same table usage.py's /api/usage/event writes)."""
    try:
        _, ts = _now()
        with _usage_lock:
            conn = _db()
            conn.execute(
                "INSERT INTO events(name, visitor_id, ts) VALUES (?, ?, ?)", (name, None, ts)
            )
            conn.commit()
    except Exception:  # a counter must never break a query
        pass


def _clean(v):
    if v is None:
        return None
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if isinstance(v, (pd.Timestamp,)):
        return str(v)
    return v


def _records(df: pd.DataFrame) -> list[dict]:
    return [{k: _clean(v) for k, v in row.items()} for row in df.to_dict(orient="records")]


def _f(df: pd.DataFrame, sym: str, col: str):
    """Single scalar for ``sym`` out of a by-sym result frame."""
    if df.empty:
        return None
    hit = df[df["sym"].astype(str) == sym]
    if hit.empty:
        return None
    return _clean(float(hit.iloc[0][col]))


def _symbol(symbol: str) -> str:
    symbol = symbol.upper()
    if _ticks is None or symbol not in [str(s) for s in _ticks.symbols]:
        raise HTTPException(404, f"unknown symbol {symbol!r}; have {list(_ticks.symbols)}")
    return symbol


def _engine_block() -> dict:
    info = _engine.info()
    return {"engine": info["engine"], "engine_label": info["label"]}


# --------------------------------------------------------------------------
# meta
# --------------------------------------------------------------------------
@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True, "engine": _engine.name if _engine else "starting"}


@app.get("/api/engine")
def api_engine() -> dict:
    info = _engine.info()
    info["dataset"] = _ticks.as_meta() if _ticks else None
    info["max_ticks"] = ticks_mod.MAX_TICKS
    info["default_ticks"] = ticks_mod.DEFAULT_TICKS
    info["symbols"] = list(ticks_mod.DEFAULT_SYMBOLS)
    return info


class GenerateIn(BaseModel):
    n: int = Field(default=ticks_mod.DEFAULT_TICKS, ge=1_000, le=ticks_mod.MAX_TICKS)
    seed: int = Field(default=7, ge=0, le=10_000_000)
    symbols: list[str] | None = None


@app.post("/api/generate")
def api_generate(payload: GenerateIn) -> dict:
    """Generate N simulated ticks and report the measured ingestion rate.

    N is capped at ``ticks.MAX_TICKS`` (500,000): the generator in
    ``data/generator.py`` is a pure-Python loop and a free-tier container has a
    fraction of a vCPU. The ticks/sec figure is the real wall-clock rate of
    building the queryable table from the generated rows on *this* container --
    it is not a kdb+ benchmark and is not comparable to one.
    """
    global _ticks
    symbols = tuple(s.upper() for s in (payload.symbols or ticks_mod.DEFAULT_SYMBOLS))
    with _state_lock:
        ts = ticks_mod.build(n_ticks=payload.n, symbols=symbols, seed=payload.seed)
        _ticks = _engine.load(ts)
    _record_event("generate_ticks")
    return {"dataset": _ticks.as_meta(), **_engine_block()}


# --------------------------------------------------------------------------
# analytics
# --------------------------------------------------------------------------
@app.get("/api/vwap")
def api_vwap(symbol: str = Query("AAPL")) -> dict:
    sym = _symbol(symbol)
    v = _engine.vwap([sym])
    t = _engine.twap([sym])
    return {
        "symbol": sym,
        "vwap": _f(v, sym, "vwap"),
        "twap": _f(t, sym, "twap"),
        "source": "q/analytics.q vwap/twap" if _engine.name == "kdb+" else
                  "webapp/analytics_pandas.py vwap/twap",
        **_engine_block(),
    }


@app.get("/api/ohlcv")
def api_ohlcv(symbol: str = Query("AAPL"), interval: int = Query(5, ge=1, le=60)) -> dict:
    sym = _symbol(symbol)
    bars = _engine.ohlcv([sym], freq=interval)
    v = _f(_engine.vwap([sym]), sym, "vwap")
    return {
        "symbol": sym,
        "interval": interval,
        "vwap": v,
        "bars": _records(bars.drop(columns=["sym"])),
        **_engine_block(),
    }


@app.get("/api/volatility")
def api_volatility(
    symbol: str = Query("AAPL"),
    interval: int = Query(5, ge=1, le=60),
    window: int = Query(20, ge=2, le=200),
) -> dict:
    sym = _symbol(symbol)
    rv = _f(_engine.realized_vol([sym]), sym, "vol")
    roll = _engine.rolling_vol([sym], freq=interval, window=window)
    return {
        "symbol": sym,
        "interval": interval,
        "window": window,
        "realized_vol": rv,
        "realized_vol_note": "sqrt(252) x population stdev of tick-to-tick log "
        "returns, exactly as q/analytics.q realizedVol computes it",
        "rolling_note": f"stdev of log returns over {window} bars of {interval} min, "
        "annualised by sqrt(252*390/interval), as python/analytics.py does it",
        "rolling": _records(roll),
        **_engine_block(),
    }


@app.get("/api/spread")
def api_spread(symbol: str = Query("AAPL")) -> dict:
    sym = _symbol(symbol)
    allsyms = [str(s) for s in _ticks.symbols]
    df = _engine.spread(allsyms)
    return {
        "symbol": sym,
        "avg_spread": _f(df, sym, "avgSpread"),
        "per_symbol": _records(df),
        **_engine_block(),
    }


@app.get("/api/topofbook")
def api_topofbook(symbol: str = Query("AAPL")) -> dict:
    sym = _symbol(symbol)
    top = _engine.top_of_book([sym])
    book = _engine.depth([sym])
    rows = _records(top)
    return {
        "symbol": sym,
        "top": rows[0] if rows else None,
        "depth": _records(book),
        "note": "depth snapshot is simulated around the last generated quote",
        **_engine_block(),
    }


# --------------------------------------------------------------------------
# static
# --------------------------------------------------------------------------
@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/favicon.ico")
def favicon() -> JSONResponse:
    return JSONResponse({}, status_code=204)


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run(
        "webapp.server:app",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
    )
