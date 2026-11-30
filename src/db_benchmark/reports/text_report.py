"""Generates a human-readable text report with a performance summary,
CRUD breakdown, indexing impact analysis, and recommendations."""

from __future__ import annotations

import logging
import os
import statistics
from datetime import datetime
from io import StringIO

logger = logging.getLogger(__name__)

DB_NAMES = ["sqlserver", "postgresql", "mongodb", "redis"]


def _database_names(benchmarker) -> list[str]:
    """Every database that produced a measurement, known ones first."""
    seen: list[str] = []
    for stats_list in list(benchmarker.results.values()) + list(benchmarker.crud_results.values()):
        for stats in stats_list:
            for db in stats:
                if db not in seen:
                    seen.append(db)
    known = [db for db in DB_NAMES if db in seen]
    return known + [db for db in seen if db not in DB_NAMES]


def generate_text_report(benchmarker, report_dir: str) -> str:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    os.makedirs(report_dir, exist_ok=True)
    report_path = os.path.join(report_dir, f"benchmark_report_{timestamp}.txt")

    buffer = StringIO()
    _write_header(buffer)
    _write_overall_performance(benchmarker, buffer)
    if benchmarker.crud_results:
        _write_crud_analysis(benchmarker, buffer)
    _write_indexing_analysis(benchmarker, buffer)
    _write_recommendations(benchmarker, buffer)

    with open(report_path, "w", encoding="utf-8") as f:
        f.write(buffer.getvalue())

    logger.info("Generated comprehensive text report at %s", report_path)
    return report_path


def _write_header(f: StringIO) -> None:
    f.write("=" * 80 + "\n")
    f.write("DATABASE BENCHMARK REPORT".center(80) + "\n")
    f.write(f"Generated: {datetime.now()}\n")
    f.write("=" * 80 + "\n\n")


def _write_overall_performance(benchmarker, f: StringIO) -> None:
    f.write("PERFORMANCE SUMMARY\n")
    f.write("-" * 80 + "\n")

    db_stats = {}
    for db in _database_names(benchmarker):
        times = [
            stat[db]["avg"]
            for query_stats in benchmarker.results.values()
            for stat in query_stats
            if db in stat
        ]
        if times:
            db_stats[db] = {"avg": statistics.mean(times), "min": min(times), "max": max(times)}

    f.write("\nOVERALL PERFORMANCE (AVERAGE ACROSS ALL QUERIES):\n\n")
    f.write(f"{'Database':<15} {'Avg Time (s)':<15} {'Min Time (s)':<15} {'Max Time (s)':<15}\n")
    f.write("-" * 60 + "\n")
    for db, stats in sorted(db_stats.items(), key=lambda x: x[1]["avg"]):
        f.write(f"{db:<15} {stats['avg']:<15.6f} {stats['min']:<15.6f} {stats['max']:<15.6f}\n")
    f.write("\n")


def _write_crud_analysis(benchmarker, f: StringIO) -> None:
    f.write("CRUD OPERATION ANALYSIS\n")
    f.write("-" * 80 + "\n\n")

    crud_stats: dict[str, dict[str, list[float]]] = {}
    for op_name, stats_list in benchmarker.crud_results.items():
        for stats in stats_list:
            for db, metrics in stats.items():
                crud_stats.setdefault(op_name, {}).setdefault(db, []).append(metrics["avg"])

    f.write(f"{'Operation':<20} {'Database':<15} {'Avg Time (s)':<15} {'Min Time (s)':<15} {'Max Time (s)':<15}\n")
    f.write("-" * 80 + "\n")
    for op_name, db_data in crud_stats.items():
        for db, times in db_data.items():
            f.write(f"{op_name:<20} {db:<15} {statistics.mean(times):<15.6f} {min(times):<15.6f} {max(times):<15.6f}\n")
    f.write("\n")


def _write_indexing_analysis(benchmarker, f: StringIO) -> None:
    f.write("INDEXING IMPACT ANALYSIS\n")
    f.write("-" * 80 + "\n")

    for query in [q for q in benchmarker.results if "(With Indexes)" in q]:
        base_name = query.replace(" (With Indexes)", "")
        non_indexed_name = f"{base_name} (Without Indexes)"
        if non_indexed_name not in benchmarker.results:
            continue

        indexed_list = benchmarker.results[query]
        non_indexed_list = benchmarker.results[non_indexed_name]
        if not indexed_list or not non_indexed_list:
            continue
        indexed_stats = indexed_list[0]
        non_indexed_stats = non_indexed_list[0]

        f.write(f"\n{base_name}:\n")
        f.write(f"{'Database':<15} {'With Indexes':<15} {'Without Indexes':<15} {'Improvement':<15}\n")
        f.write("-" * 60 + "\n")
        for db in _database_names(benchmarker):
            if db not in indexed_stats or db not in non_indexed_stats:
                continue
            indexed_time = indexed_stats[db]["avg"]
            non_indexed_time = non_indexed_stats[db]["avg"]
            improvement = ((non_indexed_time - indexed_time) / non_indexed_time) * 100 if non_indexed_time else 0
            f.write(f"{db:<15} {indexed_time:<15.6f} {non_indexed_time:<15.6f} {improvement:<15.2f}%\n")
    f.write("\n")


def _write_recommendations(benchmarker, f: StringIO) -> None:
    f.write("RECOMMENDATIONS\n")
    f.write("-" * 80 + "\n")

    db_stats = {}
    for db in _database_names(benchmarker):
        times = [
            stat[db]["avg"]
            for query_stats in benchmarker.results.values()
            for stat in query_stats
            if db in stat
        ]
        if times:
            db_stats[db] = statistics.mean(times)

    if db_stats:
        fastest_db, fastest_time = min(db_stats.items(), key=lambda x: x[1])
        f.write(f"\n* Overall fastest database: {fastest_db} (average {fastest_time:.6f} seconds)\n")

    if benchmarker.crud_results:
        f.write("\n* Best database per CRUD operation:\n")
        for op_name, stats_list in benchmarker.crud_results.items():
            best_db, best_time = None, float("inf")
            for stats in stats_list:
                for db, metrics in stats.items():
                    if metrics["avg"] < best_time:
                        best_db, best_time = db, metrics["avg"]
            if best_db:
                f.write(f"  - {op_name}: {best_db} ({best_time:.6f} sec)\n")

    f.write("\n* Indexing recommendations:\n")
    for query in [q for q in benchmarker.results if "(With Indexes)" in q]:
        base_name = query.replace(" (With Indexes)", "")
        non_indexed_name = f"{base_name} (Without Indexes)"
        if non_indexed_name not in benchmarker.results:
            continue

        indexed_list = benchmarker.results[query]
        non_indexed_list = benchmarker.results[non_indexed_name]
        if not indexed_list or not non_indexed_list:
            continue
        indexed_stats = indexed_list[0]
        non_indexed_stats = non_indexed_list[0]
        improvements = [
            ((non_indexed_stats[db]["avg"] - indexed_stats[db]["avg"]) / non_indexed_stats[db]["avg"]) * 100
            for db in indexed_stats
            if db in non_indexed_stats and non_indexed_stats[db]["avg"]
        ]
        if improvements:
            f.write(f"  - {base_name}: Average improvement with indexes: {statistics.mean(improvements):.2f}%\n")
    f.write("\n")
