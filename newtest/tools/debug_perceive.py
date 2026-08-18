#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
逐步感知执行器 — 读取FlowDefinition，逐步执行并截图验证

用法:
    python tools/debug_perceive.py kuaishou_flow.json -s FMR0223926019319

功能:
1. 执行前初始化（force-stop app，确保干净状态）
2. 逐步执行每步操作（uitest uiInput click/swipe/keyEvent）
3. 每步执行后截图验证（截图优先于UI树）
4. 检测弹窗并关闭
5. 执行后清理（回到桌面，清理截图）
6. 出错时打印诊断信息

注意事项:
- Windows下hdc file recv需设置 MSYS_NO_PATHCONV=1
- XComponent App（快手等）uitest dumpLayout无法获取内部节点
- 截图是唯一可靠的验证手段
- 执行前必须force-stop确保干净状态
- 执行后必须清理（回到桌面、删除临时文件）
"""

import sys
import os
import time
import json
import re
import subprocess
import argparse

_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _project_root)
_ui_tree_root = os.path.join(_project_root, 'ui_tree_helper')
if _ui_tree_root not in sys.path:
    sys.path.insert(0, _ui_tree_root)
from ui_tree_helper import DeviceWrapper
from ui_tree_helper.record.models import FlowDefinition
from ui_tree_helper.record.snapshot import traverse_dump_layout
from ui_tree_helper.utils import safe_print, sanitize_text, get_foreground_package

SCREENSHOT_DIR = os.path.join(_project_root, 'debug_screens')
POPUP_KEYWORDS = ['知道了', '允许', '始终允许', '同意', '以后再说', '跳过', '拒绝', '关闭',
                  '不再提醒', '登录此账号', '登录', '仅充电']


def _find_node_center(tree, text):
    """从UI树查找包含指定文本的节点，返回bounds中心坐标 (x, y) 或 None"""
    if not tree:
        return None
    for n in tree.get('nodes', []):
        t = n.get('text', '').strip()
        if t and text in t:
            bounds = n.get('bounds', '')
            m = re.findall(r'\[(\d+),(\d+)\]', bounds)
            if len(m) >= 2:
                cx = (int(m[0][0]) + int(m[1][0])) // 2
                cy = (int(m[0][1]) + int(m[1][1])) // 2
                return (cx, cy)
    return None

# 模块级 DeviceWrapper 单例，避免每步重建 socket
_DW = None
def _dw(sn):
    global _DW
    if _DW is None or _DW.serial != sn:
        _DW = DeviceWrapper(sn)
    return _DW


def init_device(sn, package_name=''):
    """执行前初始化：force-stop app，确保干净状态"""
    safe_print('--- 初始化 ---')
    dw = _dw(sn)
    if package_name:
        dw.stop_app(package_name)
        safe_print(f'  force-stop {package_name}')
    # 清理设备端临时文件（一次 subprocess 足矣）
    subprocess.run(f'hdc -t {sn} shell "rm -f /data/local/tmp/layout_*.json /data/local/tmp/record.csv"',
                  shell=True, capture_output=True, timeout=5)
    if os.path.exists(SCREENSHOT_DIR):
        for f in os.listdir(SCREENSHOT_DIR):
            if f.endswith('.jpeg'):
                os.remove(os.path.join(SCREENSHOT_DIR, f))
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)
    safe_print('  初始化完成')


def cleanup(sn, package_name=''):
    """执行后清理：回到桌面，清理临时文件"""
    safe_print('--- 清理 ---')
    dw = _dw(sn)
    dw.send_key(3)  # KEYCODE_HOME
    time.sleep(1)
    if package_name:
        dw.stop_app(package_name)
    safe_print('  清理完成')


def _detect_page_type(texts, nodes, pkg):
    """D11：从UI树文本和节点数推断页面类型（轻量版，供debug_perceive使用）

    逻辑与 PerceiveTool._detect_page_type 对齐，但仅依赖texts和nodes列表，
    不依赖 UITreeHelper 实例。
    注意：is_xcomponent默认对未知包名返回True（安全降级），但如果有文本内容，
    仍然尝试推断page_type；仅在无有效文本时才返回'xcomponent'。
    """
    nc = len(nodes)
    from ui_tree_helper.app_profiles import is_xcomponent
    is_xc = is_xcomponent(pkg)

    # XComponent App且无有效文本时，无法推断page_type
    if is_xc and not texts:
        return 'xcomponent'

    # 结算页
    if any('提交订单' in t for t in texts) or any('收货地址' in t for t in texts):
        return 'checkout'
    has_tabbar = any(t in texts for t in ['首页', '我的', '购物车'])
    if nc > 100 and len(texts) <= 8 and not has_tabbar:
        return 'checkout'

    # 购物车
    has_cart = any('购物车' in t for t in texts)
    has_checkout = any('去结算' in t for t in texts)
    has_unsel = any(t in ('未选中', '未勾选') for t in texts)
    if has_cart and (has_checkout or has_unsel):
        return 'cart'
    if has_cart:
        # 购物车标题在顶部(y<0.3h)
        cart_in_title = any(
            n.get('text', '') and '购物车' in n.get('text', '') and
            n.get('bounds', '') and
            int(re.findall(r'\[(\d+),(\d+)\]', n.get('bounds', ''))[1][1]) < 800
            for n in nodes if re.findall(r'\[(\d+),(\d+)\]', n.get('bounds', ''))
        )
        if cart_in_title:
            return 'cart'

    # 桌面
    if nc < 250 and not any('京东' in t for t in texts):
        return 'desktop'

    # 首页（有"首页"+"我的"）
    if any('首页' in t for t in texts) and any('我的' in t for t in texts):
        return 'home'

    # 搜索结果
    if any('搜索' in t for t in texts) and nc > 200:
        return 'search'

    # XComponent App有文本但无法匹配具体页面类型
    if is_xc:
        return 'xcomponent'

    return 'unknown'


def perceive(sn, step_name, dw, run_id=''):
    """感知当前页面（UI树 + 截图 + 页面类型），全部走 socket，~2s/步"""
    # 1. UI树（socket ~1.3s，内部已并行 dumpLayout+hidumper）
    raw = dw.dump_hierarchy_fast()
    nodes, display_size = traverse_dump_layout(raw) if raw else ([], [0, 0])
    pkg = get_foreground_package(sn)
    texts = [n.get('text', '') for n in nodes
             if n.get('text', '') and not re.match(r'^[\d:,.\s]+$', n.get('text', ''))]
    # D11：添加页面类型判断
    page_type = _detect_page_type(texts, nodes, pkg)
    tree = {'nodes': nodes, 'package': pkg, 'display_size': display_size, 'page_type': page_type}
    # 缓存UI树供 execute_action 的 tap 查找坐标
    execute_action._last_tree = tree
    safe_print(f'  [{step_name}] pkg={pkg} nodes={len(nodes)} page={page_type} texts={texts[:6]}')

    # 2. 截图（socket ~0.8s）
    try:
        ss_name = f'{step_name}.jpeg'
        if run_id:
            ss_name = f'{run_id}_{step_name}.jpeg'
        ss_path = f'{SCREENSHOT_DIR}/{ss_name}'
        dw.screenshot_fast(ss_path)
        safe_print(f'  [{step_name}] 截图已保存: {ss_path}')
    except Exception as e:
        safe_print(f'  [{step_name}] 截图失败: {e}')
    return tree


def dismiss_popup(tree, dw):
    """检测并关闭弹窗（坐标优先，XComponent 友好）"""
    if not tree:
        return False
    for n in tree.get('nodes', []):
        t = n.get('text', '').strip()
        if t in POPUP_KEYWORDS:
            bounds = n.get('bounds', '')
            m = re.findall(r'\[(\d+),(\d+)\]', bounds)
            if m:
                cx = (int(m[0][0]) + int(m[1][0])) // 2
                cy = (int(m[0][1]) + int(m[1][1])) // 2
                dw.tap(cx, cy)   # socket 版 click
                safe_print(f'  弹窗关闭: {t} at ({cx},{cy})')
                time.sleep(1)
                return True
    return False


def execute_action(dw, action, step, sn):
    """执行一个ActionDefinition（坐标优先，socket版）"""
    atype = action.action_type
    target = action.target
    params = action.normalized_params or action.params

    if atype == 'launch_app':
        pkg = params.get('package_name', params.get('package', ''))
        ability = params.get('ability', 'EntryAbility')
        dw.start_app(pkg, ability)
        time.sleep(4)

    elif atype == 'tap':
        x, y = target.get('x', 0), target.get('y', 0)
        if x and y:
            dw.tap(x, y)
        else:
            # 无坐标时从UI树查找目标bounds，计算中心坐标
            text_val = target.get('text', target.get('value', ''))
            if text_val and hasattr(execute_action, '_last_tree'):
                found = _find_node_center(execute_action._last_tree, text_val)
                if found:
                    dw.tap(found[0], found[1])
                    safe_print(f'  tap via UI树: "{text_val}" at ({found[0]},{found[1]})')
                else:
                    safe_print(f'  警告: UI树未找到 "{text_val}"')
            elif text_val:
                safe_print(f'  警告: tap无坐标且无UI树，text="{text_val}"未执行')
            else:
                safe_print(f'  警告: tap无坐标且无text，target={target}')
        time.sleep(2)

    elif atype in ('swipe', 'fling'):
        x1 = target.get('x', 630)
        y1 = target.get('y', 1360)
        direction = params.get('direction', 'UP').upper()
        vel = params.get('velocity_px_s') or max(int(params.get('speed', 0)*1000), 2000)
        if atype == 'fling' and vel < 4000:
            vel = 4000
        elif atype == 'swipe' and vel < 2000:
            vel = 2000
        dist = params.get('distance_px', 1200)
        if dist < 1200:
            dist = 1200
        dx, dy = {'UP': (0, -1), 'DOWN': (0, 1), 'LEFT': (-1, 0), 'RIGHT': (1, 0)}[direction]
        dw.swipe(x1, y1, x1 + dx*dist, y1 + dy*dist, vel)
        time.sleep(2)

    elif atype == 'double_click':
        x, y = target.get('x', 0), target.get('y', 0)
        if x and y:
            dw.tap(x, y)
            time.sleep(0.1)
            dw.tap(x, y)
        else:
            text_val = target.get('text', target.get('value', ''))
            if text_val and hasattr(execute_action, '_last_tree'):
                found = _find_node_center(execute_action._last_tree, text_val)
                if found:
                    dw.tap(found[0], found[1])
                    time.sleep(0.1)
                    dw.tap(found[0], found[1])
        time.sleep(2)

    elif atype == 'long_press':
        x, y = target.get('x', 0), target.get('y', 0)
        if x and y:
            # 长按：连续tap模拟（DeviceWrapper无long_press via socket）
            dw.tap(x, y)
            time.sleep(1)
        else:
            text_val = target.get('text', target.get('value', ''))
            if text_val and hasattr(execute_action, '_last_tree'):
                found = _find_node_center(execute_action._last_tree, text_val)
                if found:
                    dw.tap(found[0], found[1])
                    time.sleep(1)
        time.sleep(2)

    elif atype == 'back':
        dw.send_key(2)  # KEYCODE_BACK
        time.sleep(2)

    elif atype == 'home':
        dw.send_key(3)  # KEYCODE_HOME
        time.sleep(2)

    elif atype == 'recent':
        dw.send_key(10)  # KEYCODE_RECENT
        time.sleep(2)

    elif atype == 'input_text':
        text = params.get('text', '')
        x, y = target.get('x', 0), target.get('y', 0)
        if x and y:
            dw.tap(x, y)
            time.sleep(1)
        if text:
            dw.input_text(x, y, text)
            safe_print(f'  输入文本: {text}')
        time.sleep(2)

    else:
        safe_print(f'  未知动作: {atype}')
        time.sleep(1)


def main():
    parser = argparse.ArgumentParser(description='逐步感知执行FlowDefinition')
    parser.add_argument('flow_json', help='FlowDefinition JSON文件')
    parser.add_argument('-s', '--sn', required=True, help='设备序列号')
    parser.add_argument('--start', type=int, default=1, help='起始步骤(1-based)')
    parser.add_argument('--end', type=int, default=0, help='结束步骤(0=全部)')
    args = parser.parse_args()

    flow = FlowDefinition.from_json(args.flow_json)
    sn = args.sn
    pkg = flow.package_name
    dw = _dw(sn)
    run_id = os.path.basename(args.flow_json).replace('_flow.json', '').replace('_flow', '')

    # 初始化
    init_device(sn, pkg)

    steps = flow.steps
    if args.start > 1:
        steps = steps[args.start - 1:]
    if args.end > 0:
        steps = steps[:args.end - args.start + 1]

    safe_print(f'\n共{len(steps)}步，从步骤{args.start}开始\n')

    errors = []
    for step in steps:
        safe_print(f'=== Step {step.index}: {step.description} ===')
        try:
            execute_action(dw, step.action, step, sn)
        except Exception as e:
            errors.append(f'Step {step.index} 执行失败: {e}')
            safe_print(f'  执行异常: {e}')

        # 感知验证
        tree = perceive(sn, f'step{step.index}', dw, run_id)

        # 检查感知结果
        if tree and not tree.get('nodes'):
            errors.append(f'Step {step.index} UI树为空（可能XComponent App）')

        # 弹窗检测
        if tree:
            dismiss_popup(tree, dw)

        print()

    # 清理
    cleanup(sn, pkg)

    if errors:
        safe_print(f'\n发现{len(errors)}个问题:')
        for e in errors:
            safe_print(f'  - {e}')
    else:
        safe_print('\n所有步骤执行完毕，请检查截图验证结果')


if __name__ == '__main__':
    main()
