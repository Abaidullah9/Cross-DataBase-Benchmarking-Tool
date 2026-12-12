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
- [Running the databases with Docker](#running-the-databases-with-docker)
- [Usage](#usage)
  - [Interactive menu](#interactive-menu)
  - [Web dashboard](#web-dashboard)
  - [Command-line flags](#command-line-flags)
  - [Example workflows](#example-workflows)
- [Output / reports](#output--reports)
- [Sample output](#sample-output)
- [Extending the tool](#extending-the-tool)
- [Troubleshooting](#troubleshooting)
- [Documentation for contributors and AI agents](#documentation-for-contributors-and-ai-agents)
- [Contributing](#contributing)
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
- **Partial runs are supported** — if a database is unreachable, it is
  skipped with a clear error and the remaining databases still run.
- **Three ways to run it** — a guided interactive menu, scriptable
  `argparse` flags for CI / automation, or a local browser dashboard
  with live progress and per-database timing lanes.
- **Dashboard included** — `--serve` starts a zero-dependency local web
  UI (standard-library HTTP server, no CDN, no build step) for seeding,
  running workloads, and browsing generated reports.
- **No hardcoded credentials** — all connection details are read from
  environment variables via `.env`, so the repo is safe to make public.

## How it works

1. **Initialize** — each database gets a `users` table/collection/keyspace
   and an `orders` table/collection/keyspace, with configurable indexes
   and a configurable number of synthetic records (default 1,000 users,
   5 orders each). Initialization starts from an empty dataset, so running
   it again does not grow or duplicate the benchmark data.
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
Cross-DataBase-Benchmarking-Tool/
├── main.py                         # Entry point — run this
├── requirements.txt                # Python dependencies
├── docker-compose.yml              # Optional: spin up all 4 DBs in containers
├── .env.example                    # Template for your DB credentials
├── .gitignore
├── LICENSE
├── README.md
├── CONTRIBUTING.md
├── AGENTS.md                       # Entry instructions for AI agents (read first)
├── CONTEXT.md                      # Live handoff state: done / open / next steps
├── PROBLEM.md                      # Goals, scope, acceptance criteria
├── DESIGN.md                       # Data model, HTTP API contract, UX flows
├── ARCHITECTURE.md                 # Layers, file map, env vars, commands
├── DECISIONS.md                    # Architecture decision records (ADRs)
├── TESTING.md                      # How to verify changes + current test status
├── CLAUDE.md                       # Points to AGENTS.md
├── .cursorrules                    # Points to AGENTS.md
├── web/                            # Dashboard frontend (HTML/CSS/JS, no build)
│   ├── index.html
│   ├── styles.css
│   └── app.js
└── src/db_benchmark/
    ├── __init__.py
    ├── config.py                   # Reads all settings from environment vars
    ├── connections.py              # Opens/closes every adapter as a group
    ├── benchmarker.py              # Core timing engine + statistics
    ├── cli.py                      # Interactive menu + argparse CLI
    ├── webapp.py                   # Local JSON API + static file server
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
the tool. Connecting to the others will fail, each failure is logged
with the underlying error, and that database is skipped for the whole
run instead of aborting it.

## Installation

These steps assume you start from the repository root in a terminal.

### 1. Clone the repository

```bash
git clone https://github.com/Abaidullah9/Cross-DataBase-Benchmarking-Tool.git
cd Cross-DataBase-Benchmarking-Tool
```

### 2. Create and activate a virtual environment

```bash
python -m venv .venv
```

```bash
# macOS / Linux
source .venv/bin/activate

# Windows (PowerShell)
.venv\Scripts\Activate.ps1

# Windows (cmd.exe)
.venv\Scripts\activate.bat
```

### 3. Install the Python dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 4. Create your `.env` from the template

```bash
cp .env.example .env
```

On Windows, use `copy .env.example .env` (or `Copy-Item .env.example .env`
in PowerShell) instead. Then edit `.env` so the host, port, user, and
password match the databases you want to benchmark — see
[Configuration](#configuration).

> Run `python main.py` from the repository root: `config.py` calls
> `load_dotenv()`, which looks for `.env` in the current directory and
> then walks up the parent folders.

### 5. Check the install

```bash
python -m compileall -q main.py src
python main.py --help
```

The second command prints the CLI flags; it talks to no database, so it
also works before your database servers are ready.

## Configuration

All credentials and connection settings live in a `.env` file, which is
git-ignored so you never accidentally commit secrets.

```bash
cp .env.example .env
```

Then edit `.env`. The values below are the throwaway credentials from
`docker-compose.yml` — replace them with your own before pointing the tool at
anything you care about:

```ini
# --- SQL Server ---
SQLSERVER_DRIVER={ODBC Driver 18 for SQL Server}
SQLSERVER_HOST=localhost
SQLSERVER_DATABASE=benchmark_db
SQLSERVER_TRUSTED_CONNECTION=no
SQLSERVER_USER=sa
SQLSERVER_PASSWORD=YourStrong!Passw0rd
SQLSERVER_TRUST_SERVER_CERTIFICATE=yes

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
>
> **Driver 18 note:** ODBC Driver 18 encrypts by default. Against the
> self-signed certificate used by the Docker container, keep
> `SQLSERVER_TRUST_SERVER_CERTIFICATE=yes` (the `.env.example` default).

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
- `docker compose down -v` deletes the database volumes, so the next
  `--init` starts completely fresh.

## Usage

### Interactive menu

Run with no arguments to get a guided, numbered menu:

```bash
python main.py
```

```
============================================================
================= DATABASE BENCHMARK TOOL ==================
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

### Web dashboard

Prefer a browser? Start the included local dashboard instead of the
menu:

```bash
python main.py --serve
```

It opens `http://127.0.0.1:8000/` and uses the same adapters, dataset,
and report pipeline as the CLI. From the dashboard you can:

- See every engine's connection state, including the underlying error
  when one is unreachable.
- Seed all connected engines with the same dataset.
- Pick SELECT, JOIN, aggregation, indexing-impact, and CRUD workloads,
  then watch progress in the live activity log.
- Compare per-engine timings as lanes and indexed-vs-unindexed bars.
- Open generated CSV, PNG, and text reports directly from the page.

The server binds to loopback by default and makes no external requests.
Useful flags:

```bash
python main.py --serve --port 9000          # different port
python main.py --serve --host 0.0.0.0       # expose on your LAN (be careful)
python main.py --serve --no-browser         # do not open a browser tab
```

If none of the databases are reachable, the server stays up and shows
the failure for each engine so you can start a database and press
**Reconnect**. Opening `web/index.html` directly (without the server)
shows a clearly labelled preview with sample data; it cannot run real
benchmarks.

### Command-line flags

For scripting or CI, skip the menu entirely with flags:

```bash
python main.py [OPTIONS]
```

| Flag                | Description                                    |
|----------------------|-------------------------------------------------|
| `--init`             | (Re)create the tables and seed sample data. Existing `users`/`orders` data is replaced. |
| `--dataset-size N`   | Number of users to create when initializing (default 1000) |
| `--all`              | Run every benchmark (SELECT, JOIN, aggregation, indexing, full CRUD) |
| `--select`           | Run only the SELECT benchmark                    |
| `--join`             | Run only the JOIN benchmark                       |
| `--aggregate`        | Run only the aggregation benchmark                |
| `--index`            | Run only the indexing on/off comparison           |
| `--crud`             | Run the full CRUD operation suite (insert/select/update/delete + parallel) |
| `--iterations N`     | Number of timed iterations per benchmark (default 5) |
| `--report`           | Generate CSV, chart, and text reports from whatever ran this session |
| `--serve`            | Start the local web dashboard (see above) |
| `--host HOST`        | Dashboard bind address (default `127.0.0.1`) |
| `--port PORT`        | Dashboard port (default `8000`) |
| `--no-browser`       | Do not open a browser when `--serve` starts |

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

# Seed and benchmark from the local dashboard instead
python main.py --serve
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

- **CSV data** — one row per database for each workload, with min/max/
  avg/median/stdev execution time across the timed iterations. Good for
  further analysis in pandas, Excel, or a BI tool.
- **Graphs** — bar charts comparing the connected databases: an overall
  average, per-query breakdowns, a CRUD operation timeline, and
  indexed-vs-unindexed comparisons.
- **Text report** — a plain-language summary: overall performance
  ranking, per-operation winners, indexing improvement percentages, and
  a recommendations section.

## Sample output

The excerpts below show the shape of the generated report. The numbers
are illustrative examples, not measurements from a specific machine:
hardware, dataset size, indexes, and server tuning all move them.

### Overall performance (text report)

```
OVERALL PERFORMANCE (AVERAGE ACROSS ALL QUERIES):

Database        Avg Time (s)    Min Time (s)    Max Time (s)
------------------------------------------------------------
redis           0.001842        0.001501        0.002913
mongodb         0.003415        0.002950        0.004120
postgresql      0.006207        0.005130        0.007840
sqlserver       0.009864        0.008220        0.011950
```

| Rank | Database   | Avg time (s) | Min (s) | Max (s) |
|-----:|------------|-------------:|--------:|--------:|
| 1    | redis      | 0.001842     | 0.001501| 0.002913|
| 2    | mongodb    | 0.003415     | 0.002950| 0.004120|
| 3    | postgresql | 0.006207     | 0.005130| 0.007840|
| 4    | sqlserver  | 0.009864     | 0.008220| 0.011950|

### CRUD operations (text report)

| Operation        | Database   | Avg time (s) |
|------------------|------------|-------------:|
| INSERT Operation | redis      | 0.000612     |
| INSERT Operation | postgresql | 0.001874     |
| SELECT Operation | redis      | 0.001205     |
| SELECT Operation | postgresql | 0.004118     |
| UPDATE Operation | mongodb    | 0.000987     |
| DELETE Operation | sqlserver  | 0.003402     |

### Indexing impact (text report)

| Database   | With indexes (s) | Without indexes (s) | Improvement |
|------------|-----------------:|--------------------:|------------:|
| postgresql | 0.005912         | 0.009138            | 35.3%       |
| mongodb    | 0.002744         | 0.004601            | 40.4%       |
| redis      | 0.001331         | 0.001844            | 27.8%       |
| sqlserver  | 0.008014         | 0.012207            | 34.3%       |

### CSV export

```csv
Query,Database,Min_Time_sec,Max_Time_sec,Avg_Time_sec,Median_Time_sec,Std_Dev_sec,Timestamp
Simple SELECT,postgresql,0.005130,0.007840,0.006207,0.005950,0.000912,2026-07-03T10:15:00
Simple SELECT,mongodb,0.002950,0.004120,0.003415,0.003300,0.000410,2026-07-03T10:15:00
```

Charts are written as PNGs into `benchmark_reports/graphs/`: an overall
bar chart, one chart per benchmarked query, a CRUD timeline, and one
chart per indexed/non-indexed comparison.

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
generators all iterate over whatever adapters are registered. See
[CONTRIBUTING.md](CONTRIBUTING.md) for a fuller checklist.

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `Could not connect to any database` at startup | None of the four servers were reachable. Start at least one database and re-check the `.env` host/port/credentials. |
| A database is missing from the results | It was unreachable and was skipped. Check the startup log for the `Failed to connect to <db>` line and the underlying error. |
| `pyodbc.InterfaceError: ('IM002', ...)` | ODBC Driver for SQL Server isn't installed, or `SQLSERVER_DRIVER` in `.env` doesn't match the installed driver name exactly. |
| `pyodbc.InterfaceError: ('28000', ...)` or a login failure | `SQLSERVER_TRUSTED_CONNECTION=no` but the user/password are wrong, or trusted auth is needed and SQL auth is disabled. |
| `psycopg2.OperationalError: connection refused` | PostgreSQL isn't running, or `POSTGRES_HOST`/`POSTGRES_PORT` are wrong. |
| `pymongo.errors.ServerSelectionTimeoutError` | MongoDB isn't running or isn't reachable on `MONGODB_HOST:MONGODB_PORT`. |
| `redis.exceptions.ConnectionError` | Redis isn't running, or `REDIS_PASSWORD` is required but not set. |
| Charts look empty / report says "No benchmark results" | You ran `--report` without running any benchmarks first (or in a separate process) — combine benchmark flags and `--report` in the same command. |
| Re-running `--init` wipes the benchmark tables | Expected: initialization drops and recreates `users`/`orders` so every run starts from the same dataset. |

## Documentation for contributors and AI agents

The repository carries a small documentation suite so a new contributor — human
or AI — can pick up the project without reverse-engineering it:

| File | Read it for |
|---|---|
| [AGENTS.md](AGENTS.md) | **Start here.** Mandatory reading order, coding conventions, strict rules, workflow, and the definition of done |
| [CONTEXT.md](CONTEXT.md) | Current state: what is finished, known bugs/risks, recent commits, prioritized next steps |
| [PROBLEM.md](PROBLEM.md) | Why the tool exists, goals, in/out of scope, acceptance criteria, edge cases |
| [DESIGN.md](DESIGN.md) | Dataset schema per engine, operation semantics, dashboard HTTP API contract, `WebState` locking rules |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Layer diagram, file map, runtime data flow, dependencies, every environment variable, all commands |
| [DECISIONS.md](DECISIONS.md) | Architecture decision records — what was chosen and what was deliberately rejected |
| [TESTING.md](TESTING.md) | Verification commands, manual checklists, and the current pass/fail status |

[CLAUDE.md](CLAUDE.md) and [.cursorrules](.cursorrules) both point at
`AGENTS.md`, so any agent tool lands in the same place.

## Contributing

Contributions are welcome — bug reports, documentation fixes, and new
database adapters especially. The short version:

1. Fork the repo and create a topic branch (`git checkout -b fix/redis-join`).
2. Keep database-specific code inside `src/db_benchmark/adapters/`.
3. Run `python -m compileall -q main.py src` before committing.
4. Write a commit message that says what changed and why.
5. Open a pull request and describe how you tested it.

Full details, code style, and the adapter checklist are in
[CONTRIBUTING.md](CONTRIBUTING.md). Automated agents should start with
[AGENTS.md](AGENTS.md).

## Roadmap ideas

- [ ] Add SQLite / MySQL adapters for lighter local comparisons
- [ ] Async execution option instead of threads for parallel mode
- [ ] Export report data as JSON for programmatic consumption
- [ ] Automated smoke tests for the adapters and report generators

## License

Released under the MIT License — see [LICENSE](LICENSE).
