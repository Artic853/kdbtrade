# Deploying the KDBTrade web demo

The demo is a FastAPI app (`webapp/server.py`) serving one self-contained HTML
page. It has no build step, no npm, and no CDN dependency.

## The kdb+ situation, up front

kdb+ needs a per-user licence and a registered download from kx.com, so **it
cannot be installed on a free host and is not in the Docker image**. The demo
handles that honestly instead of pretending:

* At startup the server probes `$KDB_HOST:$KDB_PORT` (default
  `localhost:5000`). If a q process answers *and* PyKX is importable, every
  query is executed inside kdb+ by the functions in `q/analytics.q`.
* Otherwise it uses `webapp/analytics_pandas.py`, a pandas/numpy
  re-implementation of the same analytics, and the page badge reads
  `engine: pandas fallback (no kdb+ licence on this host)`.

The badge, `GET /api/engine`, and the `engine` field on every API response all
report the same thing. Nothing on the page claims kdb+ is running when it is not.

## One-click on Render (free tier)

1. Fork the repo (or use it directly).
2. Open
   `https://render.com/deploy?repo=https://github.com/Artic853/kdbtrade`
3. Render reads `render.yaml`, builds the `Dockerfile`, and starts the service
   on the **free** plan. No secrets are required.
4. Wait for the health check on `/healthz` to go green, then open the URL.

Free-tier caveats, all of them real:

* The instance sleeps after inactivity; the first request after a sleep takes
  ~30 s to wake.
* The disk is ephemeral. `usage.db` (the visitor counter) is wiped on every
  redeploy and the count honestly restarts at zero.
* ~0.1 shared vCPU and 512 MB RAM. On the 2-vCPU container this demo was
  developed on, the 500,000-tick cap took 3.2 s to generate, 0.29 s to ingest,
  and peaked at ~240 MB RSS; a free Render instance is slower than that and the
  cap is set with its 512 MB limit in mind. The ticks/sec figure on the page is
  measured on whatever hardware is actually running, and says so.

## Local

```bash
pip install -r requirements-web.txt
python -m uvicorn webapp.server:app --host 0.0.0.0 --port 8000
# open http://localhost:8000
```

Docker:

```bash
docker build -t kdbtrade-demo .
docker run --rm -p 8000:8000 kdbtrade-demo
```

## Pointing it at a real kdb+ instance

If you have a kdb+ licence, the demo will use it:

```bash
# 1. start the tick database from the repo root
q q/init.q -p 5000

# 2. build an image that contains PyKX, and point it at your q process
docker build --build-arg WITH_PYKX=1 -t kdbtrade-demo-kdb .
docker run --rm -p 8000:8000 \
  -e KDB_HOST=host.docker.internal -e KDB_PORT=5000 \
  kdbtrade-demo-kdb
```

Or without Docker:

```bash
pip install -r requirements-web.txt pykx
KDB_HOST=localhost KDB_PORT=5000 python -m uvicorn webapp.server:app --port 8000
```

The badge then reads `engine: kdb+ @ localhost:5000`, `/api/generate` pushes the
generated ticks into the `trade` table over IPC and reports the measured kdb+
ingestion rate, and VWAP / OHLCV / realized vol / spread / top-of-book are all
computed by `q/analytics.q` inside kdb+.

If the q process was started bare (`q -p 5000`) instead of with `q q/init.q`,
the server defines the schemas and analytics remotely from `q/schema.q` and
`q/analytics.q` on connect.

## Environment variables

| Variable | Default | Effect |
| --- | --- | --- |
| `PORT` | `8000` | Port to bind on `0.0.0.0`. Render/Fly inject this. |
| `KDB_HOST` | `localhost` | kdb+ host to probe at startup. |
| `KDB_PORT` | `5000` | kdb+ IPC port. |
| `KDB_TIMEOUT` | `1.0` | Seconds to wait for the probe socket. |
| `KDB_DISABLE` | unset | `1` skips the kdb+ probe entirely (pandas only). |
| `USAGE_DB` | `./usage.db` | SQLite file for the visitor/event counter. |
| `STARTUP_TICKS` | `50000` | Ticks generated at boot so the first view has data. |

What degrades without them: nothing breaks. Without `KDB_HOST`/`KDB_PORT` and
PyKX you get the pandas engine, clearly labelled. Without a writable
`USAGE_DB` path the counter badge simply hides itself rather than showing a
made-up number.

## Endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /` | The dashboard. |
| `GET /healthz` | Liveness, returns 200 with the active engine. |
| `GET /api/engine` | Which engine is active, why, and the current dataset's stats. |
| `POST /api/generate` | `{"n": 50000, "seed": 7}` — generate ticks, return the measured ingest rate. `n` is capped at 500,000. |
| `GET /api/vwap` | `?symbol=` — VWAP and TWAP. |
| `GET /api/ohlcv` | `?symbol=&interval=` — OHLCV bars at an N-minute interval. |
| `GET /api/volatility` | `?symbol=&interval=&window=` — realized vol plus the rolling series. |
| `GET /api/spread` | `?symbol=` — average quoted spread, per symbol. |
| `GET /api/topofbook` | `?symbol=` — level 1 plus the full depth snapshot. |
| `GET /api/usage`, `POST /api/usage/visit`, `POST /api/usage/event` | Real visit/event counters. |

## Tests

```bash
pip install pytest
pytest tests/ -q
```

`tests/test_engine_parity.py` contains a test that runs the *same* ticks through
kdb+ and through pandas and asserts VWAP/OHLCV/vol agree. It **skips** when no
kdb+ process is reachable, which is the case on the free host and was the case
on the machine where this demo was written — that test has therefore never been
executed. If you have a licence, run it; if it fails, `q/analytics.q` is the
reference implementation and the pandas file is what needs fixing.
