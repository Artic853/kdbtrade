/ Partitioned persistence via .Q.dpft and tickerplant-style journal replay.

/ Save an in-memory table as a date partition, splayed and parted by sym.
/ .Q.dpft[dir; partition; parted-field; table-name] — the table is passed BY
/ NAME and must exist in the root namespace.
/ Example: savePartition["db"; .z.d; `trade]
savePartition:{[db;dt;tbl] .Q.dpft[hsym `$db;dt;`sym;tbl]}

/ Map a partitioned database into the session (trade/quote become
/ partitioned tables queryable with a date constraint).
loadDb:{[db] system "l ",db}

/ Query one date from a mapped partitioned table.
/ Example: loadPartition[`trade; 2026.07.20]
loadPartition:{[tbl;dt] ?[tbl;enlist (=;`date;dt);0b;()]}

/ Replay a tickerplant journal: -11! streams each logged message back
/ through .z.ps, re-applying inserts in order.
replayJournal:{[jfile] -11!hsym `$jfile}
