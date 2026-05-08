import os
import time
from pathlib import Path
from mininet.log import info



# ============================================================
# 1. FRR RUNTIME
# ============================================================

FRR_BASE = Path("/tmp/cn3_ospf_frr")
ETC_FRR_BASE = Path("/etc/frr")
RUN_FRR_BASE = Path("/var/run/frr")
FRR_BIN_DIRS = ["/usr/lib/frr", "/usr/libexec/frr"]

CN3_ROUTERS = [
    "ce3",
    "spine1",
    "spine2",
    "leaf1",
    "leaf2",
    "leaf3",
    "leaf4",
]

PATHSPACE = {
    "ce3": "ce3cn3",
    "spine1": "s31",
    "spine2": "s32",
    "leaf1": "l31",
    "leaf2": "l32",
    "leaf3": "l33",
    "leaf4": "l34",
}

LOOPBACKS = {
    "ce3": "10.253.3.1/32",
    "spine1": "10.253.3.11/32",
    "spine2": "10.253.3.12/32",
    "leaf1": "10.253.3.21/32",
    "leaf2": "10.253.3.22/32",
    "leaf3": "10.253.3.23/32",
    "leaf4": "10.253.3.24/32",
}


# ============================================================
# 2. IP PLAN - CHI NHÁNH 3
# ============================================================

CE3_WAN_IP = "10.255.13.1/30"
PE3_WAN_IP = "10.255.13.2"

LINK_IPS = {
    ("ce3", "ce3-eth1"): "10.30.0.1/30",
    ("leaf1", "leaf1-eth0"): "10.30.0.2/30",


    ("leaf1", "leaf1-eth1"): "10.30.1.1/30",
    ("spine1", "spine1-eth0"): "10.30.1.2/30",

    ("leaf1", "leaf1-eth2"): "10.30.2.1/30",
    ("spine2", "spine2-eth0"): "10.30.2.2/30",


    ("leaf2", "leaf2-eth0"): "10.30.3.1/30",
    ("spine1", "spine1-eth1"): "10.30.3.2/30",

    ("leaf2", "leaf2-eth1"): "10.30.4.1/30",
    ("spine2", "spine2-eth1"): "10.30.4.2/30",


    ("leaf3", "leaf3-eth0"): "10.30.5.1/30",
    ("spine1", "spine1-eth2"): "10.30.5.2/30",

    ("leaf3", "leaf3-eth1"): "10.30.6.1/30",
    ("spine2", "spine2-eth2"): "10.30.6.2/30",


    ("leaf4", "leaf4-eth0"): "10.30.7.1/30",
    ("spine1", "spine1-eth3"): "10.30.7.2/30",

    ("leaf4", "leaf4-eth1"): "10.30.8.1/30",
    ("spine2", "spine2-eth3"): "10.30.8.2/30",
}

LAN_BRIDGES = {
    "leaf2": {
        "bridge": "br100",
        "members": ["leaf2-eth2", "leaf2-eth3"],
        "gateway_cidr": "172.16.100.254/24",
        "network": "172.16.100.0/24",
        "description": "WEB LAN",
    },
    "leaf3": {
        "bridge": "br110",
        "members": ["leaf3-eth2", "leaf3-eth3"],
        "gateway_cidr": "172.16.110.254/24",
        "network": "172.16.110.0/24",
        "description": "DNS LAN",
    },
    "leaf4": {
        "bridge": "br120",
        "members": ["leaf4-eth2", "leaf4-eth3"],
        "gateway_cidr": "172.16.120.254/24",
        "network": "172.16.120.0/24",
        "description": "DB LAN",
    },
}

HOSTS = {
    "web1": ("172.16.100.11/24", "172.16.100.254"),
    "web2": ("172.16.100.12/24", "172.16.100.254"),

    "dns1": ("172.16.110.21/24", "172.16.110.254"),
    "dns2": ("172.16.110.22/24", "172.16.110.254"),

    "db1": ("172.16.120.31/24", "172.16.120.254"),
    "db2": ("172.16.120.32/24", "172.16.120.254"),
}


REMOTE_NETWORKS = [
    "172.16.10.0/24",

    "172.16.20.0/24",
    "172.16.30.0/24",
    "172.16.40.0/24",
]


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


def _write_text(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")

def _enable_router(node):
    _safe(node, "sysctl -w net.ipv4.ip_forward=1")
    _safe(node, "sysctl -w net.ipv4.conf.all.rp_filter=0")
    _safe(node, "sysctl -w net.ipv4.conf.default.rp_filter=0")
    _safe(node, "for f in /proc/sys/net/ipv4/conf/*/rp_filter; do echo 0 > $f; done")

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
    node.cmd(f"pkill -f 'ospfd.*-N {alias}' 2>/dev/null || true")
    node.cmd(f"pkill -f 'staticd.*-N {alias}' 2>/dev/null || true")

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

def _make_bridge(node, bridge_name: str, members, gateway_cidr: str):
    _safe(node, f"ip link set {bridge_name} down")
    _safe(node, f"ip link del {bridge_name} type bridge")

    node.cmd(f"ip link add name {bridge_name} type bridge")

    for intf in members:
        node.cmd(f"ip link set {intf} up")
        node.cmd(f"ip link set {intf} master {bridge_name}")

    node.cmd(f"ip addr add {gateway_cidr} dev {bridge_name}")
    node.cmd(f"ip link set {bridge_name} up")

def _config_host(host, host_name: str, ip_cidr: str, gateway: str):
    intf = f"{host_name}-eth0"

    _safe(host, f"ip addr flush dev {intf}")
    host.cmd(f"ip addr add {ip_cidr} dev {intf}")
    host.cmd(f"ip link set {intf} up")

    _safe(host, "ip route del default")
    host.cmd(f"ip route replace default via {gateway}")

def _add_remote_routes(router, networks, next_hop: str):
    for network in networks:
        router.cmd(f"ip route replace {network} via {next_hop}")


# ============================================================
# 4. FRR OSPF CONFIG GENERATION
# ============================================================

def _build_frr_config(router_name: str):
    rid = LOOPBACKS[router_name].split("/")[0]

    router_networks = {
        "ce3": [
            "10.30.0.0/30",
            "10.253.3.1/32",
        ],
        "spine1": [
            "10.30.1.0/30",
            "10.30.3.0/30",
            "10.30.5.0/30",
            "10.30.7.0/30",
            "10.253.3.11/32",
        ],
        "spine2": [
            "10.30.2.0/30",
            "10.30.4.0/30",
            "10.30.6.0/30",
            "10.30.8.0/30",
            "10.253.3.12/32",
        ],
        "leaf1": [
            "10.30.0.0/30",
            "10.30.1.0/30",
            "10.30.2.0/30",
            "10.253.3.21/32",
        ],
        "leaf2": [
            "10.30.3.0/30",
            "10.30.4.0/30",
            "172.16.100.0/24",
            "10.253.3.22/32",
        ],
        "leaf3": [
            "10.30.5.0/30",
            "10.30.6.0/30",
            "172.16.110.0/24",
            "10.253.3.23/32",
        ],
        "leaf4": [
            "10.30.7.0/30",
            "10.30.8.0/30",
            "172.16.120.0/24",
            "10.253.3.24/32",
        ],
    }

    ospf_intfs = {
        "ce3": ["ce3-eth1"],
        "leaf1": ["leaf1-eth0", "leaf1-eth1", "leaf1-eth2"],
        "spine1": ["spine1-eth0", "spine1-eth1", "spine1-eth2", "spine1-eth3"],
        "spine2": ["spine2-eth0", "spine2-eth1", "spine2-eth2", "spine2-eth3"],
        "leaf2": ["leaf2-eth0", "leaf2-eth1"],
        "leaf3": ["leaf3-eth0", "leaf3-eth1"],
        "leaf4": ["leaf4-eth0", "leaf4-eth1"],
    }

    passive_intfs = {
        "leaf2": ["br100"],
        "leaf3": ["br110"],
        "leaf4": ["br120"],
    }

    conf_lines = [
        "frr defaults traditional",
        f"hostname {router_name}",
        "service integrated-vtysh-config",
        "!",
        "ip forwarding",
        "!",
    ]

    if router_name == "ce3":
        conf_lines.extend([
            f"ip route 0.0.0.0/0 {PE3_WAN_IP}",
            "!",
        ])

    conf_lines.extend([
        "interface lo",
        " ip ospf area 0",
        "!",
    ])

    for intf in ospf_intfs.get(router_name, []):
        conf_lines.extend([
            f"interface {intf}",
            " ip ospf area 0",
            " ip ospf network point-to-point",
            "!",
        ])

    for intf in passive_intfs.get(router_name, []):
        conf_lines.extend([
            f"interface {intf}",
            " ip ospf area 0",
            "!",
        ])

    conf_lines.extend([
        "router ospf",
        f" ospf router-id {rid}",
        " passive-interface default",
        " maximum-paths 4",
        " redistribute connected",
    ])

    for intf in ospf_intfs.get(router_name, []):
        conf_lines.append(f" no passive-interface {intf}")

    if router_name == "ce3":
        conf_lines.append(" default-information originate")

    for network in router_networks[router_name]:
        conf_lines.append(f" network {network} area 0")

    conf_lines.extend([
        "!",
        "line vty",
        "!",
    ])

    return "\n".join(conf_lines) + "\n"


def _write_frr_configs():
    """
    Ghi frr.conf riêng cho từng router CN3.
    """
    conf_paths = {}

    for router_name in CN3_ROUTERS:
        conf_path = FRR_BASE / router_name / "frr.conf"
        _write_text(conf_path, _build_frr_config(router_name))
        conf_paths[router_name] = conf_path

    return conf_paths


# ============================================================
# 5. VERIFY
# ============================================================

def _verify_cn3(net):
    info("\n*** [VERIFY CN3] CE3 interfaces:\n")
    info(net["ce3"].cmd("ip -brief addr"))

    info("\n*** [VERIFY CN3] CE3 routing table:\n")
    info(net["ce3"].cmd("ip route"))

    info("\n*** [VERIFY CN3] OSPF neighbors on CE3:\n")
    info(net["ce3"].cmd('vtysh -N ce3cn3 -c "show ip ospf neighbor" || true'))

    info("\n*** [VERIFY CN3] OSPF routes on leaf2 WEB:\n")
    info(net["leaf2"].cmd('vtysh -N l32 -c "show ip route ospf" || true'))

    info("\n*** [VERIFY CN3] OSPF routes on leaf3 DNS:\n")
    info(net["leaf3"].cmd('vtysh -N l33 -c "show ip route ospf" || true'))

    info("\n*** [VERIFY CN3] OSPF routes on leaf4 DB:\n")
    info(net["leaf4"].cmd('vtysh -N l34 -c "show ip route ospf" || true'))

    info("\n*** [VERIFY CN3] Server IP summary:\n")
    for host_name in HOSTS:
        info(net[host_name].cmd(f"ip -brief addr show {host_name}-eth0"))


# ============================================================
# 6. MAIN CONFIG
# ============================================================S
def run(net):
    info("*** [CONFIG] CN3 - L3 Spine/Leaf OSPF Configuration...\n")

    info("*** [CN3] Prepare routers and FRR pathspaces...\n")

    for router_name in CN3_ROUTERS:
        _enable_router(net[router_name])
        _install_vtysh_conf(PATHSPACE[router_name])


    info("*** [CN3] Configure loopback addresses...\n")

    for router_name, loopback_ip in LOOPBACKS.items():
        net[router_name].cmd("ip link set lo up")
        net[router_name].cmd(f"ip addr add {loopback_ip} dev lo 2>/dev/null || true")


    info("*** [CN3] Configure CE3 WAN interface ce3-eth0...\n")

    ce3 = net["ce3"]

    _config_interface(
        node=ce3,
        intf="ce3-eth0",
        ip_cidr=CE3_WAN_IP
    )

    ce3.cmd(f"ip route replace default via {PE3_WAN_IP}")

    _add_remote_routes(
        router=ce3,
        networks=REMOTE_NETWORKS,
        next_hop=PE3_WAN_IP
    )


    info("*** [CN3] Configure internal point-to-point links...\n")

    for (node_name, intf), ip_cidr in LINK_IPS.items():
        _config_interface(
            node=net[node_name],
            intf=intf,
            ip_cidr=ip_cidr
        )

    info("*** [CN3] Create server LAN bridges...\n")

    for node_name, bridge_data in LAN_BRIDGES.items():
        _make_bridge(
            node=net[node_name],
            bridge_name=bridge_data["bridge"],
            members=bridge_data["members"],
            gateway_cidr=bridge_data["gateway_cidr"]
        )

    info("*** [CN3] Configure server IP addresses and default gateways...\n")

    for host_name, (ip_cidr, gateway) in HOSTS.items():
        _config_host(
            host=net[host_name],
            host_name=host_name,
            ip_cidr=ip_cidr,
            gateway=gateway
        )

    info("*** [CN3] Generate FRR OSPF configs...\n")
    conf_paths = _write_frr_configs()

    for router_name in CN3_ROUTERS:
        _prepare_runtime(router_name, net[router_name])

    info("*** [CN3] Start zebra...\n")
    for router_name in CN3_ROUTERS:
        _start_daemon(router_name, net[router_name], ZEBRA_BIN, conf_paths[router_name], "zebra")
    time.sleep(2)

    info("*** [CN3] Start staticd...\n")
    for router_name in CN3_ROUTERS:
        _start_daemon(router_name, net[router_name], STATICD_BIN, conf_paths[router_name], "staticd")
    time.sleep(2)

    info("*** [CN3] Start ospfd...\n")
    for router_name in CN3_ROUTERS:
        _start_daemon(router_name, net[router_name], OSPFD_BIN, conf_paths[router_name], "ospfd")

    info("*** [CN3] Wait for OSPF convergence 12s...\n")
    time.sleep(12)

    _verify_cn3(net)

    info("*** [OK] CN3 configuration completed.\n")
