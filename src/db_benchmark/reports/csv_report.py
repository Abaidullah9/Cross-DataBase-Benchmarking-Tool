"""Writes raw benchmark timings out to CSV files."""

from __future__ import annotations

import logging
import os
from datetime import datetime

import pandas as pd

logger = logging.getLogger(__name__)


def save_benchmark_data(benchmarker, report_dir: str) -> None:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_dir = os.path.join(report_dir, "csv_data")
    os.makedirs(csv_dir, exist_ok=True)

    for query_name, stats_list in benchmarker.results.items():
        rows = [
            {
                "Query": query_name,
                "Database": db,
                "Iteration": iteration,
                "Min_Time_sec": metrics["min"],
                "Max_Time_sec": metrics["max"],
                "Avg_Time_sec": metrics["avg"],
                "Median_Time_sec": metrics["median"],
                "Std_Dev_sec": metrics["stdev"],
                "Timestamp": datetime.now().isoformat(),
            }
            for iteration, stats in enumerate(stats_list, 1)
            for db, metrics in stats.items()
        ]
        df = pd.DataFrame(rows)
        if df.empty:
            logger.warning("No data collected for %s, skipping CSV export", query_name)
            continue
        filename = f"{query_name.lower().replace(' ', '_')}_{timestamp}.csv"
        filepath = os.path.join(csv_dir, filename)
        df.to_csv(filepath, index=False, float_format="%.6f")
        logger.info("Saved benchmark data to %s", filepath)

    if benchmarker.crud_results:
        crud_rows = [
            {
                "Operation": query_name,
                "Database": db,
                "Iteration": iteration,
                "Execution_Time": metrics["avg"],
                "Timestamp": datetime.now().isoformat(),
                "Operation_Type": query_name.split()[0].upper(),
            }
            for query_name, stats_list in benchmarker.crud_results.items()
            for iteration, stats in enumerate(stats_list, 1)
            for db, metrics in stats.items()
        ]
        crud_df = pd.DataFrame(crud_rows)
        if crud_df.empty:
            logger.warning("No CRUD data collected, skipping CRUD CSV export")
        else:
            crud_filepath = os.path.join(csv_dir, f"crud_operations_{timestamp}.csv")
            crud_df.to_csv(crud_filepath, index=False, float_format="%.6f")
            logger.info("Saved CRUD benchmark data to %s", crud_filepath)
