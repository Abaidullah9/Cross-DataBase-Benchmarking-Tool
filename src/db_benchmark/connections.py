"""Sets up and tears down connections to every database under test."""

from __future__ import annotations

import logging

from .adapters import MongoAdapter, PostgresAdapter, RedisAdapter, SqlServerAdapter
from .adapters.base import DatabaseAdapter
from .config import mongo_config, postgres_config, redis_config, sqlserver_config

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Owns one adapter instance per database and manages their lifecycle."""

    def __init__(self) -> None:
        self.adapters: dict[str, DatabaseAdapter] = {
            "sqlserver": SqlServerAdapter(sqlserver_config),
            "postgresql": PostgresAdapter(postgres_config),
            "mongodb": MongoAdapter(mongo_config),
            "redis": RedisAdapter(redis_config),
        }

    def connect_all(self) -> None:
        """Connect to every database, skipping the ones that are unreachable.

        Benchmarking a subset of the databases is a supported use case (see
        the README), so one unavailable server must not abort the whole run.
        """
        failed: list[str] = []
        for name, adapter in self.adapters.items():
            try:
                adapter.connect()
                logger.info("Connected to %s", name)
            except Exception as exc:
                failed.append(name)
                logger.error("Failed to connect to %s: %s", name, exc)
                try:
                    adapter.close()
                except Exception:
                    logger.debug("Could not clean up %s after a failed connect", name)

        for name in failed:
            self.adapters.pop(name, None)

        if not self.adapters:
            raise RuntimeError(
                "Could not connect to any database. Check the settings in .env "
                "and make sure at least one database is running."
            )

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
