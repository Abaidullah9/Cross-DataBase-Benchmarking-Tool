"""Writes raw benchmark timings out to CSV files."""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime

import pandas as pd

logger = logging.getLogger(__name__)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "query"


def save_benchmark_data(benchmarker, report_dir: str) -> None:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_timestamp = datetime.now().isoformat(timespec="seconds")
    csv_dir = os.path.join(report_dir, "csv_data")
    os.makedirs(csv_dir, exist_ok=True)

    for query_name, stats_list in benchmarker.results.items():
        rows = [
            {
                "Query": query_name,
                "Database": db,
                "Min_Time_sec": metrics["min"],
                "Max_Time_sec": metrics["max"],
                "Avg_Time_sec": metrics["avg"],
                "Median_Time_sec": metrics["median"],
                "Std_Dev_sec": metrics["stdev"],
                "Timestamp": run_timestamp,
            }
            for stats in stats_list
            for db, metrics in stats.items()
        ]
        df = pd.DataFrame(rows)
        if df.empty:
            logger.warning("No data collected for %s, skipping CSV export", query_name)
            continue
        filename = f"{_slug(query_name)}_{timestamp}.csv"
        filepath = os.path.join(csv_dir, filename)
        df.to_csv(filepath, index=False, float_format="%.6f")
        logger.info("Saved benchmark data to %s", filepath)

    if benchmarker.crud_results:
        crud_rows = [
            {
                "Operation": query_name,
                "Database": db,
                "Execution_Time": metrics["avg"],
                "Timestamp": run_timestamp,
                "Operation_Type": query_name.split()[0].upper(),
            }
            for query_name, stats_list in benchmarker.crud_results.items()
            for stats in stats_list
            for db, metrics in stats.items()
        ]
        crud_df = pd.DataFrame(crud_rows)
        if crud_df.empty:
            logger.warning("No CRUD data collected, skipping CRUD CSV export")
        else:
            crud_filepath = os.path.join(csv_dir, f"crud_operations_{timestamp}.csv")
            crud_df.to_csv(crud_filepath, index=False, float_format="%.6f")
            logger.info("Saved CRUD benchmark data to %s", crud_filepath)
