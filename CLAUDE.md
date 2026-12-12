# CLAUDE.md

This repository's instructions for AI agents live in **[AGENTS.md](AGENTS.md)**.
Read it first — it is the single source of truth for conventions, rules, and
workflow.

Before modifying any code, read (in order):

1. [CONTEXT.md](CONTEXT.md) — current state, known bugs, next steps
2. [PROBLEM.md](PROBLEM.md) — goals, scope, acceptance criteria
3. [DESIGN.md](DESIGN.md) — data model, HTTP API contract, module responsibilities
4. [ARCHITECTURE.md](ARCHITECTURE.md) — layers, file map, env vars, commands
5. [DECISIONS.md](DECISIONS.md) — architecture decision records
6. [TESTING.md](TESTING.md) — how to verify changes

Quick facts:

- Python 3.9+, package code in `src/db_benchmark/`, entry point `main.py`.
- Engine, CLI, dashboard (`webapp.py`) and reports must stay adapter-agnostic;
  all database-specific code belongs in `src/db_benchmark/adapters/`.
- Dashboard frontend in `web/` is plain HTML/CSS/JS — no npm, no CDN.
- Never commit `.env`, `__pycache__/`, or `benchmark_reports/`.
- Minimum gate before committing:
  `python -m compileall -q main.py src` and `node --check web/app.js`.
