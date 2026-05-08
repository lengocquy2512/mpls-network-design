import os
import time
from ipaddress import ip_interface
from pathlib import Path
from mininet.log import info

# ============================================================
# 1. FRR RUNTIME
# ============================================================

FRR_BASE = Path("/tmp/backbone_frr")
ETC_FRR_BASE = Path("/etc/frr")
RUN_FRR_BASE = Path("/var/run/frr")
FRR_BIN_DIRS = ["/usr/lib/frr", "/usr/libexec/frr"]


ROUTERS = [
    "p1", "p2", "p3", "p4",
    "pe1", "pe2", "pe3",
]


PATHSPACE = {
    "p1": "pa",
    "p2": "pb",
    "p3": "pc",
    "p4": "pd",
    "pe1": "pea",
    "pe2": "peb",
    "pe3": "pec",
}


LOOPBACKS = {
    "p1": "10.254.0.1/32",
    "p2": "10.254.0.2/32",
    "p3": "10.254.0.3/32",
    "p4": "10.254.0.4/32",

    "pe1": "10.254.1.1/32",
    "pe2": "10.254.1.2/32",
    "pe3": "10.254.1.3/32",
}


# ============================================================
# 2. IP PLAN - BACKBONE
# ============================================================

# Link P-P và PE-P.
# Format:
# (router_a, router_b, ip_a, ip_b, ospf_cost_a, ospf_cost_b)
BACKBONE_LINKS = [
    ("p1",  "p2", "10.0.12.1/30", "10.0.12.2/30", 10, 10),
    ("p1",  "p3", "10.0.13.1/30", "10.0.13.2/30", 10, 10),
    ("p1",  "p4", "10.0.14.1/30", "10.0.14.2/30", 10, 10),

    ("p2",  "p3", "10.0.23.1/30", "10.0.23.2/30", 10, 10),
    ("p2",  "p4", "10.0.24.1/30", "10.0.24.2/30", 10, 10),

    ("p3",  "p4", "10.0.34.1/30", "10.0.34.2/30", 10, 10),


    ("pe1", "p1", "10.1.1.1/30",  "10.1.1.2/30", 10, 10),
    ("pe1", "p3", "10.1.3.1/30",  "10.1.3.2/30", 10, 10),

    ("pe2", "p3", "10.2.3.1/30",  "10.2.3.2/30", 10, 10),
    ("pe2", "p4", "10.2.4.1/30",  "10.2.4.2/30", 10, 10),

    ("pe3", "p2", "10.3.2.1/30",  "10.3.2.2/30", 10, 10),
    ("pe3", "p4", "10.3.4.1/30",  "10.3.4.2/30", 10, 10),
]


EDGE_LINKS = [
    ("ce1", "pe1", "10.255.11.1/30", "10.255.11.2/30"),
    ("ce2", "pe2", "10.255.12.1/30", "10.255.12.2/30"),
    ("ce3", "pe3", "10.255.13.1/30", "10.255.13.2/30"),
]


# Static route trên PE.
# Local branch route: next-hop là CE local.
# Remote branch route: next-hop là loopback PE remote.
PE_STATIC_ROUTES = {
    "pe1": [
        # CN1 local
        ("172.16.10.0/24", "10.255.11.1"),

        # CN2 via PE2 loopback
        ("172.16.20.0/24", "10.254.1.2"),
        ("172.16.30.0/24", "10.254.1.2"),
        ("172.16.40.0/24", "10.254.1.2"),

        # CN3 via PE3 loopback
        ("172.16.100.0/24", "10.254.1.3"),
        ("172.16.110.0/24", "10.254.1.3"),
        ("172.16.120.0/24", "10.254.1.3"),
    ],

    "pe2": [
        # CN1 via PE1 loopback
        ("172.16.10.0/24", "10.254.1.1"),

        # CN2 local
        ("172.16.20.0/24", "10.255.12.1"),
        ("172.16.30.0/24", "10.255.12.1"),
        ("172.16.40.0/24", "10.255.12.1"),

        # CN3 via PE3 loopback
        ("172.16.100.0/24", "10.254.1.3"),
        ("172.16.110.0/24", "10.254.1.3"),
        ("172.16.120.0/24", "10.254.1.3"),
    ],

    "pe3": [
        # CN1 via PE1 loopback
        ("172.16.10.0/24", "10.254.1.1"),

        # CN2 via PE2 loopback
        ("172.16.20.0/24", "10.254.1.2"),
        ("172.16.30.0/24", "10.254.1.2"),
        ("172.16.40.0/24", "10.254.1.2"),

        # CN3 local
        ("172.16.100.0/24", "10.255.13.1"),
        ("172.16.110.0/24", "10.255.13.1"),
        ("172.16.120.0/24", "10.255.13.1"),
    ],
}


# ============================================================
# 3. HELPER FUNCTIONS
# ============================================================

def _safe(node, cmd: str):
    return node.cmd(f"{cmd} 2>/dev/null || true")


def _find_frr_binary(name: str) -> str:
    for directory in FRR_BIN_DIRS:
        path = Path(directory) / name
        if path.exists():
            return str(path)
    return name


ZEBRA_BIN = _find_frr_binary("zebra")
STATICD_BIN = _find_frr_binary("staticd")
OSPFD_BIN = _find_frr_binary("ospfd")
LDPD_BIN = _find_frr_binary("ldpd")


def _write_text(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _enable_router(node):
    _safe(node, "sysctl -w net.ipv4.ip_forward=1")
    _safe(node, "sysctl -w net.ipv6.conf.all.forwarding=1")

    _safe(node, "sysctl -w net.ipv4.conf.all.rp_filter=0")
    _safe(node, "sysctl -w net.ipv4.conf.default.rp_filter=0")
    _safe(node, "for f in /proc/sys/net/ipv4/conf/*/rp_filter; do echo 0 > $f; done")

    _safe(node, "modprobe mpls_router")
    _safe(node, "modprobe mpls_iptunnel")
    _safe(node, "modprobe mpls_gso")
    _safe(node, "sysctl -w net.mpls.platform_labels=100000")


def _router_link_intf(net, left: str, right: str):
    links = net.linksBetween(net[left], net[right])

    if not links:
        raise RuntimeError(f"Không tìm thấy link giữa {left} và {right}")

    link = links[0]

    if link.intf1.node.name == left:
        return str(link.intf1), str(link.intf2)

    return str(link.intf2), str(link.intf1)


def _install_vtysh_conf(alias: str):
    pathspace_dir = ETC_FRR_BASE / alias
    run_dir = RUN_FRR_BASE / alias

    pathspace_dir.mkdir(parents=True, exist_ok=True)
    run_dir.mkdir(parents=True, exist_ok=True)

    (pathspace_dir / "vtysh.conf").write_text(
        "service integrated-vtysh-config\n",
        encoding="utf-8"
    )

    os.system(f"chown -R frr:frr {pathspace_dir} {run_dir} >/dev/null 2>&1 || true")
    os.system(f"chmod 775 {run_dir} >/dev/null 2>&1 || true")


def _prepare_runtime(node_name: str, node):
    alias = PATHSPACE[node_name]
    base = FRR_BASE / node_name
    run_dir = RUN_FRR_BASE / alias

    node.cmd(f"pkill -f 'zebra.*-N {alias}' 2>/dev/null || true")
    node.cmd(f"pkill -f 'staticd.*-N {alias}' 2>/dev/null || true")
    node.cmd(f"pkill -f 'ospfd.*-N {alias}' 2>/dev/null || true")
    node.cmd(f"pkill -f 'ldpd.*-N {alias}' 2>/dev/null || true")

    node.cmd(f"mkdir -p {base} {run_dir}")
    node.cmd(f"chown -R frr:frr {base} {run_dir} /etc/frr/{alias} >/dev/null 2>&1 || true")
    node.cmd(f"chmod 775 {run_dir} >/dev/null 2>&1 || true")
    node.cmd(f"rm -f {base}/*.pid {run_dir}/*.vty {run_dir}/*.api {run_dir}/*.sock")

    return base

def _start_daemon(node_name: str, node, binary: str, conf_path: Path, daemon_name: str):
    alias = PATHSPACE[node_name]
    base = FRR_BASE / node_name
    pid_path = base / f"{daemon_name}.pid"

    out = node.cmd(
        f"{binary} -d -u frr -g frr "
        f"-N {alias} "
        f"-f {conf_path} "
        f"-i {pid_path} "
        f"-A 127.0.0.1 2>&1"
    )

    if out.strip():
        info(f"*** [{node_name}:{daemon_name}] {out}\n")


def _config_interface(node, intf: str, ip_cidr: str):
    _safe(node, f"ip addr flush dev {intf}")
    node.cmd(f"ip addr add {ip_cidr} dev {intf}")
    node.cmd(f"ip link set {intf} up")
    node.cmd(f"ip link set dev {intf} mtu 1600 2>/dev/null || true")


def _enable_mpls_input(node, intf: str):
    _safe(node, f"sysctl -w net.mpls.conf.{intf}.input=1")
    _safe(node, f"ip link set dev {intf} mtu 1600")


# ============================================================
# 4. FRR CONFIG GENERATION
# ============================================================

def _build_frr_config(router_name: str, active_intfs, ospf_networks, intf_costs):
    """
    Tạo nội dung frr.conf cho từng router P/PE.
    """
    rid = LOOPBACKS[router_name].split("/")[0]

    conf_lines = [
        "frr defaults traditional",
        f"hostname {router_name}",
        "service integrated-vtysh-config",
        "!",
        "ip forwarding",
        "!",
    ]

    # Static route chỉ cần trên PE.
    if router_name in PE_STATIC_ROUTES:
        for prefix, next_hop in PE_STATIC_ROUTES[router_name]:
            conf_lines.append(f"ip route {prefix} {next_hop}")
        conf_lines.append("!")

    # Loopback tham gia OSPF.
    conf_lines.extend([
        "interface lo",
        " ip ospf area 0",
        "!",
    ])

    # Backbone interfaces chạy OSPF + MPLS.
    for intf in sorted(active_intfs[router_name]):
        conf_lines.extend([
            f"interface {intf}",
            " ip ospf area 0",
            " ip ospf network point-to-point",
            f" ip ospf cost {intf_costs[router_name][intf]}",
            " mpls enable",
            "!",
        ])

    # OSPF underlay.
    conf_lines.extend([
        "router ospf",
        f" ospf router-id {rid}",
        " maximum-paths 4",
        " redistribute connected",
    ])

    for prefix in ospf_networks[router_name]:
        network = ip_interface(prefix).network
        conf_lines.append(f" network {network} area 0")

    conf_lines.append("!")

    # LDP/MPLS.
    conf_lines.extend([
        "mpls ldp",
        f" router-id {rid}",
        " address-family ipv4",
        f"  discovery transport-address {rid}",
    ])

    for intf in sorted(active_intfs[router_name]):
        conf_lines.extend([
            f"  interface {intf}",
            "  !",
        ])

    conf_lines.extend([
        " exit-address-family",
        "!",
        "line vty",
        "!",
    ])

    return "\n".join(conf_lines) + "\n"


def _write_frr_configs(active_intfs, ospf_networks, intf_costs):
    """
    Ghi file frr.conf cho từng router backbone.
    """
    conf_paths = {}

    for router_name in ROUTERS:
        conf_path = FRR_BASE / router_name / "frr.conf"
        conf_text = _build_frr_config(
            router_name=router_name,
            active_intfs=active_intfs,
            ospf_networks=ospf_networks,
            intf_costs=intf_costs
        )

        _write_text(conf_path, conf_text)
        conf_paths[router_name] = conf_path

    return conf_paths


# ============================================================
# 5. VERIFY
# ============================================================

def _verify_backbone(net):
    info("\n*** [VERIFY BACKBONE] OSPF neighbors on PE/P:\n")
    for router_name in ["pe1", "pe2", "pe3", "p1", "p2", "p3", "p4"]:
        alias = PATHSPACE[router_name]
        info(f"\n--- {router_name} OSPF neighbors ---\n")
        info(net[router_name].cmd(f'vtysh -N {alias} -c "show ip ospf neighbor" || true'))

    info("\n*** [VERIFY BACKBONE] LDP neighbors on PE/P:\n")
    for router_name in ["pe1", "pe2", "pe3", "p1", "p2", "p3", "p4"]:
        alias = PATHSPACE[router_name]
        info(f"\n--- {router_name} LDP neighbors ---\n")
        info(net[router_name].cmd(f'vtysh -N {alias} -c "show mpls ldp neighbor" || true'))

    info("\n*** [VERIFY BACKBONE] MPLS forwarding table:\n")
    for router_name in ["pe1", "pe2", "pe3", "p1", "p2", "p3", "p4"]:
        info(f"\n--- {router_name} MPLS labels ---\n")
        info(net[router_name].cmd("ip -f mpls route show || true"))

    info("\n*** [VERIFY BACKBONE] Loopback reachability routes:\n")
    for pe in ["pe1", "pe2", "pe3"]:
        info(f"\n--- {pe} loopback routes ---\n")
        info(net[pe].cmd("ip route | grep -E '10.254.1.1|10.254.1.2|10.254.1.3' || true"))

    info("\n*** [VERIFY BACKBONE] Branch routes on PE:\n")
    for pe in ["pe1", "pe2", "pe3"]:
        info(f"\n--- {pe} branch routes ---\n")
        info(net[pe].cmd("ip route | grep 172.16 || true"))


# ============================================================
# 6. MAIN CONFIG
# ============================================================

def run(net):
    info("*** [CONFIG] Backbone - OSPF/LDP/MPLS Configuration...\n")


    info("*** [BACKBONE] Enable routing/MPLS on PE/P/CE routers...\n")

    for router_name in ROUTERS:
        _enable_router(net[router_name])
        _install_vtysh_conf(PATHSPACE[router_name])

    for ce_name in ["ce1", "ce2", "ce3"]:
        _enable_router(net[ce_name])


    info("*** [BACKBONE] Configure loopback addresses for PE/P routers...\n")

    for router_name, loopback_ip in LOOPBACKS.items():
        net[router_name].cmd("ip link set lo up")
        net[router_name].cmd(f"ip addr add {loopback_ip} dev lo 2>/dev/null || true")


    info("*** [BACKBONE] Configure P-P and PE-P backbone links...\n")

    active_intfs = {router_name: set() for router_name in ROUTERS}
    ospf_networks = {router_name: [LOOPBACKS[router_name]] for router_name in ROUTERS}
    intf_costs = {router_name: {} for router_name in ROUTERS}

    for a, b, ip_a, ip_b, cost_a, cost_b in BACKBONE_LINKS:
        intf_a, intf_b = _router_link_intf(net, a, b)

        _config_interface(net[a], intf_a, ip_a)
        _config_interface(net[b], intf_b, ip_b)

        active_intfs[a].add(intf_a)
        active_intfs[b].add(intf_b)

        ospf_networks[a].append(ip_a)
        ospf_networks[b].append(ip_b)

        intf_costs[a][intf_a] = cost_a
        intf_costs[b][intf_b] = cost_b

        _enable_mpls_input(net[a], intf_a)
        _enable_mpls_input(net[b], intf_b)


    info("*** [BACKBONE] Configure CE-PE edge links...\n")

    for ce, pe, ce_ip, pe_ip in EDGE_LINKS:
        intf_ce, intf_pe = _router_link_intf(net, ce, pe)

        _config_interface(net[ce], intf_ce, ce_ip)
        _config_interface(net[pe], intf_pe, pe_ip)

    # Đảm bảo CE có default route ra PE.
    net["ce1"].cmd("ip route replace default via 10.255.11.2")
    net["ce2"].cmd("ip route replace default via 10.255.12.2")
    net["ce3"].cmd("ip route replace default via 10.255.13.2")


    info("*** [BACKBONE] Generate FRR OSPF/LDP configs...\n")

    conf_paths = _write_frr_configs(
        active_intfs=active_intfs,
        ospf_networks=ospf_networks,
        intf_costs=intf_costs
    )


    info("*** [BACKBONE] Prepare FRR runtime...\n")

    for router_name in ROUTERS:
        _prepare_runtime(router_name, net[router_name])

    info("*** [BACKBONE] Start zebra...\n")
    for router_name in ROUTERS:
        _start_daemon(router_name, net[router_name], ZEBRA_BIN, conf_paths[router_name], "zebra")
    time.sleep(2)

    info("*** [BACKBONE] Start staticd...\n")
    for router_name in ROUTERS:
        _start_daemon(router_name, net[router_name], STATICD_BIN, conf_paths[router_name], "staticd")
    time.sleep(2)

    info("*** [BACKBONE] Start ospfd...\n")
    for router_name in ROUTERS:
        _start_daemon(router_name, net[router_name], OSPFD_BIN, conf_paths[router_name], "ospfd")

    info("*** [BACKBONE] Wait for OSPF convergence 15s...\n")
    time.sleep(15)

    info("*** [BACKBONE] Start ldpd...\n")
    for router_name in ROUTERS:
        _start_daemon(router_name, net[router_name], LDPD_BIN, conf_paths[router_name], "ldpd")

    info("*** [BACKBONE] Wait for LDP convergence 15s...\n")
    time.sleep(15)

    _verify_backbone(net)

    info("*** [OK] Backbone configuration completed.\n")
