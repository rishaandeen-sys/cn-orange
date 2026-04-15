"""
Tests for BandwidthAnalyzer — topology comparison and report generation.
"""

import time
import pytest

from src.bandwidth_analyzer import BandwidthAnalyzer, AnalysisReport


def _make_snapshot(ports_mbps: list) -> dict:
    """
    Build a synthetic snapshot dict mimicking StatsCollector.get_snapshots().
    ports_mbps: list of (rx_mbps, tx_mbps) per port.
    """
    port_data = {}
    for i, (rx, tx) in enumerate(ports_mbps):
        port_data[(1, i + 1)] = {
            "latest_rx_bps": rx * 1_000_000,
            "latest_tx_bps": tx * 1_000_000,
            "avg_rx_bps": rx * 1_000_000,
            "avg_tx_bps": tx * 1_000_000,
            "sample_count": 10,
        }
    return {"port": port_data, "flow": {}}


class TestBandwidthAnalyzer:

    def setup_method(self):
        self.analyzer = BandwidthAnalyzer()

    # ------------------------------------------------------------------
    # Single topology analysis
    # ------------------------------------------------------------------

    def test_empty_snapshot_returns_report(self):
        report = self.analyzer.analyze({"port": {}, "flow": {}}, "linear")
        assert isinstance(report, AnalysisReport)
        assert "linear" in report.topology_results

    def test_throughput_computed_correctly(self):
        # 2 ports each doing 10 Mbps RX and 10 Mbps TX
        snap = _make_snapshot([(10, 10), (10, 10)])
        report = self.analyzer.analyze(snap, "linear")
        result = report.topology_results["linear"]
        # total_rx = 20 Mbps, total_tx = 20 Mbps, throughput = avg = 20 Mbps
        assert abs(result.throughput_mbps - 20.0) < 0.01

    def test_peak_values_correct(self):
        snap = _make_snapshot([(5, 3), (10, 7), (2, 1)])
        report = self.analyzer.analyze(snap, "tree")
        result = report.topology_results["tree"]
        assert abs(result.peak_rx_bps - 10_000_000) < 1
        assert abs(result.peak_tx_bps - 7_000_000) < 1

    def test_port_count_matches(self):
        snap = _make_snapshot([(1, 1)] * 6)
        report = self.analyzer.analyze(snap, "single")
        assert report.topology_results["single"].port_count == 6

    # ------------------------------------------------------------------
    # Cross-topology comparison
    # ------------------------------------------------------------------

    def test_best_topology_identified(self):
        # linear: 5 Mbps throughput
        self.analyzer.analyze(_make_snapshot([(5, 5)]), "linear")
        # tree: 20 Mbps throughput
        self.analyzer.analyze(_make_snapshot([(20, 20)]), "tree")
        # single: 10 Mbps throughput
        report = self.analyzer.analyze(_make_snapshot([(10, 10)]), "single")
        assert report.best_throughput_topology == "tree"

    def test_comparison_table_sorted_descending(self):
        self.analyzer.analyze(_make_snapshot([(1, 1)]), "linear")
        self.analyzer.analyze(_make_snapshot([(50, 50)]), "tree")
        report = self.analyzer.analyze(_make_snapshot([(10, 10)]), "single")
        throughputs = [r["throughput_mbps"] for r in report.comparison_table]
        assert throughputs == sorted(throughputs, reverse=True)

    def test_all_topologies_in_report(self):
        labels = ["linear", "tree", "single"]
        for label in labels:
            report = self.analyzer.analyze(_make_snapshot([(5, 5)]), label)
        assert set(report.topology_results.keys()) == set(labels)

    def test_result_overwritten_on_repeat_label(self):
        self.analyzer.analyze(_make_snapshot([(5, 5)]), "linear")
        report = self.analyzer.analyze(_make_snapshot([(100, 100)]), "linear")
        result = report.topology_results["linear"]
        assert result.throughput_mbps > 50  # new value, not old

    # ------------------------------------------------------------------
    # Report formatting
    # ------------------------------------------------------------------

    def test_format_report_contains_topology_names(self):
        self.analyzer.analyze(_make_snapshot([(10, 10)]), "linear")
        report = self.analyzer.analyze(_make_snapshot([(20, 20)]), "tree")
        formatted = BandwidthAnalyzer.format_report(report)
        assert "linear" in formatted
        assert "tree" in formatted
        assert "Best topology" in formatted

    # ------------------------------------------------------------------
    # Notes / heuristics
    # ------------------------------------------------------------------

    def test_low_throughput_note_added(self):
        # < 1 Mbps should trigger a note
        snap = _make_snapshot([(0.01, 0.01)])
        report = self.analyzer.analyze(snap, "linear")
        notes = report.topology_results["linear"].notes
        assert any("Low throughput" in n for n in notes)
