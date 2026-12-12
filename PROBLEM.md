# PROBLEM.md — problem statement and scope

## 1. Problem statement

Engineers choosing a database for a workload (read-heavy lookups, joins,
aggregations, simple CRUD) are given vendor benchmarks, blog posts, and
single-query micro-benchmarks that are **not comparable**: different schemas,
different row counts, different query shapes, different result-set sizes. The
result is anecdote-driven database choice.

This repository removes the ambiguity by giving every database the *same*
dataset and the *same* logical operations, then timing them on the machine the
user actually has.

**One-line statement:** produce a repeatable, apples-to-apples timing
comparison of SQL Server, PostgreSQL, MongoDB and Redis on an identical
`users` + `orders` workload, on any machine, with zero database-specific code
in the benchmarking engine.

## 2. Target users

| User | What they need from this tool |
|---|---|
| Backend engineer | Evidence for a database choice on their own hardware |
| Student / learner | A worked comparison of relational, document, and key-value stores doing the same job |
| DBA / platform engineer | A quick "how much does indexing actually help here" check per engine |
| Reviewer / recruiter | A runnable demo of adapter-pattern design and benchmark methodology |
| AI coding agent | A well-structured, documented codebase to extend (see AGENTS.md) |

## 3. Goals

1. **Fairness** — identical seeded dataset (`users`: N rows, `orders`:
   `ORDERS_PER_USER` per user), identical logical operations per engine.
2. **Reproducibility** — `--init` recreates the dataset from scratch; every
   run starts from the same state.
3. **Partial availability** — running 1, 2, 3 or 4 databases is valid; the
   missing ones are reported, not fatal.
4. **Actionable output** — CSV data, PNG charts, and a plain-text report with
   ranking, per-operation winners, indexing impact, and recommendations.
5. **Low friction** — three entry points (menu, flags, browser dashboard)
   sharing one engine; dashboard adds no runtime dependency.
6. **Extensibility** — a new database can be added behind `DatabaseAdapter`
   without modifying the engine, CLI, dashboard, or reports.

## 4. Scope

### In scope

- SQL Server (pyodbc), PostgreSQL (psycopg2), MongoDB (pymongo), Redis
  (redis-py) adapters.
- Operations: `insert`, `select`, `update`, `delete`, `join`, `aggregate`.
- Workload suites: Simple SELECT, JOIN Query, Aggregation Query, Indexing
  Impact (indexed vs unindexed), full CRUD suite (including parallel
  operations).
- Index toggling per adapter (`toggle_indexes`).
- Statistics per database per workload: min, max, avg, median, stdev.
- Reports: CSV (`benchmark_reports/csv_data/`), PNG
  (`benchmark_reports/graphs/`), text
  (`benchmark_reports/benchmark_report_<ts>.txt`).
- Local web dashboard: seed, run, report, reset, reconnect, live log,
  timing board, report file browser.
- Docker Compose for local databases.
- Env-driven configuration with no hardcoded credentials.

### Out of scope (do not add without a decision record)

- Authentication / multi-user hosting for the dashboard.
- Cloud-managed database provisioning.
- SQL parser or arbitrary user-supplied query benchmarking.
- Historical result persistence across processes (results are in-memory and
  lost when the process exits; only report *files* persist).
- Mobile app, npm toolchain, or SPA framework for the dashboard.
- Load testing beyond the built-in thread-based parallel mode.

## 5. Constraints

| Constraint | Source |
|---|---|
| Python 3.9+ | README, CONTRIBUTING.md, `from __future__ import annotations` everywhere |
| Dashboard must run on the standard library only | `webapp.py` docstring; DECISIONS.md ADR-006 |
| No CDN / build step in `web/` | AGENTS.md rule 4; `web/index.html` references only `styles.css` and `app.js` |
| All credentials via env / `.env`, never committed | `config.py` docstring; `.gitignore` line 2 |
| SQL Server requires the Microsoft ODBC Driver (17 or 18) on the host | README Requirements |
| Redis is key-value: secondary indexes must be maintained by hand | `adapters/redis_adapter.py` module docstring |
| Engine, CLI, dashboard, reports stay adapter-agnostic | AGENTS.md rule 1 |
| Timings are single-machine measurements — not portable absolutes | README "Sample output" |

## 6. Acceptance criteria

A change is acceptable when all of these hold:

1. `python -m compileall -q main.py src` exits 0.
2. `node --check web/app.js` exits 0 (when `web/` is touched).
3. `python main.py --help` prints all flags listed in ARCHITECTURE.md §5.
4. `python main.py --init --dataset-size 100 --select --crud --report` against
   at least one live database produces a text report, CSVs, and PNGs in the
   report directory, and the report lists **only connected** databases.
5. An unreachable database is skipped with `Failed to connect to <name>: ...`
   in the log; the remaining databases still benchmark.
6. Running `--init` twice yields the same dataset size (no growth/duplicates).
7. `python main.py --serve` serves `index.html`, `styles.css` and `app.js`, and
   `GET /api/status` responds while a job is running.
8. No `.env`, `__pycache__/`, `*.pyc`, or `benchmark_reports/` content is
   staged for commit.

## 7. Edge cases to preserve behaviour for

| Edge case | Expected behaviour | Where enforced |
|---|---|---|
| Zero databases reachable | CLI logs an error and exits cleanly; dashboard stays up and shows per-engine errors | `cli.main()`, `WebState.connect()` |
| One database fails to seed | It is disconnected and excluded; others continue; results reset | `DatabaseBenchmarker.initialize_databases()` |
| Malformed integer env var (`POSTGRES_PORT=abc`) | Warning logged, default used, no crash | `config._int_env()` |
| `ORDERS_PER_USER` large enough to exceed Postgres' 65535 bound-parameter limit | Order rows are chunked into safe inserts | `postgres_adapter._MAX_ROWS_PER_INSERT` |
| Operation raises for one database | Error logged, rollback attempted, that database simply has no sample for that run | `DatabaseBenchmarker.benchmark_query()` |
| `iterations < 1` / `dataset_size < 1` | `ValueError` from the engine; `argparse` rejects on the CLI | `benchmarker.py`, `cli.main()` |
| Dashboard body larger than 1 MB or negative `Content-Length` | Rejected with 413 / 400 | `webapp.MAX_BODY_BYTES`, `do_POST` |
| Path traversal (`/static/../README.md`, `/reports/../x`) | 404 | `_safe_join()` |
| Job already running | 409 Conflict for run/init/report/reset/reconnect | `WebState._start`, `do_POST` |
| Report requested with no results | CLI logs an error; dashboard returns 409 with a clear message | `cli.run_from_args`, `WebState.start_report` |
| Query name with spaces/punctuation used as a file name | Slugified | `reports._slug()` in csv/chart reports |
| Fewer than 4 databases produced data | Charts and text report only list those present | `chart_report._ordered_databases`, `text_report._database_names` |
| Dashboard opened from `file://` with no server | Preview mode with clearly labelled sample data | `web/app.js` `enterPreview()` |
