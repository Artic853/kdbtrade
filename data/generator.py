"""Generate realistic tick data (exponential arrivals + Brownian prices)
and write it as CSV that q/ingest.q's loadTicks can ingest."""

import csv
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np


def generate_ticks(symbol, n=1_000_000, start_price=100.0, annual_vol=0.20,
                   ticks_per_second=1000.0, seed=None):
    """Brownian-motion ticks. annual_vol is scaled down to per-tick moves
    assuming 252 trading days * 23400 seconds * ticks_per_second."""
    rng = random.Random(seed)
    per_tick_sigma = annual_vol / np.sqrt(252 * 23400 * ticks_per_second)

    price = start_price
    time = datetime(2026, 7, 20, 9, 30, 0)
    ticks = []
    for _ in range(n):
        time += timedelta(seconds=rng.expovariate(ticks_per_second))
        price *= 1 + rng.gauss(0, per_tick_sigma)
        ticks.append((time, symbol, round(price, 2), rng.randint(1, 1000),
                      'B' if rng.random() > 0.5 else 'S'))
    return ticks


def write_csv(ticks, path):
    with open(path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['time', 'sym', 'price', 'size', 'side'])
        for time, sym, price, size, side in ticks:
            w.writerow([time.strftime('%H:%M:%S.%f')[:-3], sym, price, size, side])


if __name__ == '__main__':
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1_000_000
    out = Path(__file__).resolve().parent / 'ticks.csv'
    all_ticks = []
    for sym in ('AAPL', 'MSFT', 'GOOGL', 'AMZN'):
        all_ticks.extend(generate_ticks(sym, n // 4, seed=hash(sym) & 0xFFFF))
    all_ticks.sort(key=lambda t: t[0])
    write_csv(all_ticks, out)
    print(f"wrote {len(all_ticks)} ticks to {out}")
    print("ingest in q (from repo root):  q q/init.q  then  loadTicks[\"data/ticks.csv\"]")
