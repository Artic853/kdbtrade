"""Engine selection: real kdb+ over IPC when it is there, pandas when it is not.

At startup the server tries to reach a kdb+ process at ``$KDB_HOST:$KDB_PORT``
(default ``localhost:5000``). If the socket opens *and* PyKX is importable, the
analytics in ``q/analytics.q`` are executed inside kdb+ and this module just
marshals the results. Otherwise every query is answered by
``webapp/analytics_pandas.py``.

The active engine is reported verbatim by ``GET /api/engine`` and shown in the
page header. The dashboard never claims kdb+ is running when it is not.

Honesty note about the kdb+ branch: kdb+ requires a per-user licence and a
registered download, so it could not be installed in the environment where this
demo was written. The kdb+ code path here is written against the PyKX API and
the repo's own q functions but has **not been executed**. The pandas path is
the one that has been run and verified.
"""

from __future__ import annotations

import os
import socket
import time
from pathlib import Path

import pandas as pd

from . import analytics_pandas as ap
from .ticks import TickSet

REPO_ROOT = Path(__file__).resolve().parent.parent

KDB_HOST = os.environ.get("KDB_HOST", "localhost")
KDB_PORT = int(os.environ.get("KDB_PORT", "5000"))
KDB_CONNECT_TIMEOUT = float(os.environ.get("KDB_TIMEOUT", "1.0"))


def _port_open(host: str, port: int, timeout: float) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _q_statements(path: Path) -> list[str]:
    """Split a .q file into top-level statements.

    Comment lines (``/ ...``) and blanks are dropped; a line with no leading
    whitespace starts a new statement, indented lines continue the previous
    one. That is enough for ``q/analytics.q``.
    """
    statements: list[str] = []
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("/"):
            continue
        if line[:1].isspace() and statements:
            statements[-1] += " " + line.strip()
        else:
            statements.append(line.strip())
    return statements


class PandasEngine:
    """The fallback path. Runs ``webapp/analytics_pandas.py`` in-process."""

    name = "pandas"
    label = "pandas fallback (no kdb+ licence on this host)"

    def __init__(self, reason: str = ""):
        self.reason = reason
        self.ticks: TickSet | None = None

    def info(self) -> dict:
        return {
            "engine": self.name,
            "label": self.label,
            "detail": "analytics computed by webapp/analytics_pandas.py, "
            "mirroring q/analytics.q",
            "kdb_host": KDB_HOST,
            "kdb_port": KDB_PORT,
            "kdb_reachable": False,
            "reason": self.reason,
        }

    def load(self, ts: TickSet) -> TickSet:
        self.ticks = ts
        ts.ingest_target = "pandas DataFrame (in-process)"
        return ts

    # --- queries ---------------------------------------------------------
    def vwap(self, syms):
        return ap.vwap(self.ticks.trades, syms)

    def twap(self, syms):
        return ap.twap(self.ticks.trades, syms)

    def ohlcv(self, syms, freq=1):
        return ap.ohlcv(self.ticks.trades, syms, freq)

    def realized_vol(self, syms):
        return ap.realized_vol(self.ticks.trades, syms)

    def spread(self, syms):
        return ap.spread(self.ticks.quotes, syms)

    def top_of_book(self, syms):
        return ap.top_of_book(self.ticks.orderbook, syms)

    def depth(self, syms):
        return ap.depth(self.ticks.orderbook, syms)

    def rolling_vol(self, syms, freq=1, window=20):
        bars = self.ohlcv(syms, freq)
        return ap.rolling_vol(bars, window=window, freq=freq)


class KdbEngine:
    """The real path: q/analytics.q executed inside a kdb+ process over IPC.

    NOT EXECUTED IN CI OR IN THE DEPLOYED DEMO -- see the module docstring.
    """

    name = "kdb+"

    def __init__(self, host: str, port: int):
        import pykx as kx  # imported lazily; the fallback must not need it

        self.kx = kx
        self.host = host
        self.port = port
        self.q = kx.QConnection(host=host, port=port)
        self.ticks: TickSet | None = None
        self._ensure_analytics()

    @property
    def label(self) -> str:
        return f"kdb+ @ {self.host}:{self.port}"

    def info(self) -> dict:
        return {
            "engine": self.name,
            "label": self.label,
            "detail": "analytics computed inside kdb+ by q/analytics.q over IPC",
            "kdb_host": self.host,
            "kdb_port": self.port,
            "kdb_reachable": True,
            "reason": "",
        }

    def _ensure_analytics(self) -> None:
        """Define q/analytics.q's functions remotely if the process lacks them.

        A process started with ``q q/init.q -p 5000`` already has them; this
        covers a bare ``q -p 5000``. The definitions sent are the repo's own.
        """
        missing = bool(self.q('{not all `vwap`ohlcv`realizedVol`spread in key `.}').py())
        if missing:
            for stmt in _q_statements(REPO_ROOT / "q" / "schema.q"):
                self.q(stmt)
            for stmt in _q_statements(REPO_ROOT / "q" / "analytics.q"):
                self.q(stmt)

    def _syms(self, syms):
        return self.kx.SymbolVector(list(syms))

    def load(self, ts: TickSet) -> TickSet:
        """Push the generated ticks into kdb+ and time the insert.

        The reported ticks/sec is then a real measurement of IPC ingestion into
        kdb+ on whatever hardware the q process runs on.
        """
        self.ticks = ts
        self.q("delete from `trade; delete from `quote; delete from `orderbook;")
        t0 = time.perf_counter()
        self.q("{`trade insert x}", self.kx.toq(_trades_for_q(ts.trades)))
        ingest_ms = (time.perf_counter() - t0) * 1000.0
        self.q("{`quote insert x}", self.kx.toq(_quotes_for_q(ts.quotes)))
        self.q("{`orderbook insert x}", self.kx.toq(ts.orderbook))
        ts.ingest_ms = ingest_ms
        ts.ingest_ticks_per_sec = len(ts.trades) / (ingest_ms / 1000.0) if ingest_ms else 0.0
        ts.ingest_target = f"kdb+ over IPC @ {self.host}:{self.port}"
        return ts

    # --- queries ---------------------------------------------------------
    def vwap(self, syms):
        return self.q("{vwap[trade;x]}", self._syms(syms)).pd().reset_index()

    def twap(self, syms):
        return self.q("{twap[trade;x]}", self._syms(syms)).pd().reset_index()

    def ohlcv(self, syms, freq=1):
        df = self.q("{ohlcv[trade;x;y]}", self._syms(syms), int(freq)).pd().reset_index()
        # q returns `bar` as a minute type; normalise to minutes-since-midnight
        # plus an HH:MM label so both engines return the same shape.
        df["bar"] = df["bar"].map(_minute_to_int)
        df["bar_label"] = df["bar"].map(lambda m: f"{int(m) // 60:02d}:{int(m) % 60:02d}")
        df["sym"] = df["sym"].astype(str)
        return df[["sym", "bar", "bar_label", "open", "high", "low", "close", "volume"]]

    def realized_vol(self, syms):
        df = self.q("{realizedVol[trade;x]}", self._syms(syms)).pd().reset_index()
        df["sym"] = df["sym"].astype(str)
        return df

    def spread(self, syms):
        df = self.q("{spread[quote;x]}", self._syms(syms)).pd().reset_index()
        df["sym"] = df["sym"].astype(str)
        return df

    def top_of_book(self, syms):
        df = self.q("{topOfBook[orderbook;x]}", self._syms(syms)).pd()
        df["sym"] = df["sym"].astype(str)
        return df.reset_index(drop=True)

    def depth(self, syms):
        df = self.q("{select from orderbook where sym in x}", self._syms(syms)).pd()
        df["sym"] = df["sym"].astype(str)
        return df.sort_values("level").reset_index(drop=True)

    def rolling_vol(self, syms, freq=1, window=20):
        # The rolling series is a presentation layer over the q bars, exactly as
        # python/analytics.py does it (it also post-processes q output in pandas).
        bars = self.ohlcv(syms, freq)
        return ap.rolling_vol(bars, window=window, freq=freq)


def _minute_to_int(v) -> int:
    """q ``minute`` -> minutes since midnight, whatever PyKX hands back."""
    if hasattr(v, "hour") and hasattr(v, "minute"):
        return int(v.hour) * 60 + int(v.minute)
    if isinstance(v, str):
        h, m = v.split(":")[:2]
        return int(h) * 60 + int(m)
    return int(pd.to_timedelta(v).total_seconds() // 60)


def _trades_for_q(trades: pd.DataFrame) -> pd.DataFrame:
    """Column order/typing of the ``trade`` table in q/schema.q."""
    out = pd.DataFrame(
        {
            "time": pd.to_datetime(trades["time"]) - pd.to_datetime(trades["time"]).dt.normalize(),
            "sym": trades["sym"].astype(str),
            "price": trades["price"].astype(float),
            "size": trades["size"].astype("int64"),
            "side": trades["side"].astype(str),
        }
    )
    return out


def _quotes_for_q(quotes: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "time": pd.to_datetime(quotes["time"]) - pd.to_datetime(quotes["time"]).dt.normalize(),
            "sym": quotes["sym"].astype(str),
            "bid": quotes["bid"].astype(float),
            "ask": quotes["ask"].astype(float),
            "bsize": quotes["bsize"].astype("int64"),
            "asize": quotes["asize"].astype("int64"),
        }
    )


def detect(host: str = KDB_HOST, port: int = KDB_PORT, timeout: float = KDB_CONNECT_TIMEOUT):
    """Return a KdbEngine if kdb+ is reachable, otherwise a PandasEngine.

    Never raises: any failure degrades to pandas with the reason recorded.
    """
    if os.environ.get("KDB_DISABLE", "").lower() in ("1", "true", "yes"):
        return PandasEngine(reason="kdb+ probing disabled by KDB_DISABLE")
    if not _port_open(host, port, timeout):
        return PandasEngine(
            reason=f"no process listening on {host}:{port} "
            f"(kdb+ needs a licensed, registered install)"
        )
    try:
        import pykx  # noqa: F401
    except Exception as exc:  # pragma: no cover - depends on host packages
        return PandasEngine(reason=f"{host}:{port} is open but PyKX is not installed ({exc})")
    try:
        return KdbEngine(host, port)
    except Exception as exc:  # pragma: no cover - depends on host packages
        return PandasEngine(reason=f"kdb+ handshake failed: {exc}")
