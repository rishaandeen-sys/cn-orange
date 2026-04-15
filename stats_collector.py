"""
StatsCollector
Stores raw OpenFlow port and flow statistics and computes
per-interval bandwidth (bytes/sec) from consecutive snapshots.
"""

import logging
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

LOG = logging.getLogger(__name__)

# How many historical snapshots to retain per (dpid, port)
MAX_HISTORY = 120


@dataclass
class PortSnapshot:
    dpid: int
    port_no: int
    rx_bytes: int
    tx_bytes: int
    rx_packets: int
    tx_packets: int
    timestamp: float


@dataclass
class FlowSnapshot:
    dpid: int
    match: dict
    byte_count: int
    packet_count: int
    duration_sec: int
    timestamp: float


@dataclass
class BandwidthSample:
    dpid: int
    port_no: int
    rx_bps: float   # bits per second
    tx_bps: float
    timestamp: float


class StatsCollector:
    """
    Receives raw OpenFlow statistics and derives bandwidth samples.

    Design notes
    ------------
    * Port stats arrive as absolute counters. Bandwidth is derived by
      differencing consecutive samples and dividing by elapsed time.
    * Flow stats are stored separately; they are used for per-flow
      byte-rate analysis in BandwidthAnalyzer.
    * All history is kept in bounded deques to avoid unbounded growth.
    """

    def __init__(self):
        # (dpid, port_no) -> deque[PortSnapshot]
        self._port_history: Dict[Tuple[int, int], deque] = defaultdict(
            lambda: deque(maxlen=MAX_HISTORY)
        )
        # (dpid, port_no) -> deque[BandwidthSample]
        self._bandwidth_history: Dict[Tuple[int, int], deque] = defaultdict(
            lambda: deque(maxlen=MAX_HISTORY)
        )
        # dpid -> list[FlowSnapshot]  (latest batch only)
        self._flow_snapshots: Dict[int, List[FlowSnapshot]] = defaultdict(list)

    # ------------------------------------------------------------------
    # Ingestion
    # ------------------------------------------------------------------

    def record_port_stat(
        self,
        dpid: int,
        port_no: int,
        rx_bytes: int,
        tx_bytes: int,
        rx_packets: int,
        tx_packets: int,
        timestamp: float,
    ) -> None:
        """Store a raw port stat and derive a bandwidth sample if possible."""
        key = (dpid, port_no)
        snap = PortSnapshot(
            dpid=dpid,
            port_no=port_no,
            rx_bytes=rx_bytes,
            tx_bytes=tx_bytes,
            rx_packets=rx_packets,
            tx_packets=tx_packets,
            timestamp=timestamp,
        )

        history = self._port_history[key]
        if history:
            prev = history[-1]
            elapsed = timestamp - prev.timestamp
            if elapsed > 0:
                rx_bps = (rx_bytes - prev.rx_bytes) * 8 / elapsed
                tx_bps = (tx_bytes - prev.tx_bytes) * 8 / elapsed
                # Guard against counter resets
                if rx_bps >= 0 and tx_bps >= 0:
                    sample = BandwidthSample(
                        dpid=dpid,
                        port_no=port_no,
                        rx_bps=rx_bps,
                        tx_bps=tx_bps,
                        timestamp=timestamp,
                    )
                    self._bandwidth_history[key].append(sample)
                    LOG.debug(
                        "dpid=%016x port=%d  rx=%.1f bps  tx=%.1f bps",
                        dpid, port_no, rx_bps, tx_bps,
                    )

        history.append(snap)

    def record_flow_stat(
        self,
        dpid: int,
        match: dict,
        byte_count: int,
        packet_count: int,
        duration_sec: int,
        timestamp: float,
    ) -> None:
        """Store a flow stat snapshot (replaces previous batch for this dpid)."""
        snap = FlowSnapshot(
            dpid=dpid,
            match=dict(match),
            byte_count=byte_count,
            packet_count=packet_count,
            duration_sec=duration_sec,
            timestamp=timestamp,
        )
        # Accumulate within same polling round; cleared on next poll
        self._flow_snapshots[dpid].append(snap)

    # ------------------------------------------------------------------
    # Retrieval
    # ------------------------------------------------------------------

    def get_snapshots(self) -> Dict:
        """Return a summary dict consumed by BandwidthAnalyzer."""
        port_data = {}
        for (dpid, port_no), samples in self._bandwidth_history.items():
            if not samples:
                continue
            latest = samples[-1]
            avg_rx = sum(s.rx_bps for s in samples) / len(samples)
            avg_tx = sum(s.tx_bps for s in samples) / len(samples)
            port_data[(dpid, port_no)] = {
                "latest_rx_bps": latest.rx_bps,
                "latest_tx_bps": latest.tx_bps,
                "avg_rx_bps": avg_rx,
                "avg_tx_bps": avg_tx,
                "sample_count": len(samples),
            }

        flow_data = {
            dpid: list(snaps)
            for dpid, snaps in self._flow_snapshots.items()
        }

        return {"port": port_data, "flow": flow_data}

    def latest_bandwidth(self, dpid: int, port_no: int) -> Optional[BandwidthSample]:
        key = (dpid, port_no)
        history = self._bandwidth_history.get(key)
        if history:
            return history[-1]
        return None

    def all_bandwidth_samples(self) -> Dict[Tuple[int, int], List[BandwidthSample]]:
        return {k: list(v) for k, v in self._bandwidth_history.items()}

    def clear_flow_snapshots(self) -> None:
        """Reset flow snapshot buffer (call at the start of each poll round)."""
        self._flow_snapshots.clear()
