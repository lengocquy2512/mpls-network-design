from mininet.log import info
import time




# ============================================================
# 1. IP PLAN - CHI NHÁNH 2
# ============================================================

CE2_WAN_IP = "10.255.12.1/30"
PE2_WAN_IP = "10.255.12.2"


VLAN_SUBNETS = {
    20: {
        "name": "ADMIN",
        "gateway_cidr": "172.16.20.254/24",
        "gateway": "172.16.20.254",
        "network": "172.16.20.0/24",
    },
    30: {
        "name": "LAB",
        "gateway_cidr": "172.16.30.254/24",
        "gateway": "172.16.30.254",
        "network": "172.16.30.0/24",
    },
    40: {
        "name": "GUEST",
        "gateway_cidr": "172.16.40.254/24",
        "gateway": "172.16.40.254",
        "network": "172.16.40.0/24",
    },
}


HOSTS = {
    # VLAN 20 - ADMIN
    "admin1": ("172.16.20.11/24", "172.16.20.254"),
    "admin2": ("172.16.20.12/24", "172.16.20.254"),

    # VLAN 30 - LAB
    "lab1": ("172.16.30.11/24", "172.16.30.254"),
    "lab2": ("172.16.30.12/24", "172.16.30.254"),

    # VLAN 40 - GUEST
    "guest1": ("172.16.40.11/24", "172.16.40.254"),
    "guest2": ("172.16.40.12/24", "172.16.40.254"),
}

REMOTE_NETWORKS = [
    # CN1
    "172.16.10.0/24",

    # CN3
    "172.16.100.0/24",    # WEB
    "172.16.110.0/24",    # DNS
    "172.16.120.0/24",    # DB
]

CN2_SWITCHES = [
    "core1", "core2",
    "dist1", "dist2",
    "acc1", "acc2", "acc3",
]


# ============================================================
# 2. HELPER FUNCTIONS
# ============================================================

def _safe(node, cmd: str):
    """
    Chạy lệnh trong node Mininet.
    Nếu lỗi thì bỏ qua để tránh dừng toàn bộ script.
    """
    return node.cmd(f"{cmd} 2>/dev/null || true")


def _enable_router(node):
    """
    Bật CE2 thành router L3.
    """
    _safe(node, "sysctl -w net.ipv4.ip_forward=1")
    _safe(node, "sysctl -w net.ipv4.conf.all.rp_filter=0")
    _safe(node, "sysctl -w net.ipv4.conf.default.rp_filter=0")
    _safe(node, "for f in /proc/sys/net/ipv4/conf/*/rp_filter; do echo 0 > $f; done")


def _ovs(sw, cmd: str):
    """
    Chạy ovs-vsctl và in lỗi nếu có.
    Không nuốt stderr để dễ debug VLAN.
    """
    out = sw.cmd(f"ovs-vsctl {cmd} 2>&1")
    if out.strip():
        info(f"*** [OVS:{sw.name}] {cmd} -> {out}\n")
    return out


def _clear_port(sw, port_name: str):
    """
    Xóa cấu hình VLAN cũ trên một port OVS.
    """
    _ovs(sw, f"clear port {port_name} tag")
    _ovs(sw, f"clear port {port_name} trunks")
    _ovs(sw, f"clear port {port_name} vlan_mode")


def _set_port_access(sw, port_name: str, vlan: int):
    """
    Cấu hình port access cho host.
    """
    _clear_port(sw, port_name)
    _ovs(sw, f"set port {port_name} vlan_mode=access tag={vlan}")


def _set_port_trunk(sw, port_name: str, vlans="20,30,40"):
    """
    Cấu hình port trunk cho uplink giữa switch hoặc CE2-core.
    """
    _clear_port(sw, port_name)
    _ovs(sw, f"set port {port_name} vlan_mode=trunk trunks={vlans}")


def _disable_stp(sw):
    """
    Tắt STP trên OVS switch.
    Vì file này chủ động giữ một cây active nên không cần STP.
    """
    _ovs(sw, f"set bridge {sw.name} stp_enable=false")


def _set_link_state(node, intf: str, state: str):
    """
    Bật/tắt interface để giữ topology L2 không bị loop.
    """
    _safe(node, f"ip link set {intf} {state}")


def _config_ce2_wan(ce2):
    """
    Cấu hình WAN CE2 -> PE2.
    """
    _safe(ce2, "ip addr flush dev ce2-eth0")
    ce2.cmd(f"ip addr add {CE2_WAN_IP} dev ce2-eth0")
    ce2.cmd("ip link set ce2-eth0 up")
    ce2.cmd(f"ip route replace default via {PE2_WAN_IP}")


def _config_ce2_router_on_stick(ce2):
    """
    Cấu hình router-on-a-stick trên ce2-eth1.
    Mỗi VLAN có một subinterface riêng làm gateway.
    """
    _safe(ce2, "ip addr flush dev ce2-eth1")
    _safe(ce2, "ip addr flush dev ce2-eth2")

    for vlan in VLAN_SUBNETS:
        _safe(ce2, f"ip link delete ce2-eth1.{vlan}")

    ce2.cmd("ip link set ce2-eth1 up")
    ce2.cmd("ip link set ce2-eth2 down")

    for vlan, data in VLAN_SUBNETS.items():
        vlan_intf = f"ce2-eth1.{vlan}"

        ce2.cmd(f"ip link add link ce2-eth1 name {vlan_intf} type vlan id {vlan}")
        ce2.cmd(f"ip addr add {data['gateway_cidr']} dev {vlan_intf}")
        ce2.cmd(f"ip link set {vlan_intf} up")


def _add_remote_routes(router, networks, next_hop: str):
    """
    Thêm route từ CE2 đi tới CN1 và CN3 qua PE2.
    """
    for network in networks:
        router.cmd(f"ip route replace {network} via {next_hop}")


def _config_host(host, host_name: str, ip_cidr: str, gateway: str):
    """
    Gán IP và default gateway cho host trong CN2.
    """
    intf = f"{host_name}-eth0"

    _safe(host, f"ip addr flush dev {intf}")
    host.cmd(f"ip addr add {ip_cidr} dev {intf}")
    host.cmd(f"ip link set {intf} up")

    _safe(host, "ip route del default")
    host.cmd(f"ip route add default via {gateway}")


def _prepare_l2_switches(net):
    """
    Tắt STP trên toàn bộ OVS switch của CN2.
    """
    for sw_name in CN2_SWITCHES:
        _disable_stp(net[sw_name])


def _activate_stable_l2_tree(net):
    _set_link_state(net["core1"], "core1-eth1", "up")      # CE2
    _set_link_state(net["core1"], "core1-eth2", "up")      # Dist1
    _set_link_state(net["core1"], "core1-eth3", "down")    # Dist2 dự phòng

    for intf in ["core2-eth1", "core2-eth2", "core2-eth3"]:
        _set_link_state(net["core2"], intf, "down")

    _set_link_state(net["dist1"], "dist1-eth1", "up")      # Core1
    _set_link_state(net["dist1"], "dist1-eth2", "down")    # Core2 dự phòng
    _set_link_state(net["dist1"], "dist1-eth3", "up")      # Acc1
    _set_link_state(net["dist1"], "dist1-eth4", "up")      # Acc2
    _set_link_state(net["dist1"], "dist1-eth5", "up")      # Acc3

    for intf in [
        "dist2-eth1", "dist2-eth2",
        "dist2-eth3", "dist2-eth4", "dist2-eth5",
    ]:
        _set_link_state(net["dist2"], intf, "down")

    _set_link_state(net["acc1"], "acc1-eth1", "up")
    _set_link_state(net["acc1"], "acc1-eth2", "down")
    _set_link_state(net["acc1"], "acc1-eth3", "up")
    _set_link_state(net["acc1"], "acc1-eth4", "up")

    _set_link_state(net["acc2"], "acc2-eth1", "up")
    _set_link_state(net["acc2"], "acc2-eth2", "down")
    _set_link_state(net["acc2"], "acc2-eth3", "up")
    _set_link_state(net["acc2"], "acc2-eth4", "up")

    _set_link_state(net["acc3"], "acc3-eth1", "up")
    _set_link_state(net["acc3"], "acc3-eth2", "down")
    _set_link_state(net["acc3"], "acc3-eth3", "up")
    _set_link_state(net["acc3"], "acc3-eth4", "up")


def _configure_vlan_ports(net):
    # CE2 -> Core1 trunk
    _set_port_trunk(net["core1"], "core1-eth1")

    # Core1 -> Dist1 trunk
    _set_port_trunk(net["core1"], "core1-eth2")
    _set_port_trunk(net["dist1"], "dist1-eth1")

    # Dist1 -> Access trunk
    _set_port_trunk(net["dist1"], "dist1-eth3")   # Acc1
    _set_port_trunk(net["dist1"], "dist1-eth4")   # Acc2
    _set_port_trunk(net["dist1"], "dist1-eth5")   # Acc3

    # Access uplinks
    _set_port_trunk(net["acc1"], "acc1-eth1")
    _set_port_trunk(net["acc2"], "acc2-eth1")
    _set_port_trunk(net["acc3"], "acc3-eth1")

    # Access host ports
    _set_port_access(net["acc1"], "acc1-eth3", 20)    # admin1
    _set_port_access(net["acc1"], "acc1-eth4", 20)    # admin2

    _set_port_access(net["acc2"], "acc2-eth3", 30)    # lab1
    _set_port_access(net["acc2"], "acc2-eth4", 30)    # lab2

    _set_port_access(net["acc3"], "acc3-eth3", 40)    # guest1
    _set_port_access(net["acc3"], "acc3-eth4", 40)    # guest2


def _verify_port(sw, port_name: str):
    """
    In thông tin VLAN của một OVS port.
    """
    info(f"\n*** [VERIFY VLAN] {sw.name}:{port_name}\n")
    info(sw.cmd(f"ovs-vsctl list port {port_name}"))


def _verify_cn2(net, ce2):
    """
    Verify nhanh sau khi cấu hình CN2.
    """
    info("\n*** [VERIFY CN2] CE2 interfaces:\n")
    info(ce2.cmd("ip -brief addr"))

    info("\n*** [VERIFY CN2] CE2 routing table:\n")
    info(ce2.cmd("ip route"))

    info("\n*** [VERIFY CN2] Host IP summary:\n")
    for host_name in HOSTS:
        info(net[host_name].cmd(f"ip -brief addr show {host_name}-eth0"))

    # Verify một số port quan trọng
    _verify_port(net["core1"], "core1-eth1")
    _verify_port(net["core1"], "core1-eth2")
    _verify_port(net["dist1"], "dist1-eth1")
    _verify_port(net["dist1"], "dist1-eth3")
    _verify_port(net["acc1"], "acc1-eth1")
    _verify_port(net["acc1"], "acc1-eth3")


# ============================================================
# 3. MAIN CONFIG
# ============================================================

def run(net):
    info("*** [CONFIG] CN2 - Core/Distribution/Access VLAN Configuration...\n")

    ce2 = net["ce2"]


    info("*** [CN2] Enable routing on CE2...\n")
    _enable_router(ce2)


    info("*** [CN2] Configure CE2 WAN link to PE2...\n")
    _config_ce2_wan(ce2)

    info("*** [CN2] Configure CE2 router-on-a-stick for VLAN 20/30/40...\n")
    _config_ce2_router_on_stick(ce2)


    info("*** [CN2] Add routes from CN2 to other branches...\n")
    _add_remote_routes(ce2, REMOTE_NETWORKS, PE2_WAN_IP)


    info("*** [CN2] Prepare OVS switches...\n")
    _prepare_l2_switches(net)

    info("*** [CN2] Activate stable L2 tree to prevent loops...\n")
    _activate_stable_l2_tree(net)

    info("*** [CN2] Configure VLAN trunk/access ports...\n")
    _configure_vlan_ports(net)


    info("*** [CN2] Configure host IP addresses and default gateways...\n")

    for host_name, (ip_cidr, gateway) in HOSTS.items():
        _config_host(
            host=net[host_name],
            host_name=host_name,
            ip_cidr=ip_cidr,
            gateway=gateway
        )
        
    time.sleep(2)

    _verify_cn2(net, ce2)

    info("*** [OK] CN2 configuration completed.\n")
