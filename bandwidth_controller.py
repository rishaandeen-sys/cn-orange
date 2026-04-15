"""
Bandwidth Measurement and Analysis Controller
Ryu OpenFlow 1.3 controller that measures and compares bandwidth
across different network topologies using iperf-style flow statistics.
"""

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import CONFIG_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from ryu.ofproto import ofproto_v1_3
from ryu.lib.packet import packet, ethernet, ipv4, tcp, udp
from ryu.lib import hub

import time
import logging
from collections import defaultdict

from .topology_manager import TopologyManager
from .stats_collector import StatsCollector
from .bandwidth_analyzer import BandwidthAnalyzer
from .report_generator import ReportGenerator

LOG = logging.getLogger(__name__)


class BandwidthController(app_manager.RyuApp):
    """
    SDN Controller for bandwidth measurement and analysis.

    Installs baseline forwarding rules, polls OpenFlow port and flow
    statistics at a configurable interval, and feeds results into the
    BandwidthAnalyzer for cross-topology comparison.
    """

    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]
    POLL_INTERVAL = 5  # seconds between stats requests

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.topology_manager = TopologyManager()
        self.stats_collector = StatsCollector()
        self.analyzer = BandwidthAnalyzer()
        self.reporter = ReportGenerator()

        # dpid -> {port_no -> OFPPort}
        self.datapaths = {}
        self.mac_to_port = defaultdict(dict)

        # Start background polling thread
        self.monitor_thread = hub.spawn(self._monitor_loop)

    # ------------------------------------------------------------------
    # OpenFlow event handlers
    # ------------------------------------------------------------------

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):
        """Install table-miss flow entry on every new switch."""
        datapath = ev.msg.datapath
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser

        self.datapaths[datapath.id] = datapath
        self.topology_manager.register_switch(datapath.id)

        LOG.info("Switch %016x connected", datapath.id)

        # Table-miss: send unmatched packets to controller
        match = parser.OFPMatch()
        actions = [parser.OFPActionOutput(ofproto.OFPP_CONTROLLER,
                                          ofproto.OFPCML_NO_BUFFER)]
        self._add_flow(datapath, priority=0, match=match, actions=actions)

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def packet_in_handler(self, ev):
        """Learning-switch logic — installs forwarding rules and records traffic."""
        msg = ev.msg
        datapath = msg.datapath
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        in_port = msg.match["in_port"]

        pkt = packet.Packet(msg.data)
        eth = pkt.get_protocol(ethernet.ethernet)
        if eth is None:
            return

        dst = eth.dst
        src = eth.src
        dpid = datapath.id

        self.mac_to_port[dpid][src] = in_port

        out_port = self.mac_to_port[dpid].get(dst, ofproto.OFPP_FLOOD)

        actions = [parser.OFPActionOutput(out_port)]

        if out_port != ofproto.OFPP_FLOOD:
            match = parser.OFPMatch(in_port=in_port, eth_dst=dst, eth_src=src)
            self._add_flow(datapath, priority=1, match=match, actions=actions)

        data = msg.data if msg.buffer_id == ofproto.OFP_NO_BUFFER else None
        out = parser.OFPPacketOut(
            datapath=datapath,
            buffer_id=msg.buffer_id,
            in_port=in_port,
            actions=actions,
            data=data,
        )
        datapath.send_msg(out)

    @set_ev_cls(ofp_event.EventOFPPortStatsReply, MAIN_DISPATCHER)
    def port_stats_reply_handler(self, ev):
        """Receive port statistics and pass to StatsCollector."""
        dpid = ev.msg.datapath.id
        timestamp = time.time()

        for stat in ev.msg.body:
            self.stats_collector.record_port_stat(
                dpid=dpid,
                port_no=stat.port_no,
                rx_bytes=stat.rx_bytes,
                tx_bytes=stat.tx_bytes,
                rx_packets=stat.rx_packets,
                tx_packets=stat.tx_packets,
                timestamp=timestamp,
            )

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def flow_stats_reply_handler(self, ev):
        """Receive flow statistics and pass to StatsCollector."""
        dpid = ev.msg.datapath.id
        timestamp = time.time()

        for stat in ev.msg.body:
            self.stats_collector.record_flow_stat(
                dpid=dpid,
                match=stat.match,
                byte_count=stat.byte_count,
                packet_count=stat.packet_count,
                duration_sec=stat.duration_sec,
                timestamp=timestamp,
            )

        # After collecting stats, run analysis and generate report
        self._run_analysis()

    # ------------------------------------------------------------------
    # Background monitoring loop
    # ------------------------------------------------------------------

    def _monitor_loop(self):
        """Periodically request port and flow statistics from all switches."""
        while True:
            for dpid, datapath in list(self.datapaths.items()):
                self._request_port_stats(datapath)
                self._request_flow_stats(datapath)
            hub.sleep(self.POLL_INTERVAL)

    def _request_port_stats(self, datapath):
        parser = datapath.ofproto_parser
        req = parser.OFPPortStatsRequest(datapath, 0, datapath.ofproto.OFPP_ANY)
        datapath.send_msg(req)

    def _request_flow_stats(self, datapath):
        parser = datapath.ofproto_parser
        req = parser.OFPFlowStatsRequest(datapath)
        datapath.send_msg(req)

    # ------------------------------------------------------------------
    # Helper utilities
    # ------------------------------------------------------------------

    def _add_flow(self, datapath, priority, match, actions,
                  idle_timeout=0, hard_timeout=0):
        """Install a flow rule on the given datapath."""
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser

        inst = [parser.OFPInstructionActions(ofproto.OFPIT_APPLY_ACTIONS, actions)]
        mod = parser.OFPFlowMod(
            datapath=datapath,
            priority=priority,
            match=match,
            instructions=inst,
            idle_timeout=idle_timeout,
            hard_timeout=hard_timeout,
        )
        datapath.send_msg(mod)

    def _run_analysis(self):
        """Feed collected stats into the analyzer and refresh the report."""
        snapshots = self.stats_collector.get_snapshots()
        topology_label = self.topology_manager.current_topology()
        results = self.analyzer.analyze(snapshots, topology_label)
        self.reporter.update(results)
