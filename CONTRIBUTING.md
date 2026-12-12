# Contributing

Thanks for taking the time to improve the DB Benchmark Tool. This guide
covers the development setup, the code conventions, and the one part of
the codebase most changes touch: adding a database adapter.

This file is the short version for humans; the full rule set (including the
mandatory reading order) lives in [AGENTS.md](AGENTS.md). Read it first if you
are new, and check [TESTING.md](TESTING.md) before opening a pull request.

## Ways to contribute

- **Report a bug** — open an issue with the command you ran, the output,
  and what you expected instead. Include the database versions and
  whether you used the Docker setup or native servers.
- **Add or improve an adapter** — SQLite and MySQL are the most requested
  additions; improvements to the existing Redis or SQL Server adapters
  are just as welcome.
- **Improve the docs** — clearer installation steps, troubleshooting
  entries, or a report walkthrough all help.
- **Tighten the benchmarks** — fairer workloads, better statistics,
  or reproducible dataset generation.

## Development setup

```bash
git clone https://github.com/Abaidullah9/Cross-DataBase-Benchmarking-Tool.git
cd Cross-DataBase-Benchmarking-Tool
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
```

You do not need every database running to work on the code: the CLI,
report generators, and adapter registration can all be exercised with a
single database, or with none at all for import/argument changes.

There is no automated test suite yet. Before opening a pull request,
run the manual checklist below.

## Manual test checklist

```bash
# 1. The package still compiles
python -m compileall -q main.py src

# 2. The CLI still parses
python main.py --help

# 3. A small end-to-end run against at least one database
python main.py --init --dataset-size 100 --select --crud --report

# 4. The dashboard starts and serves its assets
python main.py --serve --no-browser --port 8000
```

Then check that:

- `benchmark_reports/` contains the text report, CSVs, and PNG charts;
- the report only lists databases you actually connected to;
- an unreachable database is skipped with a logged error, not a crash;
- running `--init` twice produces the same dataset size (no duplicates);
- the dashboard loads `styles.css` and `app.js`, reports connection
  failures without crashing, and streams job progress while a run is
  active.

## Code conventions

- **Python 3.9+**, four-space indentation, and lines kept around 100
  characters.
- Type hints on public functions and methods; keep the existing
  `from __future__ import annotations` style.
- Use `logging`, not `print`, inside `src/db_benchmark/`. The CLI module
  is the only place that prints user-facing menu text.
- Database-specific SQL or client calls belong in
  `src/db_benchmark/adapters/`. The benchmarker, connection manager, and
  report generators must stay adapter-agnostic.
- Never commit `.env`, credentials, generated `benchmark_reports/`, or
  virtual environments — `.gitignore` already covers them.
- The dashboard in `web/` is plain HTML/CSS/JS with no build step and no
  CDN dependencies; keep it that way. Run `node --check web/app.js` and
  keep the JSON shapes in `webapp.py` and `web/app.js` in sync.

## Adding a database adapter

1. **Subclass `DatabaseAdapter`** in a new file under
   `src/db_benchmark/adapters/`, e.g. `mysql_adapter.py`:

   ```python
   from .base import DatabaseAdapter


   class MySqlAdapter(DatabaseAdapter):
       name = "mysql"

       def __init__(self, config):
           self._config = config
           self._conn = None

       def connect(self) -> None:
           ...

       def close(self) -> None:
           ...

       def initialize_schema(self, dataset_size: int) -> None:
           # Recreate the tables, then seed `dataset_size` users and
           # `app_config.orders_per_user` orders each.
           ...

       def insert(self) -> None:
           ...

       # select / update / delete / join / aggregate as well
   ```

2. **Register it** in `src/db_benchmark/adapters/__init__.py` and add it
   to the adapter dict in `src/db_benchmark/connections.py`.

3. **Add its settings** to `src/db_benchmark/config.py` (a frozen
   dataclass, like the existing ones) and to `.env.example`.

4. **Seed consistently** — use `app_config.insert_batch_size`,
   `app_config.orders_per_user`, the same `users` / `orders` shape, and
   the same synthetic values as the other adapters, so timings stay
   comparable.

5. **Keep the timing shape** — each operation should do the same logical
   work and fetch/discard the results the other adapters do. Do not add
   query caching or warm-up logic to one adapter only.

6. **Add rows to the README and docs** — requirements, configuration, project
   layout, and troubleshooting in `README.md`, plus `ARCHITECTURE.md` §2/§5,
   the data model in `DESIGN.md` §1, and a note in `CONTEXT.md`.

## Commit and pull request guidelines

- Work on a topic branch: `git checkout -b fix/redis-join`.
- Keep commits focused; one logical change per commit.
- Write a commit subject in the imperative mood, under ~72 characters,
  and use the body to explain *why* the change was needed. For example:

  ```
  Skip unreachable databases instead of aborting the run

  A missing server used to raise out of ConnectionManager.connect_all,
  which contradicts the README's partial-run support. Log the failure,
  drop the adapter, and only fail when nothing is reachable.
  ```

- Describe how you tested the change in the pull request, especially for
  adapter changes (database image/version, dataset size, iterations).
- Reference the issue you are fixing when there is one.

## License

By contributing you agree that your work is released under the
repository's MIT License — see [LICENSE](LICENSE).
