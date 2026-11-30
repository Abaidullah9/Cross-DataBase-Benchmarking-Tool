"""Central configuration, loaded from environment variables / .env.

Keeping credentials out of source code is the whole point of this module:
nothing here is hardcoded, so the repository is safe to make public.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


def _bool_env(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y"}


def _int_env(name: str, default: int) -> int:
    """Read an integer setting without crashing startup on a typo.

    A malformed value used to raise ValueError while the module was being
    imported, which hid the actual problem behind an unrelated traceback.
    """
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    try:
        return int(value)
    except ValueError:
        logger.warning("Ignoring invalid %s=%r; using %d", name, value, default)
        return default


@dataclass(frozen=True)
class SqlServerConfig:
    driver: str = os.environ.get("SQLSERVER_DRIVER", "{ODBC Driver 17 for SQL Server}")
    host: str = os.environ.get("SQLSERVER_HOST", "localhost\\SQL_INSTANCE")
    database: str = os.environ.get("SQLSERVER_DATABASE", "benchmark_db")
    trusted_connection: bool = _bool_env("SQLSERVER_TRUSTED_CONNECTION", True)
    user: str = os.environ.get("SQLSERVER_USER", "")
    password: str = os.environ.get("SQLSERVER_PASSWORD", "")
    # ODBC Driver 18+ requires an encrypted connection by default, which
    # fails against the self-signed cert used by local/dev SQL Server
    # instances (e.g. the docker-compose.yml in this repo) unless the
    # client is told to trust it.
    trust_server_certificate: bool = _bool_env("SQLSERVER_TRUST_SERVER_CERTIFICATE", True)

    def connection_string(self) -> str:
        parts = [
            f"DRIVER={self.driver}",
            f"SERVER={self.host}",
            f"DATABASE={self.database}",
        ]
        if self.trusted_connection:
            parts.append("Trusted_Connection=yes")
        else:
            parts.append(f"UID={self.user}")
            parts.append(f"PWD={self.password}")
        if self.trust_server_certificate:
            parts.append("TrustServerCertificate=yes")
        return ";".join(parts) + ";"


@dataclass(frozen=True)
class PostgresConfig:
    host: str = os.environ.get("POSTGRES_HOST", "localhost")
    port: int = max(1, _int_env("POSTGRES_PORT", 5432))
    database: str = os.environ.get("POSTGRES_DATABASE", "benchmark_db")
    user: str = os.environ.get("POSTGRES_USER", "postgres")
    password: str = os.environ.get("POSTGRES_PASSWORD", "")


@dataclass(frozen=True)
class MongoConfig:
    host: str = os.environ.get("MONGODB_HOST", "localhost")
    port: int = max(1, _int_env("MONGODB_PORT", 27017))
    database: str = os.environ.get("MONGODB_DATABASE", "benchmark_db")


@dataclass(frozen=True)
class RedisConfig:
    host: str = os.environ.get("REDIS_HOST", "localhost")
    port: int = max(1, _int_env("REDIS_PORT", 6379))
    db: int = max(0, _int_env("REDIS_DB", 0))
    password: str | None = os.environ.get("REDIS_PASSWORD", "") or None


@dataclass(frozen=True)
class AppConfig:
    report_dir: str = os.environ.get("REPORT_DIR", "benchmark_reports")
    orders_per_user: int = max(1, _int_env("ORDERS_PER_USER", 5))
    insert_batch_size: int = max(1, _int_env("INSERT_BATCH_SIZE", 1000))


sqlserver_config = SqlServerConfig()
postgres_config = PostgresConfig()
mongo_config = MongoConfig()
redis_config = RedisConfig()
app_config = AppConfig()
