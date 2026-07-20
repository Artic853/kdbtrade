"""Plotting layer over the KDB bridge. All heavy aggregation happens in q;
Python only receives the (small) aggregated frames and draws them."""

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from bridge import KDBBridge


class QuantAnalytics:
    def __init__(self, host='localhost', port=5000):
        self.kdb = KDBBridge(host=host, port=port)

    def plot_price_volume(self, symbol, freq=1):
        df = self.kdb.get_ohlcv([symbol], freq=freq)
        df = df.reset_index()
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8), sharex=True)

        ax1.plot(df['bar'], df['close'], label='Close')
        ax1.set_title(f'{symbol} price ({freq}-minute bars)')
        ax1.legend()

        ax2.bar(df['bar'], df['volume'], width=0.0005, label='Volume')
        ax2.set_title(f'{symbol} volume')
        ax2.legend()

        plt.tight_layout()
        return fig

    def plot_spread_distribution(self, symbols):
        df = self.kdb.get_spread(symbols).reset_index()
        fig, ax = plt.subplots(figsize=(10, 5))
        ax.bar(df['sym'].astype(str), df['avgSpread'])
        ax.set_title('Average quoted bid-ask spread')
        ax.set_ylabel('Spread ($)')
        return fig

    def correlation_matrix(self, symbols, freq=5):
        closes = {}
        for sym in symbols:
            ohlcv = self.kdb.get_ohlcv([sym], freq=freq).reset_index()
            closes[sym] = ohlcv.set_index('bar')['close']
        return pd.DataFrame(closes).pct_change().corr()

    def volatility_regime(self, symbol, window=20, freq=1):
        ohlcv = self.kdb.get_ohlcv([symbol], freq=freq).reset_index()
        close = ohlcv.set_index('bar')['close']
        returns = np.log(close / close.shift(1))
        # Annualize per-minute bars: 252 days * 390 trading minutes.
        rolling_vol = returns.rolling(window).std() * np.sqrt(252 * 390 / freq)

        fig, ax = plt.subplots(figsize=(12, 6))
        ax.plot(rolling_vol.index, rolling_vol, label='Rolling vol')
        ax.axhline(rolling_vol.mean(), color='r', linestyle='--', label='Mean')
        ax.set_title(f'{symbol} volatility regime (window={window} bars)')
        ax.legend()
        return fig
