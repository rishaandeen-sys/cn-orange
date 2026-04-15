"""
TopologyManager
Tracks which switches are connected and what topology label is active.
Topology labels are used to group bandwidth measurements for comparison.
"""

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional

LOG = logging.getLogger(__name__)

KNOWN_TOPOLOGIES = ["linear", "tree", "single", "custom"]


@dataclass
class SwitchInfo:
    dpid: int
    ports: List[int] = field(default_factory=list)
    connected_at: float = 0.0


class TopologyManager:
    """
    Maintains a registry of connected switches and the active topology type.

    Topology type is set externally (e.g. from a config file or REST call)
    so that bandwidth measurements can be labelled and compared across runs.
    """

    def __init__(self, initial_topology: str = "linear"):
        self._switches: Dict[int, SwitchInfo] = {}
        self._topology: str = initial_topology
        LOG.info("TopologyManager initialised with topology=%s", initial_topology)

    # ------------------------------------------------------------------
    # Switch registry
    # ------------------------------------------------------------------

    def register_switch(self, dpid: int, ports: Optional[List[int]] = None) -> None:
        """Record a newly connected switch."""
        import time
        self._switches[dpid] = SwitchInfo(
            dpid=dpid,
            ports=ports or [],
            connected_at=time.time(),
        )
        LOG.info("Registered switch dpid=%016x", dpid)

    def remove_switch(self, dpid: int) -> None:
        """Remove a disconnected switch."""
        self._switches.pop(dpid, None)
        LOG.info("Removed switch dpid=%016x", dpid)

    def get_switch(self, dpid: int) -> Optional[SwitchInfo]:
        return self._switches.get(dpid)

    def all_switches(self) -> List[SwitchInfo]:
        return list(self._switches.values())

    def switch_count(self) -> int:
        return len(self._switches)

    # ------------------------------------------------------------------
    # Topology label management
    # ------------------------------------------------------------------

    def set_topology(self, label: str) -> None:
        """Set the active topology label (e.g. 'linear', 'tree')."""
        if label not in KNOWN_TOPOLOGIES:
            LOG.warning("Unknown topology label '%s'; accepting anyway", label)
        self._topology = label
        LOG.info("Active topology set to '%s'", label)

    def current_topology(self) -> str:
        return self._topology

    # ------------------------------------------------------------------
    # Topology description helpers
    # ------------------------------------------------------------------

    def describe(self) -> Dict:
        return {
            "topology": self._topology,
            "switch_count": self.switch_count(),
            "switches": [s.dpid for s in self.all_switches()],
        }
