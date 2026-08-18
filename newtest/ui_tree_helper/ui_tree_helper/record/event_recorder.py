# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""
核心录制器 - 管理完整的 uiRecord 录制生命周期

流程: cleanup -> start -> 定期pull_CSV获取事件 -> stop -> final_CSV -> save

设计原则:
1. 进程安全: 启动前必清理残留，停止后必清理进程
2. 数据可靠: 以设备端CSV为权威数据源，控制台流仅做启动检测
3. 实时反馈: 每2秒拉取CSV增量事件，提供实时事件显示
4. 优雅停止: SIGTERM让uitest flush CSV，再拉取最终数据

已知问题:
  hdc shell 管道会缓冲 uitest -c true 的控制台输出，
  导致实时流在Windows上完全不可靠（事件全部缓冲，无法及时送达）。
  因此改用定期拉取设备端CSV文件的方式获取实时事件。

使用方法:
    from ui_tree_helper.record import UIRecorder

    recorder = UIRecorder("FMR0223926019319")
    events = recorder.record(timeout=120)  # 录制120秒
    recorder.save(events, "output.json")
"""

import subprocess
import threading
import time
import json
import os
import logging
import sys

from .process import ProcessManager, ensure_clean_state
from .event_parser import ConsoleParser, CSVParser, merge_events
from .models import UIEvent, WidgetInfo
from ..utils import safe_print, sanitize_text

logger = logging.getLogger(__name__)


class UIRecorder:
    """uitest uiRecord 录制器"""

    def __init__(self, sn: str, work_dir: str = "."):
        self.sn = sn
        self.work_dir = os.path.abspath(work_dir)
        self.pm = ProcessManager(sn)
        self._proc = None
        self._stop_flag = threading.Event()
        self._csv_events: list[UIEvent] = []   # 从CSV增量拉取的事件
        self._csv_pulled_count: int = 0         # 已拉取的CSV行数(增量偏移)
        self._all_events: list[UIEvent] = []    # 合并后的事件列表
        self._seen_indices: set = set()         # 已见事件序号（去重用）
        self._seen_lines: set = set()           # N8：已拉取行的 hash（去重）
        self._csv_seq: int = 0                  # N8：全局递增计数器

    def record(self, timeout: float = 300.0,
               auto_stop_idle: float = 0,
               console_output: bool = True,
               widget_info: bool = True,
               layout_snapshot: bool = False,
               csv_poll_interval: float = 2.0,
               on_event=None) -> list[UIEvent]:
        """
        执行完整录制流程

        Args:
            timeout: 最大录制时长(秒)
            auto_stop_idle: 无操作自动停止时间(秒)，0=不自动停止
            console_output: 启用 -c true 实时输出（仅用于启动检测）
            widget_info: 启用 -W true 控件信息
            layout_snapshot: 启用 -l 布局快照
            csv_poll_interval: CSV轮询间隔(秒)，0=不轮询
            on_event: 事件回调函数，签名 on_event(event: UIEvent)

        Returns:
            录制到的事件列表
        """
        # 1. 确保干净状态
        logger.info("Step 1: Ensuring clean state...")
        if not ensure_clean_state(self.sn):
            logger.error("Failed to clean device state, aborting")
            return []

        # 清理设备端旧CSV
        self._remove_device_csv()

        # 2. 启动 uiRecord
        logger.info("Step 2: Starting uiRecord...")
        self._proc = self.pm.start_uirecord(
            console_output=console_output,
            widget_info=widget_info,
            layout_snapshot=layout_snapshot
        )
        if not self._proc:
            logger.error("Failed to start uiRecord")
            return []

        # 3. 等待uiRecord就绪（通过控制台流检测 "Started Recording"）
        self._stop_flag.clear()
        self._csv_events = []
        self._csv_pulled_count = 0
        self._all_events = []
        self._seen_indices.clear()
        self._seen_lines = []

        logger.info("Step 3: Waiting for uiRecord to start...")
        if not self._wait_for_ready(timeout=20):
            logger.warning("uiRecord ready timeout, but recording may still work")

        logger.info("Recording started. Operating the device...")
        safe_print(f"[REC] 录制中... (超时{timeout}s, Ctrl+C停止)")
        safe_print(f"[REC] 每{csv_poll_interval}s拉取CSV获取事件\n")

        # 4. 主循环: 定期拉取CSV获取增量事件
        start_time = time.time()
        last_event_time = start_time

        try:
            while not self._stop_flag.is_set():
                elapsed = time.time() - start_time
                if elapsed >= timeout:
                    logger.info(f"Timeout reached ({timeout}s), stopping...")
                    break

                # 增量拉取CSV
                if csv_poll_interval > 0:
                    new_events = self._pull_csv_incremental()
                    for evt in new_events:
                        self._all_events.append(evt)
                        last_event_time = time.time()
                        if on_event:
                            try:
                                on_event(evt)
                            except Exception as e:
                                logger.warning(f"on_event callback error: {e}")

                # 检查自动停止（基于CSV事件）
                if auto_stop_idle > 0 and self._all_events:
                    time_since_last = time.time() - last_event_time
                    if time_since_last >= auto_stop_idle:
                        logger.info(f"No events for {auto_stop_idle}s, auto-stopping...")
                        break

                time.sleep(csv_poll_interval)

        except KeyboardInterrupt:
            logger.info("Interrupted by user, stopping...")
            safe_print("\n[REC] 停止录制...")

        # 5. 停止录制 — 先优雅停止uitest，再拉取最终CSV
        self._stop_flag.set()
        logger.info("Step 5: Stopping uiRecord...")

        # 优雅停止: SIGTERM → 等待flush → SIGKILL
        self._graceful_stop_device()

        # 关闭hdc进程
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=5)
            except Exception:
                self._proc.kill()

        # 6. 拉取最终CSV（uitest已flush，数据应完整）
        logger.info("Step 6: Pulling final CSV...")
        time.sleep(0.3)  # flush 已等完，短暂等待即可
        final_events = self._pull_csv_final()
        if final_events:
            self._all_events = final_events
            logger.info(f"Final CSV: {len(final_events)} events")
        else:
            logger.info(f"Using {len(self._all_events)} events from incremental pulls")

        # 7. 清理
        logger.info("Step 7: Final cleanup...")
        self.pm.kill_device_uittest()

        return self._all_events

    def _wait_for_ready(self, timeout: float = 20.0) -> bool:
        """等待uiRecord就绪。

        权威信号：设备端 record.csv 文件出现（CSV 是权威数据源，记忆文件 §录制）。
        辅助信号：控制台 'Started Recording'（不可靠，仅 log）。
        """
        if not self._proc:
            return False
        deadline = time.time() + timeout
        # 后台线程非阻塞读控制台（仅用于 log，不依赖它判断就绪）
        import queue
        console_started = threading.Event()
        def _watch_console():
            while not self._stop_flag.is_set() and self._proc and self._proc.poll() is None:
                try:
                    line = self._proc.stdout.readline()
                    if line:
                        text = line.decode('utf-8', errors='replace').strip()
                        if 'Started Recording' in text:
                            logger.info("uiRecord ready (console)!")
                            console_started.set()
                            return
                        if 'Error' in text or 'FAIL' in text.upper():
                            logger.error(f"uiRecord start failed: {text}")
                            return
                except Exception:
                    break
        t = threading.Thread(target=_watch_console, daemon=True)
        t.start()

        # 主线程轮询 CSV 文件出现
        while time.time() < deadline:
            # 检查进程是否已死
            if self._proc.poll() is not None:
                logger.error(f"uiRecord 进程已退出 (code={self._proc.returncode})")
                return False
            # 检查 CSV 文件是否出现（权威就绪信号）
            r = subprocess.run(
                f'hdc -t {self.sn} shell "test -f /data/local/tmp/record.csv && echo OK"',
                shell=True, capture_output=True, text=True, timeout=5)
            if 'OK' in r.stdout:
                logger.info("uiRecord ready (CSV file appeared)!")
                return True
            time.sleep(0.5)
        logger.warning("uiRecord ready timeout (CSV 未出现，但进程可能在运行)")
        return False

    def _pull_csv_incremental(self) -> list[UIEvent]:
        """增量拉取设备端CSV，返回新事件列表。

        用 tail -n +N 增量拉取 + 行内容 hash 去重（N8：避免 event_index 重复）。
        """
        try:
            # 全量 cat（tail -n +N 从第1行开始，后续增量用 _csv_events 行数偏移）
            start_line = len(self._csv_events) + 1
            result = subprocess.run(
                f'hdc -t {self.sn} shell "tail -n +{start_line} /data/local/tmp/record.csv"',
                shell=True, capture_output=True, timeout=15)
            if result.returncode != 0 or not result.stdout:
                return []
            try:
                text = result.stdout.decode('utf-8')
            except UnicodeDecodeError:
                text = result.stdout.decode('utf-8', errors='replace')

            new_events = []
            for line in text.strip().splitlines():
                line = line.strip()
                if not line:
                    continue
                # N8：用行内容 hash 去重，而非 event_index
                line_hash = hash(line)
                if line_hash in self._seen_lines:
                    continue
                self._seen_lines.add(line_hash)
                try:
                    data = json.loads(line)
                    self._csv_seq += 1
                    event = CSVParser._json_to_event(data, self._csv_seq)
                    if event.event_index not in self._seen_indices:
                        self._seen_indices.add(event.event_index)
                        new_events.append(event)
                except json.JSONDecodeError:
                    continue  # 残行跳过

            if new_events:
                self._csv_events.extend(new_events)
                logger.debug(f"CSV增量: +{len(new_events)} 事件 (总计{len(self._csv_events)})")
            return new_events
        except subprocess.TimeoutExpired:
            logger.warning("CSV pull timeout")
            return []
        except Exception as e:
            logger.warning(f"CSV pull error: {e}")
            return []

    def _pull_csv_final(self) -> list[UIEvent]:
        """拉取最终完整CSV（录制停止后），合并去重"""
        csv_path = os.path.join(self.work_dir, "uirecord_output.csv")
        try:
            # 二进制拉取（避免编码问题）
            result = subprocess.run(
                f'hdc -t {self.sn} shell "cat /data/local/tmp/record.csv"',
                shell=True, capture_output=True, timeout=15
            )
            if result.returncode == 0 and result.stdout:
                with open(csv_path, 'wb') as f:
                    f.write(result.stdout)
                events = CSVParser.parse_file(csv_path)
                if events:
                    for evt in events:
                        if evt.event_index not in self._seen_indices:
                            self._seen_indices.add(evt.event_index)
                            self._all_events.append(evt)
                    self._all_events.sort(key=lambda e: e.event_index)
                    logger.info(f"Final CSV merge: {len(self._all_events)} events total")
                    return self._all_events
        except Exception as e:
            logger.warning(f"Final CSV pull failed: {e}")

        # 备选: 使用增量拉取的数据
        if self._csv_events:
            logger.info(f"Using {len(self._csv_events)} events from incremental pulls")
            return list(self._csv_events)

        return []

    def _graceful_stop_device(self):
        """优雅停止设备端uitest: SIGTERM → 等待flush → SIGKILL"""
        try:
            result = subprocess.run(
                f'hdc -t {self.sn} shell "ps -ef | grep uitest | grep -v grep"',
                shell=True, capture_output=True, text=True, timeout=10
            )
            pids = []
            for line in result.stdout.splitlines():
                parts = line.split()
                if len(parts) >= 2:
                    try:
                        pids.append(int(parts[1]))
                    except ValueError:
                        pass

            if not pids:
                logger.debug("No uitest process found on device")
                return

            # 先发SIGTERM让uitest优雅退出并flush输出
            for pid in pids:
                subprocess.run(
                    f'hdc -t {self.sn} shell "kill -15 {pid}"',
                    shell=True, capture_output=True, timeout=5
                )
            logger.info(f"Sent SIGTERM to uitest PIDs: {pids}")

            # 等待 CSV flush 完成（mtime 稳定即就绪，最多 3s）
            prev_mtime = 0
            stable_count = 0
            flush_deadline = time.time() + 3
            while time.time() < flush_deadline:
                r = subprocess.run(
                    f'hdc -t {self.sn} shell "stat -c %Y /data/local/tmp/record.csv 2>/dev/null"',
                    shell=True, capture_output=True, text=True, timeout=5)
                try:
                    mtime = int(r.stdout.strip())
                except ValueError:
                    mtime = 0
                if mtime == prev_mtime and mtime > 0:
                    stable_count += 1
                    if stable_count >= 2:  # 连续2次不变=flush完成
                        break
                else:
                    stable_count = 0
                prev_mtime = mtime
                time.sleep(0.3)

            # 检查是否仍在运行，如果是则SIGKILL
            if self.pm.is_uirecord_running_on_device():
                logger.warning("uitest still running after SIGTERM, force killing...")
                self.pm.kill_device_uittest()
        except Exception as e:
            logger.warning(f"Graceful stop error: {e}, force killing...")
            self.pm.kill_device_uittest()

    def _remove_device_csv(self):
        """删除设备端旧CSV文件"""
        try:
            subprocess.run(
                f'hdc -t {self.sn} shell "rm -f /data/local/tmp/record.csv"',
                shell=True, capture_output=True, timeout=5
            )
        except Exception:
            pass

    def save(self, events: list[UIEvent], filepath: str):
        """保存事件列表到JSON文件"""
        data = []
        for i, e in enumerate(events):
            data.append({
                'index': i + 1,
                'op_type': e.op_type,
                'pc_recv_time': e.pc_recv_time,
                'bundle': e.bundle,
                'ability': e.ability,
                'duration_ms': e.duration_ms,
                'speed': e.speed,
                'direction': list(e.direction),
                'finger_number': e.finger_number,
                'from_widget': {
                    'id': e.from_widget.id,
                    'type': e.from_widget.type,
                    'text': e.from_widget.text,
                    'bounds': e.from_widget.bounds,
                    'hier': e.from_widget.hier,
                },
                'to_widget': {
                    'id': e.to_widget.id,
                    'type': e.to_widget.type,
                    'text': e.to_widget.text,
                    'bounds': e.to_widget.bounds,
                    'hier': e.to_widget.hier,
                },
                'from_point': list(e.from_point),
                'to_point': list(e.to_point),
                'raw_console': e.raw_console,
                'raw_csv': e.raw_csv,
            })

        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        logger.info(f"Saved {len(events)} events to {filepath}")

    @staticmethod
    def load(filepath: str) -> list[UIEvent]:
        """从JSON文件加载事件列表"""
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)

        events = []
        for d in data:
            e = UIEvent(
                event_index=d.get('index', 0),
                op_type=d.get('op_type', ''),
                pc_recv_time=d.get('pc_recv_time', 0),
                bundle=d.get('bundle', ''),
                ability=d.get('ability', ''),
                duration_ms=d.get('duration_ms', 0),
                speed=d.get('speed', 0),
                direction=tuple(d.get('direction', [0, 0])),
                finger_number=d.get('finger_number', 1),
                from_point=tuple(d.get('from_point', [0, 0])),
                to_point=tuple(d.get('to_point', [0, 0])),
                raw_console=d.get('raw_console', ''),
                raw_csv=d.get('raw_csv', {}),
            )
            fw = d.get('from_widget', {})
            e.from_widget = WidgetInfo(**fw) if fw else WidgetInfo()
            tw = d.get('to_widget', {})
            e.to_widget = WidgetInfo(**tw) if tw else WidgetInfo()
            events.append(e)

        return events

    def print_summary(self, events: list[UIEvent]):
        """打印事件汇总"""
        from collections import Counter

        safe_print(f"\n{'=' * 60}")
        safe_print(f"Recording Summary: {len(events)} events")
        safe_print(f"{'=' * 60}")

        # 操作类型
        op_counts = Counter(e.op_type for e in events)
        safe_print(f"\n--- Operation Types ---")
        for op, cnt in op_counts.most_common():
            safe_print(f"  {op}: {cnt}")

        # 时延
        durations = [e.duration_ms for e in events if e.duration_ms > 0]
        if durations:
            safe_print(f"\n--- Duration (gesture duration) ---")
            safe_print(f"  Min:   {min(durations):.1f} ms")
            safe_print(f"  Max:   {max(durations):.1f} ms")
            safe_print(f"  Avg:   {sum(durations)/len(durations):.1f} ms")

        # 按类型
        by_op = {}
        for e in events:
            if e.duration_ms > 0:
                by_op.setdefault(e.op_type, []).append(e.duration_ms)
        if by_op:
            safe_print(f"\n--- Duration by Type ---")
            for op, durs in sorted(by_op.items()):
                safe_print(f"  {op:<12}: avg={sum(durs)/len(durs):7.1f}ms  min={min(durs):7.1f}ms  max={max(durs):7.1f}ms  n={len(durs)}")

        # 数据完整性
        total = len(events)
        has_from_id = sum(1 for e in events if e.from_widget.id)
        has_from_type = sum(1 for e in events if e.from_widget.type)
        has_from_text = sum(1 for e in events if e.from_widget.text)
        has_bundle = sum(1 for e in events if e.bundle)
        safe_print(f"\n--- Data Completeness ---")
        safe_print(f"  From ID:   {has_from_id}/{total} ({100*has_from_id/total:.0f}%)")
        safe_print(f"  From Type: {has_from_type}/{total} ({100*has_from_type/total:.0f}%)")
        safe_print(f"  From Text: {has_from_text}/{total} ({100*has_from_text/total:.0f}%)")
        safe_print(f"  Bundle:    {has_bundle}/{total} ({100*has_bundle/total:.0f}%)")

        # 时间线
        safe_print(f"\n--- Timeline ---")
        for e in events:
            widget = sanitize_text(e.from_widget.text or e.from_widget.type or e.from_widget.id or '', 16)
            vel_s = f"vel={e.speed:.0f}" if e.speed > 0 else ""
            dur_s = f"dur={e.duration_ms:.0f}ms" if e.duration_ms > 0 else ""
            # 显示坐标移动距离
            x1, y1 = e.from_point
            x2, y2 = e.to_point
            dist_s = f"dist={((x2-x1)**2+(y2-y1)**2)**0.5:.0f}px" if (x1 or y1 or x2 or y2) else ""
            safe_print(f"  {e.event_index:2d}. {e.op_type:<10} {dur_s:<12} {vel_s:<12} {dist_s:<12} "
                  f"widget={widget:<16}")
