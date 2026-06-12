#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import socket
import sys
import time
import random
import struct
import pandas as pd
from datetime import datetime

# ---------- 配置 ----------
TIMEOUT_INIT = 0.3          # 初始超时时间（秒）
WINDOW_SIZE = 400           # 发送窗口大小（字节）
MIN_DATA_LEN = 40
MAX_DATA_LEN = 80
TOTAL_PACKETS = 30          # 要发送的数据包个数（每个包长度随机）
STUDENT_ID_LAST4 = 2724     # 请修改为你的学号后4位
XOR_MASK = 0x5A3C
MAGIC = 3                   # magic无需多言！

log_file = None
rtt_list = []               # 存储RTT（毫秒）
send_times = {}             # {seq: send_time}
packet_data = {}            # {seq: data_bytes}
base = 0                    # 窗口基序号（字节序号）
next_seq = 0                # 下一个待发送的字节序号
sock = None
server_addr = None
total_bytes = 0             # 总数据字节数
packet_ranges = []          # 每个数据包的(起始字节, 结束字节, 数据内容)
total_sent = 0              # 总发送次数（包括重传）

def log_event(event, detail):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    log_file.write(f"[{timestamp}] {event} - {detail}\n")
    log_file.flush()

def send_packet(seq, data, is_retransmit=False):
    """发送一个数据包，seq为起始字节序号，is_retransmit指示是否重传"""
    global total_sent
    length = len(data)
    # 首部: Type(1) Flags(1) StudentID(2) Seq(4) Ack(4) Length(2) Magic(1) Timestamp(4) = 19字节
    # 客户端发送时Timestamp填0
    pkt = struct.pack('!BBHIIHBI', 3, 0, 0, seq, 0, length, MAGIC, 0) + data
    sock.sendto(pkt, server_addr)
    total_sent += 1
    if not is_retransmit:
        send_times[seq] = time.time()
    packet_data[seq] = data
    log_event("SEND" if not is_retransmit else "RETRANSMIT", 
              f"Seq={seq}, Len={length}, data={data[:20]!r}")
    # 找到对应的包编号并打印
    for idx, (s, e, _) in enumerate(packet_ranges):
        if s == seq:
            pkt_num = idx + 1
            if not is_retransmit:
                print(f"第{pkt_num}个包（第{s}~{e}字节）client端已发送")
            else:
                print(f"重传第{pkt_num}个包（第{s}~{e}字节）")
            break

def send_syn():
    student_id = (STUDENT_ID_LAST4 ^ XOR_MASK) & 0xFFFF
    # SYN报文首部: Type=1, 其他同, Timestamp=0
    syn_pkt = struct.pack('!BBHIIHBI', 1, 0, student_id, 0, 0, 0, MAGIC, 0)
    sock.sendto(syn_pkt, server_addr)
    log_event("SYN sent", f"StudentID_XOR={student_id}")

def receive_ack(timeout):
    """等待ACK，返回(ack_no, success, server_time_seconds)"""
    sock.settimeout(timeout)
    try:
        data, _ = sock.recvfrom(2048)
        if len(data) >= 19:   # 首部19字节
            # 解包: Type, Flags, _, Seq, Ack, Length, Magic, Timestamp
            type_val, flags, _, seq, ack, length, magic, ts = struct.unpack('!BBHIIHBI', data[:19])
            if type_val == 4 and magic == MAGIC:
                return ack, True, ts
    except socket.timeout:
        return None, False, None
    return None, False, None

def compute_timeout():
    """动态计算超时时间：取当前所有RTT样本平均值的5倍，确保不低于200ms"""
    if rtt_list:
        avg_rtt = sum(rtt_list) / len(rtt_list)       # 单位毫秒
        return max(0.2, avg_rtt * 5 / 1000.0)        # 转换为秒，下限0.2秒
    else:
        return TIMEOUT_INIT

def compute_stats_with_pandas(rtt_list):
    """使用pandas计算并打印统计信息"""
    if not rtt_list:
        print("没有RTT数据")
        return
    df = pd.DataFrame(rtt_list, columns=['RTT_ms'])
    max_rtt = df['RTT_ms'].max()
    min_rtt = df['RTT_ms'].min()
    mean_rtt = df['RTT_ms'].mean()
    std_rtt = df['RTT_ms'].std()
    print(f"最大RTT: {max_rtt:.2f} ms")
    print(f"最小RTT: {min_rtt:.2f} ms")
    print(f"平均RTT: {mean_rtt:.2f} ms")
    print(f"标准差: {std_rtt:.2f} ms")
    log_event("STATS", f"MaxRTT={max_rtt:.2f}, MinRTT={min_rtt:.2f}, AvgRTT={mean_rtt:.2f}, Std={std_rtt:.2f}")

def main():
    if len(sys.argv) != 3:
        print("Usage: python udpclient.py <serverIP> <serverPort>")
        sys.exit(1)
    server_ip = sys.argv[1]
    server_port = int(sys.argv[2])

    global sock, server_addr, base, next_seq, log_file, total_bytes, packet_ranges, total_sent

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server_addr = (server_ip, server_port)

    log_file = open("run_log.txt", "w", encoding='utf-8')
    log_event("Client started", f"target={server_addr}")

    # ---------- 连接建立 ----------
    send_syn()
    try:
        sock.settimeout(2.0)
        data, _ = sock.recvfrom(1024)
        if len(data) >= 19:
            type_val, _, _, _, _, _, magic, ts = struct.unpack('!BBHIIHBI', data[:19])
            if type_val == 2 and magic == MAGIC:
                log_event("SYN-ACK received", "Connection established")
                print("连接建立成功")
            else:
                print("连接失败")
                sys.exit(1)
        else:
            print("连接失败：报文长度不足")
            sys.exit(1)
    except socket.timeout:
        print("连接超时")
        sys.exit(1)

    # ---------- 准备数据 ----------
    current_byte = 0
    for i in range(TOTAL_PACKETS):
        size = random.randint(MIN_DATA_LEN, MAX_DATA_LEN)
        prefix = f"PKT{i:02d}:"
        content = prefix + "z" * max(0, size - len(prefix))
        content = content[:size]
        data_bytes = content.encode()
        packet_ranges.append((current_byte, current_byte + len(data_bytes) - 1, data_bytes))
        current_byte += len(data_bytes)
    total_bytes = current_byte
    print(f"总数据量 {total_bytes} 字节，共 {TOTAL_PACKETS} 个数据包")

    # ---------- 发送窗口管理（GBN） ----------
    base = 0
    next_seq = 0
    timeout_interval = TIMEOUT_INIT
    timer_active = False
    timer_start = 0

    def start_timer():
        nonlocal timer_active, timer_start
        if not timer_active:
            timer_active = True
            timer_start = time.time()

    def stop_timer():
        nonlocal timer_active
        timer_active = False

    while base < total_bytes:
        timeout_interval = compute_timeout()
        # 发送窗口内所有未发送的包
        while next_seq < base + WINDOW_SIZE and next_seq < total_bytes:
            for s, e, data in packet_ranges:
                if s == next_seq:
                    send_packet(next_seq, data, is_retransmit=False)
                    next_seq = e + 1
                    break
        # 启动定时器
        if base < next_seq and not timer_active:
            start_timer()
        # 等待ACK或超时
        ack, ok, server_ts = receive_ack(timeout_interval)
        if ok:
            if ack > base:
                # 累积确认
                for seq in list(send_times.keys()):
                    if seq < ack:
                        if seq in send_times:
                            rtt_ms = (time.time() - send_times[seq]) * 1000
                            rtt_list.append(rtt_ms)
                            log_event("ACK received", f"Ack={ack}, RTT={rtt_ms:.2f}ms, ServerTime={server_ts}")
                            # 打印接收信息，并附带服务器时间
                            for idx, (s, e, _) in enumerate(packet_ranges):
                                if s == seq:
                                    server_time_str = datetime.fromtimestamp(server_ts).strftime("%H:%M:%S")
                                    print(f"第{idx+1}个包（第{s}~{e}字节）server端已经收到，RTT={rtt_ms:.2f}ms，服务器时间={server_time_str}")
                                    break
                            del send_times[seq]
                            del packet_data[seq]
                base = ack
                if base >= total_bytes:
                    stop_timer()
                    break
                if base < next_seq:
                    start_timer()
                else:
                    stop_timer()
        else:
            # 超时重传
            log_event("TIMEOUT", f"Timeout, retransmitting from base={base}")
            print(f"超时，重传从基序号{base}开始的所有未确认包")
            for seq in sorted(packet_data.keys()):
                if seq >= base:
                    for idx, (s, e, _) in enumerate(packet_ranges):
                        if s == seq:
                            break
                    send_packet(seq, packet_data[seq], is_retransmit=True)
            start_timer()

    # 发送FIN
    fin_pkt = struct.pack('!BBHIIHBI', 5, 0, 0, 0, 0, 0, MAGIC, 0)
    sock.sendto(fin_pkt, server_addr)
    log_event("FIN sent", "Connection closing")

    # ---------- 统计信息 ----------
    loss_rate = TOTAL_PACKETS / total_sent if total_sent > 0 else 0
    print("\n========== 统计信息 ==========")
    print(f"实际发送总次数: {total_sent}")
    print(f"成功收到ACK的包数: {len(rtt_list)}")
    print(f"丢包率: {loss_rate*100:.2f}%")
    compute_stats_with_pandas(rtt_list)
    log_event("LOSS_RATE", f"{loss_rate*100:.2f}% (sent={total_sent}, succ={len(rtt_list)})")

    sock.close()
    log_file.close()

if __name__ == "__main__":
    main()