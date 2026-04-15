"""
BandwidthAnalyzer
Compares bandwidth measurements across different network topologies
and produces structured analysis results.
"""

import logging
import statistics
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

LOG = logging.getLogger(__name__)


@dataclass
class TopologyResult:
    """Aggregated bandwidth result for one topology run."""
    label: str
    total_rx_bps: float = 0.0
    total_tx_bps: float = 0.0
    avg_rx_bps: float = 0.0
    avg_tx_bps: float = 0.0
    peak_rx_bps: float = 0.0
    peak_tx_bps: float = 0.0
    port_count: int = 0
    throughput_mbps: float = 0.0
    notes: List[str] = field(default_factory=list)


@dataclass
class AnalysisReport:
    """Final cross-topology comparison report."""
    topology_results: Dict[str, TopologyResult] = field(default_factory=dict)
    best_throughput_topology: Optional[str] = None
    comparison_table: List[Dict] = field(default_factory=list)
    timestamp: float = 0.0


class BandwidthAnalyzer:
    """
    Analyzes bandwidth snapshots collected by StatsCollector and
    produces per-topology summaries plus a cross-topology comparison.

    Usage
    -----
    analyzer = BandwidthAnalyzer()
    result = analyzer.analyze(snapshots, topology_label="linear")
    """

    def __init__(self):
        # Accumulates one TopologyResult per label across multiple calls
        self._results: Dict[str, TopologyResult] = {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def analyze(self, snapshots: Dict, topology_label: str) -> AnalysisReport:
        """
        Process a snapshot dict from StatsCollector and update the
        accumulated result for the given topology label.

        Parameters
        ----------
        snapshots : dict  — output of StatsCollector.get_snapshots()
        topology_label : str — e.g. "linear", "tree", "single"

        Returns
        -------
        AnalysisReport with updated cross-topology comparison.
        """
        port_data = snapshots.get("port", {})
        result = self._compute_topology_result(port_data, topology_label)
        self._results[topology_label] = result

        return self._build_report()

    def get_result(self, topology_label: str) -> Optional[TopologyResult]:
        return self._results.get(topology_label)

    def all_results(self) -> Dict[str, TopologyResult]:
        return dict(self._results)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _compute_topology_result(
        self,
        port_data: Dict[Tuple[int, int], Dict],
        label: str,
    ) -> TopologyResult:
        """Aggregate per-port bandwidth into a single topology result."""
        if not port_data:
            LOG.warning("No port data available for topology '%s'", label)
            return TopologyResult(label=label, notes=["No data collected yet"])

        rx_values = [v["latest_rx_bps"] for v in port_data.values()]
        tx_values = [v["latest_tx_bps"] for v in port_data.values()]

        total_rx = sum(rx_values)
        total_tx = sum(tx_values)
        avg_rx = statistics.mean(rx_values) if rx_values else 0.0
        avg_tx = statistics.mean(tx_values) if tx_values else 0.0
        peak_rx = max(rx_values, default=0.0)
        peak_tx = max(tx_values, default=0.0)

        # Use average of RX+TX as overall throughput indicator
        throughput_bps = (total_rx + total_tx) / 2
        throughput_mbps = throughput_bps / 1_000_000

        notes = []
        if throughput_mbps < 1.0:
            notes.append("Low throughput — check link utilization")
        if peak_rx > avg_rx * 3:
            notes.append("High RX variance — possible burst traffic")

        return TopologyResult(
            label=label,
            total_rx_bps=total_rx,
            total_tx_bps=total_tx,
            avg_rx_bps=avg_rx,
            avg_tx_bps=avg_tx,
            peak_rx_bps=peak_rx,
            peak_tx_bps=peak_tx,
            port_count=len(port_data),
            throughput_mbps=round(throughput_mbps, 3),
            notes=notes,
        )

    def _build_report(self) -> AnalysisReport:
        """Build a cross-topology comparison from all accumulated results."""
        import time

        best_label: Optional[str] = None
        best_mbps = -1.0

        comparison_table = []
        for label, res in self._results.items():
            comparison_table.append({
                "topology": label,
                "throughput_mbps": res.throughput_mbps,
                "avg_rx_bps": round(res.avg_rx_bps, 2),
                "avg_tx_bps": round(res.avg_tx_bps, 2),
                "peak_rx_bps": round(res.peak_rx_bps, 2),
                "peak_tx_bps": round(res.peak_tx_bps, 2),
                "port_count": res.port_count,
                "notes": res.notes,
            })
            if res.throughput_mbps > best_mbps:
                best_mbps = res.throughput_mbps
                best_label = label

        # Sort descending by throughput
        comparison_table.sort(key=lambda r: r["throughput_mbps"], reverse=True)

        return AnalysisReport(
            topology_results=dict(self._results),
            best_throughput_topology=best_label,
            comparison_table=comparison_table,
            timestamp=time.time(),
        )

    # ------------------------------------------------------------------
    # Utility: human-readable summary
    # ------------------------------------------------------------------

    @staticmethod
    def format_report(report: AnalysisReport) -> str:
        lines = [
            "=" * 60,
            "  Bandwidth Analysis Report",
            "=" * 60,
        ]
        for row in report.comparison_table:
            lines.append(
                f"  [{row['topology']}]  "
                f"Throughput: {row['throughput_mbps']:.3f} Mbps  "
                f"Ports: {row['port_count']}"
            )
            if row["notes"]:
                for note in row["notes"]:
                    lines.append(f"    ⚠ {note}")
        if report.best_throughput_topology:
            lines.append("-" * 60)
            lines.append(
                f"  Best topology: {report.best_throughput_topology}"
            )
        lines.append("=" * 60)
        return "\n".join(lines)
