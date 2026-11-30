"""PostgreSQL adapter, backed by psycopg2."""

from __future__ import annotations

from datetime import datetime

import psycopg2

from ..config import PostgresConfig, app_config
from .base import DatabaseAdapter

# PostgreSQL rejects statements with more than 65535 bound parameters;
# every seeded row below binds exactly three of them.
_MAX_ROWS_PER_INSERT = 65535 // 3


class PostgresAdapter(DatabaseAdapter):
    name = "postgresql"

    def __init__(self, config: PostgresConfig):
        self._config = config
        self._conn: psycopg2.extensions.connection | None = None

    def connect(self) -> None:
        self._conn = psycopg2.connect(
            host=self._config.host,
            port=self._config.port,
            user=self._config.user,
            password=self._config.password,
            dbname=self._config.database,
            connect_timeout=5,
            application_name="cross-db-benchmark",
        )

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
                # MongoDB and Redis already reset their data on init; do the
                # same here so every run benchmarks an identical dataset
                # instead of appending to whatever the last run left behind.
                cursor.execute("DROP TABLE IF EXISTS orders, users CASCADE")
                cursor.execute("""
                    CREATE TABLE users (
                        id SERIAL PRIMARY KEY,
                        name VARCHAR(100),
                        email VARCHAR(100),
                        age INT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP NULL
                    )
                """)
                cursor.execute("""
                    CREATE TABLE orders (
                        id SERIAL PRIMARY KEY,
                        user_id INT,
                        amount DECIMAL(10, 2),
                        product VARCHAR(100),
                        FOREIGN KEY (user_id) REFERENCES users(id)
                    )
                """)

                batch_size = max(1, min(app_config.insert_batch_size, 5000))
                orders_per_user = max(1, app_config.orders_per_user)
                for i in range(1, dataset_size + 1, batch_size):
                    batch_end = min(i + batch_size, dataset_size + 1)

                    user_rows = [
                        cursor.mogrify(
                            "(%s, %s, %s)",
                            (f"User {uid}", f"user{uid}@example.com", uid % 80 + 18),
                        ).decode()
                        for uid in range(i, batch_end)
                    ]
                    cursor.execute(
                        f"INSERT INTO users (name, email, age) VALUES {','.join(user_rows)}"
                    )

                    order_rows = [
                        cursor.mogrify(
                            "(%s, %s, %s)",
                            (uid, (uid * j) % 1000, f"Product {(uid + j) % 10}"),
                        ).decode()
                        for uid in range(i, batch_end)
                        for j in range(1, orders_per_user + 1)
                    ]
                    # A large ORDERS_PER_USER can push one batch over the
                    # bound-parameter limit, so insert the order rows in
                    # safe slices instead of assuming they fit.
                    for start in range(0, len(order_rows), _MAX_ROWS_PER_INSERT):
                        chunk = order_rows[start:start + _MAX_ROWS_PER_INSERT]
                        cursor.execute(
                            f"INSERT INTO orders (user_id, amount, product) VALUES {','.join(chunk)}"
                        )

                # Build indexes after the bulk load: creating them once on a
                # populated table is much faster than maintaining them for
                # every inserted row.
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_name ON users (name)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_email ON users (email)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_age ON users (age)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_orders_user_id ON orders (user_id)")
                cursor.execute("CREATE INDEX IF NOT EXISTS idx_orders_product ON orders (product)")

                self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    def toggle_indexes(self, enable: bool) -> None:
        setting = "on" if enable else "off"
        with self._conn.cursor() as cursor:
            cursor.execute(f"SET enable_indexscan = {setting}")
            cursor.execute(f"SET enable_bitmapscan = {setting}")
            cursor.execute(f"SET enable_indexonlyscan = {setting}")
        self._conn.commit()

    def insert(self) -> None:
        timestamp = datetime.now()
        with self._conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO users (name, email, age, created_at) VALUES (%s, %s, %s, %s)",
                (f"New User {timestamp}", f"newuser{timestamp}@example.com", 30, timestamp),
            )

    def select(self) -> None:
        with self._conn.cursor() as cursor:
            cursor.execute("SELECT * FROM users WHERE age > 25 LIMIT 100")
            cursor.fetchall()

    def update(self) -> None:
        timestamp = datetime.now()
        with self._conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE users
                SET email = %s, updated_at = %s
                WHERE id IN (SELECT id FROM users WHERE age > 25 LIMIT 1)
                """,
                (f"updated{timestamp}@example.com", timestamp),
            )

    def delete(self) -> None:
        with self._conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO users (name, email, age) VALUES (%s, %s, %s)",
                ("User to delete", "delete@example.com", 99),
            )
            cursor.execute("""
                WITH to_delete AS (
                    SELECT id FROM users WHERE email = 'delete@example.com' LIMIT 1
                )
                DELETE FROM users WHERE id IN (SELECT id FROM to_delete)
            """)

    def join(self) -> None:
        with self._conn.cursor() as cursor:
            cursor.execute("""
                SELECT u.name, o.amount, o.product
                FROM users u JOIN orders o ON u.id = o.user_id
                WHERE u.age > 30
                LIMIT 100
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
