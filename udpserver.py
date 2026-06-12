#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import socket
import sys
import random
import struct
import time
from datetime import datetime

LOSS_RATE = 0.1
STUDENT_ID_LAST4 = 2724   # 学号后4位
XOR_MASK = 0x5A3C
MAGIC = 3                 # magic无需多言！

log_file = None

def log_event(event, detail):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    log_file.write(f"[{timestamp}] {event} - {detail}\n")
    log_file.flush()

def get_timestamp():
    """返回当前Unix时间戳（整数秒），用于填入报文的Timestamp字段"""
    return int(time.time())

def main():
    if len(sys.argv) != 2:
        print("Usage: python udpserver.py <port>")
        sys.exit(1)
    port = int(sys.argv[1])

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(('0.0.0.0', port))
    print(f"Server listening on UDP port {port}")

    global log_file
    log_file = open("run_log.txt", "w", encoding='utf-8')
    log_event("Server started", f"port={port}")

    expected_seq = 0
    client_addr = None

    while True:
        try:
            data, addr = sock.recvfrom(2048)
            if client_addr is None:
                client_addr = addr
                print(f"New client from {addr}")

            if len(data) < 19:
                continue

            # 解包19字节首部
            type_val, flags, student_id, seq, ack, length, magic, ts = struct.unpack('!BBHIIHBI', data[:19])
            payload = data[19:19+length] if length else b''

            # 丢包模拟（仅DATA）
            if type_val == 3 and random.random() < LOSS_RATE:
                log_event("DROP", f"Seq={seq} from {addr}")
                print(f"Dropped packet Seq={seq}")
                continue

            if type_val == 1:  # SYN
                calc = student_id ^ XOR_MASK
                if 0 <= calc <= 9999:
                    log_event("SYN", f"Valid StudentID, calc={calc}")
                    print(f"SYN from {addr}, StudentID OK")
                    # 响应SYN-ACK，Timestamp填充当前服务器时间
                    resp = struct.pack('!BBHIIHBI', 2, 0, 0, 0, 0, 0, MAGIC, get_timestamp())
                    sock.sendto(resp, addr)
                    log_event("SYN-ACK sent", f"to {addr}")
                else:
                    log_event("SYN rejected", f"Invalid StudentID, calc={calc}")
                    print(f"Invalid StudentID from {addr}")
            elif type_val == 3:  # DATA
                log_event("DATA", f"Seq={seq}, Len={length}")
                if seq == expected_seq:
                    expected_seq += length
                    ack_msg = struct.pack('!BBHIIHBI', 4, 0, 0, 0, expected_seq, 0, MAGIC, get_timestamp())
                    sock.sendto(ack_msg, addr)
                    log_event("ACK sent", f"Ack={expected_seq}")
                    print(f"Received data Seq={seq}, ACK={expected_seq}")
                else:
                    ack_msg = struct.pack('!BBHIIHBI', 4, 0, 0, 0, expected_seq, 0, MAGIC, get_timestamp())
                    sock.sendto(ack_msg, addr)
                    log_event("ACK (dup) sent", f"Ack={expected_seq}")
                    print(f"Out-of-order Seq={seq}, expected {expected_seq}, dup ACK sent")
            elif type_val == 5:  # FIN
                log_event("FIN", "Connection closing")
                resp = struct.pack('!BBHIIHBI', 5, 0, 0, 0, 0, 0, MAGIC, get_timestamp())
                sock.sendto(resp, addr)
                break
        except KeyboardInterrupt:
            break

    sock.close()
    log_file.close()
    print("Server shutdown.")

if __name__ == "__main__":
    main()