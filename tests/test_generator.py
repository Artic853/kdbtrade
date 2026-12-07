import csv
import tempfile
import unittest
from pathlib import Path
from data.generator import market_ticks, generate_ticks, write_csv


class TestTicks(unittest.TestCase):
    def test_count_and_order(self):
        for n in (0, 1, 3, 4, 7, 10003):
            rows = list(market_ticks(n))
            self.assertEqual(len(rows), n)
            times = [r[0] for r in rows]
            self.assertEqual(times, sorted(times))

    def test_seed_and_legacy_api(self):
        self.assertEqual(list(market_ticks(25)), list(market_ticks(25)))
        self.assertIsInstance(generate_ticks("ABC", 2), list)
        with self.assertRaises(ValueError):
            market_ticks(-1)

    def test_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.csv"
            write_csv(market_ticks(7), path)
            with path.open(newline="") as fh:
                rows = list(csv.reader(fh))
            self.assertEqual(rows[0], ["time", "sym", "price", "size", "side"])
            self.assertEqual(len(rows), 8)
            self.assertTrue(all(r[-1] in ("B", "S") for r in rows[1:]))
