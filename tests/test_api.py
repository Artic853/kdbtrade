"""Endpoint smoke tests for the web demo (pandas path).

These run without kdb+ -- that is the point of the fallback engine.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from webapp.server import app  # noqa: E402


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    with TestClient(app) as c:
        yield c


def test_healthz(client):
    assert client.get("/healthz").json()["ok"] is True


def test_engine_reports_which_path_is_active(client):
    d = client.get("/api/engine").json()
    assert d["engine"] in ("pandas", "kdb+")
    # the label must never imply kdb+ when it is not there
    if d["engine"] == "pandas":
        assert not d["kdb_reachable"]
        assert "kdb+" in d["label"] and "fallback" in d["label"]
    assert d["max_ticks"] == 500_000


def test_generate_reports_a_measured_rate(client):
    d = client.post("/api/generate", json={"n": 5000, "seed": 3}).json()["dataset"]
    assert d["n_ticks"] == 5000
    assert d["ingest_ms"] > 0 and d["ingest_ticks_per_sec"] > 0


def test_generate_rejects_more_than_the_cap(client):
    assert client.post("/api/generate", json={"n": 10_000_000}).status_code == 422


def test_vwap_sits_between_the_session_high_and_low(client):
    v = client.get("/api/vwap?symbol=AAPL").json()
    bars = client.get("/api/ohlcv?symbol=AAPL&interval=5").json()["bars"]
    assert min(b["low"] for b in bars) <= v["vwap"] <= max(b["high"] for b in bars)


def test_ohlcv_bars_are_ordered_and_consistent(client):
    d = client.get("/api/ohlcv?symbol=MSFT&interval=15").json()
    bars = d["bars"]
    assert d["interval"] == 15 and len(bars) > 5
    assert [b["bar"] for b in bars] == sorted(b["bar"] for b in bars)
    for b in bars:
        assert b["low"] <= min(b["open"], b["close"]) <= max(b["open"], b["close"]) <= b["high"]
        assert b["volume"] > 0


def test_volatility_positive(client):
    d = client.get("/api/volatility?symbol=AAPL&interval=5&window=20").json()
    assert d["realized_vol"] > 0
    assert all(r["vol"] > 0 for r in d["rolling"])


def test_spread_positive(client):
    d = client.get("/api/spread?symbol=AAPL").json()
    assert d["avg_spread"] > 0
    assert len(d["per_symbol"]) == 4


def test_topofbook(client):
    d = client.get("/api/topofbook?symbol=GOOGL").json()
    assert d["top"]["level"] == 1
    assert d["top"]["ask"] > d["top"]["bid"]
    assert len(d["depth"]) == 5


def test_unknown_symbol_404s(client):
    assert client.get("/api/vwap?symbol=TSLA").status_code == 404


def test_usage_counter_starts_at_zero_and_counts_real_visits(client, tmp_path):
    before = client.get("/api/usage").json()["unique_visitors"]
    client.post("/api/usage/visit", json={"visitor_id": "test-visitor-1"})
    client.post("/api/usage/visit", json={"visitor_id": "test-visitor-1"})  # same day: no dupe
    after = client.get("/api/usage").json()["unique_visitors"]
    assert after == before + 1


def test_index_is_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "KDBTrade" in r.text
