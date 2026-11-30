"""Core benchmarking engine: times operations across every adapter and
collects statistics ready for reporting."""

from __future__ import annotations

import logging
import statistics
import threading
import time
from typing import Dict, List

from .connections import ConnectionManager

logger = logging.getLogger(__name__)

Stats = Dict[str, Dict[str, float]]


class DatabaseBenchmarker:
    """Runs a workload against every connected database and records timings."""

    def __init__(self, connections: ConnectionManager):
        self.connections = connections
        self.results: Dict[str, List[Stats]] = {}
        self.crud_results: Dict[str, List[Stats]] = {}

    # -- setup -----------------------------------------------------------

    def initialize_databases(self, dataset_size: int = 1000) -> list[str]:
        if dataset_size < 1:
            raise ValueError("dataset_size must be at least 1")

        logger.info("Initializing databases with %d records...", dataset_size)
        seeded: list[str] = []
        for name, adapter in list(self.connections.adapters.items()):
            logger.info("Seeding %s...", name)
            try:
                adapter.initialize_schema(dataset_size)
                seeded.append(name)
            except Exception as exc:
                # Do not abort the whole run, but also do not benchmark a
                # database that only has a partial dataset.
                logger.error("Failed to seed %s, skipping it: %s", name, exc)
                self.connections.disconnect(name)

        # Timings recorded against the previous dataset are no longer valid.
        self.reset_results()
        logger.info("Database initialization complete.")
        return seeded

    def reset_results(self) -> None:
        """Forget the results of previous runs (e.g. after reseeding)."""
        self.results.clear()
        self.crud_results.clear()

    def toggle_indexes(self, enable: bool) -> None:
        for adapter in self.connections.adapters.values():
            try:
                adapter.toggle_indexes(enable)
            except Exception as exc:
                logger.warning("Error toggling indexes on %s: %s", adapter.name, exc)

    # -- single benchmark run ---------------------------------------------

    def benchmark_query(
        self,
        query_name: str,
        operation: str,
        iterations: int = 5,
        parallel: bool = False,
    ) -> Stats:
        """Time one adapter operation (e.g. "select") across all databases,
        for `iterations` rounds, and return the per-database statistics."""
        if iterations < 1:
            raise ValueError("iterations must be at least 1")

        adapters = self.connections.adapters
        if not adapters:
            raise RuntimeError("No databases are connected.")
        results: Dict[str, List[float]] = {name: [] for name in adapters}

        logger.info("Benchmarking: %s%s", query_name, " (Parallel)" if parallel else "")

        def run_once(name: str) -> float | None:
            adapter = adapters[name]
            try:
                method = getattr(adapter, operation)
                start = time.perf_counter()
                method()
                adapter.commit()
                return time.perf_counter() - start
            except Exception as exc:
                logger.error("Error benchmarking %s: %s", name, exc)
                try:
                    adapter.rollback()
                except Exception:
                    logger.warning("Rollback failed for %s", name)
                return None

        for iteration in range(iterations):
            logger.info("Iteration %d/%d", iteration + 1, iterations)

            if parallel:
                thread_results: Dict[str, float | None] = {}
                threads = []

                def thread_target(name: str) -> None:
                    thread_results[name] = run_once(name)

                for name in adapters:
                    t = threading.Thread(target=thread_target, args=(name,))
                    threads.append(t)
                    t.start()
                for t in threads:
                    t.join()

                for name, elapsed in thread_results.items():
                    if elapsed is not None:
                        results[name].append(elapsed)
            else:
                for name in adapters:
                    elapsed = run_once(name)
                    if elapsed is not None:
                        results[name].append(elapsed)

        stats: Stats = {
            name: {
                "min": min(times),
                "max": max(times),
                "avg": statistics.mean(times),
                "median": statistics.median(times),
                "stdev": statistics.stdev(times) if len(times) > 1 else 0.0,
            }
            for name, times in results.items()
            if times
        }

        # Keep only the most recent measurement for a query name. Appending
        # made repeated menu runs silently duplicate rows in reports and
        # skew the averages across runs.
        self.results[query_name] = [stats]
        if any(op in query_name.lower() for op in ("insert", "select", "update", "delete")):
            self.crud_results[query_name] = [stats]

        return stats

    def benchmark_query_with_index_toggle(
        self, query_name: str, operation: str, iterations: int
    ) -> None:
        try:
            self.toggle_indexes(True)
            self.benchmark_query(f"{query_name} (With Indexes)", operation, iterations)

            self.toggle_indexes(False)
            self.benchmark_query(f"{query_name} (Without Indexes)", operation, iterations)
        finally:
            self.toggle_indexes(True)

    # -- workload suites ---------------------------------------------------

    def benchmark_crud_operations(self, iterations: int = 5) -> None:
        logger.info("Benchmarking CRUD operations with %d iterations...", iterations)
        self.benchmark_query("INSERT Operation", "insert", iterations)
        self.benchmark_query("SELECT Operation", "select", iterations)
        self.benchmark_query("UPDATE Operation", "update", iterations)
        self.benchmark_query("DELETE Operation", "delete", iterations)

        self.benchmark_query_with_index_toggle("Indexed SELECT", "select", iterations)
        self.benchmark_query_with_index_toggle("Indexed JOIN", "join", iterations)

        self.benchmark_parallel_operations(iterations)
        logger.info("CRUD benchmarking completed.")

    def benchmark_parallel_operations(self, iterations: int = 5) -> None:
        logger.info("Benchmarking parallel operations with %d iterations...", iterations)
        operations = [
            ("Parallel SELECT", "select"),
            ("Parallel INSERT", "insert"),
            ("Parallel UPDATE", "update"),
            ("Parallel JOIN", "join"),
        ]
        for name, operation in operations:
            self.benchmark_query(name, operation, iterations, parallel=True)
        logger.info("Parallel operations benchmarking completed.")

    def run_all(self, iterations: int = 5) -> None:
        self.benchmark_query("Simple SELECT", "select", iterations)
        self.benchmark_query("JOIN Query", "join", iterations)
        self.benchmark_query("Aggregation Query", "aggregate", iterations)
        self.benchmark_query_with_index_toggle("Indexing Impact", "select", iterations)
        self.benchmark_crud_operations(iterations)
