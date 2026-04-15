"""
Tests for TopologyManager — switch registry and topology labelling.
"""

import time
import pytest

from src.topology_manager import TopologyManager


class TestTopologyManager:

    def setup_method(self):
        self.mgr = TopologyManager(initial_topology="linear")

    # ------------------------------------------------------------------
    # Switch registration
    # ------------------------------------------------------------------

    def test_initial_state_empty(self):
        assert self.mgr.switch_count() == 0
        assert self.mgr.all_switches() == []

    def test_register_single_switch(self):
        self.mgr.register_switch(0x1)
        assert self.mgr.switch_count() == 1

    def test_register_multiple_switches(self):
        for dpid in [0x1, 0x2, 0x3]:
            self.mgr.register_switch(dpid)
        assert self.mgr.switch_count() == 3

    def test_get_switch_returns_info(self):
        self.mgr.register_switch(0xABCD, ports=[1, 2, 3])
        info = self.mgr.get_switch(0xABCD)
        assert info is not None
        assert info.dpid == 0xABCD
        assert info.ports == [1, 2, 3]

    def test_get_unknown_switch_returns_none(self):
        assert self.mgr.get_switch(0xDEAD) is None

    def test_remove_switch(self):
        self.mgr.register_switch(0x1)
        self.mgr.remove_switch(0x1)
        assert self.mgr.switch_count() == 0

    def test_remove_nonexistent_switch_is_safe(self):
        self.mgr.remove_switch(0xFFFF)  # should not raise

    def test_reregistration_overwrites(self):
        self.mgr.register_switch(0x1, ports=[1])
        self.mgr.register_switch(0x1, ports=[1, 2, 3])
        info = self.mgr.get_switch(0x1)
        assert info.ports == [1, 2, 3]

    # ------------------------------------------------------------------
    # Topology labelling
    # ------------------------------------------------------------------

    def test_initial_topology_label(self):
        assert self.mgr.current_topology() == "linear"

    def test_set_known_topology(self):
        self.mgr.set_topology("tree")
        assert self.mgr.current_topology() == "tree"

    def test_set_unknown_topology_still_accepted(self):
        self.mgr.set_topology("exotic_topo")
        assert self.mgr.current_topology() == "exotic_topo"

    # ------------------------------------------------------------------
    # Describe
    # ------------------------------------------------------------------

    def test_describe_structure(self):
        self.mgr.register_switch(0x1)
        self.mgr.register_switch(0x2)
        desc = self.mgr.describe()
        assert desc["topology"] == "linear"
        assert desc["switch_count"] == 2
        assert set(desc["switches"]) == {0x1, 0x2}
