"""MongoDB adapter, backed by pymongo."""

from __future__ import annotations

from datetime import datetime

import pymongo
from pymongo import MongoClient

from ..config import MongoConfig, app_config
from .base import DatabaseAdapter


class MongoAdapter(DatabaseAdapter):
    name = "mongodb"

    def __init__(self, config: MongoConfig):
        self._config = config
        self._client: MongoClient | None = None

    @property
    def _db(self):
        return self._client[self._config.database]

    def connect(self) -> None:
        # PyMongo connects lazily, so without a short server-selection
        # timeout an unreachable server would only surface during the first
        # operation (after a 30s hang). Ping here to fail fast instead.
        self._client = MongoClient(
            self._config.host,
            self._config.port,
            serverSelectionTimeoutMS=3000,
            connectTimeoutMS=3000,
            socketTimeoutMS=30000,
        )
        self._client.admin.command("ping")

    def close(self) -> None:
        if self._client is not None:
            self._client.close()

    def initialize_schema(self, dataset_size: int) -> None:
        db = self._db
        db.users.drop()
        db.orders.drop()

        users = db.users
        orders = db.orders

        batch_size = max(1, min(app_config.insert_batch_size, 5000))
        orders_per_user = max(1, app_config.orders_per_user)
        for i in range(1, dataset_size + 1, batch_size):
            batch_end = min(i + batch_size, dataset_size + 1)

            user_docs = [
                {
                    "name": f"User {uid}",
                    "email": f"user{uid}@example.com",
                    "age": uid % 80 + 18,
                    "created_at": datetime.now(),
                }
                for uid in range(i, batch_end)
            ]
            result = users.insert_many(user_docs, ordered=False)
            user_ids = result.inserted_ids

            order_docs = []
            for idx, user_object_id in enumerate(user_ids):
                actual_user_num = i + idx
                for j in range(1, orders_per_user + 1):
                    order_docs.append({
                        "user_id": user_object_id,
                        "amount": (actual_user_num * j) % 1000,
                        "product": f"Product {(actual_user_num + j) % 10}",
                    })
            orders.insert_many(order_docs, ordered=False)

        # Indexes are built once, after the data is loaded.
        users.create_index([("name", pymongo.ASCENDING)])
        users.create_index([("email", pymongo.ASCENDING)])
        users.create_index([("age", pymongo.ASCENDING)])
        orders.create_index([("user_id", pymongo.ASCENDING)])
        orders.create_index([("product", pymongo.ASCENDING)])

    def insert(self) -> None:
        timestamp = datetime.now()
        self._db.users.insert_one({
            "name": f"New User {timestamp}",
            "email": f"newuser{timestamp}@example.com",
            "age": 30,
            "created_at": timestamp,
        })

    def select(self) -> None:
        list(self._db.users.find({"age": {"$gt": 25}}).limit(100))

    def update(self) -> None:
        timestamp = datetime.now()
        self._db.users.update_one(
            {"age": {"$gt": 25}},
            {"$set": {"email": f"updated{timestamp}@example.com", "updated_at": timestamp}},
        )

    def delete(self) -> None:
        self._db.users.insert_one({"name": "User to delete", "email": "delete@example.com", "age": 99})
        self._db.users.delete_one({"email": "delete@example.com"})

    def join(self) -> None:
        pipeline = [
            {"$match": {"age": {"$gt": 30}}},
            {"$lookup": {
                "from": "orders",
                "localField": "_id",
                "foreignField": "user_id",
                "as": "orders",
            }},
            {"$unwind": "$orders"},
            {"$limit": 100},
        ]
        list(self._db.users.aggregate(pipeline))

    def aggregate(self) -> None:
        pipeline = [
            {"$group": {
                "_id": "$product",
                "count": {"$sum": 1},
                "avg_amount": {"$avg": "$amount"},
            }}
        ]
        list(self._db.orders.aggregate(pipeline))
