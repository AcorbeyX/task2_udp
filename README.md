# task2_udp
1. 运行环境
   - Python 3.6 或更高版本
   - 操作系统：Windows / Linux

2. 文件说明
   - udpclient.py   : 客户端程序（运行在 Host OS）
   - udpserver.py   : 服务端程序（运行在 Guest OS）
   - readme.txt     : 本说明文件

3. 启动服务端
   - python udpserver.py <port>
   - 例如：python udpserver.py 8888
   - 成功启动后显示：Server listening on UDP port 8888

4. 启动客户端
   - python udpclient.py <serverIP> <serverPort>
   - 例如：python udpclient.py 192.168.30.20 8888

5. 运行过程
   - 客户端发送 SYN 报文（包含 StudentID 字段）请求连接。
   - 服务端验证 StudentID，若合法则回复 SYN-ACK，建立连接。
   - 客户端生成 30 个数据包（每个包大小 40~80 字节随机），使用 GBN 滑动窗口（400 字节）发送。
   - 服务端以 10% 的概率随机丢弃 DATA 包，模拟丢包；对收到的包进行累积确认。
   - 客户端动态计算超时时间（平均 RTT × 5，下限 200ms），超时则重传所有未确认包。
   - 传输结束后，客户端打印统计信息（丢包率、RTT 最大/最小/平均/标准差），并生成日志文件。

6. 日志文件
   - 客户端日志：run_log.txt
   - 服务端日志：run_log.txt

7. Wireshark 抓包
   - 过滤器：udp.port == 8888
   - 观察 UDP 负载中的自定义协议首部（19 字节）：Type, Flags, StudentID, Seq, Ack, Length, Magic, Timestamp
