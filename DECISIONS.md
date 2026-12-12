# DECISIONS.md — architecture decision records

Format: **Context → Decision → Alternatives rejected → Consequences**.
These are intentional trade-offs. Reversing one requires a new ADR appended
here plus a mention in CONTEXT.md; do not silently undo them.

Index
- [ADR-001 Adapter interface](#adr-001--one-adapter-class-per-database-behind-a-small-abc)
- [ADR-002 Partial connections](#adr-002--partial-connections-are-normal)
- [ADR-003 Batched seeding + indexes after load](#adr-003--batch-seeding-and-create-indexes-after-the-bulk-load)
- [ADR-004 Latest measurement only](#adr-004--keep-only-the-latest-measurement-per-workload)
- [ADR-005 Real drivers, not mocks](#adr-005--real-database-drivers-instead-of-a-mock-layer)
- [ADR-006 Stdlib dashboard](#adr-006--standard-library-http-server-and-vanilla-js-dashboard)
- [ADR-007 Background job thread](#adr-007--one-background-thread-per-dashboard-job)
- [ADR-008 Loopback bind](#adr-008--dashboard-binds-to-127001-by-default)
- [ADR-009 Lazy report imports](#adr-009--lazy-import-of-pandasmatplotlib-report-modules)
- [ADR-010 env-only configuration](#adr-010--configuration-strictly-from-environment-files)
- [ADR-011 Fail fast on connect](#adr-011--fail-fast-connect-timeouts-and-explicit-pings)
- [ADR-012 Redis manual indexes](#adr-012--redis-gets-hand-maintained-secondary-indexes)
- [ADR-013 Index toggling per engine](#adr-013--toggle-indexes-per-engine-instead-of-scripting-schema-changes)
- [ADR-014 Charts on the Agg backend](#adr-014--matplotlib-agg-backend)
- [ADR-015 Dynamic database lists in reports](#adr-015--reports-iterate-over-connected-databases)
- [ADR-016 Slugged artifact names](#adr-016--slugified-artifact-file-names)
- [ADR-017 Same-run reporting only](#adr-017--reports-are-generated-in-the-same-process-that-ran-the-benchmarks)
- [ADR-018 CSV is a summary, not per-iteration](#adr-018--csv-exports-one-summary-row-per-database)
- [ADR-019 Existing repository instead of a new project](#adr-019--extend-this-repository-instead-of-creating-a-new-one)

---

## ADR-001 — One adapter class per database behind a small ABC

- **Context:** Four engines with incompatible query languages, plus more
  likely later (MySQL, SQLite are on the roadmap).
- **Decision:** `adapters/base.py::DatabaseAdapter` declares `connect`,
  `close`, `initialize_schema`, `insert`, `select`, `update`, `delete`, `join`,
  `aggregate` as abstract and `toggle_indexes`, `commit`, `rollback` as
  default no-ops. Each engine subclasses it in its own module.
- **Rejected:** `if engine == "postgres": ...` branches in the engine; a
  plugin entry-point registry (overkill for 4 adapters).
- **Consequences:** the engine, CLI, dashboard, and reports never import a
  driver. Adding an engine touches only `adapters/`, `connections.py`,
  `config.py`, `.env.example`.

## ADR-002 — Partial connections are normal

- **Context:** Users rarely have all four engines running; a missing server
  used to abort the whole program.
- **Decision:** `ConnectionManager.connect_all()` opens all adapters
  concurrently, records failures in `manager.failures`, drops the failed
  adapter, and raises only when **zero** remain. Seeding failures likewise
  disconnect that adapter.
- **Rejected:** fail-fast on the first unreachable database.
- **Consequences:** every consumer must tolerate 1–4 adapters. Reports and
  charts iterate over whatever is present (ADR-015). The dashboard surfaces
  per-engine errors.

## ADR-003 — Batch seeding and create indexes after the bulk load

- **Context:** Row-by-row seeding made large datasets unusably slow.
- **Decision:** Insert in batches controlled by `INSERT_BATCH_SIZE`, clamped
  per engine: SQL Server ≤ 1000 via `executemany` (with
  `fast_executemany` when available), PostgreSQL ≤ 5000 via multi-row
  `VALUES` chunks additionally split at `65535 // 3` rows for the bound-
  parameter limit, MongoDB ≤ 5000 with `insert_many(ordered=False)`, Redis
  ≤ 1000 through a pipeline. All engines build indexes after loading.
- **Rejected:** row-at-a-time inserts; building indexes before loading.
- **Consequences:** seeding is fast; the dataset is always recreated (`DROP`
  + `CREATE`) so runs are reproducible. Index-maintenance cost is not paid
  per row.

## ADR-004 — Keep only the latest measurement per workload

- **Context:** Appending stats per run duplicated rows in reports and skewed
  "average across all queries".
- **Decision:** `benchmarker.results[name] = [stats]` and the same for
  `crud_results`. `initialize_databases()` clears both.
- **Rejected:** appending every run; keeping a dated history in memory.
- **Consequences:** reports and `/api/results` read `stats_list[0]` and
  ignore the extra list depth. History lives only in generated files.

## ADR-005 — Real database drivers instead of a mock layer

- **Context:** A fake driver layer would let the tool "run" without databases,
  but would produce meaningless timings.
- **Decision:** `requirements.txt` pins real drivers; adapters import them at
  module load; there is no simulation mode. The `web/app.js` preview data is
  explicitly labelled sample data and never presented as results.
- **Rejected:** built-in in-memory fakes, SQLite stand-ins.
- **Consequences:** `python main.py --help` requires the dependencies to be
  installed (imports happen before argparse runs) and real verification needs
  live servers. Documented in TESTING.md.

## ADR-006 — Standard-library HTTP server and vanilla-JS dashboard

- **Context:** The tool had no UI; users wanted a browser view without a
  toolchain.
- **Decision:** `webapp.py` uses `http.server.ThreadingHTTPServer`; `web/` is
  plain HTML/CSS/JS with relative asset URLs and no CDN, npm, or bundler.
- **Rejected:** Flask/FastAPI + Jinja (extra dependency), React/Vite (build
  step, lockfile, CI complexity).
- **Consequences:** `pip install -r requirements.txt` is unchanged by the
  dashboard. The UI must stay hand-written and dependency-free; features
  requiring server-side templating must be solved client-side.

## ADR-007 — One background thread per dashboard job

- **Context:** Benchmarks take seconds to minutes; the HTTP request must not
  block.
- **Decision:** `WebState._start()` spawns a daemon thread running the job,
  exposes state through `job_snapshot()`, and refuses a second job with
  `409`. `data_lock` is *not* held for the job's duration so `/api/status`
  stays responsive; `reset` and `reconnect` are rejected while a job runs.
- **Rejected:** synchronous requests; a task queue/Celery; holding
  `data_lock` for the whole job (froze the UI).
- **Consequences:** job state is in-memory and lost on restart; polling is
  the transport. Locking rules are documented in DESIGN.md §6.

## ADR-008 — Dashboard binds to 127.0.0.1 by default

- **Context:** The dashboard can seed and drop tables; it has no auth.
- **Decision:** `--host` defaults to `127.0.0.1`; `--serve` maps `0.0.0.0`/`::`
  to `127.0.0.1` for the browser launch URL only. Exposing on a LAN is an
  explicit opt-in.
- **Rejected:** default `0.0.0.0`; adding auth to a local dev tool.
- **Consequences:** remote use requires a deliberate `--host` and a warning in
  the README; no credential handling exists in the dashboard.

## ADR-009 — Lazy import of pandas/matplotlib report modules

- **Context:** pandas + matplotlib dominate import time and are only needed
  for reports.
- **Decision:** `cli.py` imports `from .reports import generate_report` inside
  the report branches; the dashboard imports it inside the report job.
- **Rejected:** top-level import in `cli.py`.
- **Consequences:** benchmark-only runs start faster. The report modules are
  still listed in `requirements.txt` because the CLI and the dashboard offer
  reports in the same distribution.

## ADR-010 — Configuration strictly from environment files

- **Context:** The repository is public; hardcoded credentials are a leak risk.
- **Decision:** every setting is read in `config.py` via `os.environ` after
  `load_dotenv()`; `.env` is git-ignored; `.env.example` holds placeholders.
  Malformed integers fall back to defaults with a warning instead of crashing
  at import.
- **Rejected:** a `config.json`/YAML with real values; CLI flags for every
  credential.
- **Consequences:** users must create `.env` (or export variables); tests must
  set env vars before importing `config`. Documented in ARCHITECTURE.md §5
  with names and purposes only.

## ADR-011 — Fail-fast connect timeouts and explicit pings

- **Context:** MongoDB and Redis connect lazily; an unreachable server only
  surfaced mid-benchmark after long hangs.
- **Decision:** SQL Server `timeout=5`, PostgreSQL `connect_timeout=5`,
  MongoDB `serverSelectionTimeoutMS=3000` + `connectTimeoutMS=3000` +
  `socketTimeoutMS=30000` and an `admin.command("ping")`, Redis
  `socket_connect_timeout=3` + `socket_timeout=15` and `ping()`.
- **Rejected:** driver defaults.
- **Consequences:** connection status is accurate at startup; very slow but
  healthy servers could time out and be reported as unreachable — the values
  are constants in each adapter and may be revisited there.

## ADR-012 — Redis gets hand-maintained secondary indexes

- **Context:** Redis has no secondary indexes; without them the select/join/
  aggregate workloads are not comparable.
- **Decision:** `users:name`/`users:email`/`users:age` sorted sets,
  `products:<n>` sets, and `user_orders:<id>` sets are maintained on seed and
  on `insert`; reads use `zrangebyscore`/`smembers` with pipelined
  `hgetall`/`hget`.
- **Rejected:** `KEYS`/`SCAN` per query (blocking and misleadingly slow).
- **Consequences:** `flushdb()` on seed wipes the selected Redis DB — never
  point `REDIS_DB` at a database with real data. The layout is documented in
  DESIGN.md §1.

## ADR-013 — Toggle indexes per engine instead of scripting schema changes

- **Context:** Dropping/recreating indexes per iteration is invasive and slow.
- **Decision:** `toggle_indexes(bool)` per adapter: PostgreSQL sets planner
  GUCs (`enable_indexscan`, `enable_bitmapscan`, `enable_indexonlyscan`),
  SQL Server rebuilds/disables `idx_name`/`idx_email`/`idx_age`, MongoDB and
  Redis are no-ops. The benchmarker always restores indexes in `finally`.
- **Rejected:** actually dropping indexes between runs; requiring users to
  manage indexes manually.
- **Consequences:** for MongoDB/Redis the "without indexes" numbers equal the
  "with indexes" numbers (Δ ≈ 0), which is shown honestly in the report and
  dashboard.

## ADR-014 — Matplotlib `Agg` backend

- **Context:** Report generation runs inside the dashboard thread and on
  headless machines.
- **Decision:** `matplotlib.use("Agg")` is called before importing pyplot.
- **Rejected:** interactive backends, saving via `plt.show()`.
- **Consequences:** no GUI windows; charts are files only.

## ADR-015 — Reports iterate over connected databases

- **Context:** Hardcoded four-name lists crashed (`IndexError` on colours) or
  emitted empty sections for partial runs.
- **Decision:** chart and text reports derive database names from the results
  (`_ordered_databases` / `_database_names`), keeping the familiar order first
  and appending unknown adapters; colours cycle.
- **Rejected:** assuming exactly four databases.
- **Consequences:** partial runs produce correct reports; new adapters appear
  automatically.

## ADR-016 — Slugified artifact file names

- **Context:** Query names contain spaces and parentheses; raw names produced
  awkward or unsafe file names.
- **Decision:** `_slug()` (`[^a-z0-9]+ → _`, lowercased) in the CSV and chart
  reports.
- **Rejected:** raw lowercased names with spaces.
- **Consequences:** stable, portable file names; the dashboard sorts by
  extension and modification time rather than by name.

## ADR-017 — Reports are generated in the same process that ran the benchmarks

- **Context:** Results live in memory; there is no database of results.
- **Decision:** `--report` only reports what ran in the same invocation (or
  what the menu/dashboard still holds in memory), and errors otherwise.
- **Rejected:** persisting a results file that a later `--report` would read.
- **Consequences:** documented limitation; a JSON result store is a roadmap
  candidate.

## ADR-018 — CSV exports one summary row per database

- **Context:** Results are a single latest measurement (ADR-004), so a
  per-iteration column would always say `1` and mislead.
- **Decision:** CSV columns are `Query/Operation, Database, Min_Time_sec,
  Max_Time_sec, Avg_Time_sec, Median_Time_sec, Std_Dev_sec, Timestamp`
  (CRUD adds `Operation_Type`), with the same run timestamp on every row.
- **Rejected:** keeping a fake `Iteration` column.
- **Consequences:** README sample output and any downstream spreadsheet must
  use the current column set.

## ADR-019 — Extend this repository instead of creating a new one

- **Context:** Earlier work in this workspace targeted a different, unrelated
  project; the task is to harden *this* repository.
- **Decision:** All code, dashboard, and documentation live in
  `Cross-DataBase-Benchmarking-Tool` and are pushed to
  `git@github.com:Abaidullah9/Cross-DataBase-Benchmarking-Tool.git`.
- **Rejected:** creating a second project directory.
- **Consequences:** the handoff documents describe this repository only.
