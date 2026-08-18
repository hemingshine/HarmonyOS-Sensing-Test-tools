# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""
回放模块 - 将录制的事件在设备上重放

支持的操作:
  click      -> uitest uiInput click x y
  swipe      -> uitest uiInput swipe x1 y1 x2 y2 velocity
  fling      -> uitest uiInput fling x1 y1 x2 y2 velocity stepLength
  back       -> uitest uiInput keyEvent Back
  doubleClick-> uitest uiInput doubleClick x y
  longClick  -> uitest uiInput longClick x y

策略:
  1. 优先使用坐标回放 (from_point/to_point)
  2. 如果坐标为(0,0)，尝试通过控件ID查找当前UI树获取坐标
  3. CSV事件无时间戳时，使用固定间隔
  4. 滑动距离放大，坐标钳制在屏幕边界内
"""

import subprocess
import time
import json
import re
import logging

from .models import UIEvent
from .event_parser import ConsoleParser, CSVParser, merge_events
from .process import ProcessManager
from ..constants import (
    PLAYBACK_SWIPE_VELOCITY, PLAYBACK_FLING_STEP,
    PLAYBACK_SWIPE_DISTANCE_MULTIPLIER, PLAYBACK_DEFAULT_INTERVAL,
    PLAYBACK_SCREEN_MAX,
)

logger = logging.getLogger(__name__)


class UIPlayer:
    """在设备上回放录制的UI操作"""

    def __init__(self, sn: str):
        self.sn = sn
        self.pm = ProcessManager(sn)

    def play(self, events: list[UIEvent], speed: float = 1.0,
             on_before_step=None, on_after_step=None) -> dict:
        """
        回放事件列表

        Args:
            events: 录制的事件列表
            speed: 回放速度倍率 (1.0=原速, 2.0=2倍速)
            on_before_step: 步骤前回调 (event, index)
            on_after_step: 步骤后回调 (event, index, success)

        Returns:
            结果统计 {total, success, failed, errors}
        """
        results = {'total': len(events), 'success': 0, 'failed': 0, 'errors': []}

        if not events:
            logger.warning("No events to play")
            return results

        # 确保设备端无残留uitest
        self.pm.kill_device_uittest()

        for i, event in enumerate(events):
            if on_before_step:
                on_before_step(event, i)

            logger.info(f"Step {i+1}/{len(events)}: {event.op_type}")

            try:
                success = self._execute_event(event, speed)
                if success:
                    results['success'] += 1
                else:
                    results['failed'] += 1
                    results['errors'].append({'index': i, 'op_type': event.op_type, 'reason': 'execution failed'})
            except Exception as e:
                results['failed'] += 1
                results['errors'].append({'index': i, 'op_type': event.op_type, 'reason': str(e)})
                logger.error(f"Step {i+1} error: {e}")

            if on_after_step:
                on_after_step(event, i, results['success'] > 0)

            # 等待操作间隔
            if i < len(events) - 1:
                interval = self._calc_interval(events, i, speed)
                time.sleep(interval)

        logger.info(f"Playback done: {results['success']}/{results['total']} success")
        return results

    def _calc_interval(self, events: list[UIEvent], idx: int, speed: float) -> float:
        """计算事件间等待时间

        优先使用pc_recv_time差值；如果为0（CSV事件无时间戳），使用固定间隔。
        """
        next_event = events[idx + 1]
        curr_event = events[idx]

        # 如果两个事件都有有效时间戳，用差值
        if curr_event.pc_recv_time > 0 and next_event.pc_recv_time > 0:
            interval = (next_event.pc_recv_time - curr_event.pc_recv_time) / speed
            return max(0.5, min(interval, 10.0))

        # CSV事件无时间戳，使用固定间隔
        return PLAYBACK_DEFAULT_INTERVAL / speed

    def _execute_event(self, event: UIEvent, speed: float) -> bool:
        """执行单个事件"""
        op = event.op_type

        if op == 'click':
            return self._do_click(event)
        elif op == 'doubleClick':
            return self._do_double_click(event)
        elif op == 'longClick':
            return self._do_long_click(event)
        elif op == 'swipe':
            return self._do_swipe(event)
        elif op == 'fling':
            return self._do_fling(event)
        elif op == 'back':
            return self._do_back(event)
        elif op == 'home':
            return self._do_home(event)
        elif op == 'recent':
            return self._do_recent(event)
        elif op == 'key':
            return self._do_key(event)
        elif op == 'keyEvent':
            return self._do_key_event(event)
        else:
            logger.warning(f"Unknown op_type: {op}")
            return False

    def _do_click(self, event: UIEvent) -> bool:
        """执行点击"""
        x, y = self._get_coords(event)
        if x == 0 and y == 0:
            logger.warning(f"Click at (0,0) - no valid coordinates")
            return False
        cmd = f'hdc -t {self.sn} shell "uitest uiInput click {x} {y}"'
        return self._run_cmd(cmd)

    def _do_double_click(self, event: UIEvent) -> bool:
        """执行双击"""
        x, y = self._get_coords(event)
        if x == 0 and y == 0:
            return False
        cmd = f'hdc -t {self.sn} shell "uitest uiInput doubleClick {x} {y}"'
        return self._run_cmd(cmd)

    def _do_long_click(self, event: UIEvent) -> bool:
        """执行长按"""
        x, y = self._get_coords(event)
        if x == 0 and y == 0:
            return False
        cmd = f'hdc -t {self.sn} shell "uitest uiInput longClick {x} {y}"'
        return self._run_cmd(cmd)

    def _do_swipe(self, event: UIEvent) -> bool:
        """执行滑动 — 匀速回放"""
        x1, y1, x2, y2 = self._calc_swipe_coords(event)
        vel = self._calc_velocity(event)
        cmd = f'hdc -t {self.sn} shell "uitest uiInput swipe {x1} {y1} {x2} {y2} {vel}"'
        return self._run_cmd(cmd)

    def _do_fling(self, event: UIEvent) -> bool:
        """执行快速滑动 — fling自带减速模型，初始速度=2×平均值以补偿减速"""
        x1, y1, x2, y2 = self._calc_swipe_coords(event)
        # fling减速运动：v0 = 2 × distance/duration，使总时长≈原始时长
        vel = self._calc_fling_velocity(event)
        step = max(4, int(((x2-x1)**2 + (y2-y1)**2)**0.5 / 50))  # 步长≈距离/50
        cmd = f'hdc -t {self.sn} shell "uitest uiInput fling {x1} {y1} {x2} {y2} {vel} {step}"'
        return self._run_cmd(cmd)

    def _calc_fling_velocity(self, event: UIEvent) -> int:
        """计算fling初始速度：2×平均值，补偿减速模型"""
        vel = event.speed * 2 * PLAYBACK_SWIPE_DISTANCE_MULTIPLIER
        return max(200, min(40000, int(vel)))

    def _calc_velocity(self, event: UIEvent) -> int:
        """计算回放速度：距离放大N倍时速度也放大N倍，保持手势时长不变"""
        # event.speed = 原始坐标距离 / 原始时长
        # 放大N倍距离后，要保持相同时长，速度也要放大N倍
        vel = event.speed * PLAYBACK_SWIPE_DISTANCE_MULTIPLIER
        # 钳制到uitest有效范围 [200, 40000]
        vel = max(200, min(40000, int(vel)))
        return vel

    def _calc_swipe_coords(self, event: UIEvent) -> tuple:
        """计算滑动坐标，放大距离并钳制到屏幕边界"""
        x1, y1 = event.from_point if event.from_point != (0, 0) else self._get_coords(event)
        x2, y2 = event.to_point if event.to_point != (0, 0) else (x1, y1)

        # 放大滑动距离
        dx, dy = x2 - x1, y2 - y1
        x2 = int(x1 + dx * PLAYBACK_SWIPE_DISTANCE_MULTIPLIER)
        y2 = int(y1 + dy * PLAYBACK_SWIPE_DISTANCE_MULTIPLIER)

        # 钳制到屏幕边界 [0, max]
        max_x, max_y = PLAYBACK_SCREEN_MAX
        x2 = max(0, min(max_x, x2))
        y2 = max(0, min(max_y, y2))

        return x1, y1, x2, y2

    def _do_back(self, event: UIEvent) -> bool:
        """执行返回：有坐标时回放手势，否则按键"""
        if self._has_gesture_coords(event):
            return self._do_fling(event)
        cmd = f'hdc -t {self.sn} shell "uitest uiInput keyEvent Back"'
        return self._run_cmd(cmd)

    def _do_home(self, event: UIEvent) -> bool:
        """执行Home：有坐标时回放手势，否则按键"""
        if self._has_gesture_coords(event):
            return self._do_fling(event)
        cmd = f'hdc -t {self.sn} shell "uitest uiInput keyEvent Home"'
        return self._run_cmd(cmd)

    def _do_recent(self, event: UIEvent) -> bool:
        """执行最近任务：有坐标时回放手势，否则按键"""
        if self._has_gesture_coords(event):
            return self._do_fling(event)
        from ..constants import KEYCODE_RECENT
        cmd = f'hdc -t {self.sn} shell "uitest uiInput keyEvent {KEYCODE_RECENT}"'
        return self._run_cmd(cmd)

    @staticmethod
    def _has_gesture_coords(event: UIEvent) -> bool:
        """判断事件是否包含有效手势坐标（底部上滑等被系统归类为home/recent的手势）"""
        x1, y1 = event.from_point
        x2, y2 = event.to_point
        # 有起止坐标且有速度 → 实际是手势操作
        if (x1 != 0 or y1 != 0) and (x2 != 0 or y2 != 0) and event.speed > 0:
            return True
        return False

    def _do_key(self, event: UIEvent) -> bool:
        """执行按键（op_type='key'，key_code在raw_csv中）"""
        key_code = event.raw_csv.get('KeyCode1', '') if event.raw_csv else ''
        if not key_code:
            return False
        cmd = f'hdc -t {self.sn} shell "uitest uiInput keyEvent {key_code}"'
        return self._run_cmd(cmd)

    def _do_key_event(self, event: UIEvent) -> bool:
        """执行按键（op_type='keyEvent'，uitest uiRecord输出的格式）
        支持key_name（如'Back'、'Home'）和key_code两种字段"""
        # 优先使用key_name
        key_name = event.raw_csv.get('key_name', '') if event.raw_csv else ''
        if key_name:
            # 常见key_name映射
            key_map = {'Back': 'Back', 'Home': 'Home', 'Recent': str(10)}
            mapped = key_map.get(key_name, key_name)
            cmd = f'hdc -t {self.sn} shell "uitest uiInput keyEvent {mapped}"'
            return self._run_cmd(cmd)
        # 降级：使用key_code
        key_code = event.raw_csv.get('key_code', '') if event.raw_csv else ''
        if key_code:
            cmd = f'hdc -t {self.sn} shell "uitest uiInput keyEvent {key_code}"'
            return self._run_cmd(cmd)
        # 再降级：从raw_console解析
        if event.raw_console and 'Back' in event.raw_console:
            cmd = f'hdc -t {self.sn} shell "uitest uiInput keyEvent Back"'
            return self._run_cmd(cmd)
        logger.warning("keyEvent: no key_name/key_code found")
        return False

    def _get_coords(self, event: UIEvent) -> tuple:
        """获取操作坐标，优先from_point，其次通过控件ID/类型查找"""
        # click/doubleClick/longClick 的坐标在 to_point
        if event.op_type in ('click', 'doubleClick', 'longClick'):
            x, y = event.to_point
            if x != 0 or y != 0:
                return (x, y)

        x, y = event.from_point
        if x != 0 or y != 0:
            return (x, y)

        # 如果有控件bounds，直接解析中心点
        if event.from_widget.bounds:
            coords = self._parse_bounds_center(event.from_widget.bounds)
            if coords != (0, 0):
                return coords

        # 尝试从当前UI树查找坐标
        if event.from_widget.id or event.from_widget.type:
            coords = self._find_widget_in_tree(event.from_widget.id, event.from_widget.type, event.from_widget.text)
            if coords != (0, 0):
                return coords

        return (0, 0)

    def _find_widget_in_tree(self, widget_id: str, widget_type: str, widget_text: str) -> tuple:
        """通过dumpLayout查找控件坐标"""
        try:
            result = subprocess.run(
                f'hdc -t {self.sn} shell "uitest dumpLayout"',
                shell=True, capture_output=True, text=True, timeout=15
            )
            if result.returncode != 0:
                return (0, 0)

            for line in result.stdout.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    if widget_id and (data.get('id') == widget_id):
                        bounds = data.get('bounds', '')
                        if bounds:
                            return self._parse_bounds_center(bounds)
                except json.JSONDecodeError:
                    pass

            if widget_type or widget_text:
                for line in result.stdout.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                        type_match = (widget_type and data.get('type') == widget_type) if widget_type else False
                        text_match = (widget_text and widget_text in data.get('text', '')) if widget_text else False
                        if type_match or text_match:
                            bounds = data.get('bounds', '')
                            if bounds:
                                return self._parse_bounds_center(bounds)
                    except json.JSONDecodeError:
                        pass

            return (0, 0)
        except Exception:
            return (0, 0)

    @staticmethod
    def _parse_bounds_center(bounds: str) -> tuple:
        """解析bounds "[x1,y1][x2,y2]" 为中心点"""
        m = re.findall(r'\[(\d+),(\d+)\]', bounds)
        if len(m) >= 2:
            x1, y1 = int(m[0][0]), int(m[0][1])
            x2, y2 = int(m[1][0]), int(m[1][1])
            return ((x1 + x2) // 2, (y1 + y2) // 2)
        return (0, 0)

    def _run_cmd(self, cmd: str) -> bool:
        """执行hdc shell命令"""
        try:
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=10)
            if result.returncode == 0:
                logger.debug(f"OK: {cmd}")
                return True
            else:
                logger.warning(f"FAIL: {cmd} -> {result.stderr[:100]}")
                return False
        except subprocess.TimeoutExpired:
            logger.warning(f"TIMEOUT: {cmd}")
            return False
        except Exception as e:
            logger.warning(f"ERROR: {cmd} -> {e}")
            return False

    def play_file(self, filepath: str, speed: float = 1.0) -> dict:
        """从JSON文件回放"""
        from .event_recorder import UIRecorder
        events = UIRecorder.load(filepath)
        logger.info(f"Loaded {len(events)} events from {filepath}")
        return self.play(events, speed=speed)
