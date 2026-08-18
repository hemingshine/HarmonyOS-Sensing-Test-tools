# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""
事件解析器 - 解析 uiRecord 控制台输出和 CSV JSON

数据源:
1. 控制台 -c true 输出: 包含完整控件信息(id/type/text)，实时流式
2. CSV文件: 包含完整W1_*字段(需正常flush)，事后读取

控制台输出格式示例:
  click , fingerNumber:1 ,
          finger1:click:  at Widget( id: xxx, text: 推荐, type: Text) ; from Widget(...) ; to Point(x:253, y:477) ;
  swipe , fingerNumber:1 ,
          finger1:from Widget(id: xxx, type: Stack, text: ) ; to Widget(id: xxx, type: Image, text: ) ; Off-hand speed:0.261298, Step length:0;
  fling , fingerNumber:1 ,
          finger1:from Widget(...) ; to Point(x:1015, y:1787) ; Off-hand speed:449.529, Step length:4;
  back , fingerNumber:1 ,
          finger1:from Widget(id: RecommendComponent, type: Column, text: ) ; to Point(x:610, y:1789) ;

CSV JSON格式示例:
  {"OP_TYPE":"click","BUNDLE":"com.jd.hm.mall","ABILITY":"EntryAbility",
   "duration":24574000.0,"VELO":"0.000000","fingerNumber":"1",
   "fingerList":[{"W1_ID":"xxx","W1_Type":"Image","W1_Text":"","W1_BOUNDS":"[943,1247][1109,1413]",
                  "W1_HIER":"ROOT11,...","X_POSI":"1103","Y_POSI":"1355",...}]}
"""

import re
import json
from typing import Optional

from .models import WidgetInfo, UIEvent


class ConsoleParser:
    """解析 uiRecord -c true 控制台输出"""

    # 操作类型行: "click , fingerNumber:1 ,"
    OP_LINE_RE = re.compile(
        r'^(click|swipe|fling|back|key|doubleClick|longClick)\s*,\s*fingerNumber:(\d+)'
    )
    # finger详情行: "finger1:click:  at Widget( id: xxx, text: yyy, type: zzz) ; ..."
    FINGER_LINE_RE = re.compile(r'^\s*finger(\d+):')
    # Widget: "Widget( id: xxx, type: yyy, text: zzz)"  text可能含括号，用非贪婪匹配
    WIDGET_RE = re.compile(r'Widget\(\s*id:\s*(.*?)\s*,\s*type:\s*(.*?)\s*,\s*text:\s*(.*?)\s*\)\s*;')
    # Point: "Point(x:123, y:456)"
    POINT_RE = re.compile(r'Point\(x:(\d+),\s*y:(\d+)\)')
    # Speed: "Off-hand speed:123.456" (可能有空格)
    SPEED_RE = re.compile(r'speed:\s*([\d.]+)')
    # Step length: "Step length:4"
    STEP_RE = re.compile(r'Step length:(\d+)')

    def __init__(self):
        self.events: list[UIEvent] = []
        self._current_event: Optional[UIEvent] = None
        self._event_counter = 0

    def parse_line(self, line: str, pc_time: float = 0.0) -> Optional[UIEvent]:
        """
        解析一行控制台输出，返回完成的事件或None

        控制台输出是多行的：第一行是操作类型，后续行是finger详情。
        一个事件在遇到下一个操作类型行或非finger行时才算完成。
        """
        line = line.strip()
        if not line:
            return None

        # 检查是否是新的操作类型行
        op_match = self.OP_LINE_RE.match(line)
        if op_match:
            # 如果有未完成的事件，先保存
            completed = None
            if self._current_event is not None:
                completed = self._finalize_event(self._current_event)

            # 创建新事件
            self._event_counter += 1
            self._current_event = UIEvent(
                op_type=op_match.group(1),
                finger_number=int(op_match.group(2)),
                pc_recv_time=pc_time,
                event_index=self._event_counter,
                raw_console=line
            )
            return completed

        # 检查是否是finger详情行
        finger_match = self.FINGER_LINE_RE.match(line)
        if finger_match and self._current_event is not None:
            self._parse_finger_line(line, self._current_event)
            self._current_event.raw_console += "\n" + line
            return None

        # 其他行（如 "No operation detected" 等），当前事件完成
        if self._current_event is not None:
            completed = self._finalize_event(self._current_event)
            self._current_event = None
            return completed

        return None

    def flush(self) -> Optional[UIEvent]:
        """强制完成当前未完成的事件"""
        if self._current_event is not None:
            completed = self._finalize_event(self._current_event)
            self._current_event = None
            return completed
        return None

    def _parse_finger_line(self, line: str, event: UIEvent):
        """解析 finger 详情行"""
        # 提取 from 部分: "from Widget(...) ;" 或 "from Point(...) ;" 或 "from Point(...)  to"
        from_text = self._extract_segment(line, 'from')
        if from_text:
            widget = self._parse_widget(from_text)
            point = self._parse_point(from_text)
            if widget:
                event.from_widget = widget
            if point:
                event.from_point = point

        # 提取 to 部分: "to Widget(...) ;" 或 "to Point(...) ;"
        to_text = self._extract_segment(line, 'to')
        if to_text:
            widget = self._parse_widget(to_text)
            point = self._parse_point(to_text)
            if widget:
                event.to_widget = widget
            if point:
                event.to_point = point

        # 特殊处理click: "click:  at Widget( id: xxx, type: yyy, text: zzz) ;"
        click_at = re.search(r'click:\s+at\s+Widget\(\s*id:\s*(.*?)\s*,\s*type:\s*(.*?)\s*,\s*text:\s*(.*?)\s*\)\s*;', line)
        if click_at:
            event.from_widget = WidgetInfo(
                id=click_at.group(1).strip(),
                type=click_at.group(2).strip(),
                text=click_at.group(3).strip()
            )

        # speed
        speed_match = self.SPEED_RE.search(line)
        if speed_match:
            event.speed = float(speed_match.group(1))

        # step length
        step_match = self.STEP_RE.search(line)
        if step_match:
            event.step_length = int(step_match.group(1))

    def _extract_segment(self, line: str, keyword: str) -> str:
        """
        提取 from/to 后面的 Widget(...) 或 Point(...) 文本

        例如: "from Widget(id: xxx, type: yyy, text: zzz) ; to Point(x:1, y:2) ;"
        keyword='from' → "Widget(id: xxx, type: yyy, text: zzz)"
        keyword='to' → "Point(x:1, y:2)"

        注意: 直接搜索 "keyword Widget(" 或 "keyword Point(" 避免匹配到
        Widget text 中包含 "from"/"to" 的情况
        """
        for suffix in ['Widget(', 'Point(']:
            pattern = f'{keyword} {suffix}'
            idx = line.find(pattern)
            if idx != -1:
                start = idx + len(keyword) + 1  # 跳过 "from " 或 "to "
                if suffix == 'Widget(':
                    # 找到匹配的右括号 "Widget(...)"，用括号深度处理嵌套
                    depth = 0
                    for i in range(start, len(line)):
                        if line[i] == '(':
                            depth += 1
                        elif line[i] == ')':
                            depth -= 1
                            if depth == 0:
                                return line[start:i+1]
                    return line[start:]  # fallback
                else:  # Point(
                    end = line.find(')', start)
                    if end != -1:
                        return line[start:end+1]
                    return line[start:]
        return ""

    def _parse_widget(self, text: str) -> Optional[WidgetInfo]:
        """解析 Widget(id: xxx, type: yyy, text: zzz)"""
        m = self.WIDGET_RE.search(text)
        if m:
            return WidgetInfo(
                id=m.group(1).strip(),
                type=m.group(2).strip(),
                text=m.group(3).strip()
            )
        return None

    def _parse_point(self, text: str) -> Optional[tuple]:
        """解析 Point(x:123, y:456)"""
        m = self.POINT_RE.search(text)
        if m:
            return (int(m.group(1)), int(m.group(2)))
        return None

    def _finalize_event(self, event: UIEvent) -> UIEvent:
        """完成事件，添加到列表"""
        # 根据speed自动分类 swipe vs fling（如果没有明确标记）
        if event.speed > 50 and event.op_type == 'swipe':
            event.op_type = 'fling'
        # 标记坐标是否完整（供回放器判断是否跳过/降级）
        if event.op_type in ('swipe', 'fling'):
            if event.from_point == (0, 0) or event.to_point == (0, 0):
                event.raw_console += "  [WARN: 坐标不完整，需CSV补充]"
        self.events.append(event)
        return event


class CSVParser:
    """解析 uiRecord CSV 文件（JSON Lines 格式）"""

    @staticmethod
    def parse_file(filepath: str) -> list[UIEvent]:
        """解析 CSV 文件，返回事件列表"""
        events = []
        with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
            for i, line in enumerate(f):
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    event = CSVParser._json_to_event(data, i + 1)
                    events.append(event)
                except json.JSONDecodeError:
                    pass
        return events

    @staticmethod
    def parse_string(text: str) -> list[UIEvent]:
        """解析 CSV 文本内容"""
        events = []
        for i, line in enumerate(text.splitlines()):
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                event = CSVParser._json_to_event(data, i + 1)
                events.append(event)
            except json.JSONDecodeError:
                pass
        return events

    @staticmethod
    def _json_to_event(data: dict, index: int) -> UIEvent:
        """将 CSV JSON 转换为 UIEvent"""
        dur_ns = data.get('duration', 0)
        dur_ms = dur_ns / 1_000_000 if isinstance(dur_ns, (int, float)) and dur_ns > 0 else 0

        vel = data.get('VELO', '0')
        try:
            speed = float(vel)
        except (ValueError, TypeError):
            speed = 0.0

        dir_x = data.get('direction.X', '0')
        dir_y = data.get('direction.Y', '0')
        try:
            direction = (float(dir_x), float(dir_y))
        except (ValueError, TypeError):
            direction = (0.0, 0.0)

        # 从 fingerList 提取控件信息
        from_widget = WidgetInfo()
        to_widget = WidgetInfo()
        from_point = (0, 0)
        to_point = (0, 0)

        finger_list = data.get('fingerList', [])
        if finger_list:
            f = finger_list[0]
            from_widget = WidgetInfo(
                id=f.get('W1_ID', ''),
                type=f.get('W1_Type', ''),
                text=f.get('W1_Text', ''),
                bounds=f.get('W1_BOUNDS', ''),
                hier=f.get('W1_HIER', '')
            )
            to_widget = WidgetInfo(
                id=f.get('W2_ID', ''),
                type=f.get('W2_Type', ''),
                text=f.get('W2_Text', ''),
                bounds=f.get('W2_BOUNDS', ''),
                hier=f.get('W2_HIER', '')
            )
            try:
                from_point = (int(f.get('X_POSI', 0)), int(f.get('Y_POSI', 0)))
                to_point = (int(f.get('X2_POSI', 0)), int(f.get('Y2_POSI', 0)))
            except (ValueError, TypeError):
                pass

        try:
            finger_n = int(data.get('fingerNumber', 1))
        except (ValueError, TypeError):
            finger_n = 1

        # 用坐标+时长计算真实速度（CSV的VELO/Off-hand speed不准确）
        if from_point != (0, 0) and to_point != (0, 0) and dur_ms > 0:
            dx = to_point[0] - from_point[0]
            dy = to_point[1] - from_point[1]
            distance = (dx**2 + dy**2) ** 0.5
            calculated_vel = distance / (dur_ms / 1000)  # pixels/second
        else:
            calculated_vel = speed  # 退回CSV VELO

        return UIEvent(
            op_type=data.get('OP_TYPE', ''),
            finger_number=finger_n,
            event_index=index,
            from_widget=from_widget,
            from_point=from_point,
            to_widget=to_widget,
            to_point=to_point,
            speed=calculated_vel,
            direction=direction,
            bundle=data.get('BUNDLE', ''),
            ability=data.get('ABILITY', ''),
            duration_ms=dur_ms,
            raw_csv=data,
        )


def merge_events(console_events: list[UIEvent], csv_events: list[UIEvent]) -> list[UIEvent]:
    """
    合并控制台和CSV事件数据

    控制台事件有: 实时PC时间戳、完整控件信息
    CSV事件有: duration、bundle、ability、W1_HIER、W1_BOUNDS

    策略: 以控制台事件为基准，补充CSV中的额外字段
    """
    if not console_events:
        return csv_events
    if not csv_events:
        return console_events

    # 按序号对齐（可能数量不完全一致）
    merged = []
    csv_idx = 0
    for ce in console_events:
        # 补充CSV字段
        if csv_idx < len(csv_events):
            csv_e = csv_events[csv_idx]
            # 检查操作类型是否匹配
            if ce.op_type == csv_e.op_type or csv_idx == ce.event_index - 1:
                ce.bundle = ce.bundle or csv_e.bundle
                ce.ability = ce.ability or csv_e.ability
                ce.duration_ms = ce.duration_ms or csv_e.duration_ms
                ce.direction = csv_e.direction if csv_e.direction != (0, 0) else ce.direction
                # 补充控制台可能缺少的控件信息
                if not ce.from_widget.id and csv_e.from_widget.id:
                    ce.from_widget = csv_e.from_widget
                if not ce.to_widget.id and csv_e.to_widget.id:
                    ce.to_widget = csv_e.to_widget
                # 补充坐标（swipe/fling控制台只有Widget没有Point，坐标来自CSV）
                if ce.from_point == (0, 0) and csv_e.from_point != (0, 0):
                    ce.from_point = csv_e.from_point
                if ce.to_point == (0, 0) and csv_e.to_point != (0, 0):
                    ce.to_point = csv_e.to_point
                csv_idx += 1
        merged.append(ce)

    # 添加CSV中多出的事件
    while csv_idx < len(csv_events):
        merged.append(csv_events[csv_idx])
        csv_idx += 1

    return merged
