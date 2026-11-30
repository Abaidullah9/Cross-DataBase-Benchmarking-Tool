"""Generates PNG bar charts comparing database performance."""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime

import matplotlib

# Use a non-interactive backend so reports also work on headless machines
# (servers, CI, the web dashboard) without a display or GUI toolkit.
matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402  (must follow matplotlib.use)
import pandas as pd  # noqa: E402

logger = logging.getLogger(__name__)

DB_ORDER = ["sqlserver", "postgresql", "mongodb", "redis"]
COLORS = ["#4C72B0", "#DD8452", "#55A868", "#C44E52"]
DPI = 200


def _ordered_databases(names) -> list[str]:
    """Keep the familiar database order, then append any custom adapters."""
    names = list(names)
    known = [db for db in DB_ORDER if db in names]
    return known + [db for db in names if db not in DB_ORDER]


def _colors(count: int) -> list[str]:
    return [COLORS[i % len(COLORS)] for i in range(count)]


def _slug(name: str) -> str:
    """Turn a query name into a safe file name component."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "query"


def generate_visual_reports(benchmarker, report_dir: str) -> None:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    graph_dir = os.path.join(report_dir, "graphs")
    os.makedirs(graph_dir, exist_ok=True)

    _generate_performance_chart(benchmarker, graph_dir, timestamp)

    for query_name in benchmarker.results:
        _generate_query_bar_chart(benchmarker, query_name, graph_dir, timestamp)

    if benchmarker.crud_results:
        _generate_crud_timeline_chart(benchmarker, graph_dir, timestamp)

    _generate_index_comparison_charts(benchmarker, graph_dir, timestamp)


def _generate_performance_chart(benchmarker, output_dir: str, timestamp: str) -> None:
    rows = [
        {"Query": query_name, "Database": db, "Time": metrics["avg"]}
        for query_name, stats_list in benchmarker.results.items()
        for stats in stats_list
        for db, metrics in stats.items()
    ]
    if not rows:
        logger.warning("No benchmark results available, skipping the overall chart")
        return

    df = pd.DataFrame(rows)
    avg_times = df.groupby("Database")["Time"].mean().sort_values()

    plt.figure(figsize=(14, 7))
    avg_times.plot(kind="bar", color=_colors(len(avg_times)))
    plt.title("Overall Database Performance Comparison\n(Average Across All Queries)", pad=15, fontsize=14)
    plt.ylabel("Average Execution Time (seconds)", fontsize=12)
    plt.xlabel("Database", fontsize=12)
    plt.xticks(rotation=45, ha="right")
    plt.grid(axis="y", linestyle="--", alpha=0.7)
    for i, v in enumerate(avg_times):
        plt.text(i, v + 0.001, f"{v:.4f}", ha="center", va="bottom", fontsize=10)
    plt.tight_layout()

    filepath = os.path.join(output_dir, f"overall_performance_{timestamp}.png")
    plt.savefig(filepath, dpi=DPI, bbox_inches="tight")
    plt.close()
    logger.info("Generated overall performance chart at %s", filepath)


def _generate_query_bar_chart(benchmarker, query_name: str, output_dir: str, timestamp: str) -> None:
    stats_list = benchmarker.results.get(query_name) or []
    stats = stats_list[0] if stats_list else {}
    databases = _ordered_databases(stats)
    if not databases:
        logger.warning("No data for %s, skipping its chart", query_name)
        return
    times = [stats[db]["avg"] for db in databases]

    plt.figure(figsize=(12, 6))
    bars = plt.bar(databases, times, color=_colors(len(databases)))
    for bar in bars:
        height = bar.get_height()
        plt.text(bar.get_x() + bar.get_width() / 2.0, height, f"{height:.4f}", ha="center", va="bottom", fontsize=10)

    plt.title(f"Performance: {query_name}", pad=15, fontsize=14)
    plt.ylabel("Execution Time (seconds)", fontsize=12)
    plt.xlabel("Database", fontsize=12)
    plt.grid(axis="y", linestyle="--", alpha=0.7)
    plt.tight_layout()

    filename = f"{_slug(query_name)}_{timestamp}.png"
    filepath = os.path.join(output_dir, filename)
    plt.savefig(filepath, dpi=DPI, bbox_inches="tight")
    plt.close()
    logger.info("Generated query chart at %s", filepath)


def _generate_crud_timeline_chart(benchmarker, output_dir: str, timestamp: str) -> None:
    rows = []
    for query_name, stats_list in benchmarker.crud_results.items():
        clean_name = query_name.replace(" (With Indexes)", "").replace(" (Without Indexes)", "")
        for stats in stats_list:
            for db, metrics in stats.items():
                rows.append({"Operation": clean_name, "Database": db, "Time": metrics["avg"]})

    if not rows:
        logger.warning("No CRUD results available, skipping the CRUD timeline chart")
        return

    df = pd.DataFrame(rows)
    pivot_df = df.pivot_table(index="Operation", columns="Database", values="Time", aggfunc="mean")
    columns = _ordered_databases(pivot_df.columns)
    pivot_df = pivot_df[columns]
    if pivot_df.empty:
        logger.warning("No CRUD results available, skipping the CRUD timeline chart")
        return

    pivot_df.plot(
        kind="bar", rot=45, figsize=(18, 8), width=0.8, color=_colors(len(pivot_df.columns))
    )
    plt.title("CRUD Operation Performance Timeline", pad=20, fontsize=14)
    plt.ylabel("Execution Time (seconds)", fontsize=12)
    plt.xlabel("Operation Type", fontsize=12)
    plt.grid(axis="y", linestyle="--", alpha=0.7)
    plt.legend(title="Database", fontsize=10)
    plt.tight_layout()

    filepath = os.path.join(output_dir, f"crud_timeline_{timestamp}.png")
    plt.savefig(filepath, dpi=DPI, bbox_inches="tight")
    plt.close()
    logger.info("Generated CRUD timeline chart at %s", filepath)


def _generate_index_comparison_charts(benchmarker, output_dir: str, timestamp: str) -> None:
    indexed_data, non_indexed_data = {}, {}
    for query_name, stats_list in benchmarker.results.items():
        if not stats_list:
            continue
        if "(With Indexes)" in query_name:
            indexed_data[query_name.replace(" (With Indexes)", "")] = stats_list[0]
        elif "(Without Indexes)" in query_name:
            non_indexed_data[query_name.replace(" (Without Indexes)", "")] = stats_list[0]

    for query_name, indexed_stats in indexed_data.items():
        non_indexed_stats = non_indexed_data.get(query_name)
        if not non_indexed_stats:
            continue

        databases = [
            db for db in _ordered_databases(indexed_stats)
            if db in non_indexed_stats
        ]
        if not databases:
            continue

        df = pd.DataFrame({
            "Database": databases,
            "With Indexes": [indexed_stats[db]["avg"] for db in databases],
            "Without Indexes": [non_indexed_stats[db]["avg"] for db in databases],
        })

        ax = df.plot(x="Database", kind="bar", rot=0, width=0.8, color=["#4C72B0", "#DD8452"])
        plt.title(f"Indexing Impact: {query_name}", pad=15, fontsize=14)
        plt.ylabel("Execution Time (seconds)", fontsize=12)
        plt.xlabel("Database", fontsize=12)
        plt.grid(axis="y", linestyle="--", alpha=0.7)
        plt.legend(title="Index Status", fontsize=10)
        for p in ax.patches:
            ax.annotate(
                f"{p.get_height():.4f}",
                (p.get_x() + p.get_width() / 2.0, p.get_height()),
                ha="center", va="center", xytext=(0, 5), textcoords="offset points", fontsize=9,
            )
        plt.tight_layout()

        filename = f"index_impact_{_slug(query_name)}_{timestamp}.png"
        filepath = os.path.join(output_dir, filename)
        plt.savefig(filepath, dpi=DPI, bbox_inches="tight")
        plt.close()
        logger.info("Generated index impact chart at %s", filepath)
