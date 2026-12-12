# CONTEXT.md — live handoff state

**Update this file at the end of every work session.** An incoming agent should
be able to read §1–§3 and start in under five minutes. Everything below was
verified against the repository at commit `7031b5f` (branch `main`); the last
commit on top of it adds only documentation.

- Repository: `Cross-DataBase-Benchmarking-Tool`
- Remote: `origin` → `git@github.com:Abaidullah9/Cross-DataBase-Benchmarking-Tool.git`
- Branch: `main`, tracking `origin/main`
- License: MIT (`LICENSE`)
- Entry point: `main.py` → `src/db_benchmark/cli.py::main`

## 1. One-paragraph status

The tool is **feature-complete for its stated scope** (PROBLEM.md §4): four
adapters, full workload suites, CSV/PNG/text reports, an interactive menu, CLI
flags, and a local browser dashboard. A hardening pass (commit `27b481d`)
fixed connection/seed/timeout/report issues and added the dashboard; `7031b5f`
aligned the README CSV sample. Documentation was consolidated into this
handoff suite (AGENTS/CONTEXT/PROBLEM/DESIGN/ARCHITECTURE/DECISIONS/TESTING).
There is **no automated test suite and no CI**, and the last full end-to-end
run against live databases was not performed in the audit environment.

## 2. Completed work

| Area | State | Evidence |
|---|---|---|
| Adapter layer (SQL Server, PostgreSQL, MongoDB, Redis) | Done | `src/db_benchmark/adapters/*.py` |
| Connection manager with partial-success + concurrent connects | Done | `connections.py` (`connect_all(parallel=True)`) |
| Batched seeding, indexes created after load | Done | each `initialize_schema()` (ADR-003) |
| Timing engine with min/max/avg/median/stdev, serial + threaded parallel mode | Done | `benchmarker.py::benchmark_query` |
| Workload suites (SELECT, JOIN, aggregate, index toggle, CRUD, parallel) | Done | `benchmarker.py::run_all`, `benchmark_crud_operations` |
| Reports: CSV, matplotlib charts, text summary/recommendations | Done | `reports/*` |
| Interactive menu | Done | `cli.py::run_interactive` |
| CLI flags `--init --all --select --join --aggregate --index --crud --iterations --dataset-size --report` | Done | `cli.py::build_arg_parser` |
| Dashboard flags `--serve --host --port --no-browser` | Done | `cli.py::main` → `webapp.serve` |
| Web dashboard backend (JSON API + static files + job threads) | Done | `webapp.py` |
| Web dashboard frontend (timing board, activity log, file browser, preview mode) | Done | `web/index.html`, `web/styles.css`, `web/app.js` |
| Env-driven config with tolerant int parsing | Done | `config.py::_int_env` |
| Docker Compose for all four engines | Done | `docker-compose.yml` |
| User docs (README, CONTRIBUTING) | Done | updated with dashboard section and CSV columns |
| AI handoff docs | Done | `AGENTS.md`, `CONTEXT.md`, `PROBLEM.md`, `DESIGN.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `TESTING.md` + `CLAUDE.md`/`.cursorrules` pointers (commit `dc81816`) |

## 3. In progress / open work

Nothing is half-finished in the working tree at commit `7031b5f`. The items
below are known gaps, not started changes.

## 4. Known bugs, risks, and blockers

| # | Item | Severity | Detail |
|---|---|---|---|
| 1 | No automated tests, no CI | High (for future changes) | Any regression is caught only by manual runs. See TESTING.md §6/§7 |
| 2 | Verification blocked without dependencies | Medium | `python main.py --help` fails with `ModuleNotFoundError: No module named 'pymongo'` because adapters import drivers at module load. Installing `requirements.txt` unblocks it |
| 3 | Dashboard never exercised against live engines in the audit | Medium | Routes, job locking and polling are implemented and statically checked but not executed end-to-end |
| 4 | Redis `initialize_schema` calls `flushdb()` | Medium (operational) | Pointing `REDIS_DB` at a real database wipes it. Documented in DECISIONS.md ADR-012 — do not remove the warning |
| 5 | MongoDB / Redis "without indexes" ≈ "with indexes" | Low (by design) | `toggle_indexes` is a no-op for both; deltas show ~0 |
| 6 | Redis seeding does not set `created_at`/`updated_at` | Low | `created_at`/`updated_at` hashes are written only by `insert`/`update`, so users from `initialize_schema` have no timestamp fields (Mongo and SQL engines do seed `created_at`). DESIGN.md §1 marks this |
| 7 | Redis `aggregate()` computes averages then discards them | Low | Mirrors the other adapters' "fetch and discard" contract; no bug, but easy to misread |
| 8 | Results are in-memory only | Low (documented) | ADR-017; a PDF/JSON result store is a roadmap item |
| 9 | Illustrative numbers in README "Sample output" | Low | Labelled as illustrative, not measured |
| 10 | `pyodbc` needs a host-level ODBC driver | Low (setup friction) | Cannot be installed by pip; see README Requirements |

## 5. Recent changes

| Commit | Summary |
|---|---|
| `dc81816` | Documentation suite (AGENTS/CONTEXT/PROBLEM/DESIGN/ARCHITECTURE/DECISIONS/TESTING + CLAUDE.md/.cursorrules), README documentation section, CONTRIBUTING pointer. Docs only, no code changes |
| `7031b5f` | README CSV sample aligned with the summary-column export (ADR-018) |
| `27b481d` | Added the local web dashboard (`web/`, `webapp.py`, CLI `--serve`), hardened adapters (timeouts, pings, batching, indexes, pipelines), fixed report empty/partial-run handling, CSV summary rows, env parsing; docs updated |
| `9e2020a` | Skip unreachable databases instead of aborting; make repeated runs reproducible (results replaced, not appended) |
| `9162c94` | Initial import |

## 6. Next steps for an incoming agent (prioritized)

1. **Install dependencies and prove the baseline.**
   `python -m pip install -r requirements.txt`, then
   `python main.py --help` must exit 0. Record the result in TESTING.md §0.
2. **Add a stubbed-dependency smoke test for `webapp.py`.** Stub
   `pymongo`/`redis`/`psycopg2`/`pyodbc` in `sys.modules`, build
   `WebState(auto_connect=False)`, start `ThreadingHTTPServer` on port 0 and
   assert: `GET /`, `GET /styles.css`, `GET /app.js`, `/api/status`,
   `/api/results`, traversal → 404, `/api/run` without databases → 409, and
   `/api/status` responds while a long job runs. This is the highest-value
   missing check (TESTING.md §7).
3. **Add unit tests for `benchmarker.py` and `config.py`** with fake adapters
   (no databases): stats shape, `iterations < 1` guard, zero-adapter guard,
   `initialize_databases` dropping failing adapters and resetting results,
   and `_int_env` fallbacks.
4. **Add a CI workflow** (`.github/workflows/`) running `compileall`,
   `node --check web/app.js`, and `pytest -q`.
5. **Run the full manual checklist** in TESTING.md §3–§4 against
   `docker compose` engines and record the outcome in TESTING.md §0.
6. **Optional features** (confirm with the maintainer first): JSON export of
   results (roadmap), SQLite/MySQL adapters, async parallel mode.

## 7. Working agreements for the next agent

- Read AGENTS.md before editing; follow DECISIONS.md instead of reversing it.
- Keep `webapp.py` JSON shapes and `web/app.js` consumption in sync
  (DESIGN.md §4).
- Never commit `.env`, `__pycache__/`, or `benchmark_reports/`.
- Update CONTEXT.md (§2, §4, §5, §6) and TESTING.md §0 in the same commit as
  your change.
