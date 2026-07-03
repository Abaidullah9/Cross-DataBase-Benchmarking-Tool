from .chart_report import generate_visual_reports
from .csv_report import save_benchmark_data
from .text_report import generate_text_report

__all__ = ["save_benchmark_data", "generate_visual_reports", "generate_text_report"]


def generate_report(benchmarker, report_dir: str) -> None:
    """Generate CSV data, charts, and a text report from a benchmarker's results."""
    if not benchmarker.results:
        raise ValueError("No benchmark results to report. Run benchmarks first.")

    save_benchmark_data(benchmarker, report_dir)
    generate_visual_reports(benchmarker, report_dir)
    generate_text_report(benchmarker, report_dir)
