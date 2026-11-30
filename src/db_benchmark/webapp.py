"""A small, dependency-free web dashboard for the benchmark tool.

The page in ``web/`` is plain HTML/CSS/JS and talks to a JSON API backed by
the same :class:`DatabaseBenchmarker` the CLI uses. Only the standard
library HTTP server is involved, so ``python main.py --serve`` adds no new
runtime dependencies.
"""

from __future__ import annotations

import json
import logging
import mimetypes
import threading
import time
import webbrowser
from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from .benchmarker import DatabaseBenchmarker
from .config import app_config
from .connections import ConnectionManager

logger = logging.getLogger(__name__)

WEB_DIR = Path(__file__).resolve().parent.parent.parent / "web"
DATABASE_ORDER = ["sqlserver", "postgresql", "mongodb", "redis"]
OPERATIONS = {
    "select": ("Simple SELECT", "select"),
    "join": ("JOIN Query", "join"),
    "aggregate": ("Aggregation Query", "aggregate"),
}
ALL_OPERATIONS = ["select", "join", "aggregate", "index", "crud"]
MAX_DATASET_SIZE = 200_000
MAX_ITERATIONS = 50
MAX_BODY_BYTES = 1_000_000


class _RingHandler(logging.Handler):
    """Keep the most recent log lines for the dashboard console."""

    def __init__(self, buffer: deque[str], lock: threading.Lock) -> None:
        super().__init__()
        self.buffer = buffer
        self.lock = lock
        self.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S")
        )

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = self.format(record)
        except Exception:
            return
        with self.lock:
            self.buffer.append(message)


class WebState:
    """Connection, job and result state shared by the HTTP handlers."""

    def __init__(self, web_dir: Path = WEB_DIR, report_dir: str | Path | None = None,
                 auto_connect: bool = True) -> None:
        self.web_dir = web_dir
        self.report_dir = Path(report_dir or app_config.report_dir).resolve()
        self.connections = ConnectionManager()
        self.benchmarker = DatabaseBenchmarker(self.connections)
        self.lock = threading.RLock()
        self.data_lock = threading.RLock()
        self.log_lines: deque[str] = deque(maxlen=400)
        self.log_lock = threading.Lock()
        self.job = {
            "status": "idle",
            "action": None,
            "error": None,
            "started_at": None,
            "finished_at": None,
            "message": "Ready. Seed the databases, then run a workload.",
        }
        if auto_connect:
            self.connect()

    # -- lifecycle -------------------------------------------------------

    def connect(self) -> None:
        """(Re)build adapters and connect, keeping partial success."""
        with self.data_lock:
            self.connections.reset()
            try:
                self.connections.connect_all()
            except RuntimeError:
                # The UI reports per-database failures; the server stays up
                # so the user can start a database and hit Reconnect.
                logger.warning("No database is reachable yet")
            self.benchmarker.reset_results()

    def close(self) -> None:
        self.connections.close_all()

    # -- job control -----------------------------------------------------

    def _start(self, action: str, target) -> bool:
        with self.lock:
            if self.job["status"] == "running":
                return False
            self.job = {
                "status": "running",
                "action": action,
                "error": None,
                "started_at": time.time(),
                "finished_at": None,
                "message": f"Running {action}...",
            }

        thread = threading.Thread(target=self._run_job, args=(action, target), daemon=True)
        thread.start()
        return True

    def _run_job(self, action: str, target) -> None:
        logger.info("Starting %s", action)
        try:
            # Do not hold data_lock for the whole benchmark: the status
            # endpoint must stay responsive while timings are collected.
            # Jobs are serialized by the job lock, and reconnect/reset are
            # rejected while a job is running.
            message = target() or f"{action.capitalize()} finished."
            status, error = "done", None
        except Exception as exc:
            logger.exception("%s failed", action)
            status, message, error = "error", str(exc), str(exc)
        with self.lock:
            self.job.update(
                status=status,
                finished_at=time.time(),
                message=message,
                error=error,
            )

    def start_init(self, dataset_size: int) -> bool:
        if not self.connections.adapters:
            raise RuntimeError("No databases are connected. Start one and click Reconnect.")

        def task() -> str:
            seeded = self.benchmarker.initialize_databases(dataset_size)
            if not seeded:
                raise RuntimeError("No database could be seeded. Check the activity log.")
            return f"Seeded {len(seeded)} database(s) with {dataset_size:,} users each."

        return self._start("seed", task)

    def start_benchmark(self, operations: list[str], iterations: int) -> bool:
        if not self.connections.adapters:
            raise RuntimeError("No databases are connected. Start one and click Reconnect.")

        def task() -> str:
            ran: list[str] = []
            for operation in operations:
                if operation == "index":
                    self.benchmarker.benchmark_query_with_index_toggle(
                        "Indexing Impact", "select", iterations
                    )
                    ran.append("indexing impact")
                elif operation == "crud":
                    self.benchmarker.benchmark_crud_operations(iterations)
                    ran.append("CRUD suite")
                elif operation in OPERATIONS:
                    name, method = OPERATIONS[operation]
                    self.benchmarker.benchmark_query(name, method, iterations)
                    ran.append(name)
            return f"Finished {iterations} iteration(s) of: {', '.join(ran)}."

        return self._start("benchmark", task)

    def start_report(self) -> bool:
        if not self.benchmarker.results:
            raise RuntimeError("Run a benchmark before generating reports.")

        def task() -> str:
            from .reports import generate_report

            generate_report(self.benchmarker, str(self.report_dir))
            return f"Reports written to {self.report_dir}"

        return self._start("report", task)

    def reset_results(self) -> bool:
        with self.lock:
            if self.job["status"] == "running":
                return False
        with self.data_lock:
            self.benchmarker.reset_results()
        return True

    def reconnect(self) -> bool:
        with self.lock:
            if self.job["status"] == "running":
                return False
        self.connect()
        return True

    # -- payloads --------------------------------------------------------

    def job_snapshot(self) -> dict:
        with self.lock:
            snapshot = dict(self.job)
        elapsed = None
        if snapshot["started_at"]:
            end = snapshot["finished_at"] or time.time()
            elapsed = round(end - snapshot["started_at"], 1)
        snapshot["elapsed"] = elapsed
        with self.log_lock:
            snapshot["log"] = list(self.log_lines)
        return snapshot

    def status_payload(self) -> dict:
        with self.data_lock:
            connected = set(self.connections.adapters)
            failures = dict(self.connections.failures)
            result_count = len(self.benchmarker.results)
            database_count = len(self.connections.adapters)

        names = DATABASE_ORDER + [name for name in failures if name not in DATABASE_ORDER]
        databases = [
            {
                "name": name,
                "connected": name in connected,
                "error": failures.get(name, ""),
            }
            for name in names
        ]
        return {
            "databases": databases,
            "connected": database_count,
            "result_count": result_count,
            "report_dir": str(self.report_dir),
            "defaults": {"dataset_size": 1000, "iterations": 5},
            "job": self.job_snapshot(),
        }

    def results_payload(self) -> dict:
        with self.data_lock:
            queries = {
                name: (stats_list[0] if stats_list else {})
                for name, stats_list in self.benchmarker.results.items()
            }
            crud = {
                name: (stats_list[0] if stats_list else {})
                for name, stats_list in self.benchmarker.crud_results.items()
            }
        return {"queries": queries, "crud": crud}

    def artifacts_payload(self) -> dict:
        files = []
        if self.report_dir.exists():
            for path in self.report_dir.rglob("*"):
                if not path.is_file():
                    continue
                try:
                    stat = path.stat()
                except OSError:
                    # A report file can disappear between rglob() and stat().
                    continue
                files.append({
                    "path": path.relative_to(self.report_dir).as_posix(),
                    "size": stat.st_size,
                    "modified": stat.st_mtime,
                    "ext": path.suffix.lower().lstrip("."),
                })
        files.sort(key=lambda item: item["modified"], reverse=True)
        return {"files": files}


def _safe_join(base: Path, relative: str) -> Path | None:
    """Resolve ``relative`` under ``base`` and reject path traversal."""
    try:
        base = base.resolve()
        candidate = (base / relative).resolve()
    except (OSError, ValueError):
        return None
    if candidate == base or base in candidate.parents:
        return candidate
    return None


def _make_handler(state: WebState):
    class Handler(BaseHTTPRequestHandler):
        server_version = "DBBenchmarkDashboard/1.0"
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            logger.debug("%s - %s", self.address_string(), format % args)

        # -- responses --------------------------------------------------

        def _send(self, body: bytes, content_type: str, status: int = HTTPStatus.OK) -> None:
            try:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _json(self, data, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(data).encode("utf-8")
            self._send(body, "application/json; charset=utf-8", status)

        def _error(self, message: str, status: int = HTTPStatus.BAD_REQUEST) -> None:
            self._json({"error": message}, status)

        def _serve_file(self, path: Path) -> None:
            if not path.is_file():
                self._error("Not found", HTTPStatus.NOT_FOUND)
                return
            try:
                body = path.read_bytes()
            except OSError as exc:
                self._error(f"Could not read file: {exc}", HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            content_type = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
            if content_type.startswith("text/") or content_type in {
                "application/javascript",
                "application/json",
            }:
                content_type += "; charset=utf-8"
            self._send(body, content_type)

        # -- routing ----------------------------------------------------

        def do_GET(self) -> None:  # noqa: N802
            path = unquote(urlparse(self.path).path)
            if path in {"/", "/index.html"}:
                self._serve_file(state.web_dir / "index.html")
            elif path == "/favicon.ico":
                self._send(b"", "image/x-icon", HTTPStatus.NO_CONTENT)
            elif path.startswith("/static/") or path in {"/styles.css", "/app.js"}:
                # The page uses relative asset URLs so it also renders from
                # file://; serve those same URLs when running under the API.
                relative = path[len("/static/"):] if path.startswith("/static/") else path.lstrip("/")
                target = _safe_join(state.web_dir, relative)
                if target is None:
                    self._error("Not found", HTTPStatus.NOT_FOUND)
                else:
                    self._serve_file(target)
            elif path.startswith("/reports/"):
                target = _safe_join(state.report_dir, path[len("/reports/"):])
                if target is None:
                    self._error("Not found", HTTPStatus.NOT_FOUND)
                else:
                    self._serve_file(target)
            elif path == "/api/status":
                self._json(state.status_payload())
            elif path == "/api/results":
                self._json(state.results_payload())
            elif path == "/api/artifacts":
                self._json(state.artifacts_payload())
            elif path == "/api/job":
                self._json(state.job_snapshot())
            else:
                self._error("Not found", HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length < 0:
                self._error("Invalid Content-Length")
                return
            if length > MAX_BODY_BYTES:
                self._error("Request body is too large", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                return

            raw = self.rfile.read(length) if length else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8") or "{}")
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._error("Request body must be valid JSON")
                return
            if not isinstance(payload, dict):
                self._error("Request body must be a JSON object")
                return

            try:
                if path == "/api/init":
                    dataset_size = int(payload.get("dataset_size", 1000))
                    if not 1 <= dataset_size <= MAX_DATASET_SIZE:
                        raise ValueError(f"dataset_size must be between 1 and {MAX_DATASET_SIZE:,}")
                    self._start_or_reject(state.start_init(dataset_size), "seed")
                elif path == "/api/run":
                    operations = payload.get("operations", [])
                    if not isinstance(operations, list):
                        raise ValueError("operations must be a list")
                    operations = list(dict.fromkeys(op for op in operations if isinstance(op, str)))
                    unknown = [op for op in operations if op not in ALL_OPERATIONS]
                    if unknown:
                        raise ValueError(f"unknown operation(s): {', '.join(unknown)}")
                    if not operations:
                        raise ValueError("select at least one workload")
                    iterations = int(payload.get("iterations", 5))
                    if not 1 <= iterations <= MAX_ITERATIONS:
                        raise ValueError(f"iterations must be between 1 and {MAX_ITERATIONS}")
                    self._start_or_reject(state.start_benchmark(operations, iterations), "benchmark")
                elif path == "/api/report":
                    self._start_or_reject(state.start_report(), "report")
                elif path == "/api/reset":
                    if not state.reset_results():
                        self._error("A job is running; wait for it to finish", HTTPStatus.CONFLICT)
                    else:
                        self._json({"ok": True})
                elif path == "/api/reconnect":
                    if not state.reconnect():
                        self._error("A job is running; wait for it to finish", HTTPStatus.CONFLICT)
                    else:
                        self._json({"ok": True, "status": state.status_payload()})
                else:
                    self._error("Not found", HTTPStatus.NOT_FOUND)
            except RuntimeError as exc:
                self._json({"error": str(exc)}, HTTPStatus.CONFLICT)
            except (TypeError, ValueError) as exc:
                self._error(str(exc))

        def _start_or_reject(self, started: bool, action: str) -> None:
            if not started:
                self._error("A job is already running", HTTPStatus.CONFLICT)
                return
            logger.info("Dashboard requested %s", action)
            self._json({"ok": True, "job": state.job_snapshot()}, HTTPStatus.ACCEPTED)

    return Handler


def serve(host: str = "127.0.0.1", port: int = 8000, open_browser: bool = True) -> None:
    """Run the dashboard until interrupted."""
    if not (WEB_DIR / "index.html").is_file():
        logger.error("Dashboard assets are missing: %s", WEB_DIR)
        return

    state = WebState(auto_connect=False)
    handler = _RingHandler(state.log_lines, state.log_lock)
    root_logger = logging.getLogger()
    root_logger.addHandler(handler)

    try:
        state.connect()
        httpd = ThreadingHTTPServer((host, port), _make_handler(state))
        httpd.daemon_threads = True
    except OSError as exc:
        logger.error("Could not start the dashboard on %s:%s: %s", host, port, exc)
        root_logger.removeHandler(handler)
        state.close()
        return

    browser_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    url = f"http://{browser_host}:{port}/"
    logger.info("Dashboard running at %s (press Ctrl+C to stop)", url)
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        logger.info("Stopping dashboard")
    finally:
        httpd.server_close()
        state.close()
        root_logger.removeHandler(handler)
