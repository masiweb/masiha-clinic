# Five-tab importer experiment

This branch contains an isolated test, not a production importer. It opens five actual Chromium tabs on synthetic pages intercepted by Playwright. No Boghrat connection, clinic session, patient data, database write or production configuration is used.

Run with a Python environment containing Playwright and Chromium:
```sh
python tests/five_tab_experiment.py
```

The test compares one and five tabs over 12 pages of 120 synthetic unique IDs, dynamically assigns the next unclaimed page, enforces a shared per-ID claim, simulates a duplicate and a failed record, and performs a reconciliation sweep.

Production integration still requires durable per-run page leases, account-scoped per-patient leases, protection of active target locations during concurrent page admission, a single transactional write coordinator or an equivalent atomic claim protocol, global rate and quota enforcement, a stop barrier, and verified list-end and pagination reconciliation. A worker must never publish an incomplete record as complete. The current production worker's global RUN/location variables and its single-tab lock must not be shared across concurrent worker threads.

Production pilot: only after validating the transaction/claim model and resource limits in an isolated installation, run a bounded authorized sample with verified identity, files, forms, finance and rollback behavior. Compare real elapsed throughput and errors against single-tab operation. Do not infer real throughput from synthetic timings. Do not promote this experiment to main as a live importer.

## Bounded integration pilot

`importer/parallel_pilot.py` is an explicit opt-in experimental entrypoint for a running ID-mode run, with five independent worker processes, a shared admission/write lock, in-memory ID claims, and a separate shared browser startup lock. The experiment pauses after scanning pages 1–10; it never claims the full source list is complete. The bridge excludes IDs currently claimed by other workers to preserve the bound row location. Existing single-tab entrypoint stays unchanged. Do not run the pilot alongside the production worker; the shared worker lock must be available. Start only with a manually authenticated reception tab; no automated login is attempted. This prototype passed a disposable MariaDB admission test and concurrent claim test. The first live attempt was stopped before any new record when the manual browser exited; end-to-end real-source processing is not yet validated. Crash recovery, whole-list coverage and dashboard tab status remain unvalidated. Keep on this experiment branch.
