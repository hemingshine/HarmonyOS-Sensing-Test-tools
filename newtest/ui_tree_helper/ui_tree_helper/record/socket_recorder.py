"""后台录制脚本v9：轻量记录 + 后台dump解耦

核心改进（相比v8）：
- quick_scan检测到指纹变化时，立即记录轻量跳转（texts + timestamp）
- full dump放到后台线程执行，不阻塞主轮询循环
- 每次指纹变化都独立记录，不再合并跳转
- 3秒dump不再导致中间页面丢失

使用：python -m ui_tree_helper.record socket <sn> <output.json> <app_name> <package_name> [poll_interval]
停止：创建 <output.json>.stop 文件
"""
import sys
import os
import time
import json
import socket
import re
import subprocess
import threading
import logging

from ..utils import safe_print, sanitize_text

from .snapshot import capture_ui_tree_via_hdc, compute_snapshot_diff, is_significant_transition, summarize_diff
from ..utils import get_foreground_package


class SocketRecorder:
    """基于hmdriver2 socket的极速UI录制器"""

    def __init__(self, sn: str, port: int = 10000):
        self.sn = sn
        self.port = port
        self.sock = None
        self.driver_ref = None
        self._req_id = 0
        self._lock = threading.Lock()

    def connect(self):
        """建立port forwarding + socket + Driver

        流程：
        1. 检查互斥（uiRecord运行时不可启动socket录制）
        2. 清理旧fport
        3. 启动设备端uitest daemon（确保8012端口有服务监听）
        4. 建立fport转发
        5. socket连接 + Driver.create

        互斥说明：
        - uitest uiRecord 与 uitest daemon 互斥
        - debug引擎使用uitest dumpLayout时与uiRecord互斥，但不与daemon互斥
        """
        # Step 0: 互斥检测
        from .process import is_uirecord_running
        if is_uirecord_running(self.sn):
            raise RuntimeError(
                "设备端uitest uiRecord正在运行，Socket录制与uiRecord互斥！\n"
                "请先停止录制：python -m ui_tree_helper.record clean -s " + self.sn
            )

        # Step 1: 清理旧fport
        subprocess.run(
            f'hdc -t {self.sn} fport rm tcp:{self.port} tcp:8012',
            shell=True, capture_output=True, text=True, timeout=5000
        )
        time.sleep(0.3)

        # Step 2: 启动设备端uitest daemon（hmdriver2的HmClient.start也会做这步）
        self._ensure_uitest_daemon()

        # Step 3: 建立fport转发
        r = subprocess.run(
            f'hdc -t {self.sn} fport tcp:{self.port} tcp:8012',
            shell=True, capture_output=True, text=True, timeout=10000
        )
        if r.returncode != 0:
            raise RuntimeError(f"fport tcp:{self.port} tcp:8012 失败: {r.stderr.strip() or r.stdout.strip()}")
        time.sleep(0.5)

        # Step 4: socket连接
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.settimeout(10)
        self.sock.connect(('127.0.0.1', self.port))

        resp = self._rpc('Driver.create', None, [])
        if 'result' not in resp:
            raise RuntimeError(f"Driver.create failed: {resp}")
        self.driver_ref = resp['result']

    def _ensure_uitest_daemon(self):
        """确保设备端uitest daemon已启动，8012端口有服务监听

        hmdriver2的_UITestService.init()会自动完成：
        1. push agent.so到设备
        2. kill残留uitest进程
        3. 启动 uitest start-daemon singleness
        """
        try:
            from hmdriver2._client import _UITestService
            from hmdriver2.hdc import HdcWrapper
            hdc = HdcWrapper(self.sn)
            svc = _UITestService(hdc)
            svc.init()
            return
        except ImportError:
            pass
        except Exception as e:
            logging.warning(f"_UITestService.init() 失败: {e}, 尝试手动启动")

        # 降级：手动启动uitest daemon
        # Kill残留进程
        subprocess.run(
            f'hdc -t {self.sn} shell "ps -ef | grep uitest | grep -v grep | awk \'{{print $2}}\' | xargs kill 2>/dev/null"',
            shell=True, capture_output=True, text=True, timeout=5000
        )
        time.sleep(0.3)

        # 启动daemon
        r = subprocess.run(
            f'hdc -t {self.sn} shell "uitest start-daemon singleness"',
            shell=True, capture_output=True, text=True, timeout=10000
        )
        if r.returncode != 0:
            logging.warning(f"uitest start-daemon 失败: {r.stderr.strip()}")

        time.sleep(0.5)

    def close(self):
        """关闭连接"""
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
        subprocess.run(
            f'hdc -t {self.sn} fport rm tcp:{self.port} tcp:8012',
            shell=True, capture_output=True, text=True, timeout=5000
        )

    def _rpc(self, api: str, this_val, args: list) -> dict:
        """发送JSON-RPC请求（线程安全），循环读取完整响应"""
        with self._lock:
            self._req_id += 1
            req = {
                'module': 'com.ohos.devicetest.hypiumApiHelper',
                'method': 'callHypiumApi',
                'params': {'api': api, 'this': this_val, 'args': args, 'message_type': 'hypium'},
                'request_id': str(self._req_id)
            }
            self.sock.sendall(json.dumps(req).encode('utf-8') + b'\n')
            # 循环读取直到完整 JSON（按换行符或 JSON 闭合判断）
            chunks = []
            while True:
                try:
                    chunk = self.sock.recv(65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    # 简单判断：尝试解析，成功则结束
                    try:
                        return json.loads(b''.join(chunks).decode('utf-8'))
                    except json.JSONDecodeError:
                        continue  # 还没读完
                except socket.timeout:
                    break
            return json.loads(b''.join(chunks).decode('utf-8')) if chunks else {}

    def quick_text_scan(self) -> list:
        """快速扫描当前页面所有Text组件的文本内容"""
        resp = self._rpc('On.type', 'On#seed', ['Text'])
        on_ref = resp.get('result')
        if not on_ref:
            return []

        resp = self._rpc('Driver.findComponents', self.driver_ref, [on_ref])
        components = resp.get('result')
        if not isinstance(components, list) or not components:
            return []

        texts = []
        for comp_ref in components:
            resp = self._rpc('Component.getText', comp_ref, [])
            text = resp.get('result', '')
            if text:
                texts.append(text)
        return texts

    def quick_snapshot(self) -> dict:
        """快速快照：文本列表 + 时间戳"""
        texts = self.quick_text_scan()
        return {
            "timestamp": time.time(),
            "clickable_texts": texts,
            "package": "",
            "display_size": [0, 0],
        }

    def full_snapshot(self) -> dict:
        """完整快照：通过socket RPC获取UI树（不与自身socket冲突）

        注意：uitest dumpLayout 与 uitest daemon 的 RPC 服务互斥，
        如果在socket连接期间调用dumpLayout，会导致socket连接断开。
        因此使用socket RPC的Driver.getComponents获取节点信息，
        而不走uitest dumpLayout。
        """
        try:
            # 方法1: 通过socket RPC获取组件树（与daemon兼容）
            if self.driver_ref:
                # 获取所有可点击组件（快速近似）
                on_ref = self._rpc('On.type', 'On#seed', ['Text']).get('result')
                components = []
                if on_ref:
                    resp = self._rpc('Driver.findComponents', self.driver_ref, [on_ref])
                    components = resp.get('result', [])

                texts = []
                clickable_nodes = []
                if isinstance(components, list):
                    for comp_ref in components:
                        text_resp = self._rpc('Component.getText', comp_ref, [])
                        text = text_resp.get('result', '')
                        if text:
                            texts.append(text)
                        bounds_resp = self._rpc('Component.getBounds', comp_ref, [])
                        bounds = bounds_resp.get('result', '')
                        if bounds:
                            clickable_nodes.append({"text": text, "bounds": bounds})

                # 获取当前包名
                pkg = self.current_package()

                return {
                    "timestamp": time.time(),
                    "nodes": clickable_nodes,
                    "clickable_texts": texts,
                    "package": pkg,
                    "display_size": [0, 0],
                }
        except Exception as e:
            logging.warning(f"socket RPC获取快照失败: {e}")

        # 方法2: 降级到uitest dumpLayout（注意：会中断socket连接！仅作为最后手段）
        logging.warning("降级到uitest dumpLayout，这可能导致socket连接断开")
        return capture_ui_tree_via_hdc(self.sn)

    def current_package(self) -> str:
        """获取当前前台包名"""
        return get_foreground_package(self.sn)


def _text_fingerprint(texts: list) -> frozenset:
    """从文本列表生成指纹，过滤纯数字/时间"""
    filtered = set()
    for t in texts:
        t = t.strip()
        if t and not re.match(r'^[\d:,.\s]+$', t):
            filtered.add(t)
    return frozenset(filtered)


def main():
    sn = sys.argv[1]
    output_json = sys.argv[2]
    app_name = sys.argv[3] if len(sys.argv) > 3 else ""
    package_name = sys.argv[4] if len(sys.argv) > 4 else ""
    poll_interval = float(sys.argv[5]) if len(sys.argv) > 5 else 0.5

    output_dir = os.path.dirname(output_json)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)

    safe_print(f"[REC] 连接设备 {sn}...")
    rec = SocketRecorder(sn)
    try:
        rec.connect()
    except Exception as e:
        safe_print(f"[REC] 连接失败: {e}")
        return
    safe_print(f"[REC] 连接成功! 轮询间隔{poll_interval}s")

    stop_file = output_json + ".stop"

    try:
        import signal as _sig
        _sig.signal(_sig.SIGINT, lambda s, f: None)
    except Exception:
        pass

    # v9核心：轻量记录 + 后台dump
    transitions = []
    transitions_lock = threading.Lock()
    dump_queue = []
    dump_lock = threading.Lock()

    # 初始快照
    texts = rec.quick_text_scan()
    fp = _text_fingerprint(texts)
    last_fingerprint = fp
    last_quick_snap = {
        "timestamp": time.time(),
        "clickable_texts": texts,
        "package": "",
        "display_size": [0, 0],
    }

    safe_print(f"[REC] 初始: {len(texts)}个文本, 指纹{len(fp)}项, 示例:{texts[:5]}")

    dump_running = True

    def background_dump_worker():
        """后台dump线程"""
        while dump_running or dump_queue:
            idx_to_dump = None
            with dump_lock:
                if dump_queue:
                    idx_to_dump = dump_queue.pop(0)
            if idx_to_dump is None:
                time.sleep(0.2)
                continue

            try:
                full_snap = rec.full_snapshot()
                with transitions_lock:
                    for t in transitions:
                        if t['index'] == idx_to_dump:
                            if full_snap.get('nodes'):
                                t['post_full'] = full_snap
                            break
                safe_print(f"[REC] dump#{idx_to_dump}完成: {len(full_snap.get('nodes', []))}节点")
            except Exception as e:
                safe_print(f"[REC] dump#{idx_to_dump}失败: {e}")

    dump_thread = threading.Thread(target=background_dump_worker, daemon=True)
    dump_thread.start()

    # 主轮询循环
    while not os.path.exists(stop_file):
        waited = 0.0
        while waited < poll_interval and not os.path.exists(stop_file):
            time.sleep(0.1)
            waited += 0.1
        if os.path.exists(stop_file):
            break

        try:
            texts = rec.quick_text_scan()
        except Exception as e:
            safe_print(f"[REC] 采集异常: {e}, 重连...")
            try:
                rec.close()
                time.sleep(1)
                rec = SocketRecorder(sn)
                rec.connect()
            except Exception as e2:
                safe_print(f"[REC] 重连失败: {e2}")
                break
            continue

        fp = _text_fingerprint(texts)
        if fp == last_fingerprint:
            continue

        # 页面变化！立即记录轻量跳转
        new_quick_snap = {
            "timestamp": time.time(),
            "clickable_texts": texts,
            "package": "",
            "display_size": [0, 0],
        }

        added = fp - last_fingerprint
        removed = last_fingerprint - fp
        parts = []
        if added:
            parts.append(f"新出现: {', '.join(list(added)[:5])}")
        if removed:
            parts.append(f"消失: {', '.join(list(removed)[:5])}")
        summary = '；'.join(parts) if parts else "变化"

        t_index = len(transitions) + 1
        record = {
            "type": "transition",
            "index": t_index,
            "pre": last_quick_snap,
            "post": new_quick_snap,
            "diff_summary": summary,
            "post_full": None,
        }

        with transitions_lock:
            transitions.append(record)

        with dump_lock:
            dump_queue.append(t_index)

        safe_print(f"[REC] 跳转#{t_index}: {summary[:70]}")

        last_fingerprint = fp
        last_quick_snap = new_quick_snap

    # 停止后台dump线程
    dump_running = False
    dump_thread.join(timeout=30)

    # 清理
    if os.path.exists(stop_file):
        os.remove(stop_file)
    rec.close()

    # 补充包名信息
    for t in transitions:
        if t.get('post_full') and t['post_full'].get('nodes'):
            pkg = t['post_full'].get('package', '')
            if not pkg:
                pkg = rec.current_package()
            t['post_full']['package'] = pkg

    # 构建最终输出
    final_transitions = []
    for t in transitions:
        entry = {
            "type": t["type"],
            "index": t["index"],
            "pre": t["pre"],
            "post": t["post_full"] if t.get("post_full") and t["post_full"].get("nodes") else t["post"],
            "diff_summary": t["diff_summary"],
            "has_full_dump": t.get("post_full") is not None and bool(t["post_full"].get("nodes")),
        }
        final_transitions.append(entry)

    result = {
        "app_name": app_name,
        "package_name": package_name,
        "device_info": {
            "sn": sn,
            "display_size": last_quick_snap.get('display_size', [0, 0]),
        },
        "transitions": final_transitions,
    }
    with open(output_json, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    total = len(final_transitions)
    with_full = sum(1 for t in final_transitions if t['has_full_dump'])
    safe_print(f"[REC] 完成: {total}个跳转, {with_full}个有完整dump → {output_json}")


if __name__ == "__main__":
    main()
