"""Redis adapter, backed by redis-py.

Redis has no native secondary indexes, so `users:name` / `users:email` /
`users:age` sorted sets and `products:<n>` sets are maintained by hand to
give it a fair shot at the same select/join/aggregate workload the other
databases run natively.
"""

from __future__ import annotations

import time
from datetime import datetime

import redis

from ..config import RedisConfig, app_config
from .base import DatabaseAdapter


class RedisAdapter(DatabaseAdapter):
    name = "redis"

    def __init__(self, config: RedisConfig):
        self._config = config
        self._client: redis.Redis | None = None

    def connect(self) -> None:
        self._client = redis.Redis(
            host=self._config.host,
            port=self._config.port,
            db=self._config.db,
            password=self._config.password,
            socket_connect_timeout=3,
            socket_timeout=15,
        )
        # redis-py also connects lazily; ping so an unreachable server is
        # reported during setup instead of in the first benchmarked operation.
        self._client.ping()

    def close(self) -> None:
        if self._client is not None:
            self._client.close()

    def initialize_schema(self, dataset_size: int) -> None:
        r = self._client
        r.flushdb()

        batch_size = max(1, min(app_config.insert_batch_size, 1000))
        orders_per_user = max(1, app_config.orders_per_user)
        for i in range(1, dataset_size + 1, batch_size):
            batch_end = min(i + batch_size, dataset_size + 1)
            pipe = r.pipeline()

            for user_id in range(i, batch_end):
                user_key = f"user:{user_id}"
                pipe.hset(user_key, mapping={
                    "name": f"User {user_id}",
                    "email": f"user{user_id}@example.com",
                    "age": str(user_id % 80 + 18),
                })
                score = user_id % 80 + 18
                pipe.zadd("users:name", {user_key: user_id})
                pipe.zadd("users:email", {user_key: user_id})
                pipe.zadd("users:age", {user_key: score})

                order_keys = []
                for j in range(1, orders_per_user + 1):
                    order_key = f"order:{user_id}:{j}"
                    order_keys.append(order_key)
                    pipe.hset(order_key, mapping={
                        "user_id": str(user_id),
                        "amount": str((user_id * j) % 1000),
                        "product": f"Product {(user_id + j) % 10}",
                    })
                    pipe.sadd(f"products:{(user_id + j) % 10}", order_key)
                # Keep a per-user order index so join() does not need a
                # blocking KEYS scan for every user on every iteration.
                pipe.sadd(f"user_orders:{user_id}", *order_keys)

            pipe.execute()

        # Insert() uses INCR so two inserts in the same millisecond cannot
        # overwrite each other; start it after the seeded user ids.
        r.set("user:next_id", dataset_size)

    def insert(self) -> None:
        timestamp = datetime.now()
        r = self._client
        user_id = r.incr("user:next_id")
        user_key = f"user:{user_id}"
        pipe = r.pipeline()
        pipe.hset(user_key, mapping={
            "name": f"New User {timestamp}",
            "email": f"newuser{timestamp}@example.com",
            "age": "30",
            "created_at": str(timestamp),
        })
        # Keep the manual secondary indexes in sync with the new row.
        pipe.zadd("users:name", {user_key: user_id})
        pipe.zadd("users:email", {user_key: user_id})
        pipe.zadd("users:age", {user_key: 30})
        pipe.execute()

    def select(self) -> None:
        r = self._client
        user_ids = r.zrangebyscore("users:age", 26, 100, start=0, num=100)
        if not user_ids:
            return
        # One round-trip for the whole result set instead of 100.
        pipe = r.pipeline(transaction=False)
        for user_id in user_ids:
            pipe.hgetall(user_id)
        pipe.execute()

    def update(self) -> None:
        timestamp = datetime.now()
        r = self._client
        user_ids = r.zrangebyscore("users:age", 26, 100, start=0, num=1)
        if user_ids:
            r.hset(user_ids[0], "email", f"updated{timestamp}@example.com")
            r.hset(user_ids[0], "updated_at", str(timestamp))

    def delete(self) -> None:
        r = self._client
        user_id = f"user:delete:{time.time()}"
        r.hset(user_id, mapping={
            "name": "User to delete",
            "email": "delete@example.com",
            "age": "99",
            "created_at": str(datetime.now()),
            "updated_at": "None",
        })
        r.delete(user_id)

    def join(self) -> None:
        r = self._client
        user_ids = r.zrangebyscore("users:age", 31, 100, start=0, num=100)
        if not user_ids:
            return
        # Fetch the per-user order keys in one pipeline, then all order
        # hashes in a second one. The old code issued a KEYS scan (which
        # blocks Redis) and one round-trip per order inside the loop.
        key_pipe = r.pipeline(transaction=False)
        for user_id in user_ids:
            key_pipe.smembers(f"user_orders:{user_id.decode().split(':')[1]}")
        order_key_sets = key_pipe.execute()

        pipe = r.pipeline(transaction=False)
        for user_id in user_ids:
            pipe.hgetall(user_id)
        for order_keys in order_key_sets:
            for order_key in order_keys:
                pipe.hgetall(order_key)
        pipe.execute()

    def aggregate(self) -> None:
        r = self._client
        averages: list[float] = []
        for product_index in range(10):
            order_keys = r.smembers(f"products:{product_index}")
            if not order_keys:
                continue
            # Pipeline the amount reads; one round-trip per order made this
            # workload measure network latency rather than Redis.
            pipe = r.pipeline(transaction=False)
            for key in order_keys:
                pipe.hget(key, "amount")
            # A stale set member (deleted order) has no amount; skip it
            # instead of crashing the whole aggregation benchmark.
            amounts = [float(amount) for amount in pipe.execute() if amount is not None]
            if amounts:
                averages.append(sum(amounts) / len(amounts))
