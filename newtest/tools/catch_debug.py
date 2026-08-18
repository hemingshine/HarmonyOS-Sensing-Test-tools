#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""catch_debug — 批量冒烟扫描所有 *_flow.json (FlowDefinition)，记录通过/失败。

注意：本工具是 debug_perceive 的批量入口，扫描本工具生成的 FlowDefinition。
**不是** debug 阶段1 的全量扫描入口——阶段1 用宿主 current_test/catch_app_mem_info_debug.py
跑原生 .py 用例（见 docs/debug_knowledge.md §一 步骤1 与 AGENTS.md 调试工作流）。
用法: python tools/catch_debug.py -s <SN> [--dir .] [--skip 京东]
"""
import sys
import os
import json
import time
import argparse
import subprocess

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def scan_all(sn, flow_dir, skip_apps=None):
    """遍历 flow_dir 下所有 *_flow.json，用 debug_perceive 跑一遍，记录结果。"""
    from ui_tree_helper.utils import safe_print

    skip_apps = skip_apps or []
    flows = sorted(f for f in os.listdir(flow_dir) if f.endswith('_flow.json'))
    if not flows:
        safe_print(f'未找到 *_flow.json 文件: {flow_dir}')
        return []

    results = []
    for f in flows:
        flow_path = os.path.join(flow_dir, f)
        # 读 app_name 判断是否跳过
        with open(flow_path, encoding='utf-8') as fp:
            app_name = json.load(fp).get('app_name', '')
        if any(skip in app_name for skip in skip_apps):
            safe_print(f'[SKIP] {f} ({app_name})')
            results.append({'file': f, 'app': app_name, 'status': 'SKIPPED'})
            continue

        safe_print(f"\n{'='*60}\n[RUN] {f} ({app_name})\n{'='*60}")
        # 调 debug_perceive（单进程，避免 socket 冲突）
        r = subprocess.run(
            [sys.executable,
             os.path.join(os.path.dirname(__file__), 'debug_perceive.py'),
             flow_path, '-s', sn],
            capture_output=True, text=True, timeout=1800)
        ok = r.returncode == 0 and '问题' not in r.stdout
        results.append({'file': f, 'app': app_name,
                        'status': 'PASS' if ok else 'FAIL',
                        'log': r.stdout[-500:] if r.stdout else ''})
        safe_print(f"[{'PASS' if ok else 'FAIL'}] {f}")

    # 汇总
    safe_print(f"\n{'='*60}\n全量扫描汇总:")
    for r in results:
        safe_print(f"  {r['file']}: {r['status']}")
    passed = sum(1 for r in results if r['status'] == 'PASS')
    safe_print(f"\n通过 {passed}/{len(results)}")

    # 写报告
    report = os.path.join(flow_dir, f'catch_report_{int(time.time())}.json')
    with open(report, 'w', encoding='utf-8') as fp:
        json.dump(results, fp, ensure_ascii=False, indent=2)
    safe_print(f"报告: {report}")
    return results


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='全量扫描所有用例 FlowDefinition')
    p.add_argument('-s', '--sn', required=True, help='设备序列号')
    p.add_argument('--dir', default='.', help='FlowDefinition 目录')
    p.add_argument('--skip', nargs='*', default=['京东'], help='跳过的App')
    a = p.parse_args()
    scan_all(a.sn, a.dir, a.skip)
