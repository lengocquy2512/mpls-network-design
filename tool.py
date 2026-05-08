#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TOOL.PY - Metro Ethernet/MPLS Performance Tool + GUI

Chạy GUI:
    sudo python3 tool.py
    sudo python3 tool.py gui

Chạy CLI:
    sudo python3 tool.py nodes
    sudo python3 tool.py ping --src host1 --dst web1
    sudo python3 tool.py throughput --src host1 --dst admin1 --duration 10
    sudo python3 tool.py jitter --src host1 --dst web1 --duration 10 --bandwidth 20M
    sudo python3 tool.py stress --src host1 --dst web1 --duration 20 --parallel 8
    sudo python3 tool.py traceroute --src host1 --dst web1
    sudo python3 tool.py mpls
    sudo python3 tool.py cn3ospf
    sudo python3 tool.py all
"""

import argparse
import csv
import datetime as dt
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except Exception:
    plt = None

try:
    import tkinter as tk
    from tkinter import ttk, messagebox
except Exception:
    tk = None
    ttk = None
    messagebox = None

BASE_DIR = Path(__file__).resolve().parent
RESULT_DIR = BASE_DIR / "results"
RAW_DIR = RESULT_DIR / "raw"
CSV_DIR = RESULT_DIR / "csv"
IMG_DIR = RESULT_DIR / "images"
for d in (RESULT_DIR, RAW_DIR, CSV_DIR, IMG_DIR):
    d.mkdir(parents=True, exist_ok=True)
LOG_FILE = RESULT_DIR / "tool.log"

ENDPOINTS = {
    "host1": {"ip": "172.16.10.11", "branch": "CN1", "lan_type": "Flat"},
    "host2": {"ip": "172.16.10.12", "branch": "CN1", "lan_type": "Flat"},
    "host3": {"ip": "172.16.10.13", "branch": "CN1", "lan_type": "Flat"},
    "host4": {"ip": "172.16.10.14", "branch": "CN1", "lan_type": "Flat"},
    "admin1": {"ip": "172.16.20.11", "branch": "CN2", "lan_type": "3-layer"},
    "admin2": {"ip": "172.16.20.12", "branch": "CN2", "lan_type": "3-layer"},
    "lab1": {"ip": "172.16.30.11", "branch": "CN2", "lan_type": "3-layer"},
    "lab2": {"ip": "172.16.30.12", "branch": "CN2", "lan_type": "3-layer"},
    "guest1": {"ip": "172.16.40.11", "branch": "CN2", "lan_type": "3-layer"},
    "guest2": {"ip": "172.16.40.12", "branch": "CN2", "lan_type": "3-layer"},
    "web1": {"ip": "172.16.100.11", "branch": "CN3", "lan_type": "2-layer Leaf-Spine"},
    "web2": {"ip": "172.16.100.12", "branch": "CN3", "lan_type": "2-layer Leaf-Spine"},
    "dns1": {"ip": "172.16.110.21", "branch": "CN3", "lan_type": "2-layer Leaf-Spine"},
    "dns2": {"ip": "172.16.110.22", "branch": "CN3", "lan_type": "2-layer Leaf-Spine"},
    "db1": {"ip": "172.16.120.31", "branch": "CN3", "lan_type": "2-layer Leaf-Spine"},
    "db2": {"ip": "172.16.120.32", "branch": "CN3", "lan_type": "2-layer Leaf-Spine"},
}

COMPARISON_PAIRS = [
    ("host1", "admin1", "Flat -> 3-layer"),
    ("host1", "web1", "Flat -> Leaf-Spine"),
    ("admin1", "web1", "3-layer -> Leaf-Spine"),
]

TEST_PAIRS = [
    ("host1", "host2", "CN1 internal - Flat"),
    ("admin1", "admin2", "CN2 internal - ADMIN"),
    ("lab1", "lab2", "CN2 internal - LAB"),
    ("guest1", "guest2", "CN2 internal - GUEST"),
    ("web1", "web2", "CN3 internal - WEB"),
    ("dns1", "dns2", "CN3 internal - DNS"),
    ("db1", "db2", "CN3 internal - DB"),
    ("web1", "dns1", "CN3 WEB -> DNS"),
    ("web1", "db1", "CN3 WEB -> DB"),
    ("host1", "admin1", "CN1 Flat -> CN2 3-layer"),
    ("host1", "web1", "CN1 Flat -> CN3 Leaf-Spine"),
    ("admin1", "web1", "CN2 3-layer -> CN3 Leaf-Spine"),
    ("lab1", "db1", "CN2 3-layer -> CN3 DB"),
]

BACKBONE_ROUTERS = ["pe1", "pe2", "pe3", "p1", "p2", "p3", "p4"]
CN3_OSPF_ROUTERS = ["ce3", "spine1", "spine2", "leaf1", "leaf2", "leaf3", "leaf4"]
PATHSPACE = {
    "p1": "pa", "p2": "pb", "p3": "pc", "p4": "pd",
    "pe1": "pea", "pe2": "peb", "pe3": "pec",
    "ce3": "ce3cn3", "spine1": "s31", "spine2": "s32",
    "leaf1": "l31", "leaf2": "l32", "leaf3": "l33", "leaf4": "l34",
}


def now_tag():
    return dt.datetime.now().strftime("%Y%m%d_%H%M%S")


def log(msg: str):
    line = f"[{dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def is_root():
    return hasattr(os, "geteuid") and os.geteuid() == 0


def require_root():
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        print("Hãy chạy bằng quyền root: sudo python3 tool.py ...")
        sys.exit(1)


def run_cmd(cmd: str, timeout: int = 60) -> str:
    try:
        p = subprocess.run(cmd, shell=True, text=True, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout)
        return p.stdout
    except subprocess.TimeoutExpired as e:
        return (e.stdout or "") + f"\n[TIMEOUT after {timeout}s]\n"


def shell_quote(s: str) -> str:
    return "'" + s.replace("'", "'\"'\"'") + "'"


def get_node_pid(node: str):
    out = run_cmd(f"pgrep -f '^mininet:{node}$' | head -n 1", timeout=5).strip()
    if out:
        return out
    out = run_cmd(f"ps -eo pid,cmd | awk '$0 ~ /mininet:{node}/ {{print $1; exit}}'", timeout=5).strip()
    return out or None


def node_exists(node: str) -> bool:
    return get_node_pid(node) is not None


def node_cmd(node: str, cmd: str, timeout: int = 60) -> str:
    pid = get_node_pid(node)
    if not pid:
        return f"[ERROR] Không tìm thấy node Mininet: {node}. Hãy chắc chắn topology.py đang chạy.\n"
    return run_cmd(f"mnexec -a {pid} bash -lc {shell_quote(cmd)}", timeout=timeout)


def check_nodes(nodes):
    missing = [n for n in nodes if not node_exists(n)]
    if missing:
        log(f"[WARN] Không tìm thấy node Mininet: {', '.join(missing)}")
        log("Hãy chạy topology.py ở Terminal khác trước khi chạy tool.py.")
    return missing


def has_binary(name: str) -> bool:
    return shutil.which(name) is not None


def ip_of(name_or_ip: str) -> str:
    return ENDPOINTS[name_or_ip]["ip"] if name_or_ip in ENDPOINTS else name_or_ip


def branch_of(node: str) -> str:
    return ENDPOINTS.get(node, {}).get("branch", "")


def lan_type_of(node: str) -> str:
    return ENDPOINTS.get(node, {}).get("lan_type", "")


def save_raw(filename: str, content: str):
    p = RAW_DIR / filename
    p.write_text(content, encoding="utf-8")
    return p


def write_csv(filename: str, rows, header):
    p = CSV_DIR / filename
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return p


def parse_ping(output: str):
    result = {"tx": 0, "rx": 0, "loss_percent": 100.0,
              "rtt_min_ms": None, "rtt_avg_ms": None, "rtt_max_ms": None, "rtt_mdev_ms": None}
    m = re.search(r"(\d+)\s+packets transmitted,\s+(\d+)\s+(?:packets )?received.*?([\d.]+)%\s+packet loss", output, re.S)
    if m:
        result["tx"] = int(m.group(1)); result["rx"] = int(m.group(2)); result["loss_percent"] = float(m.group(3))
    m = re.search(r"rtt min/avg/max/(?:mdev|stddev)\s+=\s+([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+)\s+ms", output)
    if m:
        result["rtt_min_ms"] = float(m.group(1)); result["rtt_avg_ms"] = float(m.group(2))
        result["rtt_max_ms"] = float(m.group(3)); result["rtt_mdev_ms"] = float(m.group(4))
    return result


def parse_iperf_tcp(output: str):
    matches = re.findall(r"([\d.]+)\s+([KMG])bits/sec", output)
    if not matches:
        return 0.0
    value, unit = matches[-1]
    mbps = float(value)
    if unit == "K": mbps /= 1000.0
    elif unit == "G": mbps *= 1000.0
    return mbps


def parse_iperf_udp(output: str):
    result = {"throughput_mbps": parse_iperf_tcp(output), "jitter_ms": None, "udp_loss_percent": None}
    m = re.search(r"([\d.]+)\s+ms\s+\d+\s*/\s*\d+\s+\(([\d.]+)%\)", output)
    if m:
        result["jitter_ms"] = float(m.group(1)); result["udp_loss_percent"] = float(m.group(2))
    return result


def ping_test(src, dst, count=20, size=56, interval=0.2):
    dst_ip = ip_of(dst)

    log(f"[PING - DELAY/LOSS] {src} -> {dst} {dst_ip}")
    log("  Purpose: use ICMP ping to measure reachability, packet loss, and RTT delay.")
    log(f"  Path info: {src}({branch_of(src)} - {lan_type_of(src)}) -> {dst}({branch_of(dst)} - {lan_type_of(dst)})")
    log(f"  Parameters: count={count}, packet_size={size} bytes, interval={interval}s, timeout_per_packet=2s")

    out = node_cmd(
        src,
        f"ping -c {count} -i {interval} -s {size} -W 2 {dst_ip}",
        timeout=max(20, int(count * interval + 20)),
    )

    raw = f"ping_{src}_to_{dst}_{now_tag()}.txt"
    save_raw(raw, out)

    p = parse_ping(out)

    if p["tx"] > 0:
        success_percent = (p["rx"] / p["tx"]) * 100.0
    else:
        success_percent = 0.0

    if p["loss_percent"] == 0 and p["rtt_avg_ms"] is not None:
        ping_result = "Reachable, no packet loss"
    elif p["loss_percent"] == 100:
        ping_result = "Unreachable or all packets lost"
    elif p["loss_percent"] < 5:
        ping_result = "Reachable with light packet loss"
    else:
        ping_result = "Reachable with high packet loss"

    row = {
        "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
        "test_type": "ping",
        "src": src,
        "dst": dst,
        "src_branch": branch_of(src),
        "dst_branch": branch_of(dst),
        "src_lan_type": lan_type_of(src),
        "dst_lan_type": lan_type_of(dst),
        "path_description": f"{branch_of(src)}->{branch_of(dst)}",
        "dst_ip": dst_ip,
        "tx": p["tx"],
        "rx": p["rx"],
        "success_percent": success_percent,
        "loss_percent": p["loss_percent"],
        "delay_min_ms": p["rtt_min_ms"],
        "delay_avg_ms": p["rtt_avg_ms"],
        "delay_max_ms": p["rtt_max_ms"],
        "delay_mdev_ms": p["rtt_mdev_ms"],
        "ping_result": ping_result,
        "raw_file": raw,
    }

    log(f"  packets: transmitted={row['tx']}, received={row['rx']}, success={success_percent:.1f}%, loss={row['loss_percent']}%")
    log(
        f"  delay_rtt: min={row['delay_min_ms']} ms, "
        f"avg={row['delay_avg_ms']} ms, "
        f"max={row['delay_max_ms']} ms, "
        f"mdev={row['delay_mdev_ms']} ms"
    )
    log(f"  conclusion: {ping_result}")

    return row



def throughput_test(src, dst, duration=10, parallel=1, port=5001):
    dst_ip = ip_of(dst)

    log(f"[THROUGHPUT TCP] {src} -> {dst} {dst_ip}, duration={duration}s, parallel_streams={parallel}")
    log("  Purpose: use TCP iperf to measure maximum usable bandwidth between two branches/endpoints.")
    log(f"  Path info: {src}({branch_of(src)} - {lan_type_of(src)}) -> {dst}({branch_of(dst)} - {lan_type_of(dst)})")

    if not has_binary("iperf"):
        log("[ERROR] iperf chưa được cài. Cài bằng: sudo apt install iperf")
        return {
            "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
            "src": src,
            "dst": dst,
            "src_branch": branch_of(src),
            "dst_branch": branch_of(dst),
            "src_lan_type": lan_type_of(src),
            "dst_lan_type": lan_type_of(dst),
            "dst_ip": dst_ip,
            "duration_s": duration,
            "parallel": parallel,
            "throughput_mbps": 0.0,
            "throughput_gbps": 0.0,
            "throughput_result": "iperf not installed",
            "raw_file": "",
        }

    log("  Step 1/4: Stop old iperf processes if they exist.")
    node_cmd(dst, "killall -9 iperf 2>/dev/null || true", timeout=5)
    node_cmd(src, "killall -9 iperf 2>/dev/null || true", timeout=5)

    log("  Step 2/4: Start TCP iperf server on destination.")
    node_cmd(dst, f"iperf -s -p {port} -D", timeout=5)
    time.sleep(1)

    log("  Step 3/4: Run TCP iperf client from source.")
    out = node_cmd(
        src,
        f"iperf -c {dst_ip} -p {port} -t {duration} -P {parallel} -f m",
        timeout=duration + 30,
    )

    log("  Step 4/4: Stop iperf and parse throughput.")
    node_cmd(dst, "killall -9 iperf 2>/dev/null || true", timeout=5)
    node_cmd(src, "killall -9 iperf 2>/dev/null || true", timeout=5)

    raw = f"throughput_{src}_to_{dst}_{now_tag()}.txt"
    save_raw(raw, out)

    mbps = parse_iperf_tcp(out)
    gbps = mbps / 1000.0

    if mbps <= 0:
        throughput_result = "No throughput parsed or test failed"
    elif mbps < 100:
        throughput_result = "Low throughput"
    elif mbps < 1000:
        throughput_result = "Moderate throughput"
    else:
        throughput_result = "High throughput"

    row = {
        "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
        "src": src,
        "dst": dst,
        "src_branch": branch_of(src),
        "dst_branch": branch_of(dst),
        "src_lan_type": lan_type_of(src),
        "dst_lan_type": lan_type_of(dst),
        "dst_ip": dst_ip,
        "duration_s": duration,
        "parallel": parallel,
        "throughput_mbps": mbps,
        "throughput_gbps": gbps,
        "throughput_result": throughput_result,
        "raw_file": raw,
    }

    log(f"  measured_throughput={mbps:.2f} Mbps ({gbps:.3f} Gbps)")
    log(f"  parallel_streams={parallel}, duration={duration}s")
    log(f"  conclusion={throughput_result}")

    return row




def run_throughput_suite(pairs, duration=10, parallel=1):
    rows = [throughput_test(s, d, duration=duration, parallel=parallel) for s, d, _ in pairs]

    path = write_csv(
        f"performance_throughput_{now_tag()}.csv",
        [
            [
                r["timestamp"],
                r["src"],
                r["dst"],
                r["src_branch"],
                r["dst_branch"],
                r["src_lan_type"],
                r["dst_lan_type"],
                r["dst_ip"],
                r["duration_s"],
                r["parallel"],
                r["throughput_mbps"],
                r.get("throughput_gbps", r["throughput_mbps"] / 1000.0),
                r.get("throughput_result", ""),
                r["raw_file"],
            ]
            for r in rows
        ],
        [
            "timestamp",
            "src",
            "dst",
            "src_branch",
            "dst_branch",
            "src_lan_type",
            "dst_lan_type",
            "dst_ip",
            "duration_s",
            "parallel",
            "throughput_mbps",
            "throughput_gbps",
            "throughput_result",
            "raw_file",
        ],
    )

    log(f"[THROUGHPUT SUITE] CSV saved: {path}")
    plot_throughput(rows)

    if rows:
        values = [r["throughput_mbps"] for r in rows if r["throughput_mbps"] is not None]
        if values:
            avg_mbps = sum(values) / len(values)
            max_mbps = max(values)
            min_mbps = min(values)
            log(
                f"[THROUGHPUT SUMMARY] tested_paths={len(rows)}, "
                f"avg={avg_mbps:.2f} Mbps, min={min_mbps:.2f} Mbps, max={max_mbps:.2f} Mbps"
            )

    return rows
def _bandwidth_to_mbps(bandwidth: str):
    """
    Đổi chuỗi băng thông iperf như 20M, 500K, 1G sang Mbps để tính hiệu suất UDP.
    """
    if bandwidth is None:
        return None

    text = str(bandwidth).strip()
    m = re.match(r"^([\d.]+)\s*([KMG])?$", text, re.I)
    if not m:
        return None

    value = float(m.group(1))
    unit = (m.group(2) or "M").upper()

    if unit == "K":
        return value / 1000.0
    if unit == "G":
        return value * 1000.0
    return value


def jitter_test(src, dst, duration=10, bandwidth="20M", port=5002):
    dst_ip = ip_of(dst)
    target_mbps = _bandwidth_to_mbps(bandwidth)

    log(f"[JITTER UDP] {src} -> {dst} {dst_ip}, duration={duration}s, target_bw={bandwidth}")
    log("  Purpose: use UDP iperf to measure jitter, UDP packet loss, and delivered UDP throughput.")

    if not has_binary("iperf"):
        log("[ERROR] iperf chưa được cài. Cài bằng: sudo apt install iperf")
        return {
            "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
            "src": src,
            "dst": dst,
            "src_branch": branch_of(src),
            "dst_branch": branch_of(dst),
            "src_lan_type": lan_type_of(src),
            "dst_lan_type": lan_type_of(dst),
            "dst_ip": dst_ip,
            "duration_s": duration,
            "udp_bandwidth": bandwidth,
            "target_udp_mbps": target_mbps,
            "udp_throughput_mbps": 0.0,
            "udp_efficiency_percent": None,
            "jitter_ms": None,
            "udp_loss_percent": None,
            "jitter_result": "iperf not installed",
            "raw_file": "",
        }

    node_cmd(dst, "killall -9 iperf 2>/dev/null || true", timeout=5)
    node_cmd(src, "killall -9 iperf 2>/dev/null || true", timeout=5)

    log("  Step 1/3: Start UDP iperf server on destination.")
    node_cmd(dst, f"iperf -s -u -p {port} -D", timeout=5)
    time.sleep(1)

    log("  Step 2/3: Send UDP traffic from source to destination.")
    out = node_cmd(
        src,
        f"iperf -c {dst_ip} -u -p {port} -b {bandwidth} -t {duration}",
        timeout=duration + 30,
    )

    log("  Step 3/3: Stop iperf and parse jitter/loss result.")
    node_cmd(dst, "killall -9 iperf 2>/dev/null || true", timeout=5)
    node_cmd(src, "killall -9 iperf 2>/dev/null || true", timeout=5)

    raw = f"jitter_{src}_to_{dst}_{now_tag()}.txt"
    save_raw(raw, out)

    p = parse_iperf_udp(out)

    if target_mbps and target_mbps > 0:
        udp_efficiency = (p["throughput_mbps"] / target_mbps) * 100.0
    else:
        udp_efficiency = None

    jitter_value = p["jitter_ms"]
    loss_value = p["udp_loss_percent"]

    if loss_value is None and jitter_value is None:
        jitter_result = "No UDP result parsed"
    elif (loss_value or 0) == 0 and (jitter_value or 0) <= 1:
        jitter_result = "Good UDP stability"
    elif (loss_value or 0) == 0:
        jitter_result = "No UDP loss, but jitter is noticeable"
    elif (loss_value or 0) < 5:
        jitter_result = "Light UDP loss/jitter"
    else:
        jitter_result = "High UDP loss/jitter"

    row = {
        "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
        "src": src,
        "dst": dst,
        "src_branch": branch_of(src),
        "dst_branch": branch_of(dst),
        "src_lan_type": lan_type_of(src),
        "dst_lan_type": lan_type_of(dst),
        "dst_ip": dst_ip,
        "duration_s": duration,
        "udp_bandwidth": bandwidth,
        "target_udp_mbps": target_mbps,
        "udp_throughput_mbps": p["throughput_mbps"],
        "udp_efficiency_percent": udp_efficiency,
        "jitter_ms": jitter_value,
        "udp_loss_percent": loss_value,
        "jitter_result": jitter_result,
        "raw_file": raw,
    }

    log(f"  target_udp_bandwidth={bandwidth} ({target_mbps} Mbps)")
    log(
        f"  measured: udp_throughput={row['udp_throughput_mbps']:.2f} Mbps, "
        f"jitter={row['jitter_ms']} ms, "
        f"udp_loss={row['udp_loss_percent']}%"
    )
    log(f"  udp_efficiency={udp_efficiency}%, conclusion={jitter_result}")

    return row


def stress_test(src, dst, duration=20, parallel=8, port=5003):
    dst_ip = ip_of(dst)
    log(f"[STRESS] {src} -> {dst} {dst_ip}, duration={duration}s, parallel={parallel}")
    log("  Step 1/3: Baseline ping before load, used as normal-condition reference.")

    if not has_binary("iperf"):
        log("[ERROR] iperf chưa được cài. Cài bằng: sudo apt install iperf")
        return None

    # 1) Baseline ping trước khi tạo tải
    baseline_ping_out = node_cmd(
        src,
        f"ping -c 10 -i 0.2 -W 2 {dst_ip}",
        timeout=20,
    )
    baseline_raw = f"stress_baseline_ping_{src}_to_{dst}_{now_tag()}.txt"
    save_raw(baseline_raw, baseline_ping_out)
    baseline = parse_ping(baseline_ping_out)

    log(
        f"  baseline: loss={baseline['loss_percent']}%, "
        f"avg_delay={baseline['rtt_avg_ms']} ms, "
        f"mdev={baseline['rtt_mdev_ms']} ms"
    )

    # 2) Tạo tải TCP bằng iperf nhiều luồng
    log("  Step 2/3: Start TCP iperf load in background.")

    node_cmd(dst, "killall -9 iperf 2>/dev/null || true", timeout=5)
    node_cmd(src, "killall -9 iperf 2>/dev/null || true", timeout=5)
    node_cmd(dst, f"iperf -s -p {port} -D", timeout=5)
    time.sleep(1)

    node_cmd(
        src,
        f"iperf -c {dst_ip} -p {port} -t {duration} -P {parallel} -f m "
        f">/tmp/stress_iperf_{src}_{dst}.log 2>&1 &",
        timeout=5,
    )

    # 3) Ping trong lúc đang tải để đo loss/delay khi mạng bị stress
    log("  Step 3/3: Ping while iperf load is running, used as stress-condition measurement.")

    stress_ping_out = node_cmd(
        src,
        f"ping -c {duration} -i 1 -W 2 {dst_ip}",
        timeout=duration + 20,
    )

    time.sleep(1)

    iperf_out = node_cmd(
        src,
        f"cat /tmp/stress_iperf_{src}_{dst}.log 2>/dev/null || true",
        timeout=5,
    )

    node_cmd(dst, "killall -9 iperf 2>/dev/null || true", timeout=5)
    node_cmd(src, "killall -9 iperf 2>/dev/null || true", timeout=5)

    stress_ping_raw = f"stress_ping_{src}_to_{dst}_{now_tag()}.txt"
    iperf_raw = f"stress_iperf_{src}_to_{dst}_{now_tag()}.txt"

    save_raw(stress_ping_raw, stress_ping_out)
    save_raw(iperf_raw, iperf_out)

    stress = parse_ping(stress_ping_out)
    stress_throughput_mbps = parse_iperf_tcp(iperf_out)

    baseline_delay = baseline["rtt_avg_ms"]
    stress_delay = stress["rtt_avg_ms"]

    if baseline_delay is not None and stress_delay is not None:
        delay_increase_ms = stress_delay - baseline_delay
    else:
        delay_increase_ms = None

    loss_increase_percent = stress["loss_percent"] - baseline["loss_percent"]

    if stress["loss_percent"] == 0 and (delay_increase_ms is None or delay_increase_ms <= 1):
        stress_result = "Stable under load"
    elif stress["loss_percent"] == 0:
        stress_result = "No packet loss, but delay increased"
    elif stress["loss_percent"] < 5:
        stress_result = "Light packet loss under load"
    else:
        stress_result = "High packet loss under load"

    row = {
        "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
        "src": src,
        "dst": dst,
        "src_branch": branch_of(src),
        "dst_branch": branch_of(dst),
        "src_lan_type": lan_type_of(src),
        "dst_lan_type": lan_type_of(dst),
        "dst_ip": dst_ip,
        "duration_s": duration,
        "parallel": parallel,

        "baseline_loss_percent": baseline["loss_percent"],
        "baseline_delay_avg_ms": baseline["rtt_avg_ms"],
        "baseline_delay_mdev_ms": baseline["rtt_mdev_ms"],

        "stress_throughput_mbps": stress_throughput_mbps,
        "stress_loss_percent": stress["loss_percent"],
        "stress_delay_avg_ms": stress["rtt_avg_ms"],
        "stress_delay_mdev_ms": stress["rtt_mdev_ms"],

        "loss_increase_percent": loss_increase_percent,
        "delay_increase_ms": delay_increase_ms,
        "stress_result": stress_result,

        "baseline_ping_raw_file": baseline_raw,
        "ping_raw_file": stress_ping_raw,
        "iperf_raw_file": iperf_raw,
    }

    log(
        f"  stress: throughput={stress_throughput_mbps:.2f} Mbps, "
        f"loss={stress['loss_percent']}%, "
        f"avg_delay={stress['rtt_avg_ms']} ms, "
        f"mdev={stress['rtt_mdev_ms']} ms"
    )
    log(
        f"  comparison: loss_increase={loss_increase_percent}%, "
        f"delay_increase={delay_increase_ms} ms"
    )
    log(f"  conclusion: {stress_result}")

    return row


def _parse_traceroute_hops(output: str):
    """
    Tách các hop từ output traceroute.
    Trả về danh sách hop dạng:
        [{"hop": 1, "ip": "172.16.x.x", "raw": "..."}]
    """
    hops = []

    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue

        m = re.match(r"^(\d+)\s+(.+)$", line)
        if not m:
            continue

        hop_no = int(m.group(1))
        body = m.group(2)

        ip_match = re.search(r"(\d+\.\d+\.\d+\.\d+)", body)
        ip_addr = ip_match.group(1) if ip_match else "*"

        hops.append({
            "hop": hop_no,
            "ip": ip_addr,
            "raw": line,
        })

    return hops


def _classify_hop(ip_addr: str):
    """
    Gán nhãn dễ đọc cho hop trong traceroute.
    """
    if ip_addr == "*":
        return "No reply"

    if ip_addr.startswith("172.16.10."):
        return "CN1 LAN"
    if ip_addr.startswith("172.16.20.") or ip_addr.startswith("172.16.30.") or ip_addr.startswith("172.16.40."):
        return "CN2 LAN"
    if ip_addr.startswith("172.16.100.") or ip_addr.startswith("172.16.110.") or ip_addr.startswith("172.16.120."):
        return "CN3 LAN"

    if ip_addr.startswith("10.255.11."):
        return "CE1-PE1 WAN"
    if ip_addr.startswith("10.255.12."):
        return "CE2-PE2 WAN"
    if ip_addr.startswith("10.255.13."):
        return "CE3-PE3 WAN"

    if ip_addr.startswith("10.254."):
        return "Backbone loopback"

    if ip_addr.startswith("10.0.") or ip_addr.startswith("10.1.") or ip_addr.startswith("10.2.") or ip_addr.startswith("10.3."):
        return "MPLS backbone link"

    return "Unknown/Transit"


def traceroute_test(src, dst, max_hops=20):
    dst_ip = ip_of(dst)
    log(f"[TRACEROUTE] {src} -> {dst} {dst_ip}")

    if not has_binary("traceroute"):
        out = "[ERROR] traceroute chưa được cài. Cài bằng: sudo apt install traceroute\n"
    else:
        # -I dùng ICMP traceroute, thường dễ thấy đường đi hơn trong Mininet.
        # Nếu traceroute không decode MPLS label, raw output vẫn được lưu để đối chiếu.
        out = node_cmd(src, f"traceroute -I -n -q 1 -w 2 -m {max_hops} {dst_ip}", timeout=60)

    raw = f"traceroute_{src}_to_{dst}_{now_tag()}.txt"
    save_raw(raw, out)

    hops = _parse_traceroute_hops(out)
    mpls_label_seen = bool(re.search(r"MPLS|Label", out, re.I))
    hop_count = len(hops)

    hop_summary = []
    backbone_hop_count = 0

    for h in hops:
        role = _classify_hop(h["ip"])
        if role in {"MPLS backbone link", "Backbone loopback"}:
            backbone_hop_count += 1
        hop_summary.append(f"{h['hop']}:{h['ip']}[{role}]")

    summary_text = " -> ".join(hop_summary) if hop_summary else "NO_HOPS_PARSED"

    row = {
        "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
        "src": src,
        "dst": dst,
        "dst_ip": dst_ip,
        "hop_count": hop_count,
        "backbone_hop_count": backbone_hop_count,
        "mpls_label_seen_in_traceroute": mpls_label_seen,
        "path_summary": summary_text,
        "raw_file": raw,
    }

    log(f"  hop_count={hop_count}, backbone_hops={backbone_hop_count}")
    log(f"  path={summary_text}")

    if mpls_label_seen:
        log("  MPLS label shown in traceroute: YES")
    else:
        log("  MPLS label shown in traceroute: NO/NOT SHOWN")
        log("  note: Linux traceroute/Mininet may not decode MPLS labels. Use MPLS/OSPF/LDP Check as the main MPLS proof.")

    return row


def mpls_check():
    log("[MPLS CHECK] Checking OSPF/LDP/MPLS on PE/P routers...")
    rows = []
    for router in BACKBONE_ROUTERS:
        if not node_exists(router):
            log(f"[SKIP] Không thấy node {router}"); continue
        alias = PATHSPACE[router]
        ospf = node_cmd(router, f'vtysh -N {alias} -c "show ip ospf neighbor"', timeout=10)
        ldp = node_cmd(router, f'vtysh -N {alias} -c "show mpls ldp neighbor"', timeout=10)
        binding = node_cmd(router, f'vtysh -N {alias} -c "show mpls ldp binding"', timeout=10)
        labels = node_cmd(router, "ip -f mpls route show", timeout=10)
        routes = node_cmd(router, "ip route | grep -E '10.254.1.1|10.254.1.2|10.254.1.3|172.16' || true", timeout=10)
        files = []
        for suffix, content in [("ospf", ospf), ("ldp", ldp), ("ldp_binding", binding), ("labels", labels), ("routes", routes)]:
            fn = f"mpls_{router}_{suffix}_{now_tag()}.txt"; save_raw(fn, content); files.append(fn)
        ospf_full = len(re.findall(r"\bFull\b|FULL", ospf)); ldp_hint = len(re.findall(r"Peer|OPERATIONAL|Operational|ESTABLISHED|Established|TCP connection", ldp))
        label_count = len([x for x in labels.splitlines() if x.strip()]); binding_count = len(re.findall(r"lib entry|remote binding|local binding|label", binding, re.I))
        branch_routes = len(re.findall(r"172\.16\.", routes))
        rows.append([router, alias, ospf_full, ldp_hint, label_count, binding_count, branch_routes] + files)
        log(f"  {router}: alias={alias}, OSPF_full={ospf_full}, LDP_hint={ldp_hint}, MPLS_labels={label_count}, branch_routes={branch_routes}")
    path = write_csv(f"mpls_check_{now_tag()}.csv", rows,
                     ["router", "pathspace", "ospf_full_count", "ldp_neighbor_hint_count", "mpls_label_count", "ldp_binding_hint_count", "branch_route_count",
                      "ospf_raw_file", "ldp_raw_file", "ldp_binding_raw_file", "mpls_label_raw_file", "route_raw_file"])
    log(f"[MPLS CHECK] CSV saved: {path}")
    return rows


def cn3_ospf_check():
    log("[CN3 OSPF CHECK] Checking OSPF on CN3 spine/leaf routers...")
    rows = []
    for router in CN3_OSPF_ROUTERS:
        if not node_exists(router):
            log(f"[SKIP] Không thấy node {router}"); continue
        alias = PATHSPACE[router]
        neigh = node_cmd(router, f'vtysh -N {alias} -c "show ip ospf neighbor"', timeout=10)
        route = node_cmd(router, f'vtysh -N {alias} -c "show ip route ospf"', timeout=10)
        linux_route = node_cmd(router, "ip route", timeout=10)
        neigh_fn = f"cn3_{router}_ospf_neighbor_{now_tag()}.txt"; route_fn = f"cn3_{router}_ospf_route_{now_tag()}.txt"; linux_fn = f"cn3_{router}_linux_route_{now_tag()}.txt"
        save_raw(neigh_fn, neigh); save_raw(route_fn, route); save_raw(linux_fn, linux_route)
        full = len(re.findall(r"\bFull\b|FULL", neigh)); ospf_routes = len([l for l in route.splitlines() if l.strip().startswith("O")]); linux_routes = len([l for l in linux_route.splitlines() if l.strip()])
        rows.append([router, alias, full, ospf_routes, linux_routes, neigh_fn, route_fn, linux_fn])
        log(f"  {router}: pathspace={alias}, OSPF_full={full}, OSPF_routes={ospf_routes}")
    path = write_csv(f"cn3_ospf_check_{now_tag()}.csv", rows,
                     ["router", "pathspace", "ospf_full_neighbor_count", "ospf_route_count", "linux_route_count", "ospf_neighbor_raw_file", "ospf_route_raw_file", "linux_route_raw_file"])
    log(f"[CN3 OSPF CHECK] CSV saved: {path}")
    return rows


def run_ping_suite(pairs, count=20):
    rows = [ping_test(s, d, count=count) for s, d, _ in pairs]

    path = write_csv(
        f"performance_ping_delay_loss_{now_tag()}.csv",
        [
            [
                r["timestamp"],
                r["src"],
                r["dst"],
                r["src_branch"],
                r["dst_branch"],
                r["src_lan_type"],
                r["dst_lan_type"],
                r["dst_ip"],
                r["tx"],
                r["rx"],
                r["success_percent"],
                r["loss_percent"],
                r["delay_min_ms"],
                r["delay_avg_ms"],
                r["delay_max_ms"],
                r["delay_mdev_ms"],
                r["ping_result"],
                r["raw_file"],
            ]
            for r in rows
        ],
        [
            "timestamp",
            "src",
            "dst",
            "src_branch",
            "dst_branch",
            "src_lan_type",
            "dst_lan_type",
            "dst_ip",
            "tx_packets",
            "rx_packets",
            "success_percent",
            "packet_loss_percent",
            "delay_min_ms",
            "delay_avg_ms",
            "delay_max_ms",
            "delay_mdev_ms",
            "ping_result",
            "raw_file",
        ],
    )

    log(f"[PING SUITE] CSV saved: {path}")
    plot_delay_loss(rows)

    if rows:
        no_loss = sum(1 for r in rows if r["loss_percent"] == 0)
        reachable = sum(1 for r in rows if r["loss_percent"] < 100)
        avg_values = [r["delay_avg_ms"] for r in rows if r["delay_avg_ms"] is not None]
        if avg_values:
            avg_delay_all = sum(avg_values) / len(avg_values)
            log(
                f"[PING SUMMARY] tested_paths={len(rows)}, "
                f"reachable_paths={reachable}, "
                f"paths_without_packet_loss={no_loss}, "
                f"avg_delay_all_paths={avg_delay_all:.3f} ms"
            )
        else:
            log(
                f"[PING SUMMARY] tested_paths={len(rows)}, "
                f"reachable_paths={reachable}, "
                f"paths_without_packet_loss={no_loss}"
            )

    return rows



def run_jitter_suite(pairs, duration=10, bandwidth="20M"):
    rows = [jitter_test(s, d, duration=duration, bandwidth=bandwidth) for s, d, _ in pairs]

    path = write_csv(
        f"performance_jitter_udp_{now_tag()}.csv",
        [
            [
                r["timestamp"],
                r["src"],
                r["dst"],
                r["src_branch"],
                r["dst_branch"],
                r["src_lan_type"],
                r["dst_lan_type"],
                r["dst_ip"],
                r["duration_s"],
                r["udp_bandwidth"],
                r["target_udp_mbps"],
                r["udp_throughput_mbps"],
                r["udp_efficiency_percent"],
                r["jitter_ms"],
                r["udp_loss_percent"],
                r["jitter_result"],
                r["raw_file"],
            ]
            for r in rows
        ],
        [
            "timestamp",
            "src",
            "dst",
            "src_branch",
            "dst_branch",
            "src_lan_type",
            "dst_lan_type",
            "dst_ip",
            "duration_s",
            "udp_bandwidth",
            "target_udp_mbps",
            "udp_throughput_mbps",
            "udp_efficiency_percent",
            "jitter_ms",
            "udp_loss_percent",
            "jitter_result",
            "raw_file",
        ],
    )

    log(f"[JITTER SUITE] CSV saved: {path}")
    plot_jitter(rows)

    if rows:
        no_loss = sum(1 for r in rows if r["udp_loss_percent"] == 0)
        good = sum(1 for r in rows if r["jitter_result"] == "Good UDP stability")
        log(
            f"[JITTER SUMMARY] tested_paths={len(rows)}, "
            f"paths_without_udp_loss={no_loss}, "
            f"good_udp_stability={good}"
        )

    return rows


def run_stress_suite(pairs, duration=20, parallel=8):
    rows = []

    for s, d, _ in pairs:
        r = stress_test(s, d, duration=duration, parallel=parallel)
        if r:
            rows.append(r)

    path = write_csv(
        f"performance_stress_loss_{now_tag()}.csv",
        [
            [
                r["timestamp"],
                r["src"],
                r["dst"],
                r["src_branch"],
                r["dst_branch"],
                r["src_lan_type"],
                r["dst_lan_type"],
                r["dst_ip"],
                r["duration_s"],
                r["parallel"],

                r["baseline_loss_percent"],
                r["baseline_delay_avg_ms"],
                r["baseline_delay_mdev_ms"],

                r["stress_throughput_mbps"],
                r["stress_loss_percent"],
                r["stress_delay_avg_ms"],
                r["stress_delay_mdev_ms"],

                r["loss_increase_percent"],
                r["delay_increase_ms"],
                r["stress_result"],

                r["baseline_ping_raw_file"],
                r["ping_raw_file"],
                r["iperf_raw_file"],
            ]
            for r in rows
        ],
        [
            "timestamp",
            "src",
            "dst",
            "src_branch",
            "dst_branch",
            "src_lan_type",
            "dst_lan_type",
            "dst_ip",
            "duration_s",
            "parallel",

            "baseline_packet_loss_percent",
            "baseline_delay_avg_ms",
            "baseline_delay_mdev_ms",

            "stress_throughput_mbps",
            "stress_packet_loss_percent",
            "stress_delay_avg_ms",
            "stress_delay_mdev_ms",

            "loss_increase_percent",
            "delay_increase_ms",
            "stress_result",

            "baseline_ping_raw_file",
            "stress_ping_raw_file",
            "iperf_raw_file",
        ],
    )

    log(f"[STRESS SUITE] CSV saved: {path}")
    plot_stress(rows)

    if rows:
        stable = sum(1 for r in rows if r["stress_result"] == "Stable under load")
        no_loss = sum(1 for r in rows if r["stress_loss_percent"] == 0)
        log(
            f"[STRESS SUMMARY] tested_paths={len(rows)}, "
            f"paths_without_packet_loss={no_loss}, "
            f"stable_under_load={stable}"
        )

    return rows


def run_traceroute_suite(pairs):
    rows = [traceroute_test(s, d) for s, d, _ in pairs]

    path = write_csv(
        f"mpls_traceroute_paths_{now_tag()}.csv",
        [
            [
                r["timestamp"],
                r["src"],
                r["dst"],
                r["dst_ip"],
                r["hop_count"],
                r["backbone_hop_count"],
                r["mpls_label_seen_in_traceroute"],
                r["path_summary"],
                r["raw_file"],
            ]
            for r in rows
        ],
        [
            "timestamp",
            "src",
            "dst",
            "dst_ip",
            "hop_count",
            "backbone_hop_count",
            "mpls_label_seen_in_traceroute",
            "path_summary",
            "raw_file",
        ],
    )

    log(f"[TRACEROUTE SUITE] CSV saved: {path}")

    total = len(rows)
    label_seen = sum(1 for r in rows if r["mpls_label_seen_in_traceroute"])
    backbone_seen = sum(1 for r in rows if r["backbone_hop_count"] > 0)

    log(
        f"[TRACEROUTE SUMMARY] tested_paths={total}, "
        f"paths_with_backbone_hops={backbone_seen}, "
        f"paths_showing_mpls_label={label_seen}"
    )

    if label_seen == 0:
        log("[TRACEROUTE SUMMARY] No MPLS label was decoded by traceroute. This is acceptable in Linux/Mininet; verify MPLS using mpls_check_*.csv.")

    return rows


def run_report_summary(ping_rows, throughput_rows, jitter_rows, stress_rows):
    by = {}
    def key(r): return f"{r['src']}->{r['dst']}"
    for r in ping_rows or []:
        by.setdefault(key(r), {}).update({
            "src": r["src"],
            "dst": r["dst"],
            "src_branch": r["src_branch"],
            "dst_branch": r["dst_branch"],
            "src_lan_type": r["src_lan_type"],
            "dst_lan_type": r["dst_lan_type"],
            "delay_avg_ms": r["delay_avg_ms"],
            "packet_loss_percent": r["loss_percent"],
            "success_percent": r.get("success_percent", ""),
            "ping_result": r.get("ping_result", ""),
        })
    for r in throughput_rows or []:
        by.setdefault(key(r), {}).update({
            "src": r["src"],
            "dst": r["dst"],
            "src_branch": r["src_branch"],
            "dst_branch": r["dst_branch"],
            "src_lan_type": r["src_lan_type"],
            "dst_lan_type": r["dst_lan_type"],
            "throughput_mbps": r["throughput_mbps"],
            "throughput_gbps": r.get("throughput_gbps", ""),
            "throughput_result": r.get("throughput_result", ""),
        })
    for r in jitter_rows or []:
        by.setdefault(key(r), {}).update({
            "src": r["src"],
            "dst": r["dst"],
            "src_branch": r["src_branch"],
            "dst_branch": r["dst_branch"],
            "src_lan_type": r["src_lan_type"],
            "dst_lan_type": r["dst_lan_type"],
            "jitter_ms": r["jitter_ms"],
            "udp_loss_percent": r["udp_loss_percent"],
            "udp_efficiency_percent": r.get("udp_efficiency_percent", ""),
            "jitter_result": r.get("jitter_result", ""),
        })
    for r in stress_rows or []:
        by.setdefault(key(r), {}).update({
            "src": r["src"],
            "dst": r["dst"],
            "src_branch": r["src_branch"],
            "dst_branch": r["dst_branch"],
            "src_lan_type": r["src_lan_type"],
            "dst_lan_type": r["dst_lan_type"],
            "stress_throughput_mbps": r["stress_throughput_mbps"],
            "stress_packet_loss_percent": r["stress_loss_percent"],
            "stress_delay_avg_ms": r["stress_delay_avg_ms"],
            "loss_increase_percent": r.get("loss_increase_percent", ""),
            "delay_increase_ms": r.get("delay_increase_ms", ""),
            "stress_result": r.get("stress_result", ""),
        })
    rows = []
    for name, d in by.items():
        rows.append([name,d.get("src",""),d.get("dst",""),d.get("src_branch",""),d.get("dst_branch",""),d.get("src_lan_type",""),d.get("dst_lan_type",""),d.get("throughput_mbps",""),d.get("delay_avg_ms",""),d.get("packet_loss_percent",""),d.get("jitter_ms",""),d.get("udp_loss_percent",""),d.get("stress_throughput_mbps",""),d.get("stress_delay_avg_ms",""),d.get("stress_packet_loss_percent","")])
    path = write_csv(f"REPORT_SUMMARY_performance_{now_tag()}.csv", rows,
                     ["pair","src","dst","src_branch","dst_branch","src_lan_type","dst_lan_type","throughput_mbps","delay_avg_ms","packet_loss_percent","jitter_ms","udp_loss_percent","stress_throughput_mbps","stress_delay_avg_ms","stress_packet_loss_percent"])
    log(f"[REPORT SUMMARY] CSV saved: {path}"); return path


def generate_analysis_template():
    text = """PHÂN TÍCH KẾT QUẢ THỰC NGHIỆM MẠNG

1. Bảng thống kê hiệu năng mạng
Sử dụng REPORT_SUMMARY_performance_*.csv để trình bày Throughput, Delay, Packet loss và Jitter. Với Throughput, đối chiếu thêm performance_throughput_*.csv để xem duration, số luồng TCP song song, Mbps/Gbps và kết luận thông lượng. Với Jitter, đối chiếu thêm performance_jitter_udp_*.csv để xem băng thông UDP mục tiêu, throughput UDP thực tế, jitter, UDP loss và kết luận ổn định.

2. Đồ thị so sánh hiệu năng
- throughput_comparison_*.png: so sánh throughput giữa các chi nhánh.
- delay_packet_loss_*.png: so sánh độ trễ và packet loss.
- stress_packet_loss_*.png: thể hiện packet loss khi tải mạng tăng.

3. Phân tích ảnh hưởng của kiến trúc LAN
CN1 là mạng phẳng nên đơn giản và ít tầng xử lý. CN2 dùng kiến trúc 3 lớp với VLAN, phù hợp quản trị và mở rộng hơn nhưng có thêm trunk/inter-VLAN routing. CN3 dùng Leaf-Spine L3 với OSPF, có nhiều đường uplink và phù hợp đánh giá tính ổn định. Dùng cn3_ospf_check_*.csv để chứng minh OSPF nội bộ CN3 hoạt động.

4. Đánh giá hoạt động MPLS
Dùng mpls_check_*.csv để kiểm tra OSPF/LDP/MPLS trên P/PE. Dùng mpls_traceroute_paths_*.csv và raw traceroute để phân tích đường đi của gói tin. Nếu traceroute không hiển thị trực tiếp MPLS label thì không kết luận MPLS lỗi, vì Linux/Mininet có thể không decode nhãn trong output traceroute. Bằng chứng chính là OSPF neighbor Full, LDP có neighbor và bảng MPLS có label trong mpls_check_*.csv. MPLS chuyển tiếp dựa trên label trong core, phù hợp mô hình Metro Ethernet/MPLS nhiều chi nhánh.
"""
    p = RESULT_DIR / f"REPORT_ANALYSIS_TEMPLATE_{now_tag()}.txt"
    p.write_text(text, encoding="utf-8")
    log(f"[REPORT TEMPLATE] saved: {p}")
    return p


def _labels(rows): return [f"{r['src']}→{r['dst']}" for r in rows]

def plot_throughput(rows):
    if plt is None or not rows: return
    fig, ax = plt.subplots(figsize=(11,5)); ax.bar(range(len(rows)), [float(r.get("throughput_mbps") or 0) for r in rows])
    ax.set_xticks(range(len(rows))); ax.set_xticklabels(_labels(rows), rotation=35, ha="right"); ax.set_ylabel("Throughput (Mbps)"); ax.set_title("Throughput comparison between branches"); fig.tight_layout()
    p = IMG_DIR / f"throughput_comparison_{now_tag()}.png"; fig.savefig(p, dpi=170); plt.close(fig); log(f"[PLOT] {p}")

def plot_delay_loss(rows):
    if plt is None or not rows: return
    x = list(range(len(rows))); fig, ax1 = plt.subplots(figsize=(11,5))
    ax1.bar(x, [float(r["delay_avg_ms"] or 0) for r in rows]); ax1.set_ylabel("Average Delay / RTT (ms)"); ax1.set_xticks(x); ax1.set_xticklabels(_labels(rows), rotation=35, ha="right"); ax1.set_title("Delay and Packet Loss comparison")
    ax2 = ax1.twinx(); ax2.plot(x, [float(r["loss_percent"] or 0) for r in rows], marker="o", linestyle="--"); ax2.set_ylabel("Packet Loss (%)")
    fig.tight_layout(); p = IMG_DIR / f"delay_packet_loss_{now_tag()}.png"; fig.savefig(p, dpi=170); plt.close(fig); log(f"[PLOT] {p}")

def plot_jitter(rows):
    if plt is None or not rows: return
    fig, ax = plt.subplots(figsize=(11,5)); ax.bar(range(len(rows)), [float(r["jitter_ms"] or 0) for r in rows])
    ax.set_xticks(range(len(rows))); ax.set_xticklabels(_labels(rows), rotation=35, ha="right"); ax.set_ylabel("Jitter (ms)"); ax.set_title("UDP Jitter comparison between branches"); fig.tight_layout()
    p = IMG_DIR / f"jitter_comparison_{now_tag()}.png"; fig.savefig(p, dpi=170); plt.close(fig); log(f"[PLOT] {p}")

def plot_stress(rows):
    if plt is None or not rows: return
    x = list(range(len(rows))); fig, ax1 = plt.subplots(figsize=(11,5))
    ax1.bar(x, [float(r["stress_throughput_mbps"] or 0) for r in rows]); ax1.set_ylabel("Stress Throughput (Mbps)"); ax1.set_xticks(x); ax1.set_xticklabels(_labels(rows), rotation=35, ha="right"); ax1.set_title("Packet Loss when network load increases")
    ax2 = ax1.twinx(); ax2.plot(x, [float(r["stress_loss_percent"] or 0) for r in rows], marker="o", linestyle="--"); ax2.set_ylabel("Packet Loss during stress (%)")
    fig.tight_layout(); p = IMG_DIR / f"stress_packet_loss_{now_tag()}.png"; fig.savefig(p, dpi=170); plt.close(fig); log(f"[PLOT] {p}")


def print_nodes():
    print("\nENDPOINT NODES - dùng để đo hiệu năng:")
    print("-" * 78)
    print(f"{'Node':10s} {'IP':18s} {'Branch':8s} {'LAN Type'}")
    print("-" * 78)

    for node, data in ENDPOINTS.items():
        print(f"{node:10s} {data['ip']:18s} {data['branch']:8s} {data['lan_type']}")

    print("-" * 78)

    print("\nCN1 - Flat Network:")
    print("  Routers : ce1")
    print("  Switches: sw1, sw2")
    print("  Hosts   : host1, host2, host3, host4")

    print("\nCN2 - 3-layer Core/Distribution/Access:")
    print("  Routers : ce2")
    print("  Core    : core1, core2")
    print("  Dist    : dist1, dist2")
    print("  Access  : acc1, acc2, acc3")
    print("  Hosts   : admin1, admin2, lab1, lab2, guest1, guest2")

    print("\nCN3 - L3 Spine/Leaf:")
    print("  Routers : ce3")
    print("  Spine   : spine1, spine2")
    print("  Leaf    : leaf1, leaf2, leaf3, leaf4")
    print("  Servers : web1, web2, dns1, dns2, db1, db2")

    print("\nBackbone MPLS:")
    print("  P routers : p1, p2, p3, p4")
    print("  PE routers: pe1, pe2, pe3")
    print("  CE routers: ce1, ce2, ce3")

    print("\nFRR Pathspace:")
    print("  p1=pa, p2=pb, p3=pc, p4=pd")
    print("  pe1=pea, pe2=peb, pe3=pec")
    print("  ce3=ce3cn3")
    print("  spine1=s31, spine2=s32")
    print("  leaf1=l31, leaf2=l32, leaf3=l33, leaf4=l34")

    print()

def pair_from_args(args):
    return [(args.src, args.dst, f"{args.src}->{args.dst}")] if getattr(args,"src",None) and getattr(args,"dst",None) else COMPARISON_PAIRS


def run_all(args):
    check_nodes(sorted(set(ENDPOINTS) | set(BACKBONE_ROUTERS) | set(CN3_OSPF_ROUTERS)))
    log("[ALL] Running ping/delay/loss suite..."); ping_rows = run_ping_suite(COMPARISON_PAIRS, count=20)
    log("[ALL] Running throughput suite..."); thr_rows = run_throughput_suite(COMPARISON_PAIRS, duration=args.duration, parallel=args.parallel)
    log("[ALL] Running jitter suite..."); jit_rows = run_jitter_suite(COMPARISON_PAIRS, duration=args.duration, bandwidth=args.udp_bandwidth)
    log("[ALL] Running stress suite..."); stress_rows = run_stress_suite(COMPARISON_PAIRS, duration=args.stress_duration, parallel=args.stress_parallel)
    log("[ALL] Running traceroute/MPLS path suite..."); run_traceroute_suite(COMPARISON_PAIRS)
    log("[ALL] Running MPLS/OSPF/LDP check..."); mpls_check()
    log("[ALL] Running CN3 OSPF check..."); cn3_ospf_check()
    run_report_summary(ping_rows, thr_rows, jit_rows, stress_rows); generate_analysis_template()


def build_parser():
    p = argparse.ArgumentParser(description="Metro Ethernet/MPLS performance tool with CLI and GUI.")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("gui", help="Open Tkinter GUI"); sub.add_parser("nodes", help="List endpoint nodes and IP addresses")
    pp = sub.add_parser("ping", help="Measure delay and packet loss using ping"); pp.add_argument("--src"); pp.add_argument("--dst"); pp.add_argument("--count", type=int, default=20)
    pt = sub.add_parser("throughput", help="Measure TCP throughput using iperf"); pt.add_argument("--src"); pt.add_argument("--dst"); pt.add_argument("--duration", type=int, default=10); pt.add_argument("--parallel", type=int, default=1)
    pj = sub.add_parser("jitter", help="Measure UDP jitter/loss using iperf"); pj.add_argument("--src"); pj.add_argument("--dst"); pj.add_argument("--duration", type=int, default=10); pj.add_argument("--bandwidth", default="20M")
    ps = sub.add_parser("stress", help="Run stress test and measure loss under load"); ps.add_argument("--src"); ps.add_argument("--dst"); ps.add_argument("--duration", type=int, default=20); ps.add_argument("--parallel", type=int, default=8)
    pr = sub.add_parser("traceroute", help="Run traceroute path checks"); pr.add_argument("--src"); pr.add_argument("--dst")
    sub.add_parser("mpls", help="Check OSPF/LDP/MPLS status on backbone routers"); sub.add_parser("cn3ospf", help="Check OSPF status on CN3 spine/leaf routers")
    pa = sub.add_parser("all", help="Run all required measurements and generate CSV/PNG/report template")
    pa.add_argument("--duration", type=int, default=10); pa.add_argument("--stress-duration", type=int, default=20); pa.add_argument("--parallel", type=int, default=4); pa.add_argument("--stress-parallel", type=int, default=8); pa.add_argument("--udp-bandwidth", default="20M")
    return p


def cli_main(argv=None):
    args = build_parser().parse_args(argv)
    if not args.cmd or args.cmd == "gui": return launch_gui()
    require_root()
    if args.cmd == "nodes": print_nodes(); return
    if args.cmd in ["ping","throughput","jitter","stress","traceroute"]:
        pairs = pair_from_args(args); check_nodes(sorted({n for s,d,_ in pairs for n in (s,d)}))
    if args.cmd == "ping": run_ping_suite(pairs, count=args.count)
    elif args.cmd == "throughput": run_throughput_suite(pairs, duration=args.duration, parallel=args.parallel)
    elif args.cmd == "jitter": run_jitter_suite(pairs, duration=args.duration, bandwidth=args.bandwidth)
    elif args.cmd == "stress": run_stress_suite(pairs, duration=args.duration, parallel=args.parallel)
    elif args.cmd == "traceroute": run_traceroute_suite(pairs)
    elif args.cmd == "mpls": check_nodes(BACKBONE_ROUTERS); mpls_check()
    elif args.cmd == "cn3ospf": check_nodes(CN3_OSPF_ROUTERS); cn3_ospf_check()
    elif args.cmd == "all": run_all(args)
    log(f"Hoàn tất. Kết quả nằm trong thư mục: {RESULT_DIR}")


# GUI
GUI_ENDPOINTS = {n: f"{d['branch']} - {d['lan_type']} - {d['ip']}" for n,d in ENDPOINTS.items()}
DEFAULT_PAIRS = {"Flat -> 3-layer": ("host1","admin1"), "Flat -> Leaf-Spine": ("host1","web1"), "3-layer -> Leaf-Spine": ("admin1","web1"), "CN1 internal": ("host1","host2"), "CN2 internal": ("admin1","admin2"), "CN3 WEB internal": ("web1","web2"), "CN3 WEB -> DNS": ("web1","dns1"), "CN3 WEB -> DB": ("web1","db1")}

class MetroMPLSGUI(tk.Tk if tk else object):
    def __init__(self):
        if tk is None: raise RuntimeError("Tkinter không khả dụng.")
        super().__init__(); self.title("Metro Ethernet/MPLS - Performance Tool"); self.geometry("1220x780"); self.minsize(1080,700)
        self.proc = None; self.output_queue = queue.Queue(); self.test_type = tk.StringVar(value="ping"); self.pair_choice = tk.StringVar(value="Flat -> Leaf-Spine"); self.custom_pair = tk.BooleanVar(value=False)
        self.src_node = tk.StringVar(value="host1"); self.dst_node = tk.StringVar(value="web1"); self.count = tk.StringVar(value="20"); self.duration = tk.StringVar(value="10"); self.parallel = tk.StringVar(value="4"); self.stress_duration = tk.StringVar(value="20"); self.stress_parallel = tk.StringVar(value="8"); self.udp_bandwidth = tk.StringVar(value="20M"); self.status = tk.StringVar(value="Ready")
        self._build_ui(); self._poll_queue(); self.protocol("WM_DELETE_WINDOW", self.on_close)
    def _build_ui(self):
        self.columnconfigure(1, weight=1); self.rowconfigure(0, weight=1); left = ttk.Frame(self, padding=12); left.grid(row=0,column=0,sticky="nsw"); right = ttk.Frame(self, padding=(0,12,12,12)); right.grid(row=0,column=1,sticky="nsew"); right.rowconfigure(1, weight=1); right.columnconfigure(0, weight=1); self._left(left); self._right(right)
    def _left(self, parent):
        ttk.Label(parent, text="Metro Ethernet/MPLS Tool", font=("Arial",16,"bold")).grid(row=0,column=0,sticky="w",pady=(0,8)); ttk.Label(parent, text="Giao diện tích hợp trong tool.py để đo Throughput, Delay, Packet loss, Jitter, Stress, MPLS và CN3 OSPF.", wraplength=360).grid(row=1,column=0,sticky="w",pady=(0,10))
        if not is_root(): ttk.Label(parent, text="⚠ Nên chạy bằng: sudo python3 tool.py", foreground="red").grid(row=2,column=0,sticky="w",pady=(0,10))
        test_box = ttk.LabelFrame(parent, text="1. Loại kiểm thử", padding=10); test_box.grid(row=3,column=0,sticky="ew",pady=(0,10))
        tests = [("Ping - Delay/Loss","ping"),("Throughput - TCP iperf","throughput"),("Jitter - UDP iperf","jitter"),("Stress - Loss khi tải tăng","stress"),("Traceroute - Đường đi","traceroute"),("MPLS/OSPF/LDP Check","mpls"),("CN3 OSPF Check","cn3ospf"),("Run All - CSV/PNG đầy đủ","all"),("List Nodes","nodes")]
        for i,(text,val) in enumerate(tests): ttk.Radiobutton(test_box,text=text,value=val,variable=self.test_type,command=self._update_state).grid(row=i,column=0,sticky="w",pady=2)
        pair_box = ttk.LabelFrame(parent, text="2. Cặp kiểm thử", padding=10); pair_box.grid(row=4,column=0,sticky="ew",pady=(0,10)); pair_box.columnconfigure(1, weight=1)
        ttk.Checkbutton(pair_box,text="Tự chọn source/destination",variable=self.custom_pair,command=self._update_state).grid(row=0,column=0,columnspan=2,sticky="w",pady=(0,6))
        ttk.Label(pair_box,text="Cặp mẫu:").grid(row=1,column=0,sticky="w"); self.pair_combo = ttk.Combobox(pair_box,textvariable=self.pair_choice,values=list(DEFAULT_PAIRS.keys()),state="readonly",width=30); self.pair_combo.grid(row=1,column=1,sticky="ew",pady=3); self.pair_combo.bind("<<ComboboxSelected>>", self._on_pair)
        nodes = list(ENDPOINTS.keys()); ttk.Label(pair_box,text="Source:").grid(row=2,column=0,sticky="w"); self.src_combo = ttk.Combobox(pair_box,textvariable=self.src_node,values=nodes,state="readonly",width=30); self.src_combo.grid(row=2,column=1,sticky="ew",pady=3); ttk.Label(pair_box,text="Destination:").grid(row=3,column=0,sticky="w"); self.dst_combo = ttk.Combobox(pair_box,textvariable=self.dst_node,values=nodes,state="readonly",width=30); self.dst_combo.grid(row=3,column=1,sticky="ew",pady=3)
        param_box = ttk.LabelFrame(parent,text="3. Tham số",padding=10); param_box.grid(row=5,column=0,sticky="ew",pady=(0,10)); param_box.columnconfigure(1, weight=1)
        for r,(lab,var) in enumerate([("Ping count:",self.count),("Duration:",self.duration),("Parallel:",self.parallel),("Stress duration:",self.stress_duration),("Stress parallel:",self.stress_parallel),("UDP bandwidth:",self.udp_bandwidth)]): ttk.Label(param_box,text=lab).grid(row=r,column=0,sticky="w",pady=3); ttk.Entry(param_box,textvariable=var,width=18).grid(row=r,column=1,sticky="ew",pady=3)
        run_box = ttk.LabelFrame(parent,text="4. Điều khiển",padding=10); run_box.grid(row=6,column=0,sticky="ew",pady=(0,10)); run_box.columnconfigure(0,weight=1); run_box.columnconfigure(1,weight=1)
        self.run_button = ttk.Button(run_box,text="Run Test",command=self.run_test); self.run_button.grid(row=0,column=0,sticky="ew",padx=(0,4),pady=3); self.stop_button = ttk.Button(run_box,text="Stop",command=self.stop_test,state="disabled"); self.stop_button.grid(row=0,column=1,sticky="ew",padx=(4,0),pady=3); ttk.Button(run_box,text="Clear Log",command=self.clear_log).grid(row=1,column=0,sticky="ew",padx=(0,4),pady=3); ttk.Button(run_box,text="Open Results",command=lambda: open_folder(RESULT_DIR)).grid(row=1,column=1,sticky="ew",padx=(4,0),pady=3)
        folder_box = ttk.LabelFrame(parent,text="5. Thư mục kết quả",padding=10); folder_box.grid(row=7,column=0,sticky="ew"); ttk.Button(folder_box,text="CSV",command=lambda: open_folder(CSV_DIR)).grid(row=0,column=0,sticky="ew",padx=3,pady=3); ttk.Button(folder_box,text="Images",command=lambda: open_folder(IMG_DIR)).grid(row=0,column=1,sticky="ew",padx=3,pady=3); ttk.Button(folder_box,text="Raw Logs",command=lambda: open_folder(RAW_DIR)).grid(row=1,column=0,sticky="ew",padx=3,pady=3); ttk.Button(folder_box,text="Report",command=lambda: open_folder(RESULT_DIR)).grid(row=1,column=1,sticky="ew",padx=3,pady=3); self._update_state()
    def _right(self, parent):
        endpoint_box = ttk.LabelFrame(parent,text="Endpoint/IP Plan",padding=8); endpoint_box.grid(row=0,column=0,sticky="ew",pady=(0,8)); endpoint_box.columnconfigure(0,weight=1); endpoint = tk.Text(endpoint_box,height=8,wrap="none"); endpoint.grid(row=0,column=0,sticky="ew"); endpoint.insert("end", "\n".join([f"{n:8s} | {d}" for n,d in GUI_ENDPOINTS.items()] + ["", "Backbone: " + ", ".join(BACKBONE_ROUTERS), "CN3 OSPF: " + ", ".join(CN3_OSPF_ROUTERS)])); endpoint.configure(state="disabled")
        log_box = ttk.LabelFrame(parent,text="Runtime Log",padding=8); log_box.grid(row=1,column=0,sticky="nsew"); log_box.rowconfigure(0,weight=1); log_box.columnconfigure(0,weight=1); self.log_text = tk.Text(log_box,wrap="word"); self.log_text.grid(row=0,column=0,sticky="nsew"); scrollbar = ttk.Scrollbar(log_box,orient="vertical",command=self.log_text.yview); scrollbar.grid(row=0,column=1,sticky="ns"); self.log_text.configure(yscrollcommand=scrollbar.set); ttk.Label(parent,textvariable=self.status).grid(row=2,column=0,sticky="w",pady=(6,0))
    def _on_pair(self, _event=None):
        if not self.custom_pair.get(): src,dst = DEFAULT_PAIRS[self.pair_choice.get()]; self.src_node.set(src); self.dst_node.set(dst)
    def _update_state(self):
        pair_test = self.test_type.get() in {"ping","throughput","jitter","stress","traceroute"}; custom = self.custom_pair.get(); self.pair_combo.configure(state="readonly" if pair_test and not custom else "disabled"); self.src_combo.configure(state="readonly" if pair_test and custom else "disabled"); self.dst_combo.configure(state="readonly" if pair_test and custom else "disabled");
        if pair_test and not custom: self._on_pair()
    def _build_cmd(self):
        base = [sys.executable or "python3", str(Path(__file__).resolve())]; t = self.test_type.get()
        if t in {"nodes","mpls","cn3ospf"}: return base + [t]
        if t == "all": return base + ["all","--duration",self.duration.get(),"--parallel",self.parallel.get(),"--stress-duration",self.stress_duration.get(),"--stress-parallel",self.stress_parallel.get(),"--udp-bandwidth",self.udp_bandwidth.get()]
        src,dst = self.src_node.get(), self.dst_node.get()
        if t == "ping": return base + ["ping","--src",src,"--dst",dst,"--count",self.count.get()]
        if t == "throughput": return base + ["throughput","--src",src,"--dst",dst,"--duration",self.duration.get(),"--parallel",self.parallel.get()]
        if t == "jitter": return base + ["jitter","--src",src,"--dst",dst,"--duration",self.duration.get(),"--bandwidth",self.udp_bandwidth.get()]
        if t == "stress": return base + ["stress","--src",src,"--dst",dst,"--duration",self.stress_duration.get(),"--parallel",self.stress_parallel.get()]
        if t == "traceroute": return base + ["traceroute","--src",src,"--dst",dst]
        raise ValueError(f"Unknown test type: {t}")
    def run_test(self):
        if self.proc and self.proc.poll() is None: messagebox.showwarning("Đang chạy", "Một test đang chạy. Hãy bấm Stop trước."); return
        try: cmd = self._build_cmd()
        except Exception as exc: messagebox.showerror("Command error", str(exc)); return
        self._append("\n" + "="*96 + "\nRUN: " + " ".join(cmd) + "\n" + "="*96 + "\n\n"); self.status.set("Running..."); self.run_button.configure(state="disabled"); self.stop_button.configure(state="normal")
        env = os.environ.copy(); env["PYTHONUNBUFFERED"] = "1"
        try: self.proc = subprocess.Popen(cmd,cwd=str(BASE_DIR),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1,env=env)
        except Exception as exc: self.status.set("Failed"); self.run_button.configure(state="normal"); self.stop_button.configure(state="disabled"); messagebox.showerror("Run error", str(exc)); return
        threading.Thread(target=self._reader, daemon=True).start()
    def _reader(self):
        if not self.proc or not self.proc.stdout: return
        for line in self.proc.stdout: self.output_queue.put(line)
        rc = self.proc.wait(); self.output_queue.put(f"\n[PROCESS EXITED] return_code={rc}\n"); self.output_queue.put("__DONE__")
    def stop_test(self):
        if self.proc and self.proc.poll() is None:
            self._append("\n[STOP] Terminating process...\n"); self.proc.terminate(); time.sleep(1)
            if self.proc.poll() is None: self.proc.kill()
        self.status.set("Stopped"); self.run_button.configure(state="normal"); self.stop_button.configure(state="disabled")
    def _poll_queue(self):
        try:
            while True:
                item = self.output_queue.get_nowait()
                if item == "__DONE__": self.status.set("Done"); self.run_button.configure(state="normal"); self.stop_button.configure(state="disabled")
                else: self._append(item)
        except queue.Empty: pass
        self.after(100, self._poll_queue)
    def _append(self, text): self.log_text.insert("end", text); self.log_text.see("end")
    def clear_log(self): self.log_text.delete("1.0", "end")
    def on_close(self):
        if self.proc and self.proc.poll() is None:
            if not messagebox.askyesno("Thoát", "Test đang chạy. Dừng và thoát không?"): return
            self.stop_test()
        self.destroy()


def open_folder(path: Path):
    path.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform.startswith("linux"): subprocess.Popen(["xdg-open", str(path)])
        elif sys.platform == "darwin": subprocess.Popen(["open", str(path)])
        elif os.name == "nt": os.startfile(str(path))
    except Exception as exc:
        if messagebox: messagebox.showerror("Open folder error", str(exc))
        else: print(f"Open folder error: {exc}")


def launch_gui():
    if tk is None:
        print("Tkinter không khả dụng. Hãy chạy CLI, ví dụ: sudo python3 tool.py all")
        return 1
    app = MetroMPLSGUI(); app.mainloop(); return 0


if __name__ == "__main__":
    cli_main()
