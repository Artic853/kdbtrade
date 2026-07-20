/ Core analytics. All take a table and a symbol list so they work on both
/ in-memory and loaded partitions.

/ Volume-weighted average price
vwap:{[t;s] select vwap:size wavg price by sym from t where sym in s}

/ Time-weighted average price (equal-weight over ticks)
twap:{[t;s] select twap:avg price by sym from t where sym in s}

/ OHLCV bars, freq in minutes
ohlcv:{[t;s;freq]
  select open:first price, high:max price, low:min price, close:last price,
         volume:sum size
  by sym, bar:freq xbar time.minute
  from t where sym in s}

/ Realized volatility of tick-to-tick log returns, annualized with a
/ sqrt(252) day factor. Note: this treats each tick as one period; for a
/ calendar-time vol, compute returns on ohlcv close instead.
realizedVol:{[t;s]
  select vol:(sqrt 252) * dev 1 _ log price % prev price by sym from t where sym in s}

/ Average quoted bid-ask spread
spread:{[qt;s] select avgSpread:avg ask - bid by sym from qt where sym in s}

/ Top of book from a depth snapshot
topOfBook:{[ob;s] select from ob where sym in s, level = 1}
