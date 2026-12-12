# DESIGN.md — data model, contracts, and module responsibilities

## 1. Data model (seeded by every adapter)

Logical schema, identical across engines (defaults: 1,000 users × 5 orders).

**users**

| Field | Relational type | Mongo field | Redis |
|---|---|---|---|
| id | identity / serial PK | `_id` (ObjectId) | key `user:<id>` |
| name | `VARCHAR(100)` | string `User <id>` | hash field `name` |
| email | `VARCHAR(100)` | string `user<id>@example.com` | hash field `email` |
| age | `INT` = `id % 80 + 18` (18–97) | int | hash field `age` |
| created_at | `TIMESTAMP DEFAULT CURRENT_TIMESTAMP` | datetime | hash field `created_at` (inserts only) |
| updated_at | `TIMESTAMP NULL` | set by `update` | hash field `updated_at` (update/delete only) |

**orders**

| Field | Relational | Mongo | Redis |
|---|---|---|---|
| id | identity / serial PK | `_id` | — (`order:<userId>:<j>` key) |
| user_id | FK → users.id | `user_id` (user ObjectId) | hash field `user_id` (numeric id string) |
| amount | `DECIMAL(10,2)` = `(user_id * j) % 1000` | int | hash field `amount` |
| product | `VARCHAR(100)` = `Product (user_id + j) % 10` | string | hash field `product` |

**Redis layout (manual secondary indexes)**

| Key | Type | Content |
|---|---|---|
| `user:<id>` | hash | user fields |
| `order:<id>:<j>` | hash | order fields |
| `user:next_id` | string | last used user id (`INCR` on each insert) |
| `user:delete:<ts>` | hash | transient key used by the delete benchmark |
| `users:name` / `users:email` | sorted set | member `user:<id>`, score = id |
| `users:age` | sorted set | member `user:<id>`, score = age |
| `products:<0-9>` | set | order keys for that product |
| `user_orders:<id>` | set | order keys belonging to the user (used by join) |

**Indexes**

| Engine | users | orders |
|---|---|---|
| SQL Server | `idx_name`, `idx_email`, `idx_age` | `idx_orders_user_id`, `idx_orders_product` |
| PostgreSQL | `idx_name`, `idx_email`, `idx_age` | `idx_orders_user_id`, `idx_orders_product` |
| MongoDB | `name`, `email`, `age` | `user_id`, `product` |
| Redis | manual sorted sets (above) | manual sets (above) |

All engines create indexes **after** the bulk load.

## 2. Operation semantics (must stay equivalent)

| Op | Logical work |
|---|---|
| `select` | first 100 users with `age > 25` |
| `join` | first 100 (user, order) pairs for users with `age > 30` |
| `aggregate` | count + average `amount` grouped by the 10 `product` values |
| `insert` | insert one user with `age = 30` and a timestamped email/name |
| `update` | update one user matching `age > 25` (email + `updated_at`) |
| `delete` | insert a sentinel user then delete it by email |

Each adapter fetches and discards the results so timings include transfer.
No adapter may warm up, cache, or short-circuit these.

## 3. In-process data structures

### `DatabaseBenchmarker` (`benchmarker.py`)

```python
Stats = Dict[str, Dict[str, float]]          # {db_name: {min,max,avg,median,stdev}}

results:      Dict[str, List[Stats]]         # query_name -> [stats]   (exactly one entry)
crud_results: Dict[str, List[Stats]]         # same, for names containing insert/select/update/delete
```

`ConnectionManager` (`connections.py`):

```python
adapters: dict[str, DatabaseAdapter]   # only successfully connected adapters
failures: dict[str, str]               # db_name -> error message from a failed connect
```

## 4. Dashboard HTTP API (contract — `webapp.py` ↔ `web/app.js`)

Server: `http.server.ThreadingHTTPServer`, HTTP/1.1, `Cache-Control: no-store`,
`X-Content-Type-Options: nosniff`. JSON only for `/api/*`; errors are
`{"error": "<message>"}` with 400 / 404 / 409 / 413.

### GET

| Route | Response |
|---|---|
| `/` or `/index.html` | `web/index.html` |
| `/styles.css`, `/app.js`, `/static/<path>` | files under `web/` (traversal → 404) |
| `/reports/<path>` | files under `REPORT_DIR` (traversal → 404) |
| `/favicon.ico` | `204 No Content` |
| `/api/status` | see below |
| `/api/results` | see below |
| `/api/artifacts` | `{"files":[{"path","size","modified","ext"}]}` sorted newest first |
| `/api/job` | job snapshot (below) |

`/api/status`:

```json
{
  "databases": [{"name": "sqlserver", "connected": true, "error": ""}],
  "connected": 4,
  "result_count": 5,
  "report_dir": "<absolute path>",
  "defaults": {"dataset_size": 1000, "iterations": 5},
  "job": { ...job snapshot... }
}
```

`defaults` is a fixed literal in `status_payload()` (the dashboard's initial
input values), not the values used by the CLI (`--dataset-size` /
`--iterations` default to the same numbers).

`databases` always lists `sqlserver`, `postgresql`, `mongodb`, `redis`
(`DATABASE_ORDER`) plus any other adapter, with `connected=false` and a
non-empty `error` when unreachable.

`/api/results`:

```json
{
  "queries": {"Simple SELECT": {"postgresql": {"min":0.006,"max":0.008,"avg":0.0062,"median":0.0061,"stdev":0.0004}}},
  "crud":    {"INSERT Operation": {"...": {"...": "..."}}}
}
```

Job snapshot (`/api/job` and nested in `/api/status`):

```json
{"status": "idle|running|done|error", "action": "seed|benchmark|report|null",
 "error": null, "started_at": null, "finished_at": null,
 "message": "Ready. Seed the databases, then run a workload.",
 "elapsed": null, "log": ["09:41:02 [INFO] Connected to postgresql", "..."]}
```

### POST (JSON body; missing body is treated as `{}`)

| Route | Body | Success | Notes |
|---|---|---|---|
| `/api/init` | `{"dataset_size": int}` | `202` `{"ok":true,"job":{...}}` | 1 ≤ n ≤ 200000 (`MAX_DATASET_SIZE`) |
| `/api/run` | `{"operations": ["select","join","aggregate","index","crud"], "iterations": int}` | `202` | unknown/empty ops → 400; 1 ≤ iterations ≤ 50 (`MAX_ITERATIONS`) |
| `/api/report` | `{}` | `202` | 409 if no results |
| `/api/reset` | `{}` | `200 {"ok":true}` | 409 while a job runs |
| `/api/reconnect` | `{}` | `200 {"ok":true,"status":{...}}` | 409 while a job runs |

Other failure modes: invalid JSON or non-object body → 400; body > 1 MB → 413;
negative `Content-Length` → 400; no connected databases → 409.

## 5. Dashboard UX flow (`web/index.html` + `web/app.js`)

Single page, three zones:

1. **Topbar** — brand, connection badge (`CHECKING`, `ALL ONLINE`, `PARTIAL`,
   `OFFLINE`, `PREVIEW`), **Reconnect** button.
2. **Hero + readouts** — engines online, workloads selected, last run
   duration, current leader (lowest mean across queries).
3. **Two-column layout** — left *rack* (controls) and right *workbench*.

Rack sections:

- **01 Connections** — one row per engine with LED, name, reachability text
  (or the connect error) and `ONLINE/OFFLINE`.
- **02 Load** — `Users per engine` (1–200000), `Iterations` (1–50).
- **03 Workloads** — checkboxes for `select`, `join`, `aggregate`, `index`,
  `crud`; keys `S J A I C` toggle them when focus is not in an input.
- **Actions** — **Run benchmarks** (primary), **Seed databases**, **Generate
  reports**; a warning that seeding drops and recreates the tables.

Workbench panels:

- **Activity** — job state chip (`IDLE/RUNNING/DONE/ERROR`), elapsed, message,
  auto-scrolling log console (colourised `[INFO]/[WARNING]/[ERROR]`).
- **Timing board** — tabs `Queries` / `CRUD suite`; per-workload cards with a
  lane per engine (relative bar, time, delta to leader); indexing cards show
  indexed vs unindexed bars with a Δ percentage; `<details>` tables expand to
  min/median/max/σ or indexed/unindexed/Δ.
- **Report files** — links to `/reports/<path>` grouped by extension.

Interaction rules:

- Polling: 350 ms after a job starts, then every 900 ms while running; on
  completion `refreshAll()` reloads status, results and artifacts.
- Buttons are disabled while a job runs, while reconnecting, or in preview
  mode.
- `enterPreview()` runs when `/api/status` cannot be fetched (e.g. the page
  was opened from disk): sample status, sample results, sample files, a
  banner explaining how to start the server, and toasts on every action.

Preview/demo data lives in `demoStatus()`, `demoResults()`, `demoSeries()`,
`demoFiles()` in `web/app.js` and is clearly labelled sample data.

## 6. State management and locking (`WebState`)

| Field | Purpose |
|---|---|
| `connections` / `benchmarker` | shared engine instances |
| `job` | dict: `status`, `action`, `error`, `started_at`, `finished_at`, `message` |
| `lock` (`RLock`) | guards `job` |
| `data_lock` (`RLock`) | guards `connections.adapters/failures` and `benchmarker.results` |
| `log_lines` (deque 400) + `log_lock` | console history fed by `_RingHandler` |

Rules:

- Only one job at a time — `_start()` refuses if `job["status"] == "running"`.
- **`data_lock` is never held for the duration of a job.** `_run_job` runs the
  target without it so `/api/status` stays responsive; only short critical
  sections (`connect`, `reset_results`, payload readers) take it.
- `reset` and `reconnect` are refused while a job runs (409).

## 7. Module responsibilities

| Module | Owns | Must not |
|---|---|---|
| `main.py` | `sys.path` bootstrap, call `cli.main()` | contain logic |
| `config.py` | env → frozen dataclasses; tolerant int/bool parsing; SQL Server connection string | read `.env` values into docs with real secrets |
| `connections.py` | build/connect/reset/close adapters; concurrent connect with timeouts; `failures` map | know a specific engine's API |
| `benchmarker.py` | seeding loop, timing loop (serial + parallel), statistics, result store, workload suites | contain SQL or driver calls |
| `adapters/base.py` | `DatabaseAdapter` ABC (abstract: connect, close, initialize_schema, insert, select, update, delete, join, aggregate; default no-ops: toggle_indexes, commit, rollback) | import drivers |
| `adapters/*_adapter.py` | all engine-specific SQL/commands, connection timeouts, seeding, indexes | be imported by reports |
| `cli.py` | argparse, interactive menus, ordering of operations, error messages | START the dashboard logic itself (delegates to `webapp.serve`) |
| `webapp.py` | HTTP server, routes, job threads, JSON payloads, static file serving | perform benchmark logic itself |
| `reports/__init__.py` | `generate_report()` orchestration | duplicate report code |
| `reports/csv_report.py` | summary CSV per workload, `crud_operations_*.csv` | compute statistics |
| `reports/chart_report.py` | matplotlib charts (`Agg`), dynamic DB order/colors | assume exactly 4 databases |
| `reports/text_report.py` | human-readable ranking/CRUD/index recommendations | assume exactly 4 databases |
| `web/index.html` | page structure and element IDs consumed by `app.js` | contain logic |
| `web/app.js` | fetch/poll, rendering, demo fallback, toasts | contain benchmark logic |
| `web/styles.css` | visual design (ink `#08131f`, amber `#ffb000`, cyan `#4fd1c5`; display/body/mono font stacks; breakpoints at 1040/900/640 px plus `prefers-reduced-motion`) | load external fonts/CDNs |
