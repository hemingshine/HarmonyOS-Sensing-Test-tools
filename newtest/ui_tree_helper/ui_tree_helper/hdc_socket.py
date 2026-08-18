"""hdc 持久连接客户端 — 通过 TCP 直连 hdc server 绕过进程启动开销

hdc CLI 每条命令启动新进程，固有延迟 ~1.4s。
本模块直接通过 TCP 连接 hdc server (127.0.0.1:8710)，
将每条命令延迟降至设备端执行时间 (~0.01s~1.3s)。

协议格式 (从抓包逆向):
  握手: 双方互发 48 字节 (4字节长度44 + "OHOS HDC" + 8字节填充)
  命令: 4字节长度 + 命令字符串 + \\0
  响应: 4字节长度 + 输出数据

注意: hdc server 每条命令后关闭连接，需重新建立。
"""

from __future__ import annotations
import logging
import socket
import struct
from typing import Optional

logger = logging.getLogger(__name__)

HDC_SERVER_HOST = "127.0.0.1"
HDC_SERVER_PORT = 8710
HDC_HEADER_LEN = 44
HDC_MAGIC = b"OHOS HDC"


class HdcSocket:
    """hdc TCP 连接客户端

    用法:
        hdc = HdcSocket("FMR0223926019319")
        out = hdc.shell("echo ok")       # ~0.01s
        out = hdc.shell("aa dump -l")    # ~0.15s
    """

    def __init__(self, sn: str = "",
                 host: str = HDC_SERVER_HOST,
                 port: int = HDC_SERVER_PORT):
        self.sn = sn
        self._host = host
        self._port = port

    def shell(self, cmd: str, timeout: float = 15.0) -> str:
        """执行 shell 命令并返回输出。

        注意：hdc server 每条命令后关闭连接，因此每次新建连接+握手(~5ms)。
        比 subprocess(~1.4s) 快两个数量级，但非 0.001s。

        _send_command 内部处理 target 失败时自动重连，返回可用 socket。
        """
        sock = None
        try:
            sock = self._connect()
            sock = self._send_command(sock, cmd)
            return self._read_response(sock, timeout)
        except Exception as e:
            logger.warning(f"HdcSocket.shell 失败: {e}")
            return ""
        finally:
            if sock:
                try:
                    sock.close()
                except Exception:
                    pass

    def _connect(self) -> socket.socket:
        """建立 TCP 连接并完成握手"""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(10)
        sock.connect((self._host, self._port))

        # 接收 server hello (48 bytes: 4字节长度 + 44字节payload)
        server_hello = self._recv_exact(sock, 48)
        if not server_hello or HDC_MAGIC not in server_hello:
            sock.close()
            raise RuntimeError("hdc 握手失败: 未收到 OHOS HDC")

        # 发送 client hello (48 bytes)
        client_hello = bytearray(48)
        struct.pack_into(">I", client_hello, 0, HDC_HEADER_LEN)  # payload长度=44
        client_hello[4:4 + len(HDC_MAGIC)] = HDC_MAGIC           # "OHOS HDC"
        struct.pack_into(">I", client_hello, 12, 0x48)            # 协议标识
        client_hello[16:19] = b"any"                               # 连接标识
        sock.sendall(bytes(client_hello))

        return sock

    def _send_command(self, sock: socket.socket, cmd: str) -> socket.socket:
        """发送 shell 命令，带设备序列号路由。

        hdc 协议：server 每条命令后关闭连接。
        target {sn} 完成后必须重新建立连接再发 shell 命令。
        N12修正：某些 hdc 版本 target 命令导致连接重置，
        因此统一策略：先发 target（若需要），重建连接，再发 shell。
        返回实际使用的 socket。
        """
        if self.sn:
            try:
                target_payload = f"target {self.sn}\x00".encode("utf-8")
                target_header = struct.pack(">I", len(target_payload))
                sock.sendall(target_header + target_payload)
                # 读取 target 响应（丢弃）；server 随后关闭连接
                try:
                    self._read_response_raw(sock, timeout=3)
                except Exception:
                    pass
                sock.close()
                # target 完成后必须重建连接（server 已关闭旧连接）
                sock = self._connect()
            except Exception as e:
                # target 整体失败时重建连接，跳过 target 直接发 shell
                logger.debug(f"target 命令失败: {e}，跳过 target")
                try:
                    sock.close()
                except Exception:
                    pass
                sock = self._connect()
        payload = f'shell "{cmd}"\x00'.encode("utf-8")
        header = struct.pack(">I", len(payload))
        sock.sendall(header + payload)
        return sock

    def shell_raw(self, cmd: str, timeout: float = 15.0) -> bytes:
        """执行 shell 命令并返回原始二进制数据

        用于截图等需要传输二进制数据的场景。
        """
        sock = None
        try:
            sock = self._connect()
            sock = self._send_command(sock, cmd)
            return self._read_response_raw(sock, timeout)
        except Exception as e:
            logger.warning(f"HdcSocket.shell_raw 失败: {e}")
            return b""
        finally:
            if sock:
                sock.close()

    def _read_response(self, sock: socket.socket, timeout: float) -> str:
        """读取并解析文本响应"""
        raw = self._read_response_raw(sock, timeout)
        return raw.decode("utf-8", errors="replace")

    def _read_response_raw(self, sock: socket.socket, timeout: float) -> bytes:
        """读取原始二进制响应

        hdc协议: 连接关闭前可能收到多个 [4字节长度][payload] 块。
        """
        sock.settimeout(timeout)
        all_data = b""
        try:
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                all_data += chunk
        except socket.timeout:
            pass

        # 解析: 可能收到多个 length+payload 块
        result = b""
        offset = 0
        while offset + 4 <= len(all_data):
            length = struct.unpack(">I", all_data[offset:offset + 4])[0]
            offset += 4
            if offset + length > len(all_data):
                break
            result += all_data[offset:offset + length]
            offset += length

        return result

    @staticmethod
    def _recv_exact(sock: socket.socket, n: int) -> bytes:
        """精确接收 n 字节"""
        data = b""
        while len(data) < n:
            chunk = sock.recv(n - len(data))
            if not chunk:
                break
            data += chunk
        return data

    @staticmethod
    def is_available() -> bool:
        """检查 hdc server 是否可连接"""
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(2)
            sock.connect((HDC_SERVER_HOST, HDC_SERVER_PORT))
            sock.close()
            return True
        except Exception:
            return False
