"""Sets up and tears down connections to every database under test."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from .adapters import MongoAdapter, PostgresAdapter, RedisAdapter, SqlServerAdapter
from .adapters.base import DatabaseAdapter
from .config import mongo_config, postgres_config, redis_config, sqlserver_config

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Owns one adapter instance per database and manages their lifecycle."""

    def __init__(self) -> None:
        self.adapters: dict[str, DatabaseAdapter] = {}
        self.failures: dict[str, str] = {}
        self._build_adapters()

    def _build_adapters(self) -> None:
        self.adapters = {
            "sqlserver": SqlServerAdapter(sqlserver_config),
            "postgresql": PostgresAdapter(postgres_config),
            "mongodb": MongoAdapter(mongo_config),
            "redis": RedisAdapter(redis_config),
        }

    def connect_all(self, parallel: bool = True) -> None:
        """Connect to every database, skipping the ones that are unreachable.

        Benchmarking a subset of the databases is a supported use case (see
        the README), so one unavailable server must not abort the whole run.
        Connections are opened concurrently so an unreachable server cannot
        add its whole timeout to the startup time of the others.
        """

        def attempt(name: str, adapter: DatabaseAdapter) -> tuple[str, str | None]:
            try:
                adapter.connect()
                logger.info("Connected to %s", name)
                return name, None
            except Exception as exc:
                logger.error("Failed to connect to %s: %s", name, exc)
                try:
                    adapter.close()
                except Exception:
                    logger.debug("Could not clean up %s after a failed connect", name)
                return name, str(exc)

        items = list(self.adapters.items())
        if parallel and len(items) > 1:
            with ThreadPoolExecutor(max_workers=len(items)) as pool:
                outcomes = list(pool.map(lambda item: attempt(*item), items))
        else:
            outcomes = [attempt(name, adapter) for name, adapter in items]

        failures: dict[str, str] = {}
        for name, error in outcomes:
            if error is not None:
                failures[name] = error
                self.adapters.pop(name, None)

        self.failures = failures
        if not self.adapters:
            raise RuntimeError(
                "Could not connect to any database. Check the settings in .env "
                "and make sure at least one database is running."
            )

    def reset(self) -> None:
        """Close everything and rebuild the adapters from current settings."""
        self.close_all()
        self.failures = {}
        self._build_adapters()

    def disconnect(self, name: str) -> None:
        """Close and forget one adapter, e.g. when seeding it failed."""
        adapter = self.adapters.pop(name, None)
        if adapter is None:
            return
        try:
            adapter.close()
        except Exception as exc:
            logger.warning("Error closing connection to %s: %s", name, exc)

    def close_all(self) -> None:
        for name in list(self.adapters):
            self.disconnect(name)

    def __enter__(self) -> "ConnectionManager":
        self.connect_all()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close_all()
