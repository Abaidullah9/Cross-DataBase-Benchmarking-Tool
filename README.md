# DB Benchmark Tool

A command-line tool that benchmarks and compares the performance of four
databases — **SQL Server**, **PostgreSQL**, **MongoDB**, and **Redis** —
running the exact same workload (inserts, selects, updates, deletes, joins,
aggregations, and indexed vs. non-indexed queries), then generates CSV
data, charts, and a text report so you can compare them side by side.

Built for anyone who wants a repeatable, apples-to-apples answer to
*"which database is actually faster for my workload?"*

---

## Table of contents

- [Why this tool exists](#why-this-tool-exists)
- [Features](#features)
- [How it works](#how-it-works)
- [Project layout](#project-layout)
- [Requirements](#requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
  - [Interactive menu](#interactive-menu)
  - [Command-line flags](#command-line-flags)
  - [Example workflows](#example-workflows)
- [Output / reports](#output--reports)
- [Extending the tool](#extending-the-tool)
- [Troubleshooting](#troubleshooting)
- [Roadmap ideas](#roadmap-ideas)
- [License](#license)

---

## Why this tool exists

Benchmarking databases fairly is harder than it sounds — different tools
use different schemas, different dataset sizes, and different query
shapes, which makes head-to-head comparisons meaningless. This project
seeds all four databases with the **same** synthetic dataset (`users` +
`orders`) and runs the **same** logical operations against each one
(translated into that database's native query language), so the timing
numbers are actually comparable.

## Features

- **Four databases, one workload** — SQL Server, PostgreSQL, MongoDB,
  and Redis are all seeded with identical `users` / `orders` data.
- **Full CRUD benchmarking** — Insert, Select, Update, Delete, each
  timed individually per database.
- **Join & aggregation benchmarks** — relational joins vs. MongoDB
  `$lookup` vs. manual Redis key-scans.
- **Indexing impact analysis** — every relevant query is run with
  indexes enabled and disabled so you can see the real-world cost/benefit
  of indexing per database.
- **Parallel execution mode** — operations can be run concurrently
  across databases using threads, to simulate concurrent load.
- **Automatic reporting** — every benchmark run can produce:
  - Raw timing data as CSV
  - Bar charts (overall comparison, per-query, CRUD timeline, indexing
    impact) as PNG
  - A readable `.txt` report with a summary and recommendations
- **Two ways to run it** — a guided interactive menu, or scriptable
  `argparse` flags for CI / automation.
- **No hardcoded credentials** — all connection details are read from
  environment variables via `.env`, so the repo is safe to make public.

## How it works

1. **Initialize** — each database gets a `users` table/collection/keyspace
   and an `orders` table/collection/keyspace, with configurable indexes
   and a configurable number of synthetic records (default 1,000 users,
   5 orders each).
2. **Benchmark** — a chosen operation (e.g. `select`) is called once per
   database, timed with `time.perf_counter()`, repeated for N iterations,
   and reduced to min/max/avg/median/stdev per database.
3. **Report** — the collected statistics are exported to CSV, rendered as
   matplotlib bar charts, and summarized into a text report that also
   ranks the databases and computes the average speed-up from indexing.

Every database is wrapped behind the same small adapter interface
(`connect`, `close`, `initialize_schema`, `insert`, `select`, `update`,
`delete`, `join`, `aggregate`, `toggle_indexes`, `commit`, `rollback`), so
the benchmarking engine itself has zero database-specific code — it just
calls the same method name on whichever adapter it's currently timing.

## Project layout

```
db-benchmark-tool/
├── main.py                        # Entry point — run this
├── requirements.txt                # Python dependencies
├── docker-compose.yml              # Optional: spin up all 4 DBs in containers
├── .env.example                    # Template for your DB credentials
├── .gitignore
├── LICENSE
├── README.md
└── src/db_benchmark/
    ├── __init__.py
    ├── config.py                   # Reads all settings from environment vars
    ├── connections.py              # Opens/closes every adapter as a group
    ├── benchmarker.py              # Core timing engine + statistics
    ├── cli.py                      # Interactive menu + argparse CLI
    ├── adapters/                   # One adapter per database, common interface
    │   ├── base.py                 # Abstract base class every adapter implements
    │   ├── sqlserver_adapter.py    # pyodbc
    │   ├── postgres_adapter.py     # psycopg2
    │   ├── mongo_adapter.py        # pymongo
    │   └── redis_adapter.py        # redis-py
    └── reports/                    # Report generation
        ├── csv_report.py
        ├── chart_report.py
        └── text_report.py
```

## Requirements

- **Python 3.9+**
- Running instances of the databases you want to benchmark (they don't
  all have to be local — anything reachable over the network works):
  - SQL Server
  - PostgreSQL
  - MongoDB
  - Redis
- The **Microsoft ODBC Driver for SQL Server** (17 or 18) installed on
  your machine — this is a system-level driver `pyodbc` depends on, not a
  Python package. See
  [Microsoft's install docs](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server)
  if `pyodbc.connect(...)` fails with a driver-not-found error.

If you only care about a subset of these databases, you can still run
the tool — connecting will fail for the ones you don't have running, and
the benchmarker will log the error and simply skip that database for
each operation rather than crashing.

## Installation

```bash
# 1. Clone the repository
git clone https://github.com/<your-username>/db-benchmark-tool.git
cd db-benchmark-tool

# 2. Create and activate a virtual environment
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt
```

## Configuration

All credentials and connection settings live in a `.env` file, which is
git-ignored so you never accidentally commit secrets.

```bash
cp .env.example .env
```

Then edit `.env`:

```ini
# --- SQL Server ---
SQLSERVER_DRIVER={ODBC Driver 17 for SQL Server}
SQLSERVER_HOST=localhost\SQL_INSTANCE
SQLSERVER_DATABASE=benchmark_db
SQLSERVER_TRUSTED_CONNECTION=yes
SQLSERVER_USER=
SQLSERVER_PASSWORD=

# --- PostgreSQL ---
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DATABASE=benchmark_db
POSTGRES_USER=postgres
POSTGRES_PASSWORD=changeme

# --- MongoDB ---
MONGODB_HOST=localhost
MONGODB_PORT=27017
MONGODB_DATABASE=benchmark_db

# --- Redis ---
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=0
REDIS_PASSWORD=
```

Optional tuning variables (also read from `.env`, with sensible defaults
if you leave them out):

| Variable             | Default               | Meaning                                        |
|----------------------|------------------------|-------------------------------------------------|
| `REPORT_DIR`          | `benchmark_reports`   | Where CSVs/charts/reports get written           |
| `ORDERS_PER_USER`     | `5`                    | Orders generated per seeded user                |
| `INSERT_BATCH_SIZE`   | `1000`                 | Batch size used when seeding Postgres/Mongo/Redis|

> **SQL Server auth note:** if `SQLSERVER_TRUSTED_CONNECTION=yes`, Windows
> integrated authentication is used and `SQLSERVER_USER` /
> `SQLSERVER_PASSWORD` are ignored. Set it to `no` and fill in
> user/password for SQL authentication instead.

## Running the databases with Docker

You don't need to install any of the four databases natively — a
`docker-compose.yml` is included that spins up SQL Server, PostgreSQL,
MongoDB, and Redis in containers, pre-configured to match the defaults
already in `.env.example`.

```bash
# Start all four databases in the background
docker compose up -d

# Check that they're all healthy (may take ~30s for SQL Server)
docker compose ps

# Once healthy, copy the env file (its defaults already match the containers)
cp .env.example .env

# Run the tool as usual — it connects to localhost, which now points at
# the containers
python main.py --init --all --report

# When you're done
docker compose down          # stop containers, keep data
docker compose down -v       # stop containers and wipe all data volumes
```

Notes:

- You still need `pyodbc`, `psycopg2`, `pymongo`, and `redis` installed
  in your Python environment (`pip install -r requirements.txt`) — Docker
  only replaces the *database servers*, not the Python client libraries,
  and the tool itself still runs on your host machine, not in a container.
- The SQL Server container still needs the Microsoft **ODBC Driver**
  installed on your host for `pyodbc` to connect — Docker doesn't get you
  out of that one requirement. See [Requirements](#requirements) above.
- If you'd rather run everything (app + databases) inside containers so
  you don't need the ODBC driver on your host either, you can extend
  `docker-compose.yml` with a service built from a Dockerfile based on
  `mcr.microsoft.com/mssql/server` tooling images or `debian` +
  `msodbcsql18` — not included here to keep the base setup minimal.

## Usage

### Interactive menu

Run with no arguments to get a guided, numbered menu:

```bash
python main.py
```

```
============================================================
=================== DATABASE BENCHMARK TOOL ===================
============================================================

MAIN MENU:
1. Initialize databases (required first step)
2. Run all benchmark tests
3. Run specific benchmark test
4. Generate performance reports
5. Exit
```

Typical first-time flow: **1** (initialize) → **2** (run all benchmarks)
→ **4** (generate reports) → **5** (exit).

### Command-line flags

For scripting or CI, skip the menu entirely with flags:

```bash
python main.py [OPTIONS]
```

| Flag                | Description                                    |
|----------------------|-------------------------------------------------|
| `--init`             | Initialize all databases with sample data        |
| `--dataset-size N`   | Number of users to create when initializing (default 1000) |
| `--all`              | Run every benchmark (SELECT, JOIN, aggregation, indexing, full CRUD) |
| `--select`           | Run only the SELECT benchmark                    |
| `--join`             | Run only the JOIN benchmark                       |
| `--aggregate`        | Run only the aggregation benchmark                |
| `--index`            | Run only the indexing on/off comparison           |
| `--crud`             | Run the full CRUD operation suite (insert/select/update/delete + parallel) |
| `--iterations N`     | Number of timed iterations per benchmark (default 5) |
| `--report`           | Generate CSV, chart, and text reports from whatever ran this session |

Any combination of flags is allowed — e.g. `--select --join --report`
runs two benchmarks and then generates reports for them.

### Example workflows

```bash
# First run: seed every database with 5,000 users (25,000 orders)
python main.py --init --dataset-size 5000

# Run everything, 10 iterations per benchmark, then generate reports
python main.py --all --iterations 10 --report

# Just check how much indexes help SELECT performance
python main.py --index --iterations 5 --report

# Quick CRUD-only check with report
python main.py --crud --iterations 3 --report
```

Note: `--init`, benchmarks, and `--report` can all be combined in a
single invocation, or run separately across multiple invocations — the
in-memory results only persist for the lifetime of one `python main.py`
process, so if you want a report you must include `--report` in the same
run as the benchmarks (or generate it from within the interactive menu
after running tests).

## Output / reports

Running with `--report` (or menu option 4) creates a `benchmark_reports/`
folder (configurable via `REPORT_DIR`) with three kinds of output:

```
benchmark_reports/
├── csv_data/
│   ├── simple_select_20260703_101500.csv
│   ├── join_query_20260703_101500.csv
│   ├── crud_operations_20260703_101500.csv
│   └── ...
├── graphs/
│   ├── overall_performance_20260703_101500.png
│   ├── simple_select_20260703_101500.png
│   ├── crud_timeline_20260703_101500.png
│   ├── index_impact_indexing_impact_20260703_101500.png
│   └── ...
└── benchmark_report_20260703_101500.txt
```

- **CSV data** — one row per database per iteration, with min/max/avg/
  median/stdev execution time. Good for further analysis in pandas,
  Excel, or a BI tool.
- **Graphs** — bar charts comparing all four databases: an overall
  average, per-query breakdowns, a CRUD operation timeline, and
  indexed-vs-unindexed comparisons.
- **Text report** — a plain-language summary: overall performance
  ranking, per-operation winners, indexing improvement percentages, and
  a recommendations section.

## Extending the tool

Because every database sits behind the same `DatabaseAdapter` interface
(`src/db_benchmark/adapters/base.py`), adding a new database is a matter
of:

1. Create `src/db_benchmark/adapters/your_db_adapter.py` implementing
   `connect`, `close`, `initialize_schema`, `insert`, `select`, `update`,
   `delete`, `join`, `aggregate` (and `toggle_indexes`/`commit`/
   `rollback` if relevant).
2. Register it in `src/db_benchmark/adapters/__init__.py` and
   `src/db_benchmark/connections.py`.
3. Add its connection settings to `src/db_benchmark/config.py` and
   `.env.example`.

No changes are needed anywhere else — the benchmarker, CLI, and report
generators all iterate over whatever adapters are registered.

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `pyodbc.InterfaceError: ('IM002', ...)` | ODBC Driver for SQL Server isn't installed, or `SQLSERVER_DRIVER` in `.env` doesn't match the installed driver name exactly. |
| `psycopg2.OperationalError: connection refused` | PostgreSQL isn't running, or `POSTGRES_HOST`/`POSTGRES_PORT` are wrong. |
| `pymongo.errors.ServerSelectionTimeoutError` | MongoDB isn't running or isn't reachable on `MONGODB_HOST:MONGODB_PORT`. |
| `redis.exceptions.ConnectionError` | Redis isn't running, or `REDIS_PASSWORD` is required but not set. |
| One database is silently skipped in results | Connecting to it failed and was logged — check the console output at startup for a `Failed to connect to <db>` line. |
| Charts look empty / report says "No benchmark results" | You ran `--report` without running any benchmarks first (or in a separate process) — combine benchmark flags and `--report` in the same command. |

## Roadmap ideas

- [ ] Add SQLite / MySQL adapters for lighter local comparisons
- [ ] Async execution option instead of threads for parallel mode
- [ ] Export report data as JSON for programmatic consumption
- [ ] Dockerized four-database test environment for one-command demos

## License

MIT — see `LICENSE` (add one if you haven't already; GitHub can generate
this for you when creating the repo).
