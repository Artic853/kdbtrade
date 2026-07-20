"""IPC bridge to a running kdb+ process.

Uses PyKX in unlicensed (IPC-only) mode: start the server first with
    q q/init.q -p 5000
then connect from Python. PyKX replaces the long-deprecated pyq, which
never supported Windows.
"""

import pykx as kx


class KDBBridge:
    def __init__(self, host='localhost', port=5000):
        self.q = kx.QConnection(host=host, port=port)

    # --- ingestion -------------------------------------------------------
    def push_trade(self, symbol, price, size, side):
        self.q('{[s;p;z;d] `trade insert (.z.n;s;p;z;first d)}',
               kx.SymbolAtom(symbol), float(price), int(size), side)

    def push_quote(self, symbol, bid, ask, bsize, asize):
        self.q('{[s;b;a;bz;az] `quote insert (.z.n;s;b;a;bz;az)}',
               kx.SymbolAtom(symbol), float(bid), float(ask), int(bsize), int(asize))

    def gen_ticks(self, n, symbols):
        """Server-side generation of n random ticks (fast path)."""
        return self.q('genTicks', n, [kx.SymbolAtom(s) for s in symbols]).py()

    # --- analytics (defined in q/analytics.q, executed in kdb+) ----------
    def _syms(self, symbols):
        return kx.SymbolVector(list(symbols))

    def get_vwap(self, symbols):
        return self.q('{vwap[trade;x]}', self._syms(symbols)).pd()

    def get_twap(self, symbols):
        return self.q('{twap[trade;x]}', self._syms(symbols)).pd()

    def get_ohlcv(self, symbols, freq=1):
        return self.q('{ohlcv[trade;x;y]}', self._syms(symbols), freq).pd()

    def get_realized_vol(self, symbols):
        return self.q('{realizedVol[trade;x]}', self._syms(symbols)).pd()

    def get_spread(self, symbols):
        return self.q('{spread[quote;x]}', self._syms(symbols)).pd()

    def get_orderbook(self, symbol):
        return self.q('{select from orderbook where sym = x}',
                      kx.SymbolAtom(symbol)).pd()

    def close(self):
        self.q.close()
