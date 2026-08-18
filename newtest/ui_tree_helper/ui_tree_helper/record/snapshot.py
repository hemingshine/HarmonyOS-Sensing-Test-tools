"""
共享快照工具函数

提取自 flow/recorder.py，供 flow_recorder, device_recorder, socket_recorder 等共用:
- capture_ui_tree_via_hdc: 通过hdc shell uitest dumpLayout获取设备UI树
- traverse_dump_layout: 递归解析dumpLayout JSON
- compute_snapshot_diff: 比较两个UI树快照的差异
- is_significant_transition: 判断快照间是否存在显著变化
- summarize_diff: 生成差异中文摘要
- normalize_action: 归一化动作参数
- auto_verify_rules: 自动生成验证规则
"""

import os
import re
import json
import time
import subprocess
import tempfile
from typing import Optional, List, Dict, Any

from .models import ActionDefinition
from ..utils import get_foreground_package


# ═══════════════════════════════════════════════
# UI树采集
# ═══════════════════════════════════════════════

def traverse_dump_layout(tree_data, display_size: list = None) -> tuple[list[dict], list[int]]:
    """递归解析 dumpLayout JSON 为扁平节点列表

    Args:
        tree_data: dumpLayout 输出的 JSON 数据 (list 或 dict)
        display_size: 可选的屏幕尺寸覆盖值 [w, h]

    Returns:
        (nodes, display_size) 节点列表和屏幕尺寸
    """
    if display_size is None:
        display_size = [0, 0]
    else:
        display_size = list(display_size)

    nodes = []

    def traverse(node, depth=0):
        nonlocal display_size
        attrs = node.get('attributes', {})
        bounds_str = attrs.get('bounds', '')
        node_info = {
            "type": attrs.get('type', ''),
            "text": attrs.get('text', ''),
            "id": attrs.get('id', attrs.get('key', '')),
            "bounds": bounds_str,
            "clickable": attrs.get('clickable', False),
            "enabled": attrs.get('enabled', True),
            "index": len(nodes),
            "depth": depth,
        }
        nodes.append(node_info)

        # 从任意节点提取屏幕尺寸（取最大的bounds）
        if bounds_str:
            m = re.match(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', bounds_str)
            if m:
                w, h = int(m.group(3)), int(m.group(4))
                if w > display_size[0] or h > display_size[1]:
                    display_size = [w, h]

        for child in node.get('children', []):
            traverse(child, depth + 1)

    if isinstance(tree_data, list):
        for node in tree_data:
            traverse(node)
    elif isinstance(tree_data, dict):
        traverse(tree_data)

    return nodes, display_size


# 模块级 DeviceWrapper 缓存（避免每次调用重建 socket）
_DW_CACHE = {}
def _get_or_cache_wrapper(sn: str):
    if sn not in _DW_CACHE:
        from ..device import DeviceWrapper
        _DW_CACHE[sn] = DeviceWrapper(sn)
    return _DW_CACHE[sn]


def capture_ui_tree_via_hdc(sn: str) -> dict:
    """获取设备UI树。

    优先 DeviceWrapper socket 版（~1.3s），降级 subprocess（~3.5s）。
    Returns: {"timestamp", "nodes", "package", "display_size"}
    """
    # 路径1: socket 版（复用 DeviceWrapper，避免 6 次 subprocess）
    try:
        from ..device import DeviceWrapper
        dw = _get_or_cache_wrapper(sn)
        raw = dw.dump_hierarchy_fast()
        if raw:
            nodes, display_size = traverse_dump_layout(raw)
            return {
                "timestamp": time.time(),
                "nodes": nodes,
                "package": get_foreground_package(sn),
                "display_size": display_size,
            }
    except Exception as e:
        logger.debug(f"socket dump 失败，降级 subprocess: {e}")

    # 路径2: subprocess 降级（原逻辑，保留）
    return _capture_ui_tree_via_subprocess(sn)


# ═══════════════════════════════════════════════
# 状态跳转检测
# ═══════════════════════════════════════════════

def compute_snapshot_diff(snap_before: dict, snap_after: dict) -> dict:
    """比较两个UI树快照的差异

    Returns:
        {
            "package_changed": bool,
            "before_package": str,
            "after_package": str,
            "node_count_diff": int,
            "before_node_count": int,
            "after_node_count": int,
            "added_texts": [str],
            "removed_texts": [str],
            "clickable_count_diff": int,
            "common_clickable_texts": [str],
        }
    """
    before_nodes = snap_before.get('nodes', [])
    after_nodes = snap_after.get('nodes', [])

    before_texts = {n['text'] for n in before_nodes if n.get('text')}
    after_texts = {n['text'] for n in after_nodes if n.get('text')}
    before_clickable = {n['text'] for n in before_nodes if n.get('clickable') and n.get('text')}
    after_clickable = {n['text'] for n in after_nodes if n.get('clickable') and n.get('text')}

    return {
        "package_changed": snap_before.get('package', '') != snap_after.get('package', ''),
        "before_package": snap_before.get('package', ''),
        "after_package": snap_after.get('package', ''),
        "node_count_diff": len(after_nodes) - len(before_nodes),
        "before_node_count": len(before_nodes),
        "after_node_count": len(after_nodes),
        "added_texts": sorted(after_texts - before_texts),
        "removed_texts": sorted(before_texts - after_texts),
        "clickable_count_diff": len(after_clickable) - len(before_clickable),
        "common_clickable_texts": sorted(before_clickable & after_clickable),
    }


def is_significant_transition(diff: dict) -> bool:
    """判断两个快照之间是否存在显著变化

    判定逻辑：
    - 包名变化 → 显著（页面切换）
    - 节点数量变化超过20% → 显著
    - 可点击元素数量变化超过3个 → 显著
    - 新增或消失的文本超过3个 → 显著
    """
    if diff['package_changed']:
        return True
    before_count = diff['before_node_count']
    after_count = diff['after_node_count']
    if before_count > 0 and abs(after_count - before_count) / before_count > 0.2:
        return True
    if abs(diff['clickable_count_diff']) > 3:
        return True
    if len(diff['added_texts']) > 3 or len(diff['removed_texts']) > 3:
        return True
    return False


def summarize_diff(diff: dict) -> str:
    """生成差异的中文摘要，用于向用户展示"""
    parts = []
    if diff['package_changed']:
        parts.append(f"应用从'{diff['before_package']}'切换到'{diff['after_package']}'")
    if diff['added_texts']:
        sample = diff['added_texts'][:5]
        parts.append(f"新出现: {', '.join(sample)}{'...' if len(diff['added_texts']) > 5 else ''}")
    if diff['removed_texts']:
        sample = diff['removed_texts'][:5]
        parts.append(f"消失: {', '.join(sample)}{'...' if len(diff['removed_texts']) > 5 else ''}")
    if not parts:
        parts.append("轻微变化")
    return "；".join(parts)


# ═══════════════════════════════════════════════
# 动作归一化
# ═══════════════════════════════════════════════

SWIPE_SPEED_SLOW = 0.5
SWIPE_SPEED_NORMAL = 0.2
SWIPE_SPEED_FAST = 0.1
LONG_PRESS_DURATION = 1.0


def normalize_action(action: ActionDefinition) -> ActionDefinition:
    """归一化动作参数，确保回放时参数一致

    - swipe/fling: 统一 velocity_px_s (px/s)，距离 ≥1200px（记忆文件 §七）
    - tap: 坐标优先（XComponent App BY.text 完全无效），降级 BY 选择器
    - input_text: 保留文本内容，click_first=True
    - long_press: duration 统一为 1.0s
    - launch_app: 使用 package_name
    """
    normalized = dict(action.params)

    if action.action_type == 'swipe':
        raw_vel = action.params.get('velocity_px_s',
                  action.params.get('speed', 0))
        # 记忆文件 §七：swipe≥2000 px/s，钳制到 uitest 有效范围 [200,40000]
        vel = max(2000, min(40000, int(raw_vel)) if raw_vel else 2000)
        normalized['velocity_px_s'] = vel
        if 'direction' not in normalized:
            normalized['direction'] = action.params.get('direction', 'UP')
        if 'distance_px' not in normalized:
            normalized['distance_px'] = action.params.get('distance_px', 1200)
        # 保留旧字段兼容 FlowPlayer（标记 deprecated）
        normalized['speed'] = vel  # legacy，单位 px/s

    elif action.action_type == 'fling':
        raw_vel = action.params.get('velocity_px_s',
                  action.params.get('speed', 0))
        # 记忆文件 §七：fling≥4000 px/s
        vel = max(4000, min(40000, int(raw_vel)) if raw_vel else 4000)
        normalized['velocity_px_s'] = vel
        if 'direction' not in normalized:
            normalized['direction'] = action.params.get('direction', 'UP')
        if 'distance_px' not in normalized:
            normalized['distance_px'] = action.params.get('distance_px', 1200)
        normalized['speed'] = vel  # legacy，单位 px/s

    elif action.action_type == 'tap':
        # XComponent App（快手/拼多多/抖音）坐标优先，BY.text 完全无效（记忆文件 §二）
        has_coord = bool(action.target.get('x')) and bool(action.target.get('y'))
        if has_coord:
            normalized['by'] = 'coord'
            normalized['x'] = action.target['x']
            normalized['y'] = action.target['y']
        elif action.target.get('by') in ('text', 'key'):
            normalized['by'] = action.target['by']
            normalized['value'] = action.target['value']
        normalized['wait_time'] = action.params.get('wait_time', 0.1)

    elif action.action_type == 'input_text':
        normalized['text'] = action.params.get('text', '')
        normalized['click_first'] = True

    elif action.action_type == 'long_press':
        normalized['duration'] = LONG_PRESS_DURATION

    elif action.action_type == 'launch_app':
        normalized['package_name'] = action.params.get('package_name', '')
        normalized['app_name'] = action.params.get('app_name', '')

    elif action.action_type == 'scroll_to_find':
        if 'direction' not in normalized:
            normalized['direction'] = action.params.get('direction', 'DOWN')
        if 'max_swipes' not in normalized:
            normalized['max_swipes'] = action.params.get('max_swipes', 10)

    return ActionDefinition(
        action_type=action.action_type,
        target=action.target,
        params=action.params,
        normalized_params=normalized
    )


# ═══════════════════════════════════════════════
# 自动验证规则生成
# ═══════════════════════════════════════════════

def auto_verify_rules(pre: dict, post: dict, action: ActionDefinition) -> dict:
    """根据前后快照差异和动作类型，自动生成验证规则

    Returns:
        {
            "must_appear": [{"by": "text", "value": "xxx", "coord": (x,y)}, ...],
            "must_disappear": [{"by": "text", "value": "xxx"}, ...],
            "current_package": str or None,
            "screenshot_diff_expected": bool (XComponent App 时为 True),
        }
    """
    rules = {
        "must_appear": [],
        "must_disappear": [],
        "current_package": None,
    }

    # XComponent App：BY.text 完全失效，改用截图 diff 验证（记忆文件 §四）
    is_xc = pre.get('is_xcomponent') or post.get('is_xcomponent')
    if is_xc:
        rules['screenshot_diff_expected'] = True
        if action.action_type == 'launch_app':
            rules['current_package'] = post.get('package', '')
        return rules  # 不生成 BY.text 规则

    diff = compute_snapshot_diff(pre, post)

    if action.action_type == 'launch_app':
        rules['current_package'] = post.get('package', '')
    elif diff['package_changed']:
        rules['current_package'] = post.get('package', '')

    # 新出现的关键文本（取前3个可点击的）作为 must_appear，附带坐标
    after_clickable = {n['text'] for n in post.get('nodes', []) if n.get('clickable') and n.get('text')}
    before_clickable = {n['text'] for n in pre.get('nodes', []) if n.get('clickable') and n.get('text')}
    new_clickable = after_clickable - before_clickable
    for text in sorted(new_clickable)[:3]:
        rule = {"by": "text", "value": text}
        # 附带坐标，回放器可在 BY.text 失效时降级坐标验证
        for n in post.get('nodes', []):
            if n.get('text') == text and n.get('bounds'):
                m = re.findall(r'\[(\d+),(\d+)\]', n['bounds'])
                if len(m) >= 2:
                    rule['coord'] = ((int(m[0][0]) + int(m[1][0])) // 2,
                                     (int(m[0][1]) + int(m[1][1])) // 2)
                break
        rules['must_appear'].append(rule)

    # 消失的关键可点击文本作为 must_disappear（前2个）
    removed_clickable = before_clickable - after_clickable
    for text in sorted(removed_clickable)[:2]:
        rules['must_disappear'].append({"by": "text", "value": text})

    # input_text: 验证输入文本出现
    if action.action_type == 'input_text':
        input_text_val = action.params.get('text', '')
        if input_text_val:
            rules['must_appear'].append({"by": "text", "value": input_text_val})

    return rules


def _capture_ui_tree_via_subprocess(sn: str) -> dict:
    """subprocess 降级路径（原 capture_ui_tree_via_hdc 实现）"""
    # Step 1: 清旧文件
    subprocess.run(
        ['hdc', '-t', sn, 'shell', 'rm -f /data/local/tmp/layout_*.json'],
        capture_output=True, text=True, timeout=5000
    )
    # Step 2: dump
    result = subprocess.run(
        ['hdc', '-t', sn, 'shell', 'uitest dumpLayout'],
        capture_output=True, text=True, timeout=20000
    )
    # 用轮询替代固定 sleep(1)：检测文件出现即继续（最多 1s）
    remote_path = ""
    for _ in range(10):  # 10 x 100ms
        find = subprocess.run(
            ['hdc', '-t', sn, 'shell', 'find /data/local/tmp -name "layout_*.json" -type f'],
            capture_output=True, text=True, timeout=10000)
        for line in find.stdout.strip().split('\n'):
            if 'layout_' in line:
                remote_path = line.strip()
                break
        if remote_path:
            break
        time.sleep(0.1)
    if not remote_path:
        return {"timestamp": time.time(), "nodes": [], "package": "", "display_size": [0, 0]}

    local_path = os.path.join(tempfile.gettempdir(), f"uitree_{sn}_{int(time.time()*1000)}.json")

    try:
        env = os.environ.copy()
        env['MSYS_NO_PATHCONV'] = '1'
        subprocess.run(
            f'hdc -t {sn} file recv {remote_path} {local_path}',
            shell=True, capture_output=True, text=True, timeout=10000, env=env
        )
        subprocess.run(f'hdc -t {sn} shell rm {remote_path}', shell=True, capture_output=True, text=True, timeout=5000)

        with open(local_path, 'r', encoding='utf-8') as f:
            tree_data = json.load(f)
    except Exception:
        return {"timestamp": time.time(), "nodes": [], "package": "", "display_size": [0, 0]}
    finally:
        if os.path.exists(local_path):
            os.remove(local_path)

    # 递归解析控件树
    nodes, display_size = traverse_dump_layout(tree_data)

    # 获取当前前台包名
    current_package = get_foreground_package(sn)

    return {
        "timestamp": time.time(),
        "nodes": nodes,
        "package": current_package,
        "display_size": display_size,
    }
