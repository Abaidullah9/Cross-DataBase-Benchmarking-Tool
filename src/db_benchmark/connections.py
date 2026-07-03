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
        for name, adapter in self.adapters.items():
            try:
                adapter.connect()
                logger.info("Connected to %s", name)
            except Exception:
                logger.error("Failed to connect to %s", name)
                raise

    def close_all(self) -> None:
        for name, adapter in self.adapters.items():
            try:
                adapter.close()
            except Exception:
                logger.warning("Error closing connection to %s", name)

    def __enter__(self) -> "ConnectionManager":
        self.connect_all()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close_all()
