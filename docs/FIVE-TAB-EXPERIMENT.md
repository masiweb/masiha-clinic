# Five-tab importer experiment

This branch contains an isolated test, not a production importer. It opens five actual Chromium tabs on synthetic pages intercepted by Playwright. No Boghrat connection, clinic session, patient data, database write or production configuration is used.

Run with a Python environment containing Playwright and Chromium:
```sh
python tests/five_tab_experiment.py
```

The test compares one and five tabs over 12 pages of 120 synthetic unique IDs, dynamically assigns the next unclaimed page, enforces a shared per-ID claim, simulates a duplicate and a failed record, and performs a reconciliation sweep.

Production integration still requires durable per-run page leases, account-scoped per-patient leases, protection of active target locations during concurrent page admission, a single transactional write coordinator or an equivalent atomic claim protocol, global rate and quota enforcement, a stop barrier, and verified list-end and pagination reconciliation. A worker must never publish an incomplete record as complete. The current production worker's global RUN/location variables and its single-tab lock must not be shared across concurrent worker threads.

Production pilot: only after validating the transaction/claim model and resource limits in an isolated installation, run a bounded authorized sample with verified identity, files, forms, finance and rollback behavior. Compare real elapsed throughput and errors against single-tab operation. Do not infer real throughput from synthetic timings. Do not promote this experiment to main as a live importer.
