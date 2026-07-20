/ Entry point — run FROM THE REPO ROOT:  q q/init.q -p 5000
/ Loads schemas + analytics and leaves the process listening for IPC
/ (the Python bridge connects to this port).
\l q/schema.q
\l q/ingest.q
\l q/analytics.q
\l q/persistence.q
-1 "kdbtrade loaded. tables: ",", " sv string tables[];
