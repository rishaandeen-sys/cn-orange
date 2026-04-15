"""
run_topology.py
===============
Mininet topology runner for bandwidth measurement experiments.

Usage
-----
  sudo python3 run_topology.py --topo linear --switches 4
  sudo python3 run_topology.py --topo tree --depth 2 --fanout 2
  sudo python3 run_topology.py --topo single --hosts 4

The script:
  1. Builds the requested Mininet topology.
  2. Connects to the Ryu controller (127.0.0.1:6633 by default).
  3. Runs iperf between all host pairs.
  4. Prints a throughput summary table.

Requires Mininet and iperf to be installed.
"""

import argparse
import sys
import time

try:
    from mininet.net import Mininet
    from mininet.topo import LinearTopo, TreeTopo, SingleSwitchTopo
    from mininet.node import RemoteController
    from mininet.log import setLogLevel
    from mininet.cli import CLI
    from mininet.link import TCLink
except ImportError:
    print("ERROR: Mininet is not installed. Run inside a Mininet environment.")
    sys.exit(1)


CONTROLLER_IP = "127.0.0.1"
CONTROLLER_PORT = 6633
IPERF_DURATION = 10  # seconds per iperf run


def build_topology(args):
    """Return a Mininet topology object based on CLI arguments."""
    topo_name = args.topo.lower()
    if topo_name == "linear":
        return LinearTopo(k=args.switches)
    elif topo_name == "tree":
        return TreeTopo(depth=args.depth, fanout=args.fanout)
    elif topo_name == "single":
        return SingleSwitchTopo(k=args.hosts)
    else:
        raise ValueError(f"Unknown topology: {topo_name}")


def run_iperf_all_pairs(net):
    """
    Run iperf TCP between every unique host pair and return results.

    Returns a list of dicts:
      { 'src': name, 'dst': name, 'throughput_mbps': float }
    """
    hosts = net.hosts
    results = []

    for i, src in enumerate(hosts):
        for dst in hosts[i + 1:]:
            print(f"  iperf {src.name} -> {dst.name} ... ", end="", flush=True)
            # Start iperf server on dst
            dst.cmd(f"iperf -s -p 5001 &")
            time.sleep(0.5)
            # Run iperf client on src
            output = src.cmd(
                f"iperf -c {dst.IP()} -p 5001 -t {IPERF_DURATION} -f m"
            )
            # Kill server
            dst.cmd("kill %iperf")
            # Parse throughput
            throughput = _parse_iperf_output(output)
            print(f"{throughput:.2f} Mbps")
            results.append({
                "src": src.name,
                "dst": dst.name,
                "throughput_mbps": throughput,
            })

    return results


def _parse_iperf_output(output: str) -> float:
    """Extract Mbps value from iperf output. Returns 0.0 on parse failure."""
    for line in output.splitlines():
        if "Mbits/sec" in line and "sender" not in line.lower():
            parts = line.split()
            try:
                idx = parts.index("Mbits/sec")
                return float(parts[idx - 1])
            except (ValueError, IndexError):
                pass
    return 0.0


def print_results_table(topo_name: str, results: list) -> None:
    """Print a formatted table of iperf results."""
    print()
    print("=" * 55)
    print(f"  Topology: {topo_name.upper()}")
    print("=" * 55)
    print(f"  {'Source':<10} {'Destination':<12} {'Throughput (Mbps)':>18}")
    print("-" * 55)
    for r in results:
        print(f"  {r['src']:<10} {r['dst']:<12} {r['throughput_mbps']:>18.2f}")
    print("-" * 55)
    if results:
        avg = sum(r["throughput_mbps"] for r in results) / len(results)
        peak = max(r["throughput_mbps"] for r in results)
        print(f"  {'Average':<23} {avg:>18.2f}")
        print(f"  {'Peak':<23} {peak:>18.2f}")
    print("=" * 55)


def main():
    parser = argparse.ArgumentParser(
        description="Mininet bandwidth measurement runner"
    )
    parser.add_argument(
        "--topo", choices=["linear", "tree", "single"],
        default="linear", help="Topology type"
    )
    parser.add_argument("--switches", type=int, default=4,
                        help="Number of switches (linear topology)")
    parser.add_argument("--depth", type=int, default=2,
                        help="Tree depth (tree topology)")
    parser.add_argument("--fanout", type=int, default=2,
                        help="Tree fanout (tree topology)")
    parser.add_argument("--hosts", type=int, default=4,
                        help="Number of hosts (single topology)")
    parser.add_argument("--cli", action="store_true",
                        help="Drop into Mininet CLI after tests")
    parser.add_argument("--controller-ip", default=CONTROLLER_IP)
    parser.add_argument("--controller-port", type=int, default=CONTROLLER_PORT)
    args = parser.parse_args()

    setLogLevel("info")

    topo = build_topology(args)
    net = Mininet(
        topo=topo,
        controller=lambda name: RemoteController(
            name, ip=args.controller_ip, port=args.controller_port
        ),
        link=TCLink,
    )

    try:
        net.start()
        print(f"\n[*] Topology '{args.topo}' started with "
              f"{len(net.hosts)} hosts and {len(net.switches)} switches")
        print("[*] Waiting for controller to install flows...")
        time.sleep(3)

        print("\n[*] Running iperf measurements...\n")
        results = run_iperf_all_pairs(net)
        print_results_table(args.topo, results)

        if args.cli:
            CLI(net)
    finally:
        net.stop()


if __name__ == "__main__":
    main()
