"""Interactive menu and argparse-driven CLI for the benchmark tool."""

from __future__ import annotations

import argparse
import logging
import os

from .benchmarker import DatabaseBenchmarker
from .config import app_config
from .connections import ConnectionManager
from .reports import generate_report

logger = logging.getLogger(__name__)


def _prompt_int(prompt: str, default: int) -> int:
    raw = input(prompt).strip()
    return int(raw) if raw.isdigit() else default


def display_menu() -> int:
    print("\n" + "=" * 60)
    print(" DATABASE BENCHMARK TOOL ".center(60, "="))
    print("=" * 60)
    print("\nMAIN MENU:")
    print("1. Initialize databases (required first step)")
    print("2. Run all benchmark tests")
    print("3. Run specific benchmark test")
    print("4. Generate performance reports")
    print("5. Exit")

    while True:
        choice = input("\nEnter your choice (1-5): ").strip()
        if choice in {"1", "2", "3", "4", "5"}:
            return int(choice)
        print("Invalid input. Please enter a number between 1 and 5.")


def display_benchmark_menu() -> int:
    print("\n" + "=" * 60)
    print(" BENCHMARK SELECTION ".center(60, "="))
    print("=" * 60)
    print("\nSelect benchmark to run:")
    print("1. Simple SELECT")
    print("2. JOIN Query")
    print("3. Aggregation Query")
    print("4. Indexing Impact")
    print("5. CRUD Operations")
    print("6. Back to main menu")

    while True:
        choice = input("\nEnter your choice (1-6): ").strip()
        if choice in {"1", "2", "3", "4", "5", "6"}:
            return int(choice)
        print("Invalid input. Please enter a number between 1 and 6.")


def run_interactive(benchmarker: DatabaseBenchmarker) -> None:
    while True:
        choice = display_menu()

        if choice == 1:
            size = _prompt_int("\nEnter number of records to create (default 1000): ", 1000)
            print("\nInitializing databases...")
            benchmarker.initialize_databases(size)
            print("\nDatabase initialization completed successfully.")

        elif choice == 2:
            iterations = _prompt_int("\nEnter number of iterations (default 5): ", 5)
            print("\nRunning all benchmark tests...")
            benchmarker.run_all(iterations)
            print("\nAll benchmark tests completed.")

        elif choice == 3:
            while True:
                test_choice = display_benchmark_menu()
                if test_choice == 6:
                    break
                iterations = _prompt_int("\nEnter number of iterations (default 5): ", 5)
                if test_choice == 1:
                    benchmarker.benchmark_query("Simple SELECT", "select", iterations)
                elif test_choice == 2:
                    benchmarker.benchmark_query("JOIN Query", "join", iterations)
                elif test_choice == 3:
                    benchmarker.benchmark_query("Aggregation Query", "aggregate", iterations)
                elif test_choice == 4:
                    benchmarker.benchmark_query_with_index_toggle("Indexing Impact", "select", iterations)
                elif test_choice == 5:
                    benchmarker.benchmark_crud_operations(iterations)
                print("\nBenchmark test completed.")

        elif choice == 4:
            if not benchmarker.results:
                print("\nNo benchmark results available. Please run tests first.")
                continue
            generate_report(benchmarker, app_config.report_dir)
            print(f"\nReports generated in: {os.path.abspath(app_config.report_dir)}")

        elif choice == 5:
            print("\n" + "=" * 60)
            print(" THANK YOU FOR USING THE BENCHMARK TOOL ".center(60, "="))
            print("=" * 60)
            print("\nExiting the benchmark tool. Goodbye!\n")
            break


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Multi-database benchmark tool")
    parser.add_argument("--init", action="store_true", help="Initialize databases")
    parser.add_argument("--dataset-size", type=int, default=1000, help="Number of records to create")
    parser.add_argument("--all", action="store_true", help="Run all benchmarks")
    parser.add_argument("--select", action="store_true", help="Run SELECT benchmark")
    parser.add_argument("--join", action="store_true", help="Run JOIN benchmark")
    parser.add_argument("--aggregate", action="store_true", help="Run AGGREGATION benchmark")
    parser.add_argument("--index", action="store_true", help="Run INDEXING benchmark")
    parser.add_argument("--crud", action="store_true", help="Run CRUD operations benchmark")
    parser.add_argument("--iterations", type=int, default=5, help="Number of iterations")
    parser.add_argument("--report", action="store_true", help="Generate reports")
    return parser


def run_from_args(benchmarker: DatabaseBenchmarker, args: argparse.Namespace) -> None:
    if args.init:
        benchmarker.initialize_databases(args.dataset_size)

    if args.all or args.select:
        benchmarker.benchmark_query("Simple SELECT", "select", args.iterations)
    if args.all or args.join:
        benchmarker.benchmark_query("JOIN Query", "join", args.iterations)
    if args.all or args.aggregate:
        benchmarker.benchmark_query("Aggregation Query", "aggregate", args.iterations)
    if args.all or args.index:
        benchmarker.benchmark_query_with_index_toggle("Indexing Impact", "select", args.iterations)
    if args.all or args.crud:
        benchmarker.benchmark_crud_operations(args.iterations)

    if args.report:
        if benchmarker.results:
            generate_report(benchmarker, app_config.report_dir)
        else:
            logger.error(
                "No benchmark results to report - run a benchmark in the same invocation."
            )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    parser = build_arg_parser()
    args = parser.parse_args()

    connections = ConnectionManager()
    try:
        connections.connect_all()
    except RuntimeError as exc:
        logger.error("%s", exc)
        return

    try:
        benchmarker = DatabaseBenchmarker(connections)
        has_cli_flags = any(
            [args.init, args.all, args.select, args.join, args.aggregate, args.index, args.crud, args.report]
        )
        if has_cli_flags:
            run_from_args(benchmarker, args)
        else:
            run_interactive(benchmarker)
    finally:
        connections.close_all()
