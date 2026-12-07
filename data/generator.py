"""Generate realistic tick data (exponential arrivals + Brownian prices)
and write it as CSV that q/ingest.q's loadTicks can ingest."""

import csv
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

from heapq import merge
from math import sqrt


def iter_ticks(symbol, n=1_000_000, start_price=100.0, annual_vol=0.20,
                   ticks_per_second=1000.0, seed=None):
    """Brownian-motion ticks. annual_vol is scaled down to per-tick moves
    assuming 252 trading days * 23400 seconds * ticks_per_second."""
    if n < 0 or ticks_per_second <= 0 or start_price <= 0 or annual_vol < 0:
        raise ValueError("Check count, tick rate, starting price and volatility")
    rng = random.Random(seed)
    per_tick_sigma = annual_vol / sqrt(252 * 23400 * ticks_per_second)

    price = start_price
    time = datetime(2026, 7, 20, 9, 30, 0)
    for _ in range(n):
        time += timedelta(seconds=rng.expovariate(ticks_per_second))
        price *= 1 + rng.gauss(0, per_tick_sigma)
        yield (time, symbol, round(price, 2), rng.randint(1, 1000),
                      'B' if rng.random() > 0.5 else 'S')


def generate_ticks(*args, **kwargs):
    """Keep the list API for existing notebook users."""
    return list(iter_ticks(*args, **kwargs))


def market_ticks(count, seed=42):
    """Merge four sorted streams using one lookahead tick per symbol."""
    if count < 0:
        raise ValueError("count must be non-negative")
    symbols = ('AAPL', 'MSFT', 'GOOGL', 'AMZN')
    whole, extra = divmod(count, len(symbols))
    streams = [iter_ticks(sym, whole + (i < extra), seed=seed + i)
               for i, sym in enumerate(symbols)]
    return merge(*streams, key=lambda tick: tick[0])


def write_csv(ticks, path):
    with open(path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['time', 'sym', 'price', 'size', 'side'])
        for time, sym, price, size, side in ticks:
            w.writerow([time.strftime('%H:%M:%S.%f')[:-3], sym, price, size, side])


if __name__ == '__main__':
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1_000_000
    out = Path(__file__).resolve().parent / 'ticks.csv'
    write_csv(market_ticks(n), out)
    print(f"wrote {n} ticks to {out}")
    print("ingest in q (from repo root):  q q/init.q  then  loadTicks[\"data/ticks.csv\"]")
