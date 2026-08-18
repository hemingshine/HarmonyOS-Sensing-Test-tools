#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Hybrid录制数据 → FlowDefinition → Hypium测试用例生成器

用法:
    python tools/hybrid_to_flow.py hybrid_test.json --app 快手 --pkg com.kuaishou.hmapp --outdir kuaishou_test

功能:
1. 读取hybrid录制的JSON文件
2. 将events和transitions转换为FlowDefinition
3. 用FlowCodeGen生成Hypium测试用例(.py + .json)
"""

import sys
import os
import json
import argparse
import re

# 确保ui_tree_helper可导入
_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _project_root)
from ui_tree_helper.record.models import ActionDefinition, StepDefinition, FlowDefinition
from ui_tree_helper.record.codegen import FlowCodeGen
from ui_tree_helper.record.hybrid_recorder import HybridRecorder
from ui_tree_helper.utils import safe_print
from ui_tree_helper.app_profiles import get_profile


def load_hybrid_data(filepath: str) -> dict:
    """加载hybrid录制数据"""
    return HybridRecorder.load(filepath)


def hybrid_events_to_flow(data: dict, app_name: str = '', package_name: str = '') -> FlowDefinition:
    """将hybrid录制数据转换为FlowDefinition

    Args:
        data: HybridRecorder.load()返回的字典
        app_name: 应用名称（覆盖录制数据中的值）
        package_name: 包名（覆盖录制数据中的值）
    """
    events = data.get('events', [])
    transitions = data.get('transitions', [])

    if not app_name:
        app_name = data.get('app_name', 'Unknown')
    if not package_name:
        package_name = data.get('package_name', '')

    sn = data.get('device_sn', '')
    display_size = [0, 0]

    steps = []
    for i, evt in enumerate(events):
        op = evt.op_type  # click, back, swipe, fling, home

        # 确定action_type
        if op == 'click':
            action_type = 'tap'
        elif op == 'doubleClick':
            action_type = 'double_click'
        elif op in ('swipe', 'fling'):
            action_type = op
        elif op == 'back':
            action_type = 'back'
        elif op == 'home':
            action_type = 'home'
        else:
            action_type = op

        # 确定target — 同时保留text和坐标
        target = {}
        if action_type in ('tap', 'double_click'):
            # click 坐标权威来源：to_point（记忆文件 §AGENTS：to Point(x,y)）
            # CSV 单点 from==to，控制台流 to_point 是真实点
            coord = (0, 0)
            if hasattr(evt, 'to_point') and evt.to_point and any(evt.to_point):
                coord = evt.to_point
            elif hasattr(evt, 'from_point') and evt.from_point and any(evt.from_point):
                coord = evt.from_point  # 降级
            if coord != (0, 0):
                target = {'by': 'coord', 'x': coord[0], 'y': coord[1]}
            # 也保留text信息（用于非XComponent App）
            if hasattr(evt, 'from_widget') and evt.from_widget.text:
                target['text'] = evt.from_widget.text
        elif action_type in ('swipe', 'fling'):
            # swipe/fling 起点 = from_point
            if hasattr(evt, 'from_point') and evt.from_point and any(evt.from_point):
                target = {'by': 'coord', 'x': evt.from_point[0], 'y': evt.from_point[1]}

        # 确定params
        params = {}
        if action_type in ('swipe', 'fling'):
            dx, dy = evt.direction if hasattr(evt, 'direction') else (0, 0)
            if abs(dy) > abs(dx):
                direction = 'UP' if dy < 0 else 'DOWN'
            else:
                direction = 'LEFT' if dx < 0 else 'RIGHT'
            # 统一 px/s（记忆文件 §七：swipe≥2000, fling≥4000）
            raw_vel = evt.speed if hasattr(evt, 'speed') and evt.speed > 0 else 0
            dist = max(abs(dx), abs(dy), 1200)  # 距离≥1200px
            params = {
                'direction': direction,
                'velocity_px_s': int(raw_vel),      # 全程 px/s
                'distance_px': dist,
            }

        # 生成描述（T9：清洗 widget_desc，去掉纯数字/属性值）
        widget_desc = ''
        if hasattr(evt, 'from_widget'):
            raw = evt.from_widget.text or ''
            # 过滤纯数字、带小数点的属性值（如 10448.000000）
            if raw and not re.match(r'^[\d.]+$', raw) and len(raw) < 30:
                widget_desc = raw
            elif getattr(evt.from_widget, 'type', ''):
                widget_desc = evt.from_widget.type
        desc_map = {
            'tap': f'{i+1}、点击 {widget_desc}',
            'double_click': f'{i+1}、双击 {widget_desc}',
            'back': f'{i+1}、返回',
            'home': f'{i+1}、回到桌面',
            'swipe': f'{i+1}、滑动 {widget_desc}',
            'fling': f'{i+1}、快速滑动 {widget_desc}',
        }
        desc = desc_map.get(action_type, f'{i+1}、{op} {widget_desc}')
        # L13: swipe/fling 坐标不完整时标记 TODO
        if action_type in ('swipe', 'fling'):
            if not (target.get('x') and target.get('y')):
                desc += ' [TODO: 坐标缺失，需补录或手填]'

        action = ActionDefinition(
            action_type=action_type,
            target=target,
            params=params,
            normalized_params=params,
        )

        step = StepDefinition(index=i+1, description=desc, action=action)
        steps.append(step)

    # 第一个click事件且有bundle → 替换为launch_app
    if steps and events and events[0].op_type == 'click' and events[0].bundle:
        ability = events[0].ability or 'EntryAbility'
        steps[0].action = ActionDefinition(
            action_type='launch_app',
            target={},
            params={'package_name': events[0].bundle, 'ability': ability},
            normalized_params={'package_name': events[0].bundle, 'ability': ability},
        )
        steps[0].description = f'1、启动应用 {events[0].bundle}'

    # 获取 AppProfile，注入 device_info
    profile = get_profile(package_name or (events[0].bundle if events else ''))
    is_xc = profile.is_xcomponent if profile else False

    return FlowDefinition(
        app_name=app_name,
        package_name=package_name,
        device_info={'sn': sn, 'display_size': display_size,
                     'is_xcomponent': is_xc,
                     'app_name_en': profile.app_name_en if profile else ''},
        steps=steps,
    )


def main():
    parser = argparse.ArgumentParser(description='Hybrid录制数据→FlowDefinition→测试用例')
    parser.add_argument('input', help='hybrid录制JSON文件路径')
    parser.add_argument('--app', default='', help='应用名称')
    parser.add_argument('--pkg', default='', help='包名')
    parser.add_argument('--outdir', default='', help='输出目录')
    args = parser.parse_args()

    # 加载数据
    data = load_hybrid_data(args.input)
    events = data.get('events', [])
    transitions = data.get('transitions', [])
    print(f'录制数据: {len(events)}个事件, {len(transitions)}个跳转')

    # 转换为FlowDefinition
    flow = hybrid_events_to_flow(data, args.app, args.pkg)

    safe_print(f'FlowDefinition: {len(flow.steps)}个步骤')
    for s in flow.steps:
        safe_print(f'  {s.index}. {s.description} [{s.action.action_type}]')

    # 保存FlowDefinition JSON（N4：执行用，放 outdir 根）
    if args.outdir and os.path.isdir(args.outdir):
        flow_json = os.path.join(args.outdir, os.path.splitext(os.path.basename(args.input))[0] + '_flow')
    else:
        flow_json = os.path.splitext(args.input)[0] + '_flow'
    flow.to_json(flow_json + '.json')
    safe_print(f'FlowDefinition(执行用): {flow_json}.json')

    # 生成Hypium测试用例（N4：部署用，放 outdir/base/）
    codegen_outdir = args.outdir if args.outdir else os.path.splitext(args.input)[0] + '_test'
    codegen = FlowCodeGen(flow)
    files = codegen.generate(codegen_outdir)
    safe_print(f'测试用例(部署用):')
    for f in files:
        safe_print(f'  {f}')
    safe_print(f'  区分: {flow_json}.json = debug_perceive 执行; base/*_0010.json = xdevice 部署')


if __name__ == '__main__':
    main()
