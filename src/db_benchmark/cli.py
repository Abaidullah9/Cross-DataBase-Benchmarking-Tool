"""Interactive menu and argparse-driven CLI for the benchmark tool."""

from __future__ import annotations

import argparse
import logging
import os

from .benchmarker import DatabaseBenchmarker
from .config import app_config
from .connections import ConnectionManager

logger = logging.getLogger(__name__)


def _prompt_int(prompt: str, default: int) -> int:
    """Ask for a positive integer, falling back to the default."""
    raw = input(prompt).strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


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


def _initialize(benchmarker: DatabaseBenchmarker, dataset_size: int) -> None:
    seeded = benchmarker.initialize_databases(dataset_size)
    if seeded:
        print(f"\nSeeded: {', '.join(seeded)}")
    else:
        print("\nNo database could be seeded. Check the log above for details.")


def run_interactive(benchmarker: DatabaseBenchmarker) -> None:
    while True:
        choice = display_menu()

        if choice == 1:
            size = _prompt_int("\nEnter number of records to create (default 1000): ", 1000)
            print("\nInitializing databases...")
            _initialize(benchmarker, size)

        elif choice == 2:
            if not benchmarker.connections.adapters:
                print("\nNo databases are connected. Start one and reopen the tool.")
                continue
            iterations = _prompt_int("\nEnter number of iterations (default 5): ", 5)
            print("\nRunning all benchmark tests...")
            benchmarker.run_all(iterations)
            print("\nAll benchmark tests completed.")

        elif choice == 3:
            if not benchmarker.connections.adapters:
                print("\nNo databases are connected. Start one and reopen the tool.")
                continue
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
            # Imported lazily so a plain benchmark run does not pay the
            # pandas/matplotlib import cost.
            from .reports import generate_report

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
    parser.add_argument("--serve", action="store_true", help="Start the web dashboard instead of the CLI")
    parser.add_argument("--host", default="127.0.0.1", help="Dashboard bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Dashboard port (default: 8000)")
    parser.add_argument("--no-browser", action="store_true", help="Do not open a browser for --serve")
    return parser


def run_from_args(benchmarker: DatabaseBenchmarker, args: argparse.Namespace) -> None:
    if args.init:
        seeded = benchmarker.initialize_databases(args.dataset_size)
        logger.info("Seeded databases: %s", ", ".join(seeded) if seeded else "none")
        if not benchmarker.connections.adapters:
            logger.error("No database could be seeded; skipping benchmarks and reports.")
            return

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
            from .reports import generate_report

            generate_report(benchmarker, app_config.report_dir)
        else:
            logger.error(
                "No benchmark results to report - run a benchmark in the same invocation."
            )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    parser = build_arg_parser()
    args = parser.parse_args()

    if args.serve:
        if not 1 <= args.port <= 65535:
            parser.error("--port must be between 1 and 65535")
        from .webapp import serve

        serve(host=args.host, port=args.port, open_browser=not args.no_browser)
        return

    if args.iterations < 1:
        parser.error("--iterations must be at least 1")
    if args.dataset_size < 1:
        parser.error("--dataset-size must be at least 1")

    connections = ConnectionManager()
    try:
        connections.connect_all()
    except RuntimeError as exc:
        logger.error("%s", exc)
        return

    try:
        logger.info("Benchmarking against: %s", ", ".join(connections.adapters))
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
