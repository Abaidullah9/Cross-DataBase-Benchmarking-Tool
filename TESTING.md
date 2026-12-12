# TESTING.md — verification strategy and current status

## 0. Status snapshot

Recorded by the documentation audit on branch `main` at commit `7031b5f`.
Re-run the commands below and update this table whenever you change code.

| Check | Command | Result | Notes |
|---|---|---|---|
| Python syntax | `python -m compileall -q main.py src` | **PASS** (exit 0) | Ran on Python 3.12.11 |
| JS syntax | `node --check web/app.js` | **PASS** (exit 0) | Ran on Node v24.15.0 |
| CLI parses / `--help` | `python main.py --help` | **BLOCKED** in the audit environment | Fails with `ModuleNotFoundError: No module named 'pymongo'` — dependencies are not installed there. This is a dependency prerequisite, not a source defect. |
| Dashboard runtime | `python main.py --serve --no-browser` | **NOT RUN** in the audit environment | Requires the same dependencies |
| Database integration | `python main.py --init --dataset-size 100 --select --crud --report` | **NOT RUN** | Requires live database servers |
| Automated test suite | — | **DOES NOT EXIST** | No test directory, no test runner, no CI workflow |

Environment used for the audit:
`Python 3.12.11`, `Node v24.15.0`, `git 2.56.0`; installed packages checked with
`python -c "import importlib.util ..."` →
`pyodbc`, `psycopg2`, `pymongo`, `redis`, `pandas`, `matplotlib`, `dotenv`,
`pytest` are **all absent**.

## 1. Levels of testing that exist today

| Level | What exists | How to run |
|---|---|---|
| Static / syntax | `compileall` (Python), `node --check` (JS) | §2 |
| Import / smoke | `python main.py --help` (exercises imports, env parsing, argparse) | §2 |
| Manual integration | Real runs against live databases | §3 |
| End-to-end dashboard | Start `--serve`, exercise every control | §4 |

## 2. Static checks (fast; need only Python + Node)

```bash
python -m compileall -q main.py src      # must exit 0
node --check web/app.js                  # must exit 0
git status --short                       # nothing unintended staged
```

These catch syntax errors and are the minimum gate before any commit. They do
**not** execute code.

Optional, once dependencies are installed:

```bash
python main.py --help                    # imports every module, parses env, prints flags
python -c "from db_benchmark.config import app_config, postgres_config; print(app_config, postgres_config)"
```

(Run the second command from `src/`, or add `src` to `PYTHONPATH`.)

## 3. Integration checks (need databases)

### 3.1 Bring up the databases

```bash
docker compose up -d
docker compose ps                        # wait until all four are healthy (SQL Server ~30s)
cp .env.example .env                     # defaults already match docker-compose.yml
```

### 3.2 Small end-to-end run

```bash
python main.py --init --dataset-size 100 --select --crud --report
```

Expected:

- Log lines `Connected to <db>` for reachable engines and
  `Failed to connect to <db>: ...` for the others.
- `benchmark_reports/benchmark_report_<ts>.txt`, files in
  `benchmark_reports/csv_data/`, several PNGs in `benchmark_reports/graphs/`.
- Every table/section lists **only** the connected engines.

### 3.3 Per-area checks

| Area | Command | What to confirm |
|---|---|---|
| Seeding idempotency | Run `--init --dataset-size 100` twice | Same row counts; no duplicates; Redis `DBSIZE` stable |
| Partial failure | Stop one container (`docker compose stop postgres`) and re-run | PostgreSQL reported as failed, the other three still benchmark |
| Index impact | `python main.py --index --iterations 5 --report` | `(With Indexes)` / `(Without Indexes)` pairs appear; Postgres/SQL Server show a non-zero delta; MongoDB/Redis show ~0 by design (ADR-013) |
| Iterations guard | `python main.py --iterations 0` | `argparse` error: `--iterations must be at least 1` |
| Dataset guard | `python main.py --dataset-size 0` | `argparse` error: `--dataset-size must be at least 1` |
| Bad env value | Set `POSTGRES_PORT=abc` and run | Warning `Ignoring invalid POSTGRES_PORT=...`, run proceeds |
| All databases down | `docker compose stop`, then run | `Could not connect to any database...` logged, exit without traceback |
| Interactive menu with zero databases | Start with nothing reachable | Connecting exits with the error above; menu options 2/3 print "No databases are connected..." |
| Report without results | `python main.py --report` (no benchmark flags) | `No benchmark results to report - run a benchmark in the same invocation.` |

### 3.4 Report content assertions

- CSV header is exactly
  `Query,Database,Min_Time_sec,Max_Time_sec,Avg_Time_sec,Median_Time_sec,Std_Dev_sec,Timestamp`
  (CRUD file: `Operation,Database,Execution_Time,Timestamp,Operation_Type`) —
  see ADR-018.
- Chart file names are slugified (e.g.
  `graphs/simple_select_<ts>.png`, `graphs/index_impact_indexing_impact_<ts>.png`).
- Text report contains `PERFORMANCE SUMMARY`, `OVERALL PERFORMANCE`, and —
  when the CRUD suite ran — `CRUD OPERATION ANALYSIS`.

## 4. Manual dashboard checklist (end-to-end)

```bash
python main.py --serve --no-browser --port 8000
# then open http://127.0.0.1:8000/
```

- [ ] Page loads with `styles.css` and `app.js` applied (no 404s in devtools).
- [ ] Connection rows show the real state of each engine; unreachable engines
      display the connect error text.
- [ ] Badge shows `ALL ONLINE`, `PARTIAL`, or `OFFLINE` as appropriate.
- [ ] **Seed databases** starts a job, the log streams, and status keeps
      updating while it runs (no frozen page).
- [ ] **Run benchmarks** with a workload subset updates the Timing board;
      lanes show relative bars and the fastest engine is marked `LEADER`.
- [ ] Workloads `S/J/A/I/C` keys toggle checkboxes when no input is focused.
- [ ] **Generate reports** makes `/reports/...` links appear and open the files.
- [ ] **Clear** resets the board; while a job runs it is rejected
      (button disabled; the API also returns 409).
- [ ] **Reconnect** picks up a database that was started after the server.
- [ ] Opening `web/index.html` directly (no server) shows the preview banner
      and sample data; actions show a toast instead of doing anything.
- [ ] `GET /api/status`, `/api/results`, `/api/artifacts`, `/api/job` return the
      shapes in DESIGN.md §4.
- [ ] `GET /static/../README.md` and `/reports/../README.md` return 404.

## 5. Test data / fixtures

- No fixtures are committed. The dataset is generated deterministically by
  each adapter's `initialize_schema(n)`:
  users 1..n with `age = id % 80 + 18` (18–97), emails `user<id>@example.com`,
  and `ORDERS_PER_USER` orders per user with
  `amount = (user_id * j) % 1000`, `product = "Product (user_id + j) % 10"`.
- Default dataset: `--dataset-size 1000`, `ORDERS_PER_USER=5`
  (1,000 users, 5,000 orders).
- The dashboard's preview data (`demoStatus`, `demoResults`, `demoSeries`,
  `demoFiles` in `web/app.js`) is UI sample data only — never used as results.

## 6. Known test gaps

1. **No automated tests.** There is no `tests/` directory and no `pytest`
   dependency; `pytest` is not installed in the audit environment.
2. **No CI.** No `.github/workflows` directory exists.
3. **Dashboard backend untested in this environment.** `webapp.py` imports the
   adapters, which require all drivers, so no HTTP route could be exercised
   during the audit. A stubbed-driver smoke test is the highest-value addition
   (see CONTEXT.md next steps).
4. **Adapter behaviour is only covered by manual runs.** Seeding chunking,
   index toggling, and `toggle_indexes` restoration have no unit tests.
5. **Report generators have no golden-file tests.**
6. **No performance regression guard** for seeding speed.

## 7. Suggested first tests (when adding a suite)

```python
# tests/test_benchmarker.py — no database needed
#   - benchmark_query with a fake adapter: stats shape, one entry per name,
#     raises on iterations < 1 and on zero adapters
#   - initialize_databases drops failing adapters and resets results
# tests/test_config.py — set env vars, re-import config, assert clamping
# tests/test_webapp.py — build WebState with stubbed adapters, drive
#   _make_handler over a ThreadingHTTPServer on port 0: routes, 404s on
#   traversal, 409s while a job runs, /api/status responsiveness
# tests/test_reports.py — run generate_report on synthetic results and assert
#   file names, CSV header, and presence of report sections
```

Adapter tests should be opt-in (marked `slow` / skipped when the server is
unreachable), so `pytest` stays green on machines without databases.

## 8. Commands cheat-sheet

```bash
python -m compileall -q main.py src            # syntax gate
node --check web/app.js                        # JS syntax gate
python main.py --help                          # CLI smoke (needs deps)
python main.py --init --dataset-size 100 --select --crud --report   # E2E
python main.py --serve --no-browser --port 8000                     # dashboard
pytest -q                                      # only once a suite exists
```
