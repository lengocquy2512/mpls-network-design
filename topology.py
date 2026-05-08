#!/usr/bin/env python3

import os
import sys

import config_backbone
import config_cn1
import config_cn2
import config_cn3_ospf

from mininet.cli import CLI
from mininet.link import TCLink
from mininet.log import info, setLogLevel
from mininet.net import Mininet
from mininet.node import Host, OVSSwitch
from mininet.topo import Topo


# ============================================================
# 1. ROUTER CLASS
# ============================================================

class LinuxRouter(Host):
    """
    Linux host được bật chức năng router.
    Dùng cho CE/PE/P và các node L3 trong CN3.
    """

    def config(self, **params):
        super().config(**params)

        # Bật định tuyến IPv4/IPv6
        self.cmd("sysctl -w net.ipv4.ip_forward=1 >/dev/null 2>&1")
        self.cmd("sysctl -w net.ipv6.conf.all.forwarding=1 >/dev/null 2>&1")

        # Tắt rp_filter để tránh drop gói khi định tuyến nhiều đường
        self.cmd("sysctl -w net.ipv4.conf.all.rp_filter=0 >/dev/null 2>&1")
        self.cmd("sysctl -w net.ipv4.conf.default.rp_filter=0 >/dev/null 2>&1")

        # MPLS kernel support
        self.cmd("modprobe mpls_router >/dev/null 2>&1 || true")
        self.cmd("modprobe mpls_iptunnel >/dev/null 2>&1 || true")
        self.cmd("modprobe mpls_gso >/dev/null 2>&1 || true")
        self.cmd("sysctl -w net.mpls.platform_labels=100000 >/dev/null 2>&1 || true")

    def terminate(self):
        self.cmd("sysctl -w net.ipv4.ip_forward=0 >/dev/null 2>&1")
        self.cmd("sysctl -w net.ipv6.conf.all.forwarding=0 >/dev/null 2>&1")
        super().terminate()


# ============================================================
# 2. PHYSICAL TOPOLOGY
# ============================================================

class HybridPhysicalTopo(Topo):
    def build(self):

        # ========================================================
        # BACKBONE MPLS / WAN
        # ========================================================

        p1 = self.addHost("p1", cls=LinuxRouter, ip=None)
        p2 = self.addHost("p2", cls=LinuxRouter, ip=None)
        p3 = self.addHost("p3", cls=LinuxRouter, ip=None)
        p4 = self.addHost("p4", cls=LinuxRouter, ip=None)

        pe1 = self.addHost("pe1", cls=LinuxRouter, ip=None)
        pe2 = self.addHost("pe2", cls=LinuxRouter, ip=None)
        pe3 = self.addHost("pe3", cls=LinuxRouter, ip=None)

        ce1 = self.addHost("ce1", cls=LinuxRouter, ip=None)
        ce2 = self.addHost("ce2", cls=LinuxRouter, ip=None)
        ce3 = self.addHost("ce3", cls=LinuxRouter, ip=None)

        # Core MPLS P-P links
        self.addLink(p1, p2)       # p1-eth0 <-> p2-eth0
        self.addLink(p1, p3)       # p1-eth1 <-> p3-eth0
        self.addLink(p1, p4)       # p1-eth2 <-> p4-eth0
        self.addLink(p2, p3)       # p2-eth1 <-> p3-eth1
        self.addLink(p2, p4)       # p2-eth2 <-> p4-eth1
        self.addLink(p3, p4)       # p3-eth2 <-> p4-eth2

        # PE-P links
        self.addLink(pe1, p1)      # pe1-eth0 <-> p1-eth3
        self.addLink(pe1, p3)      # pe1-eth1 <-> p3-eth3

        self.addLink(pe2, p3)      # pe2-eth0 <-> p3-eth4
        self.addLink(pe2, p4)      # pe2-eth1 <-> p4-eth3

        self.addLink(pe3, p2)      # pe3-eth0 <-> p2-eth3
        self.addLink(pe3, p4)      # pe3-eth1 <-> p4-eth4

        # CE-PE edge links
        self.addLink(ce1, pe1)     # ce1-eth0 <-> pe1-eth2
        self.addLink(ce2, pe2)     # ce2-eth0 <-> pe2-eth2
        self.addLink(ce3, pe3)     # ce3-eth0 <-> pe3-eth2

        # ========================================================
        # CN1 - FLAT L2 NETWORK
        # ========================================================

        sw1 = self.addSwitch("sw1", failMode="standalone")
        sw2 = self.addSwitch("sw2", failMode="standalone")

        self.addHost("host1", ip=None)
        self.addHost("host2", ip=None)
        self.addHost("host3", ip=None)
        self.addHost("host4", ip=None)

        self.addLink(ce1, sw1)         # ce1-eth1 <-> sw1-eth1
        self.addLink(sw1, sw2)         # sw1-eth2 <-> sw2-eth1

        self.addLink("host1", sw1)     # host1-eth0 <-> sw1-eth3
        self.addLink("host2", sw1)     # host2-eth0 <-> sw1-eth4
        self.addLink("host3", sw2)     # host3-eth0 <-> sw2-eth2
        self.addLink("host4", sw2)     # host4-eth0 <-> sw2-eth3

        # ========================================================
        # CN2 - 3-LAYER CORE / DISTRIBUTION / ACCESS
        # ========================================================

        core1 = self.addSwitch("core1", failMode="standalone")
        core2 = self.addSwitch("core2", failMode="standalone")

        dist1 = self.addSwitch("dist1", failMode="standalone")
        dist2 = self.addSwitch("dist2", failMode="standalone")

        acc1 = self.addSwitch("acc1", failMode="standalone")
        acc2 = self.addSwitch("acc2", failMode="standalone")
        acc3 = self.addSwitch("acc3", failMode="standalone")

        self.addHost("admin1", ip=None)
        self.addHost("admin2", ip=None)
        self.addHost("lab1", ip=None)
        self.addHost("lab2", ip=None)
        self.addHost("guest1", ip=None)
        self.addHost("guest2", ip=None)

        # CE2 to core switches
        self.addLink(ce2, core1)       # ce2-eth1 <-> core1-eth1
        self.addLink(ce2, core2)       # ce2-eth2 <-> core2-eth1

        # Core to distribution
        self.addLink(core1, dist1)     # core1-eth2 <-> dist1-eth1
        self.addLink(core1, dist2)     # core1-eth3 <-> dist2-eth1
        self.addLink(core2, dist1)     # core2-eth2 <-> dist1-eth2
        self.addLink(core2, dist2)     # core2-eth3 <-> dist2-eth2

        # Distribution to access
        self.addLink(dist1, acc1)      # dist1-eth3 <-> acc1-eth1
        self.addLink(dist1, acc2)      # dist1-eth4 <-> acc2-eth1
        self.addLink(dist1, acc3)      # dist1-eth5 <-> acc3-eth1

        self.addLink(dist2, acc1)      # dist2-eth3 <-> acc1-eth2
        self.addLink(dist2, acc2)      # dist2-eth4 <-> acc2-eth2
        self.addLink(dist2, acc3)      # dist2-eth5 <-> acc3-eth2

        # Access to hosts
        self.addLink("admin1", acc1)   # admin1-eth0 <-> acc1-eth3
        self.addLink("admin2", acc1)   # admin2-eth0 <-> acc1-eth4

        self.addLink("lab1", acc2)     # lab1-eth0 <-> acc2-eth3
        self.addLink("lab2", acc2)     # lab2-eth0 <-> acc2-eth4

        self.addLink("guest1", acc3)   # guest1-eth0 <-> acc3-eth3
        self.addLink("guest2", acc3)   # guest2-eth0 <-> acc3-eth4

        # ========================================================
        # CN3 - L3 SPINE / LEAF OSPF
        # ========================================================

        spine1 = self.addHost("spine1", cls=LinuxRouter, ip=None)
        spine2 = self.addHost("spine2", cls=LinuxRouter, ip=None)

        leaf1 = self.addHost("leaf1", cls=LinuxRouter, ip=None)
        leaf2 = self.addHost("leaf2", cls=LinuxRouter, ip=None)
        leaf3 = self.addHost("leaf3", cls=LinuxRouter, ip=None)
        leaf4 = self.addHost("leaf4", cls=LinuxRouter, ip=None)

        self.addHost("web1", ip=None)
        self.addHost("web2", ip=None)
        self.addHost("dns1", ip=None)
        self.addHost("dns2", ip=None)
        self.addHost("db1", ip=None)
        self.addHost("db2", ip=None)

        # CE3 to transit leaf
        self.addLink(ce3, leaf1)       # ce3-eth1 <-> leaf1-eth0

        # Transit leaf to spine
        self.addLink(leaf1, spine1)    # leaf1-eth1 <-> spine1-eth0
        self.addLink(leaf1, spine2)    # leaf1-eth2 <-> spine2-eth0

        # Server leaf to spine
        self.addLink(leaf2, spine1)    # leaf2-eth0 <-> spine1-eth1
        self.addLink(leaf2, spine2)    # leaf2-eth1 <-> spine2-eth1

        self.addLink(leaf3, spine1)    # leaf3-eth0 <-> spine1-eth2
        self.addLink(leaf3, spine2)    # leaf3-eth1 <-> spine2-eth2

        self.addLink(leaf4, spine1)    # leaf4-eth0 <-> spine1-eth3
        self.addLink(leaf4, spine2)    # leaf4-eth1 <-> spine2-eth3

        # Server LAN links
        self.addLink("web1", leaf2)    # web1-eth0 <-> leaf2-eth2
        self.addLink("web2", leaf2)    # web2-eth0 <-> leaf2-eth3

        self.addLink("dns1", leaf3)    # dns1-eth0 <-> leaf3-eth2
        self.addLink("dns2", leaf3)    # dns2-eth0 <-> leaf3-eth3

        self.addLink("db1", leaf4)     # db1-eth0 <-> leaf4-eth2
        self.addLink("db2", leaf4)     # db2-eth0 <-> leaf4-eth3


# ============================================================
# 3. BUILD NETWORK
# ============================================================

def build_net():
    topo = HybridPhysicalTopo()
    return Mininet(
        topo=topo,
        controller=None,
        switch=OVSSwitch,
        link=TCLink,
        autoSetMacs=True,
    )


# ============================================================
# 4. PRINT SUMMARY
# ============================================================

def print_summary():
    info("\n" + "=" * 76 + "\n")
    info("METRO ETHERNET/MPLS MULTI-BRANCH TOPOLOGY\n")
    info("=" * 76 + "\n")
    info("Topology vat ly da duoc dung thanh cong.\n")
    info("Cac module cau hinh duoc goi lan luot:\n")
    info("  - config_cn1.py\n")
    info("  - config_cn2.py\n")
    info("  - config_cn3_ospf.py\n")
    info("  - config_backbone.py\n\n")

    info("BACKBONE/MPLS:\n")
    info("  P routers : p1, p2, p3, p4\n")
    info("  PE routers: pe1, pe2, pe3\n")
    info("  CE routers: ce1, ce2, ce3\n\n")

    info("BRANCH 1 - FLAT NETWORK:\n")
    info("  ce1 -> sw1 -> sw2 -> host1..host4\n")
    info("  LAN: 172.16.10.0/24\n")
    info("  Gateway: 172.16.10.254\n\n")

    info("BRANCH 2 - CORE/DISTRIBUTION/ACCESS:\n")
    info("  ce2 -> core1/core2 -> dist1/dist2 -> acc1/acc2/acc3\n")
    info("  VLAN 20 ADMIN: 172.16.20.0/24\n")
    info("  VLAN 30 LAB  : 172.16.30.0/24\n")
    info("  VLAN 40 GUEST: 172.16.40.0/24\n\n")

    info("BRANCH 3 - L3 SPINE/LEAF OSPF:\n")
    info("  ce3 -> leaf1\n")
    info("  leaf1 -> spine1/spine2\n")
    info("  leaf2 -> web1/web2   : 172.16.100.0/24\n")
    info("  leaf3 -> dns1/dns2   : 172.16.110.0/24\n")
    info("  leaf4 -> db1/db2     : 172.16.120.0/24\n\n")

    info("CE-PE WAN LINKS:\n")
    info("  ce1-pe1: 10.255.11.0/30\n")
    info("  ce2-pe2: 10.255.12.0/30\n")
    info("  ce3-pe3: 10.255.13.0/30\n\n")

    info("GOI Y KIEM TRA NOI BO:\n")
    info("  host1 ping -c 4 172.16.10.12\n")
    info("  admin1 ping -c 4 172.16.20.12\n")
    info("  web1 ping -c 4 172.16.100.12\n")
    info("  web1 ping -c 4 172.16.110.21\n\n")

    info("GOI Y KIEM TRA BACKBONE:\n")
    info("  ce1 ping -c 4 10.255.11.2\n")
    info("  ce2 ping -c 4 10.255.12.2\n")
    info("  ce3 ping -c 4 10.255.13.2\n")
    info("  pe1 ping -c 4 10.254.1.2\n")
    info("  pe1 ping -c 4 10.254.1.3\n")
    info("  pe1 vtysh -N pea -c \"show ip ospf neighbor\"\n")
    info("  pe1 vtysh -N pea -c \"show mpls ldp neighbor\"\n\n")

    info("GOI Y KIEM TRA CN3 OSPF:\n")
    info("  spine1 vtysh -N s31 -c \"show ip ospf neighbor\"\n")
    info("  spine2 vtysh -N s32 -c \"show ip ospf neighbor\"\n")
    info("  leaf2 vtysh -N l32 -c \"show ip route ospf\"\n\n")

    info("GOI Y KIEM TRA LIEN CHI NHANH:\n")
    info("  host1 ping -c 4 172.16.20.11\n")
    info("  host1 ping -c 4 172.16.100.11\n")
    info("  admin1 ping -c 4 172.16.120.31\n")
    info("  web1 ping -c 4 172.16.10.11\n")
    info("=" * 76 + "\n\n")


# ============================================================
# 5. RUN
# ============================================================

def run():
    net = build_net()
    try:
        net.start()

        info("*** Running config_cn1...\n")
        config_cn1.run(net)

        info("*** Running config_cn2...\n")
        config_cn2.run(net)

        info("*** Running config_cn3_ospf...\n")
        config_cn3_ospf.run(net)

        info("*** Running config_backbone...\n")
        config_backbone.run(net)

        print_summary()
        CLI(net)

    finally:
        net.stop()


topos = {
    "hybridphysical": lambda: HybridPhysicalTopo()
}


if __name__ == "__main__":
    setLogLevel("info")

    if os.geteuid() != 0:
        print("Hay chay bang quyen root: sudo python3 topology.py")
        sys.exit(1)

    run()
