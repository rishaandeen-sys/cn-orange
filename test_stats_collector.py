"""
Tests for StatsCollector — bandwidth derivation and snapshot retrieval.
"""

import time
import pytest

from src.stats_collector import StatsCollector


DPID = 0x0000000000000001
PORT = 1


class TestStatsCollector:

    def setup_method(self):
        self.collector = StatsCollector()

    # ------------------------------------------------------------------
    # Port stats ingestion
    # ------------------------------------------------------------------

    def test_first_sample_does_not_produce_bandwidth(self):
        """The first port stat snapshot cannot produce a delta."""
        self.collector.record_port_stat(
            dpid=DPID, port_no=PORT,
            rx_bytes=1000, tx_bytes=500,
            rx_packets=10, tx_packets=5,
            timestamp=time.time(),
        )
        result = self.collector.latest_bandwidth(DPID, PORT)
        assert result is None

    def test_second_sample_produces_bandwidth(self):
        t0 = 1000.0
        self.collector.record_port_stat(
            dpid=DPID, port_no=PORT,
            rx_bytes=0, tx_bytes=0,
            rx_packets=0, tx_packets=0,
            timestamp=t0,
        )
        self.collector.record_port_stat(
            dpid=DPID, port_no=PORT,
            rx_bytes=125_000,   # 1 Mbit in 1 second
            tx_bytes=62_500,    # 0.5 Mbit
            rx_packets=100, tx_packets=50,
            timestamp=t0 + 1.0,
        )
        sample = self.collector.latest_bandwidth(DPID, PORT)
        assert sample is not None
        assert abs(sample.rx_bps - 1_000_000) < 1  # 1 Mbps
        assert abs(sample.tx_bps - 500_000) < 1    # 0.5 Mbps

    def test_counter_reset_is_ignored(self):
        """Negative delta (counter wrap) should not produce a sample."""
        t0 = 1000.0
        self.collector.record_port_stat(
            dpid=DPID, port_no=PORT,
            rx_bytes=100_000, tx_bytes=50_000,
            rx_packets=100, tx_packets=50,
            timestamp=t0,
        )
        # Simulate counter reset: new values lower than previous
        self.collector.record_port_stat(
            dpid=DPID, port_no=PORT,
            rx_bytes=0, tx_bytes=0,
            rx_packets=0, tx_packets=0,
            timestamp=t0 + 1.0,
        )
        result = self.collector.latest_bandwidth(DPID, PORT)
        assert result is None

    def test_multiple_ports_tracked_independently(self):
        t0 = 1000.0
        for port in [1, 2, 3]:
            self.collector.record_port_stat(
                dpid=DPID, port_no=port,
                rx_bytes=0, tx_bytes=0,
                rx_packets=0, tx_packets=0,
                timestamp=t0,
            )
            self.collector.record_port_stat(
                dpid=DPID, port_no=port,
                rx_bytes=port * 125_000,
                tx_bytes=port * 62_500,
                rx_packets=port * 10, tx_packets=port * 5,
                timestamp=t0 + 1.0,
            )
        for port in [1, 2, 3]:
            sample = self.collector.latest_bandwidth(DPID, port)
            assert sample is not None
            assert abs(sample.rx_bps - port * 1_000_000) < 1

    # ------------------------------------------------------------------
    # Flow stats ingestion
    # ------------------------------------------------------------------

    def test_flow_snapshot_stored(self):
        self.collector.record_flow_stat(
            dpid=DPID,
            match={"eth_dst": "ff:ff:ff:ff:ff:ff"},
            byte_count=5000,
            packet_count=10,
            duration_sec=10,
            timestamp=time.time(),
        )
        snaps = self.collector.get_snapshots()
        assert DPID in snaps["flow"]
        assert len(snaps["flow"][DPID]) == 1

    def test_clear_flow_snapshots(self):
        self.collector.record_flow_stat(
            dpid=DPID,
            match={},
            byte_count=100,
            packet_count=1,
            duration_sec=1,
            timestamp=time.time(),
        )
        self.collector.clear_flow_snapshots()
        snaps = self.collector.get_snapshots()
        assert snaps["flow"] == {}

    # ------------------------------------------------------------------
    # Snapshot aggregation
    # ------------------------------------------------------------------

    def test_get_snapshots_averages(self):
        t0 = 1000.0
        # Record three consecutive samples
        for i in range(4):
            self.collector.record_port_stat(
                dpid=DPID, port_no=PORT,
                rx_bytes=i * 125_000,
                tx_bytes=i * 62_500,
                rx_packets=i * 10, tx_packets=i * 5,
                timestamp=t0 + i,
            )
        snaps = self.collector.get_snapshots()
        key = (DPID, PORT)
        assert key in snaps["port"]
        entry = snaps["port"][key]
        assert entry["sample_count"] == 3  # 4 samples -> 3 deltas
        assert entry["avg_rx_bps"] > 0
