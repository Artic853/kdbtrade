/ Table schemas. Sizes are longs (q's native integer); timespan gives
/ nanosecond resolution intraday timestamps.
trade:([] time:`timespan$(); sym:`symbol$(); price:`float$(); size:`long$(); side:`char$());
quote:([] time:`timespan$(); sym:`symbol$(); bid:`float$(); ask:`float$(); bsize:`long$(); asize:`long$());

/ Order book snapshot, one row per (sym; depth level)
orderbook:([] sym:`symbol$(); level:`long$(); bid:`float$(); bsize:`long$(); ask:`float$(); asize:`long$());
