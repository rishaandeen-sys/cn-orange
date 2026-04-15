"""
ReportGenerator
Persists bandwidth analysis results to JSON/YAML and prints
human-readable throughput tables to stdout/log.
"""

import json
import logging
import os
import tempfile
import time
from dataclasses import asdict
from typing import Optional

from .bandwidth_analyzer import AnalysisReport, BandwidthAnalyzer

LOG = logging.getLogger(__name__)

DEFAULT_OUTPUT_PATH = "reports/bandwidth_report.json"


class ReportGenerator:
    """
    Receives AnalysisReport objects from BandwidthAnalyzer and:
      1. Logs a formatted summary to the console/log.
      2. Atomically writes a JSON report to disk for offline inspection.

    The JSON file is written to a temp file first and then renamed into
    place so partial writes are never visible to readers.
    """

    def __init__(self, output_path: str = DEFAULT_OUTPUT_PATH):
        self._output_path = output_path
        self._last_report: Optional[AnalysisReport] = None
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update(self, report: AnalysisReport) -> None:
        """Accept a new report, log it, and persist it."""
        self._last_report = report
        self._log_report(report)
        self._persist_report(report)

    def latest_report(self) -> Optional[AnalysisReport]:
        return self._last_report

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _log_report(self, report: AnalysisReport) -> None:
        summary = BandwidthAnalyzer.format_report(report)
        LOG.info("\n%s", summary)

    def _persist_report(self, report: AnalysisReport) -> None:
        """Write report as JSON using an atomic rename."""
        payload = {
            "generated_at": time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime(report.timestamp)
            ),
            "best_topology": report.best_throughput_topology,
            "comparison": report.comparison_table,
        }

        dir_name = os.path.dirname(self._output_path) or "."
        try:
            fd, tmp_path = tempfile.mkstemp(dir=dir_name, suffix=".tmp")
            with os.fdopen(fd, "w") as f:
                json.dump(payload, f, indent=2)
            os.replace(tmp_path, self._output_path)
            LOG.debug("Report written to %s", self._output_path)
        except OSError as exc:
            LOG.error("Failed to persist report: %s", exc)

    # ------------------------------------------------------------------
    # Display helpers
    # ------------------------------------------------------------------

    @staticmethod
    def print_comparison_table(report: AnalysisReport) -> None:
        """Pretty-print a comparison table to stdout (useful in tests/CLI)."""
        print(BandwidthAnalyzer.format_report(report))
