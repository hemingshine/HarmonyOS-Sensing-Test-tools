# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""
混合录制器 - 触控事件 + 页面跳转并行录制

组合 UIRecorder（uitest uiRecord CSV触控事件）+ CSV事件推断页面跳转，
实现低延迟的完整录制方案。

关键优化：
- CSV轮询间隔可调（默认0.5s，原2.0）
- 从CSV事件流推断bundle变化和页面跳转
- stop文件机制优雅停止
- 记录pc_recv_time时间戳
- GBK安全输出

使用方法：
    python -m ui_tree_helper.record hybrid -s FMR0223926019319 -o recording.json
    # 停止: 创建 <output>.stop 文件
"""

import subprocess
import threading
import time
import json
import os
import sys
import logging

from .event_recorder import UIRecorder
from .models import UIEvent
from ..utils import safe_print, sanitize_text

logger = logging.getLogger(__name__)


class HybridRecorder:
    """混合录制器：触控事件 + 页面跳转推断"""

    def __init__(self, sn: str, work_dir: str = "."):
        self.sn = sn
        self.work_dir = os.path.abspath(work_dir)
        self.ui_recorder = UIRecorder(sn, work_dir=work_dir)
        self._transitions = []
        self._transitions_lock = threading.Lock()
        self._record_start_time = 0

    def record(self, timeout: float = 300.0,
               auto_stop_idle: float = 0,
               csv_poll_interval: float = 0.5,
               on_touch_event=None,
               on_transition=None,
               filepath: str = "hybrid_record.json") -> dict:
        """
        执行混合录制流程

        Args:
            timeout: 最大录制时长(秒)
            auto_stop_idle: 无操作自动停止(秒)，0=不自动停止
            csv_poll_interval: CSV轮询间隔(秒)，默认0.5
            on_touch_event: 触控事件回调
            on_transition: 页面跳转回调
            filepath: 输出文件路径，同时用作stop文件基名

        Returns:
            dict with events, transitions, timeline
        """
        # stop文件路径（创建 <filepath>.stop 即可优雅停止）
        stop_file = os.path.abspath(filepath + ".stop") if filepath else None
        if stop_file and os.path.exists(stop_file):
            os.remove(stop_file)

        # 1. 清理设备状态
        logger.info("[Hybrid] 清理设备状态...")
        from .process import ensure_clean_state
        if not ensure_clean_state(self.sn):
            logger.error("清理失败，终止录制")
            return {"events": [], "transitions": [], "timeline": []}

        # 2. 启动uitest uiRecord
        logger.info("[Hybrid] 启动uitest uiRecord...")
        self.ui_recorder._remove_device_csv()
        self.ui_recorder._proc = self.ui_recorder.pm.start_uirecord(
            console_output=True,
            widget_info=True,
            layout_snapshot=False
        )
        if not self.ui_recorder._proc:
            logger.error("[Hybrid] uiRecord启动失败")
            return {"events": [], "transitions": [], "timeline": []}

        self.ui_recorder._stop_flag.clear()
        self.ui_recorder._csv_events = []
        self.ui_recorder._csv_pulled_count = 0
        self.ui_recorder._all_events = []

        if not self.ui_recorder._wait_for_ready(timeout=20):
            logger.warning("[Hybrid] uiRecord就绪超时，但可能仍在工作")

        self._record_start_time = time.time()
        safe_print(f"[Hybrid] 录制中... (超时{timeout}s, 创建{stop_file}停止)")

        # 3. 主循环
        all_touch_events = []
        last_event_time = time.time()
        last_bundle = ""
        last_widget_sig = ""
        seen_indices = set()  # 去重用

        try:
            while True:
                # 检查stop文件
                if stop_file and os.path.exists(stop_file):
                    logger.info("[Hybrid] 检测到stop文件，停止录制")
                    break

                elapsed = time.time() - self._record_start_time
                if elapsed >= timeout:
                    logger.info(f"[Hybrid] 超时({timeout}s)，停止录制")
                    break

                # 增量拉取CSV
                new_events = self._pull_csv_incremental_safe()
                for evt in new_events:
                    # 去重：同一事件不重复添加
                    if evt.event_index in seen_indices:
                        continue
                    seen_indices.add(evt.event_index)

                    # 记录PC端接收时间戳
                    evt.pc_recv_time = time.time()
                    all_touch_events.append(evt)
                    last_event_time = time.time()

                    # 从CSV事件推断跳转
                    cur_bundle = evt.bundle or ""
                    fw_text = sanitize_text(evt.from_widget.text)
                    tw_text = sanitize_text(evt.to_widget.text)
                    cur_widget_sig = f"{evt.from_widget.type or ''}|{fw_text}|{evt.to_widget.type or ''}|{tw_text}"

                    # bundle变化 -> App切换
                    if cur_bundle and cur_bundle != last_bundle:
                        t_index = len(self._transitions) + 1
                        transition = {
                            "type": "app_switch",
                            "index": t_index,
                            "timestamp": evt.pc_recv_time,
                            "elapsed_ms": int((evt.pc_recv_time - self._record_start_time) * 1000),
                            "from_bundle": last_bundle,
                            "to_bundle": cur_bundle,
                            "diff_summary": f"App切换: {last_bundle or '?'} -> {cur_bundle}",
                            "trigger_event": f"#{evt.event_index} {evt.op_type}",
                        }
                        with self._transitions_lock:
                            self._transitions.append(transition)
                        if on_transition:
                            try:
                                on_transition(transition)
                            except Exception:
                                pass
                        safe_print(f"[Hybrid] App切换#{t_index}: {last_bundle or '?'} -> {cur_bundle}")

                    # click/doubleClick后widget显著变化 -> 页面跳转
                    elif evt.op_type in ("click", "doubleClick") and last_widget_sig and cur_widget_sig != last_widget_sig:
                        if tw_text and tw_text != '?' * len(tw_text):
                            t_index = len(self._transitions) + 1
                            transition = {
                                "type": "page_transition",
                                "index": t_index,
                                "timestamp": evt.pc_recv_time,
                                "elapsed_ms": int((evt.pc_recv_time - self._record_start_time) * 1000),
                                "diff_summary": f"页面跳转: -> {tw_text}",
                                "trigger_event": f"#{evt.event_index} {evt.op_type}",
                                "bundle": cur_bundle,
                            }
                            with self._transitions_lock:
                                self._transitions.append(transition)
                            if on_transition:
                                try:
                                    on_transition(transition)
                                except Exception:
                                    pass
                            safe_print(f"[Hybrid] 跳转#{t_index}: -> {tw_text}")

                    last_widget_sig = cur_widget_sig
                    if cur_bundle and not last_bundle:
                        last_bundle = cur_bundle

                    if on_touch_event:
                        try:
                            on_touch_event(evt)
                        except Exception:
                            pass

                # 自动停止
                if auto_stop_idle > 0 and all_touch_events:
                    if time.time() - last_event_time >= auto_stop_idle:
                        logger.info(f"[Hybrid] {auto_stop_idle}s无操作，自动停止")
                        break

                # 快速轮询步进
                waited = 0.0
                while waited < csv_poll_interval:
                    if stop_file and os.path.exists(stop_file):
                        break
                    time.sleep(0.1)
                    waited += 0.1

        except KeyboardInterrupt:
            logger.info("[Hybrid] 用户中断")
            safe_print("\n[Hybrid] 停止录制...")

        # 4. 停止uitest
        self.ui_recorder._stop_flag.set()
        self.ui_recorder._graceful_stop_device()
        if self.ui_recorder._proc and self.ui_recorder._proc.poll() is None:
            try:
                self.ui_recorder._proc.terminate()
                self.ui_recorder._proc.wait(timeout=5)
            except Exception:
                try:
                    self.ui_recorder._proc.kill()
                except Exception:
                    pass

        # 5. 拉取最终CSV（合并去重，不覆盖实时捕获的事件）
        logger.info("[Hybrid] 拉取最终CSV...")
        time.sleep(2)
        final_events = self.ui_recorder._pull_csv_final()
        if final_events:
            for evt in final_events:
                if evt.event_index not in seen_indices:
                    if evt.pc_recv_time == 0:
                        evt.pc_recv_time = self._record_start_time + evt.duration_ms / 1000
                    all_touch_events.append(evt)
                    seen_indices.add(evt.event_index)
            # 按事件索引排序
            all_touch_events.sort(key=lambda e: e.event_index)

        # 6. 清理
        self.ui_recorder.pm.kill_device_uittest()

        # 7. 合并时间线
        timeline = self._build_timeline(all_touch_events)

        # 8. 打印摘要
        self._print_summary(all_touch_events, timeline)

        # 9. 自动保存
        if filepath:
            self.save({"events": all_touch_events, "transitions": self._transitions, "timeline": timeline}, filepath)
            safe_print(f"\n已保存到: {filepath}")

        # 清理stop文件
        if stop_file and os.path.exists(stop_file):
            os.remove(stop_file)

        return {"events": all_touch_events, "transitions": self._transitions, "timeline": timeline}

    def _pull_csv_incremental_safe(self) -> list:
        """安全增量拉取CSV"""
        try:
            return self.ui_recorder._pull_csv_incremental()
        except Exception as e:
            logger.debug(f"CSV pull error: {e}")
            return []

    def _build_timeline(self, touch_events: list) -> list:
        """合并触控事件和页面跳转为统一时间线"""
        timeline = []
        for evt in touch_events:
            # 优先使用 record_start + duration 估算事件发生时间
            est_time = self._record_start_time + evt.duration_ms / 1000 if evt.duration_ms > 0 else evt.pc_recv_time
            timeline.append({
                "type": "touch",
                "index": evt.event_index,
                "timestamp": est_time,
                "elapsed_ms": int((est_time - self._record_start_time) * 1000),
                "op_type": evt.op_type,
                "widget_text": sanitize_text(evt.from_widget.text) or (evt.from_widget.type or "")[:20],
                "from_point": list(evt.from_point),
                "to_point": list(evt.to_point),
                "speed": round(evt.speed, 1),
                "duration_ms": round(evt.duration_ms, 1),
                "bundle": evt.bundle,
            })

        with self._transitions_lock:
            for t in self._transitions:
                timeline.append({
                    "type": t.get("type", "transition"),
                    "index": t["index"],
                    "timestamp": t["timestamp"],
                    "elapsed_ms": t["elapsed_ms"],
                    "diff_summary": t.get("diff_summary", ""),
                })

        timeline.sort(key=lambda x: x.get("timestamp", 0) or 0)
        return timeline

    def _print_summary(self, touch_events, timeline):
        """打印录制摘要"""
        from collections import Counter
        op_counts = Counter(e.op_type for e in touch_events)
        safe_print(f"\n--- 触控事件 ({len(touch_events)}) ---")
        for op, cnt in op_counts.most_common():
            safe_print(f"  {op}: {cnt}")

        safe_print(f"\n--- 页面跳转 ({len(self._transitions)}) ---")
        for t in self._transitions:
            safe_print(f"  #{t['index']} [{t['elapsed_ms']}ms] [{t.get('type','')}] {sanitize_text(t.get('diff_summary',''), 50)}")

        safe_print(f"\n--- 合并时间线 ({len(timeline)}条) ---")
        for item in timeline[:30]:
            if item["type"] == "touch":
                safe_print(f"  [{item['elapsed_ms']:6d}ms] TOUCH #{item['index']} {item['op_type']} widget={sanitize_text(item['widget_text'])}")
            else:
                safe_print(f"  [{item['elapsed_ms']:6d}ms] JUMP  #{item['index']} {sanitize_text(item.get('diff_summary',''), 40)}")

        if len(timeline) > 30:
            safe_print(f"  ... 还有{len(timeline) - 30}条")

    def save(self, result: dict, filepath: str):
        """保存录制结果到JSON"""
        output = {
            "recorder": "hybrid",
            "device_sn": self.sn,
            "record_start": self._record_start_time,
            "touch_event_count": len(result.get("events", [])),
            "transition_count": len(result.get("transitions", [])),
            "events": [],
            "transitions": result.get("transitions", []),
            "timeline": result.get("timeline", []),
        }

        for e in result.get("events", []):
            output["events"].append({
                'index': e.event_index,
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
            })

        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(output, f, ensure_ascii=False, indent=2)
        logger.info(f"已保存到 {filepath}")

    @staticmethod
    def load(filepath: str) -> dict:
        """从JSON文件加载录制结果"""
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)

        from .models import WidgetInfo
        events = []
        for d in data.get("events", []):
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
            )
            fw = d.get('from_widget', {})
            e.from_widget = WidgetInfo(**fw) if fw else WidgetInfo()
            tw = d.get('to_widget', {})
            e.to_widget = WidgetInfo(**tw) if tw else WidgetInfo()
            events.append(e)

        return {
            "recorder": data.get("recorder", "hybrid"),
            "device_sn": data.get("device_sn", ""),
            "record_start": data.get("record_start", 0),
            "events": events,
            "transitions": data.get("transitions", []),
            "timeline": data.get("timeline", []),
        }
