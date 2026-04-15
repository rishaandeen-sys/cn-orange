# Bandwidth Measurement and Analysis

Ryu-based OpenFlow 1.3 controller that measures and compares network throughput across different Mininet topologies using iperf and OpenFlow port statistics.

## Features

* Per-port bandwidth sampling from OpenFlow statistics (rx/tx bits-per-second)
* Cross-topology throughput comparison (linear, tree, single, custom)
* iperf-driven end-to-end measurement runner
* Live analysis with peak, average, and total bandwidth metrics
* Atomic JSON report generation for offline inspection
* Regression tests for bandwidth derivation and topology comparison

## Quick Start

1. Install dependencies:
   * `pip install -r requirements.txt`
2. Configure the active topology:
   * `config/topology.yaml`
3. Start the Ryu controller:
   * `ryu-manager src/bandwidth_controller.py`
4. In another terminal, run the Mininet topology:
   * `sudo python3 src/run_topology.py --topo linear --switches 4`
   * `sudo python3 src/run_topology.py --topo tree --depth 2 --fanout 2`
   * `sudo python3 src/run_topology.py --topo single --hosts 6`
5. Run tests:
   * `pytest -q`

## Technical Overview

This project implements an SDN-based bandwidth measurement pipeline in Python using Ryu and Mininet. The controller collects OpenFlow port statistics on a configurable polling interval, derives per-port bandwidth deltas, and feeds results into the `BandwidthAnalyzer` for cross-topology comparison.

### Runtime Flow

1. The controller registers each connected switch and installs a table-miss rule that forwards unknown packets to the controller.
2. The learning-switch logic installs per-flow forwarding rules as hosts communicate.
3. A background polling thread requests `OFPPortStatsRequest` and `OFPFlowStatsRequest` from every switch every `poll_interval_seconds`.
4. `StatsCollector` receives the replies and derives bits-per-second by differencing consecutive absolute byte counters.
5. `BandwidthAnalyzer` aggregates per-port samples into topology-level metrics (total, average, peak throughput).
6. `ReportGenerator` logs a formatted summary and atomically writes a JSON report to `reports/bandwidth_report.json`.

### Bandwidth Derivation Model

Port statistics are received as monotonically increasing absolute byte counters. Instantaneous bandwidth is computed as:

```
bps = (current_bytes - previous_bytes) * 8 / elapsed_seconds
```

* Negative deltas (counter resets or switch reconnects) are silently discarded.
* Up to 120 historical samples are retained per (dpid, port) pair.
* Average bandwidth is computed over the full history window.

### Topology Comparison Model

Each `run_topology.py` invocation is labelled with the topology name from `config/topology.yaml`. `BandwidthAnalyzer` stores one `TopologyResult` per label and overwrites it on each analysis cycle. The `AnalysisReport` contains:

* Per-topology: total RX/TX bps, average RX/TX bps, peak RX/TX bps, port count, throughput in Mbps.
* Cross-topology: comparison table sorted by descending throughput, best topology label.

### iperf Integration

`run_topology.py` runs iperf TCP between every unique host pair in the topology. Results are parsed from iperf's `-f m` (megabits) output. The script prints a formatted table showing per-pair throughput plus average and peak values across all pairs.

### Persistence Layer

`ReportGenerator` writes results using an atomic rename pattern:

* Data is serialized to a temporary file in the same directory.
* `os.replace()` atomically promotes the temporary file to the target path.
* Readers never observe a partially written report.

### Verification and Regression Testing

* `test_stats_collector.py` — bandwidth derivation, counter-reset handling, multi-port tracking, snapshot aggregation.
* `test_bandwidth_analyzer.py` — throughput computation, peak values, cross-topology ranking, note heuristics.
* `test_topology_manager.py` — switch registration, label management, describe output.

## Project Expectations

| Expectation | Implementation |
|---|---|
| Use iperf for testing | `run_topology.py` runs iperf between all host pairs |
| Compare multiple topologies | `BandwidthAnalyzer` accumulates results per topology label |
| Record throughput | `StatsCollector` derives bps from OpenFlow port stats; iperf output is also parsed |
| Analyze performance | `AnalysisReport` ranks topologies by throughput; peak/avg metrics surfaced |

## About

SDN Mininet Project — Orange Problem Set, Question 10.
