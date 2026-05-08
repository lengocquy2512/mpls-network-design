# Metro Ethernet/MPLS Multi-Branch Network Simulation

## 1. Giới thiệu

Đây là project mô phỏng mô hình mạng **Metro Ethernet/MPLS** dùng để kết nối nhiều chi nhánh doanh nghiệp thông qua backbone của nhà cung cấp dịch vụ. Mô hình được triển khai trên **Mininet**, sử dụng **Linux Router**, **Open vSwitch** và **FRRouting (FRR)** để cấu hình định tuyến, OSPF, LDP và MPLS.

Project tập trung vào việc:

- Thiết kế mô hình mạng đa chi nhánh.
- Triển khai backbone MPLS với các router P, PE và CE.
- Mô phỏng ba kiến trúc LAN khác nhau tại ba chi nhánh.
- Kiểm tra kết nối nội bộ và liên chi nhánh.
- Đánh giá hiệu năng mạng qua Throughput, Delay, Packet Loss, Jitter và Stress Test.
- Tự động hóa kiểm thử bằng công cụ `tool.py`.

---

## 2. Mô hình mạng

Hệ thống gồm 3 phần chính:

### 2.1 Backbone MPLS

Backbone đóng vai trò là mạng lõi của nhà cung cấp dịch vụ, gồm:

- Router P: `p1`, `p2`, `p3`, `p4`
- Router PE: `pe1`, `pe2`, `pe3`
- Router CE: `ce1`, `ce2`, `ce3`

Backbone sử dụng:

- OSPF để định tuyến nền.
- LDP để phân phối nhãn MPLS.
- MPLS để chuyển tiếp gói tin dựa trên nhãn.

### 2.2 Chi nhánh 1 - Flat Network

Chi nhánh 1 sử dụng mô hình mạng phẳng.

Thiết bị gồm:

- Router CE: `ce1`
- Switch: `sw1`, `sw2`
- Host: `host1`, `host2`, `host3`, `host4`

Dải mạng:

```text
172.16.10.0/24
Gateway: 172.16.10.254
```

### 2.3 Chi nhánh 2 - Core--Distribution--Access

Chi nhánh 2 sử dụng mô hình mạng 3 lớp.

Thiết bị gồm:

- Router CE: `ce2`
- Core switch: `core1`, `core2`
- Distribution switch: `dist1`, `dist2`
- Access switch: `acc1`, `acc2`, `acc3`
- Host: `admin1`, `admin2`, `lab1`, `lab2`, `guest1`, `guest2`

Các VLAN chính:

```text
VLAN 20 - ADMIN: 172.16.20.0/24
VLAN 30 - LAB  : 172.16.30.0/24
VLAN 40 - GUEST: 172.16.40.0/24
```

### 2.4 Chi nhánh 3 - Leaf--Spine

Chi nhánh 3 sử dụng mô hình hai lớp Leaf--Spine, trong đó các node Leaf và Spine hoạt động ở lớp 3 và chạy OSPF nội bộ.

Thiết bị gồm:

- Router CE: `ce3`
- Spine router: `spine1`, `spine2`
- Leaf router: `leaf1`, `leaf2`, `leaf3`, `leaf4`
- Server/Host: `web1`, `web2`, `dns1`, `dns2`, `db1`, `db2`

Các dải mạng dịch vụ:

```text
WEB: 172.16.100.0/24
DNS: 172.16.110.0/24
DB : 172.16.120.0/24
```

---

## 3. Cấu trúc file

```text
.
├── topology.py
├── config_cn1.py
├── config_cn2.py
├── config_cn3_ospf.py
├── config_backbone.py
├── tool.py
├── results/
│   ├── csv/
│   ├── images/
│   └── raw/
└── README.md
```

| File | Mô tả |
|---|---|
| `topology.py` | Tạo topology vật lý trên Mininet |
| `config_cn1.py` | Cấu hình mạng phẳng cho chi nhánh 1 |
| `config_cn2.py` | Cấu hình VLAN, trunk, access port và gateway cho chi nhánh 2 |
| `config_cn3_ospf.py` | Cấu hình Leaf--Spine và OSPF nội bộ cho chi nhánh 3 |
| `config_backbone.py` | Cấu hình backbone MPLS, OSPF, LDP, MPLS cho P/PE/CE |
| `tool.py` | Công cụ GUI/CLI để kiểm thử, đo hiệu năng và xuất kết quả |
| `results/csv/` | Lưu kết quả đo dạng CSV |
| `results/images/` | Lưu biểu đồ PNG |
| `results/raw/` | Lưu raw log từ các lệnh kiểm thử |

---

## 4. Yêu cầu môi trường

Project cần chạy trên Linux, khuyến nghị Ubuntu.

Các công cụ cần có:

- Python 3
- Mininet
- Open vSwitch
- FRRouting
- iperf
- traceroute
- tcpdump
- matplotlib
- pandas

Cài đặt các gói cơ bản:

```bash
sudo apt update
sudo apt install -y mininet openvswitch-switch frr frr-pythontools iperf iperf3 traceroute tcpdump python3 python3-pip
pip3 install matplotlib pandas
```

Kiểm tra Mininet:

```bash
sudo mn --test pingall
```

---

## 5. Cách chạy topology

Chạy project bằng quyền root:

```bash
sudo python3 topology.py
```

Sau khi chạy, chương trình sẽ:

1. Khởi tạo topology vật lý.
2. Chạy cấu hình cho chi nhánh 1.
3. Chạy cấu hình cho chi nhánh 2.
4. Chạy cấu hình cho chi nhánh 3.
5. Chạy cấu hình backbone MPLS.
6. Mở Mininet CLI để kiểm thử.

---

## 6. Một số lệnh kiểm tra trong Mininet

### 6.1 Kiểm tra topology

```bash
links
net
nodes
```

### 6.2 Kiểm tra kết nối nội bộ

Chi nhánh 1:

```bash
host1 ping -c 4 172.16.10.12
```

Chi nhánh 2:

```bash
admin1 ping -c 4 172.16.20.12
```

Chi nhánh 3:

```bash
web1 ping -c 4 172.16.100.12
web1 ping -c 4 172.16.110.21
```

### 6.3 Kiểm tra kết nối liên chi nhánh

```bash
host1 ping -c 4 172.16.20.11
host1 ping -c 4 172.16.100.11
admin1 ping -c 4 172.16.120.31
web1 ping -c 4 172.16.10.11
```

### 6.4 Kiểm tra OSPF backbone

```bash
pe1 vtysh -N pea -c "show ip ospf neighbor"
p1 vtysh -N pa -c "show ip ospf neighbor"
```

### 6.5 Kiểm tra LDP/MPLS

```bash
pe1 vtysh -N pea -c "show mpls ldp neighbor"
p1 vtysh -N pa -c "show mpls ldp neighbor"

pe1 vtysh -N pea -c "show mpls ldp binding"
p1 ip -f mpls route show
pe1 ip -f mpls route show
```

### 6.6 Kiểm tra OSPF nội bộ chi nhánh 3

```bash
spine1 vtysh -N s31 -c "show ip ospf neighbor"
spine2 vtysh -N s32 -c "show ip ospf neighbor"
leaf2 vtysh -N l32 -c "show ip route ospf"
```

---

## 7. Sử dụng công cụ kiểm thử `tool.py`

Công cụ `tool.py` hỗ trợ kiểm thử bằng giao diện GUI hoặc CLI.

### 7.1 Chạy giao diện GUI

```bash
sudo python3 tool.py
```

Giao diện hỗ trợ các chức năng:

- Ping - Delay/Loss
- Throughput - TCP iperf
- Jitter - UDP iperf
- Stress - Loss khi tải tăng
- Traceroute - Đường đi
- MPLS/OSPF/LDP Check
- CN3 OSPF Check
- Run All - CSV/PNG đầy đủ
- List Nodes

### 7.2 Liệt kê endpoint

```bash
sudo python3 tool.py nodes
```

### 7.3 Kiểm tra ping

```bash
sudo python3 tool.py ping --src host1 --dst admin1 --count 20
```

### 7.4 Đo throughput

```bash
sudo python3 tool.py throughput --src host1 --dst admin1 --duration 10 --parallel 4
```

### 7.5 Đo jitter UDP

```bash
sudo python3 tool.py jitter --src host1 --dst admin1 --duration 10 --bandwidth 20M
```

### 7.6 Stress test

```bash
sudo python3 tool.py stress --src host1 --dst admin1 --duration 20 --parallel 8
```

### 7.7 Traceroute

```bash
sudo python3 tool.py traceroute --src host1 --dst web1
```

### 7.8 Kiểm tra MPLS/OSPF/LDP

```bash
sudo python3 tool.py mpls
```

### 7.9 Kiểm tra OSPF nội bộ CN3

```bash
sudo python3 tool.py cn3ospf
```

---

## 8. Các cặp kiểm thử chính

Các cặp endpoint đại diện cho ba kiến trúc LAN:

| Cặp kiểm thử | Ý nghĩa |
|---|---|
| `host1 -> admin1` | Flat Network sang 3-layer Network |
| `host1 -> web1` | Flat Network sang Leaf--Spine |
| `admin1 -> web1` | 3-layer Network sang Leaf--Spine |

Các chỉ số được đo:

- Throughput
- Delay
- Packet Loss
- Jitter
- Stress Throughput
- Stress Packet Loss

---

## 9. Kết quả đầu ra

Sau khi chạy kiểm thử, kết quả được lưu trong thư mục `results`.

```text
results/
├── csv/
│   ├── performance_ping_delay_loss_*.csv
│   ├── performance_throughput_*.csv
│   ├── performance_jitter_udp_*.csv
│   ├── performance_stress_loss_*.csv
│   ├── mpls_check_*.csv
│   ├── cn3_ospf_check_*.csv
│   └── REPORT_SUMMARY_performance_*.csv
├── images/
│   ├── throughput_comparison_*.png
│   ├── delay_packet_loss_*.png
│   ├── jitter_comparison_*.png
│   └── stress_packet_loss_*.png
└── raw/
    └── *.txt
```

---

## 10. Ghi chú kỹ thuật

- `topology.py` chỉ tạo node và link vật lý.
- Không nên tự ý đổi thứ tự `addLink()` nếu chưa sửa lại interface trong các file cấu hình.
- IP, VLAN, OSPF, LDP và MPLS được cấu hình trong các file riêng.
- `config_backbone.py` chịu trách nhiệm cấu hình backbone MPLS.
- `config_cn3_ospf.py` chịu trách nhiệm cấu hình OSPF nội bộ chi nhánh 3.
- `tool.py` dùng để kiểm thử và thu thập số liệu phục vụ báo cáo.

---

## 11. Tác giả

```text
Sinh viên thực hiện: Lê Ngọc Quy
Môn học: Thiết kế mạng
Chuyên ngành: Mạng máy tính và Truyền thông dữ liệu
Năm: 2026
```

---

## 12. Kết luận

Project đã xây dựng được mô hình mạng Metro Ethernet/MPLS kết nối đa chi nhánh doanh nghiệp trên Mininet. Mô hình đáp ứng các yêu cầu chính gồm: triển khai ba kiến trúc LAN khác nhau, xây dựng backbone MPLS, kiểm tra OSPF/LDP/MPLS, đo hiệu năng mạng và xuất kết quả dưới dạng CSV/PNG. Đây là cơ sở để phân tích khả năng kết nối liên chi nhánh, đánh giá hiệu năng truyền dữ liệu và so sánh ảnh hưởng của các kiến trúc LAN nội bộ đến hệ thống mạng tổng thể.
