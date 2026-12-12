# ARCHITECTURE.md — system layout, data flow, and commands

## 1. High-level architecture

```
┌──────────────────────────── entry points ────────────────────────────┐
│  main.py  →  src/db_benchmark/cli.main()                              │
│      ├── interactive menu (no flags)                                  │
│      ├── argparse flags (--init --all --select ... --report)          │
│      └── --serve  →  webapp.serve()  →  HTTP API + web/ static assets │
└───────────────────────────────┬──────────────────────────────────────┘
                                │
                    ┌───────────▼────────────┐
                    │ DatabaseBenchmarker    │  timing engine + statistics
                    └───────────┬────────────┘
                                │  .adapters, .failures
                    ┌───────────▼────────────┐
                    │ ConnectionManager      │  one adapter per database
                    └───────────┬────────────┘
              ┌─────────┬───────┴───────┬──────────┐
      SqlServerAdapter PostgresAdapter MongoAdapter RedisAdapter
        (pyodbc)        (psycopg2)      (pymongo)    (redis-py)
                                │
                    ┌───────────▼────────────┐
                    │ reports/               │  CSV → PNG → text
                    └────────────────────────┘
```

Two invariants define the design:

- **Adapters are the only place that knows a database.** Everything above the
  adapter layer iterates over `ConnectionManager.adapters` and calls the same
  method names.
- **One engine, three front ends.** The CLI and the dashboard both construct a
  `DatabaseBenchmarker` over a `ConnectionManager`; the dashboard only adds
  job state and JSON serialisation.

## 2. Directory / file map

```
Cross-DataBase-Benchmarking-Tool/
├── main.py                              # entry point; inserts src/ on sys.path
├── requirements.txt                     # runtime deps (see §4)
├── docker-compose.yml                   # SQL Server 2022, postgres:16, mongo:7, redis:7
├── .env.example                         # env template (placeholders only)
├── .gitignore                           # ignores .env, venv, __pycache__, benchmark_reports, IDE dirs
├── LICENSE                              # MIT
├── README.md                            # user overview, quickstart, flags, troubleshooting
├── CONTRIBUTING.md                      # human contribution guide
├── AGENTS.md                            # AI agent entry contract (read first)
├── CONTEXT.md  PROBLEM.md  DESIGN.md  ARCHITECTURE.md  DECISIONS.md  TESTING.md
├── web/                                 # dashboard frontend (no build step)
│   ├── index.html                       # single page: topbar, hero, readouts, rack (controls), workbench
│   ├── styles.css                       # dark "timing board" theme, responsive at 1040/900/640px
│   └── app.js                           # vanilla JS: fetch API, polling, rendering, demo fallback
└── src/db_benchmark/
    ├── __init__.py
    ├── config.py                        # env → frozen dataclasses; load_dotenv() at import
    ├── connections.py                   # ConnectionManager: build/connect/disconnect/reset
    ├── benchmarker.py                   # DatabaseBenchmarker: seed, time, aggregate stats
    ├── cli.py                           # interactive menu + argparse; main()
    ├── webapp.py                        # WebState, HTTP handler, serve()
    ├── adapters/
    │   ├── __init__.py                  # exports MongoAdapter, PostgresAdapter, RedisAdapter, SqlServerAdapter
    │   ├── base.py                      # DatabaseAdapter ABC
    │   ├── sqlserver_adapter.py
    │   ├── postgres_adapter.py
    │   ├── mongo_adapter.py
    │   └── redis_adapter.py
    └── reports/
        ├── __init__.py                  # generate_report() = csv → charts → text
        ├── csv_report.py                # save_benchmark_data()
        ├── chart_report.py              # generate_visual_reports() (matplotlib Agg)
        └── text_report.py               # generate_text_report()
```

Generated at runtime (git-ignored): `benchmark_reports/` (default
`REPORT_DIR`) containing `csv_data/`, `graphs/`, and
`benchmark_report_<YYYYmmdd_HHMMSS>.txt`.

## 3. Runtime data flow

### 3.1 Startup (both front ends)

1. `main.py` prepends `src/` to `sys.path`, imports `db_benchmark.cli`.
2. Importing `cli` transitively imports `config` → which calls
   `load_dotenv()` and reads every env var into frozen dataclasses
   (`sqlserver_config`, `postgres_config`, `mongo_config`, `redis_config`,
   `app_config`) and imports `connections` → `adapters` → each driver module.
   **All driver libraries must be installed even for `--help`.**
3. `ConnectionManager()` builds the four adapters (connections are *not*
   opened yet in `__init__`).
4. `connect_all()` opens all four **concurrently** in a `ThreadPoolExecutor`,
   applying per-driver connect timeouts; failures are recorded in
   `manager.failures` and the adapter is dropped. Raises `RuntimeError` only
   if zero adapters remain.

### 3.2 Seeding (`--init` / dashboard "Seed databases")

`benchmarker.initialize_databases(dataset_size)` loops over connected
adapters sequentially, calling `adapter.initialize_schema(n)`:

- Drops and recreates `users` / `orders`, then bulk-inserts.
- Inserts are batched (`INSERT_BATCH_SIZE`, clamped per adapter) and indexes
  are created **after** the load.
- A failing adapter is disconnected and excluded from the run.
- Results from any previous dataset are cleared (`reset_results()`).
- Returns the list of successfully seeded adapter names.

### 3.3 Benchmarking

`benchmarker.benchmark_query(name, operation, iterations, parallel=False)`:

- For each iteration, for each connected adapter (sequentially, or one thread
  per adapter when `parallel=True`), calls `getattr(adapter, operation)()`
  wrapped by `time.perf_counter()` and then `adapter.commit()`.
- Exceptions are logged; `rollback()` is attempted; that database contributes
  no sample for the iteration.
- Reduces samples to `{min, max, avg, median, stdev}` per database and stores
  `results[name] = [stats]` (latest measurement only).

Workload naming is significant — reports parse these strings:

| Caller | Names produced |
|---|---|
| `run_all()` / flags | `Simple SELECT`, `JOIN Query`, `Aggregation Query`, `Indexing Impact (With Indexes)`, `Indexing Impact (Without Indexes)` + CRUD suite |
| `benchmark_crud_operations()` | `INSERT Operation`, `SELECT Operation`, `UPDATE Operation`, `DELETE Operation`, `Indexed SELECT (With/Without Indexes)`, `Indexed JOIN (With/Without Indexes)`, `Parallel SELECT`, `Parallel INSERT`, `Parallel UPDATE`, `Parallel JOIN` |
| Dashboard `/api/run` | `select` → `Simple SELECT`, `join` → `JOIN Query`, `aggregate` → `Aggregation Query`, `index` → `Indexing Impact ...`, `crud` → the CRUD suite |

`crud_results` is populated automatically for any name containing
`insert|select|update|delete` (case-insensitive), which is why the CRUD tab
and CRUD CSV include parallel and indexed-SELECT rows too.

### 3.4 Index toggling

`benchmark_query_with_index_toggle()` calls `toggle_indexes(True)`, benchmarks
`"<name> (With Indexes)"`, calls `toggle_indexes(False)`, benchmarks
`"<name> (Without Indexes)"`, and always restores indexes in a `finally`
block.

Per adapter: Postgres toggles planner GUCs (`enable_indexscan`,
`enable_bitmapscan`, `enable_indexonlyscan`); SQL Server uses
`ALTER INDEX ... REBUILD` / `DISABLE` on `idx_name`, `idx_email`, `idx_age`;
MongoDB and Redis inherit the no-op default from `DatabaseAdapter`.

### 3.5 Reporting

`reports.generate_report(benchmarker, report_dir)` (imported lazily so a
benchmark-only run does not pay pandas/matplotlib import cost):

1. `save_benchmark_data` → `csv_data/<slug>_<ts>.csv` + `crud_operations_<ts>.csv`
2. `generate_visual_reports` → `graphs/overall_performance_<ts>.png`,
   `graphs/<slug(query)>_<ts>.png`, `graphs/crud_timeline_<ts>.png`,
   `graphs/index_impact_<slug>_<ts>.png`
3. `generate_text_report` → `benchmark_report_<ts>.txt`

Charts use the non-interactive `Agg` backend (set before pyplot import) so
they work headless.

### 3.6 Dashboard flow

`python main.py --serve` → `webapp.serve(host, port, open_browser)`:

1. Verify `web/index.html` exists (`WEB_DIR` is resolved relative to
   `src/db_benchmark/webapp.py` → `<repo>/web`).
2. Create `WebState(auto_connect=False)`, attach `_RingHandler` to the root
   logger (keeps the last 400 log lines for the console panel).
3. `state.connect()` (partial connect is fine — the server stays up).
4. Start `ThreadingHTTPServer` with `daemon_threads=True`,
   `protocol_version="HTTP/1.1"`.
5. Optionally open a browser ~0.8 s later; block in `serve_forever()` until
   Ctrl+C, then close the server and connections.

The browser then polls: `/api/status` (0.35–0.9 s while a job runs),
`/api/job`, and refreshes `/api/results` + `/api/artifacts` when a job
finishes. Full route contract: DESIGN.md §4.

## 4. External dependencies

### Python runtime (`requirements.txt`)

| Package | Constraint | Used by |
|---|---|---|
| `pandas` | `>=2.0.0` | CSV export, chart data frames |
| `matplotlib` | `>=3.7.0` | PNG charts (`Agg` backend) |
| `pyodbc` | `>=5.0.0` | SQL Server adapter |
| `psycopg2-binary` | `>=2.9.0` | PostgreSQL adapter |
| `pymongo` | `>=4.6.0` | MongoDB adapter |
| `redis` | `>=5.0.0` | Redis adapter |
| `python-dotenv` | `>=1.0.0` | `.env` loading in `config.py` |

Standard library only otherwise (`http.server`, `threading`,
`concurrent.futures`, `statistics`, `argparse`, `logging`, `dataclasses`).

### System / infrastructure

- Python 3.9+ interpreter.
- Microsoft ODBC Driver 17 or 18 for SQL Server (host-level, not a pip
  package).
- Running database servers — optionally via `docker-compose.yml`:
  `mcr.microsoft.com/mssql/server:2022-latest`, `postgres:16`, `mongo:7`,
  `redis:7`.

### Dev-only

- Node.js — only for `node --check web/app.js` (syntax check); the browser
  does the real execution.

## 5. Environment variables (names + purpose only)

Loaded by `config.py` via `load_dotenv()`; `.env.example` documents defaults.

| Variable | Purpose | Default in code |
|---|---|---|
| `SQLSERVER_DRIVER` | ODBC driver name | `{ODBC Driver 17 for SQL Server}` |
| `SQLSERVER_HOST` | Server\instance | `localhost\SQL_INSTANCE` |
| `SQLSERVER_DATABASE` | Database name | `benchmark_db` |
| `SQLSERVER_TRUSTED_CONNECTION` | Use Windows integrated auth instead of UID/PWD | `true` |
| `SQLSERVER_USER` / `SQLSERVER_PASSWORD` | SQL auth credentials (used only when trusted connection is off) | empty |
| `SQLSERVER_TRUST_SERVER_CERTIFICATE` | Accept self-signed certs (Driver 18 default encryption) | `true` |
| `POSTGRES_HOST` / `POSTGRES_PORT` / `POSTGRES_DATABASE` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | PostgreSQL connection | `localhost` / `5432` / `benchmark_db` / `postgres` / empty |
| `MONGODB_HOST` / `MONGODB_PORT` / `MONGODB_DATABASE` | MongoDB connection | `localhost` / `27017` / `benchmark_db` |
| `REDIS_HOST` / `REDIS_PORT` / `REDIS_DB` / `REDIS_PASSWORD` | Redis connection | `localhost` / `6379` / `0` / none |
| `REPORT_DIR` | Output directory for CSV/PNG/text | `benchmark_reports` |
| `ORDERS_PER_USER` | Orders seeded per user | `5` |
| `INSERT_BATCH_SIZE` | Rows per seed batch (clamped per adapter) | `1000` |

Booleans accept `1/true/yes/y` (case-insensitive). Invalid integers log a
warning and fall back to the default. Never commit real values — only
`.env.example` belongs in git.

## 6. Setup / build / run commands

```bash
# Clone
git clone https://github.com/Abaidullah9/Cross-DataBase-Benchmarking-Tool.git
cd Cross-DataBase-Benchmarking-Tool

# Environment
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env                 # Windows: copy .env.example .env
```

```bash
# Databases (optional, Docker)
docker compose up -d
docker compose ps                    # SQL Server takes ~30s to become healthy
docker compose down                  # keep data; `down -v` wipes volumes
```

```bash
# Checks
python -m compileall -q main.py src
python main.py --help
node --check web/app.js
```

```bash
# Run
python main.py                                             # interactive menu
python main.py --init --all --iterations 5 --report         # scripted
python main.py --init --dataset-size 5000                   # reseed
python main.py --index --iterations 5 --report              # indexing impact only
python main.py --serve                                      # dashboard on 127.0.0.1:8000
python main.py --serve --port 9000 --no-browser             # dashboard, no auto-open
```

No build step exists; nothing is compiled or bundled. Tests: see TESTING.md.
