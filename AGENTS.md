# AGENTS.md — read this first

Entry contract for any AI coding agent (or new human contributor) working in
`Cross-DataBase-Benchmarking-Tool`. Everything here is grounded in files that
exist in this repository. If you change behaviour, update the affected
handoff files in the same commit.

## 1. Mandatory reading order (before modifying any code)

Read these in order. They are short and each answers one class of question.

| # | File | Answers |
|---|------|---------|
| 1 | [CONTEXT.md](CONTEXT.md) | Where the project stands **right now**: done, in-progress, known bugs, next steps |
| 2 | [PROBLEM.md](PROBLEM.md) | Why the project exists, goals, scope, constraints, acceptance criteria |
| 3 | [DESIGN.md](DESIGN.md) | Data model, API contracts, dashboard flows, module responsibilities |
| 4 | [ARCHITECTURE.md](ARCHITECTURE.md) | Layers, file map, runtime data flow, env vars, commands |
| 5 | [DECISIONS.md](DECISIONS.md) | ADRs — choices already made. **Do not silently reverse them** |
| 6 | [TESTING.md](TESTING.md) | How to verify a change and what is currently untested |
| — | [README.md](README.md) | User-facing overview and quickstart |
| — | [CONTRIBUTING.md](CONTRIBUTING.md) | Human contribution conventions (mirrors this file) |

Do not start editing until you have read at least CONTEXT.md, DECISIONS.md and
TESTING.md. If a task conflicts with an ADR, surface it instead of undoing it.

## 2. What this project is

A Python 3.9+ benchmark tool that seeds **the same** `users` + `orders`
dataset into SQL Server, PostgreSQL, MongoDB and Redis, times **the same**
logical operations against each, and reports CSV / PNG / text results. It
runs via an interactive menu, `argparse` flags, or a local browser dashboard
(`python main.py --serve`).

Everything connects through one interface: `src/db_benchmark/adapters/base.py`
(`DatabaseAdapter`). The engine never talks to a database directly.

## 3. Strict rules

1. **No database-specific code outside `src/db_benchmark/adapters/`.**
   `benchmarker.py`, `connections.py`, `cli.py`, `webapp.py`, `config.py` and
   `reports/` must stay adapter-agnostic. Test: could a new adapter be added
   without touching those files? If yes, the layering is intact.
2. **Never commit secrets.** `.env` is git-ignored (see `.gitignore`). Only
   `.env.example` placeholders may be committed. Never put real credentials,
   connection strings with passwords, or tokens in docs, code, tests, or
   commit messages.
3. **Never print to stdout inside `src/db_benchmark/`.** Use
   `logging.getLogger(__name__)`. `cli.py` is the only module that `print()`s
   (menu text and results intended for a human).
4. **No new runtime dependencies for the dashboard.** `web/` is plain
   HTML/CSS/JS served by `http.server` from the standard library. No npm, no
   bundler, no CDN `<script>`/`<link>` tags, no frameworks.
5. **Keep the dashboard API and the frontend in sync.** `webapp.py` produces
   the JSON; `web/app.js` consumes it. Changing one without the other breaks
   the UI silently. Contracts are listed in DESIGN.md §4.
6. **Partial failure is normal.** Any database may be unreachable. Code must
   degrade to "use the databases that connected" instead of crashing. Do not
   reintroduce "raise when one database is down".
7. **Timing fairness.** Every adapter's `select`/`join`/`aggregate`/CRUD path
   must do the same logical work as the others (fetch and discard the same
   number of rows). Do not add caching, warm-ups, or shortcuts to a single
   adapter.
8. **Results are a single latest measurement.** `DatabaseBenchmarker.results`
   and `.crud_results` map name → list with exactly one stats entry
   (`self.results[name] = [stats]`). Reports and the dashboard assume
   `stats_list[0]`. Do not append (an older version did, which duplicated
   report rows); the payload contract is in DESIGN.md §4.
9. **Update docs with code.** If you change CLI flags, env vars, API routes,
   file layout, or the test strategy, update the matching handoff file in the
   same commit.
10. **Small, explainable commits.** Imperative subject ≤ 72 chars, body
    explains *why*. See CONTRIBUTING.md for the canonical example.

## 4. Workflow expectations

```bash
# 0. Orient
git status && git log --oneline -5
```

Then, for any code change:

```bash
# 1. Make the change

# 2. Static checks (must pass — no dependencies required beyond Python + Node)
python -m compileall -q main.py src          # Python syntax
node --check web/app.js                      # JS syntax

# 3. Real checks (need `pip install -r requirements.txt` and at least one DB)
python main.py --help
python main.py --init --dataset-size 100 --select --crud --report
python main.py --serve --no-browser --port 8000
```

Full detail and the manual acceptance checklist: [TESTING.md](TESTING.md).

Commit & push:

```bash
git add -A
git commit -m "Imperative subject\n\nWhy this change was needed."
git push origin main
```

## 5. Where to put things

| Change | Location |
|---|---|
| New database support | `src/db_benchmark/adapters/<name>_adapter.py` + `adapters/__init__.py` + `connections.py` + `config.py` + `.env.example` |
| New workload or statistic | `src/db_benchmark/benchmarker.py` |
| New report artefact | `src/db_benchmark/reports/` (wire it in `reports/__init__.py`) |
| New CLI flag | `build_arg_parser()` in `cli.py` (+ README flag table) |
| New dashboard endpoint | `webapp.py` (`do_GET`/`do_POST`) + call it from `web/app.js` |
| Dashboard styling | `web/styles.css` only |

## 6. Known traps

- Importing `db_benchmark` requires all six third-party libraries
  (`pymongo`, `redis`, `psycopg2`, `pyodbc`, `pandas`, `matplotlib`,
  `python-dotenv`); adapters import their drivers at module load. Without
  them, `python main.py --help` fails at import time.
- `config.py` calls `load_dotenv()` at import; run from the repo root so the
  `.env` is found (or export variables in the environment).
- File name collisions: two adapters (Postgres, SQL Server) name their indexes
  differently on purpose; see DECISIONS.md.
- The dashboard binds `127.0.0.1` by default and has **no authentication**.
  Never default it to `0.0.0.0`.
- Jobs in the dashboard run on a background thread. `/api/status` must never
  take `data_lock` for the duration of a job, or the UI freezes — read the
  locking notes in DESIGN.md §6 before touching `WebState`.

## 7. Definition of done for an agent task

- [ ] Code change matches the rule list above
- [ ] `python -m compileall -q main.py src` passes
- [ ] `node --check web/app.js` passes (if `web/` touched)
- [ ] Affected handoff docs updated
- [ ] No secrets, caches, or generated reports staged (`git status` clean of
      `__pycache__/`, `benchmark_reports/`, `.env`)
- [ ] Commit message + push (or clear instructions left for the human)
