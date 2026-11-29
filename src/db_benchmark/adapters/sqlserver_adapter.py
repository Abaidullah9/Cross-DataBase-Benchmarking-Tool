"""SQL Server adapter, backed by pyodbc."""

from __future__ import annotations

import logging
from datetime import datetime

import pyodbc

from ..config import SqlServerConfig, app_config
from .base import DatabaseAdapter

logger = logging.getLogger(__name__)

_INDEXES = ("idx_name", "idx_email", "idx_age")


class SqlServerAdapter(DatabaseAdapter):
    name = "sqlserver"

    def __init__(self, config: SqlServerConfig):
        self._config = config
        self._conn: pyodbc.Connection | None = None

    def connect(self) -> None:
        self._conn = pyodbc.connect(self._config.connection_string())

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def initialize_schema(self, dataset_size: int) -> None:
        try:
            with self._conn.cursor() as cursor:
                # Drop in foreign-key order so a re-run starts from the same
                # empty dataset as the other adapters.
                cursor.execute("IF OBJECT_ID('orders', 'U') IS NOT NULL DROP TABLE orders")
                cursor.execute("IF OBJECT_ID('users', 'U') IS NOT NULL DROP TABLE users")
                cursor.execute("""
                    CREATE TABLE users (
                        id INT IDENTITY(1,1) PRIMARY KEY,
                        name NVARCHAR(100),
                        email NVARCHAR(100),
                        age INT,
                        created_at DATETIME DEFAULT GETDATE(),
                        updated_at DATETIME NULL
                    )
                """)
                cursor.execute("""
                    CREATE TABLE orders (
                        id INT IDENTITY(1,1) PRIMARY KEY,
                        user_id INT,
                        amount DECIMAL(10, 2),
                        product NVARCHAR(100),
                        FOREIGN KEY (user_id) REFERENCES users(id)
                    )
                """)
                cursor.execute("""
                    IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name='idx_orders_user_id' AND object_id = OBJECT_ID('orders'))
                    CREATE INDEX idx_orders_user_id ON orders(user_id)
                """)
                cursor.execute("""
                    IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name='idx_orders_product' AND object_id = OBJECT_ID('orders'))
                    CREATE INDEX idx_orders_product ON orders(product)
                """)
                for column, index_name in (("name", "idx_name"), ("email", "idx_email"), ("age", "idx_age")):
                    cursor.execute(f"""
                        IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name='{index_name}' AND object_id = OBJECT_ID('users'))
                        CREATE INDEX {index_name} ON users({column})
                    """)

                batch_size = 100  # SQL Server row-value limits require small batches
                for i in range(1, dataset_size + 1, batch_size):
                    batch_end = min(i + batch_size, dataset_size + 1)
                    for user_id in range(i, batch_end):
                        cursor.execute(
                            "INSERT INTO users (name, email, age) VALUES (?, ?, ?)",
                            (f"User {user_id}", f"user{user_id}@example.com", user_id % 80 + 18),
                        )
                        for j in range(1, app_config.orders_per_user + 1):
                            cursor.execute(
                                "INSERT INTO orders (user_id, amount, product) VALUES (?, ?, ?)",
                                (user_id, (user_id * j) % 1000, f"Product {(user_id + j) % 10}"),
                            )
                    self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    def toggle_indexes(self, enable: bool) -> None:
        with self._conn.cursor() as cursor:
            for index in _INDEXES:
                try:
                    if enable:
                        cursor.execute(f"ALTER INDEX {index} ON users REBUILD")
                    else:
                        cursor.execute(f"ALTER INDEX {index} ON users DISABLE")
                except Exception as exc:
                    logger.warning("Could not toggle index %s: %s", index, exc)
                    self._conn.rollback()
        self._conn.commit()

    def insert(self) -> None:
        timestamp = datetime.now()
        with self._conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO users (name, email, age, created_at) VALUES (?, ?, ?, ?)",
                (f"New User {timestamp}", f"newuser{timestamp}@example.com", 30, timestamp),
            )

    def select(self) -> None:
        with self._conn.cursor() as cursor:
            cursor.execute("SELECT TOP 100 * FROM users WHERE age > 25")
            cursor.fetchall()

    def update(self) -> None:
        timestamp = datetime.now()
        with self._conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE TOP (1) users
                SET email = ?, updated_at = ?
                FROM (SELECT TOP 1 id FROM users WHERE age > 25) AS t
                WHERE users.id = t.id
                """,
                (f"updated{timestamp}@example.com", timestamp),
            )

    def delete(self) -> None:
        with self._conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO users (name, email, age) VALUES (?, ?, ?)",
                ("User to delete", "delete@example.com", 99),
            )
            cursor.execute("DELETE TOP (1) FROM users WHERE email = 'delete@example.com'")

    def join(self) -> None:
        with self._conn.cursor() as cursor:
            cursor.execute("""
                SELECT TOP 100 u.name, o.amount, o.product
                FROM users u JOIN orders o ON u.id = o.user_id
                WHERE u.age > 30
            """)
            cursor.fetchall()

    def aggregate(self) -> None:
        with self._conn.cursor() as cursor:
            cursor.execute("""
                SELECT product, COUNT(*) as count, AVG(amount) as avg_amount
                FROM orders
                GROUP BY product
            """)
            cursor.fetchall()

    def verify_indexes(self) -> list[str]:
        with self._conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT name FROM sys.indexes
                WHERE object_id = OBJECT_ID('users')
                AND name IN ('idx_name', 'idx_email', 'idx_age')
                """
            )
            return [row[0] for row in cursor.fetchall()]
