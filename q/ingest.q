/ Tick generation and CSV ingestion.

/ Generate n simulated trades across a symbol universe and insert into `trade.
/ Times are sorted random offsets across the 6.5h session; prices follow a
/ random walk so downstream analytics (vol, OHLCV) look sane.
genTicks:{[n;universe]
  times:0D09:30 + asc n?0D06:30:00.000000000;
  syms:n?universe;
  prices:abs 100f + sums -0.05 + n?0.1;
  sizes:1 + n?1000;
  sides:n?"BS";
  `trade insert (times;syms;prices;sizes;sides);
  count trade}

/ Matching quotes: mid +/- half a random spread.
genQuotes:{[n;universe]
  times:0D09:30 + asc n?0D06:30:00.000000000;
  syms:n?universe;
  mids:abs 100f + sums -0.05 + n?0.1;
  spreads:0.01 + n?0.05;
  bsizes:1 + n?500;
  asizes:1 + n?500;
  `quote insert (times;syms;mids - spreads%2;mids + spreads%2;bsizes;asizes);
  count quote}

/ Load ticks written by data/generator.py (columns: time,sym,price,size,side).
loadTicks:{[f]
  t:("TSFJ*";enlist ",") 0: hsym `$f;
  `trade insert select `timespan$time, sym, price, size, side:first each side from t;
  count trade}

/ Throughput benchmark: inserts n ticks, prints ticks/sec.
benchIngest:{[n]
  delete from `trade;
  ms:system "t genTicks[",string[n];";`AAPL`MSFT`GOOGL`AMZN]";
  0N!"ticks/sec: ",string floor n % ms % 1000;
  floor n % ms % 1000}

/ Run: genTicks[1000000;`AAPL`MSFT`GOOGL`AMZN]
