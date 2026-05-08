from mininet.log import info
import time




# ============================================================
# 1. IP PLAN - CHI NHÁNH 1
# ============================================================

CN1_LAN = "172.16.10.0/24"

CE1_LAN_IP = "172.16.10.254/24"
CE1_LAN_GW = "172.16.10.254"

CE1_WAN_IP = "10.255.11.1/30"
PE1_WAN_IP = "10.255.11.2"

HOSTS = {
    "host1": "172.16.10.11/24",
    "host2": "172.16.10.12/24",
    "host3": "172.16.10.13/24",
    "host4": "172.16.10.14/24",
}


# Các mạng ở chi nhánh khác.
# CE1 sẽ đẩy traffic đến các mạng này qua PE1.
REMOTE_NETWORKS = [
    # CN2 - 3-layer network
    "172.16.20.0/24",     # VLAN ADMIN
    "172.16.30.0/24",     # VLAN LAB
    "172.16.40.0/24",     # VLAN GUEST

    # CN3 - Leaf-Spine network
    "172.16.100.0/24",    # WEB
    "172.16.110.0/24",    # DNS
    "172.16.120.0/24",    # DB
]


# ============================================================
# 2. HELPER FUNCTIONS
# ============================================================

def _safe(node, cmd: str):
    """
    Chạy lệnh Linux trong node Mininet.
    Nếu lệnh lỗi thì bỏ qua để tránh dừng toàn bộ chương trình.
    """
    return node.cmd(f"{cmd} 2>/dev/null || true")


def _enable_router(node):
    """
    Bật chức năng định tuyến cho CE1.
    """
    _safe(node, "sysctl -w net.ipv4.ip_forward=1")
    _safe(node, "sysctl -w net.ipv4.conf.all.rp_filter=0")
    _safe(node, "sysctl -w net.ipv4.conf.default.rp_filter=0")
    _safe(node, "for f in /proc/sys/net/ipv4/conf/*/rp_filter; do echo 0 > $f; done")


def _config_interface(node, intf: str, ip_cidr: str):
    """
    Xóa IP cũ, gán IP mới và bật interface.
    """
    _safe(node, f"ip addr flush dev {intf}")
    node.cmd(f"ip addr add {ip_cidr} dev {intf}")
    node.cmd(f"ip link set {intf} up")


def _config_host(host, host_name: str, ip_cidr: str, gateway: str):
    """
    Gán IP và default gateway cho host trong CN1.
    """
    intf = f"{host_name}-eth0"

    _safe(host, f"ip addr flush dev {intf}")
    host.cmd(f"ip addr add {ip_cidr} dev {intf}")
    host.cmd(f"ip link set {intf} up")

    _safe(host, "ip route del default")
    host.cmd(f"ip route add default via {gateway}")


def _add_remote_routes(router, networks, next_hop: str):
    """
    Thêm route từ CE1 đi tới các mạng chi nhánh khác thông qua PE1.
    """
    for network in networks:
        router.cmd(f"ip route replace {network} via {next_hop}")


def _verify_cn1(net, ce1):
    """
    In nhanh thông tin kiểm tra sau khi cấu hình.
    """
    info("\n*** [VERIFY CN1] CE1 interfaces:\n")
    info(ce1.cmd("ip -brief addr"))

    info("\n*** [VERIFY CN1] CE1 routing table:\n")
    info(ce1.cmd("ip route"))

    info("\n*** [VERIFY CN1] Host IP summary:\n")
    for host_name in HOSTS:
        info(net[host_name].cmd(f"ip -brief addr show {host_name}-eth0"))


# ============================================================
# 3. MAIN CONFIG
# ============================================================

def run(net):
    info("*** [CONFIG] CN1 - Flat Network Configuration...\n")

    ce1 = net["ce1"]

    info("*** [CN1] Enable routing on CE1...\n")
    _enable_router(ce1)


    info("*** [CN1] Configure CE1 WAN interface ce1-eth0...\n")

    _config_interface(
        node=ce1,
        intf="ce1-eth0",
        ip_cidr=CE1_WAN_IP
    )

    ce1.cmd(f"ip route replace default via {PE1_WAN_IP}")


    info("*** [CN1] Configure CE1 LAN interface ce1-eth1...\n")

    _config_interface(
        node=ce1,
        intf="ce1-eth1",
        ip_cidr=CE1_LAN_IP
    )

    
    info("*** [CN1] Add routes from CN1 to other branches...\n")

    _add_remote_routes(
        router=ce1,
        networks=REMOTE_NETWORKS,
        next_hop=PE1_WAN_IP
    )


    info("*** [CN1] Configure host IP addresses and default gateways...\n")

    for host_name, ip_cidr in HOSTS.items():
        _config_host(
            host=net[host_name],
            host_name=host_name,
            ip_cidr=ip_cidr,
            gateway=CE1_LAN_GW
        )


    time.sleep(2)


    _verify_cn1(net, ce1)

    info("*** [OK] CN1 configuration completed.\n")
