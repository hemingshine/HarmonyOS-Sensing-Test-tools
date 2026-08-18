# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""
录制/回放/代码生成统一命令行入口

合并自原 uirecord/cli.py 和 flow/capture_runner.py，提供：
- record: 事件录制 (uitest uiRecord)
- replay: 查看录制内容
- play: 回放录制事件
- flow: UI树快照录制 (DemoRecorder轮询)
- socket: 极速录制 (SocketRecorder v9)
- clean: 清理残留进程
- info: 查看设备状态

用法:
  python -m ui_tree_helper.record record -s <sn>           # 事件录制
  python -m ui_tree_helper.record record -s <sn> -t 120    # 录制120秒
  python -m ui_tree_helper.record replay file.json          # 查看录制内容
  python -m ui_tree_helper.record play file.json -s <sn>    # 回放录制
  python -m ui_tree_helper.record flow -s <sn> <app> <pkg>  # UI树快照录制
  python -m ui_tree_helper.record socket -s <sn> <out.json> # 极速录制
  python -m ui_tree_helper.record clean -s <sn>             # 清理残留进程
  python -m ui_tree_helper.record info -s <sn>              # 查看设备状态
"""

import argparse
import atexit
import sys
import os
import logging
import subprocess

from .models import UIEvent
from .event_recorder import UIRecorder
from .event_player import UIPlayer
from .process import ProcessManager
from .flow_recorder import DemoRecorder
from .hybrid_recorder import HybridRecorder
from ..utils import safe_print, sanitize_text


def _get_default_sn() -> str:
    """尝试获取默认设备SN"""
    try:
        result = subprocess.run("hdc list targets", shell=True, capture_output=True, text=True, timeout=5)
        lines = [l.strip() for l in result.stdout.strip().splitlines()
                 if l.strip() and l.strip() != '[Empty]']
        return lines[0] if lines else ""
    except Exception:
        return ""


# ─────────────────────────────────────────────
# 事件录制子命令
# ─────────────────────────────────────────────

def cmd_record(args):
    """录制命令"""
    sn = args.sn or _get_default_sn()
    if not sn:
        print("ERROR: No device SN found. Use -s to specify.")
        return 1

    recorder = UIRecorder(sn, work_dir=os.getcwd())
    output_path = args.output

    def on_event(event: UIEvent):
        widget = sanitize_text(event.from_widget.text or event.from_widget.type or event.from_widget.id or '')
        vel_s = f"vel={event.speed:.0f}" if event.speed > 0 else ""
        dur_s = f"dur={event.duration_ms:.0f}ms" if event.duration_ms > 0 else ""
        x1, y1 = event.from_point
        x2, y2 = event.to_point
        dist_s = f"dist={((x2-x1)**2+(y2-y1)**2)**0.5:.0f}px" if (x1 or y1 or x2 or y2) else ""
        safe_print(f"  #{event.event_index:2d} {event.op_type:<10} {dur_s:<12} {vel_s:<12} "
              f"({x1},{y1})→({x2},{y2}) {dist_s}  {widget}")

    # atexit兜底：进程被强杀时尝试保存已采集的事件
    def _atexit_save():
        if recorder._csv_events and not os.path.exists(output_path):
            safe_print(f"\n[atexit] 进程异常退出，尝试保存 {len(recorder._csv_events)} 个事件...")
            try:
                recorder._graceful_stop_device()
                final_events = recorder._pull_csv_final()
                events_to_save = final_events if final_events else recorder._csv_events
                recorder.save(events_to_save, output_path)
                safe_print(f"[atexit] 已保存到: {output_path}")
            except Exception as e:
                safe_print(f"[atexit] 保存失败: {e}")

    atexit.register(_atexit_save)

    print(f"Recording on device {sn}", flush=True)
    print(f"Timeout: {args.timeout}s | Auto-stop idle: {args.idle}s", flush=True)
    print(f"Output: {args.output}", flush=True)
    print(flush=True)

    events = recorder.record(
        timeout=args.timeout,
        auto_stop_idle=args.idle,
        console_output=True,
        widget_info=True,
        layout_snapshot=args.layout,
        on_event=on_event,
    )

    # 正常退出时注销atexit，避免重复保存
    atexit.unregister(_atexit_save)

    if not events:
        print("\nNo events recorded.")
        return 1

    recorder.save(events, args.output)
    recorder.print_summary(events)
    print(f"\nSaved to: {args.output}")
    return 0


def cmd_replay(args):
    """查看录制内容"""
    if not os.path.exists(args.file):
        print(f"ERROR: File not found: {args.file}")
        return 1

    events = UIRecorder.load(args.file)
    print(f"Loaded {len(events)} events from {args.file}")
    recorder = UIRecorder("")
    recorder.print_summary(events)
    return 0


def cmd_play(args):
    """回放录制事件"""
    safe_print("[提示] play 命令对 XComponent App 可能失效，"
               "推荐用 debug_perceive.py 执行 FlowDefinition")
    sn = args.sn or _get_default_sn()
    if not sn:
        print("ERROR: No device SN found. Use -s to specify.")
        return 1

    if not os.path.exists(args.file):
        print(f"ERROR: File not found: {args.file}")
        return 1

    events = UIRecorder.load(args.file)
    print(f"Loaded {len(events)} events from {args.file}")

    player = UIPlayer(sn)

    def on_before(event, idx):
        op = event.op_type
        x, y = event.from_point
        vel_s = f" vel={event.speed:.0f}" if event.speed > 0 else ""
        widget = sanitize_text(event.from_widget.text or event.from_widget.type or '', 16)
        safe_print(f"  [{idx+1}/{len(events)}] {op:<10} pos=({x},{y}){vel_s}  widget={widget}")

    def on_after(event, idx, success):
        status = "OK" if success else "FAIL"
        # 不换行，追加状态
        pass

    print(f"\nPlaying {len(events)} events on {sn} (speed={args.speed}x)...")
    result = player.play(events, speed=args.speed, on_before_step=on_before, on_after_step=on_after)

    print(f"\nPlayback result: {result['success']}/{result['total']} success")
    if result['errors']:
        print("Errors:")
        for err in result['errors']:
            print(f"  Step {err['index']+1} ({err['op_type']}): {err['reason']}")

    return 0 if result['failed'] == 0 else 1


# ─────────────────────────────────────────────
# Flow录制子命令 (原 capture_runner)
# ─────────────────────────────────────────────

def cmd_flow(args):
    """UI树快照录制命令 (DemoRecorder)"""
    sn = args.sn or _get_default_sn()
    if not sn:
        print("ERROR: No device SN found. Use -s to specify.")
        return 1

    app_name = args.app_name
    package_name = args.package_name
    output_json = args.output or f"{app_name}_{sn}.json"
    poll_interval = args.poll_interval

    recorder = DemoRecorder(sn=sn, app_name=app_name, package_name=package_name, poll_interval=poll_interval)

    # 采集初始快照
    initial = recorder.start_capture()
    safe_print(f"[REC] 录制开始: {app_name} ({package_name})")
    safe_print(f"[REC] 初始快照: {len(initial.get('nodes', []))}个节点")
    safe_print(f"[REC] 操作设备完成后，创建停止文件: {output_json}.stop")

    # 等待停止信号
    while not os.path.exists(output_json + ".stop"):
        import time
        time.sleep(1)

    # 停止采集
    snapshots = recorder.stop_capture()
    safe_print(f"[REC] 采集停止，共 {len(snapshots)} 个快照")

    # 保存快照数据（不标注，仅保存原始快照供后续处理）
    import json
    with open(output_json, 'w', encoding='utf-8') as f:
        json.dump({
            "app_name": app_name,
            "package_name": package_name,
            "device_info": {
                "sn": sn,
                "display_size": initial.get('display_size', [0, 0]),
            },
            "snapshots": snapshots,
        }, f, ensure_ascii=False, indent=2)

    # 清理停止文件
    if os.path.exists(output_json + ".stop"):
        os.remove(output_json + ".stop")

    safe_print(f"[REC] 快照已保存到: {output_json}")
    return 0


# ─────────────────────────────────────────────
# Socket录制子命令 (原 capture_bg)
# ─────────────────────────────────────────────

def cmd_socket(args):
    """极速录制命令 (SocketRecorder v9)"""
    sn = args.sn or _get_default_sn()
    if not sn:
        print("ERROR: No device SN found. Use -s to specify.")
        return 1

    output_json = args.output
    app_name = args.app_name or ""
    package_name = args.package_name or ""
    poll_interval = args.poll_interval

    # 调用 socket_recorder.main() 的逻辑
    from .socket_recorder import SocketRecorder, _text_fingerprint
    import time
    import json
    import socket
    import re
    import threading

    output_dir = os.path.dirname(output_json)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)

    safe_print(f"[REC] 连接设备 {sn}...")
    rec = SocketRecorder(sn)
    try:
        rec.connect()
    except Exception as e:
        safe_print(f"[REC] 连接失败: {e}")
        return 1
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
    return 0


# ─────────────────────────────────────────────
# 混合录制子命令
# ─────────────────────────────────────────────

def cmd_hybrid(args):
    """混合录制: 触控事件 + 页面跳转"""
    sn = args.sn or _get_default_sn()
    if not sn:
        print("ERROR: No device SN found. Use -s to specify.")
        return 1

    recorder = HybridRecorder(sn, work_dir=os.getcwd())

    def on_touch(evt):
        widget = sanitize_text(evt.from_widget.text or evt.from_widget.type or '?')
        vel_s = f"vel={evt.speed:.0f}" if evt.speed > 0 else ""
        dur_s = f"dur={evt.duration_ms:.0f}ms" if evt.duration_ms > 0 else ""
        x1, y1 = evt.from_point
        x2, y2 = evt.to_point
        safe_print(f"  #{evt.event_index:2d} {evt.op_type:<10} {dur_s:<12} {vel_s:<12} ({x1},{y1})->({x2},{y2}) {widget}")

    def on_trans(t):
        pass  # HybridRecorder内部已打印

    result = recorder.record(
        timeout=args.timeout,
        auto_stop_idle=args.idle,
        csv_poll_interval=args.csv_interval,
        on_touch_event=on_touch,
        on_transition=on_trans,
        filepath=args.output,
    )

    if not result["events"] and not result["transitions"]:
        safe_print("\n未录制到任何数据")
        return 1

    return 0


# ─────────────────────────────────────────────
# 清理/信息子命令
# ─────────────────────────────────────────────

def cmd_clean(args):
    """清理残留进程"""
    sn = args.sn or _get_default_sn()
    if not sn:
        print("ERROR: No device SN found. Use -s to specify.")
        return 1

    print(f"Cleaning processes for device {sn}...")
    pm = ProcessManager(sn)
    pm.cleanup_all()
    print("Done.")
    return 0


def cmd_device(args):
    """端侧录制（DeviceRecorder，设备端循环 dump，PC 拉数据，N5）"""
    sn = args.sn or _get_default_sn()
    if not sn:
        print("ERROR: No device SN found. Use -s to specify.")
        return 1
    from .device_recorder import DeviceRecorder
    rec = DeviceRecorder(sn=sn, app_name=args.app_name, package_name=args.package_name)
    flow = rec.record(output_dir=args.output)
    safe_print(f"[REC] 端侧录制完成: {len(flow.steps)} 步")
    return 0


def cmd_info(args):
    """查看设备状态"""
    sn = args.sn or _get_default_sn()
    if not sn:
        print("ERROR: No device SN found.")
        return 1

    print(f"Device: {sn}")

    # 设备连接
    result = subprocess.run("hdc list targets", shell=True, capture_output=True, text=True, timeout=5)
    connected = sn in result.stdout
    print(f"Connected: {connected}")

    if connected:
        # uitest版本
        ver = subprocess.run(f'hdc -t {sn} shell "uitest --version"', shell=True, capture_output=True, text=True, timeout=5)
        print(f"uitest version: {ver.stdout.strip()}")

        # uitest进程
        pm = ProcessManager(sn)
        running = pm.is_uirecord_running_on_device()
        print(f"uitest running: {running}")

    return 0


# ─────────────────────────────────────────────
# 主入口
# ─────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        prog="ui_tree_helper.record",
        description="HarmonyOS UI操作录制/回放/代码生成统一框架"
    )

    subparsers = parser.add_subparsers(dest="command", help="子命令")

    # record - 事件录制
    rec = subparsers.add_parser("record", help="录制UI操作 (uitest uiRecord)")
    rec.add_argument("-s", "--sn", default=None, help="设备SN (默认自动检测)")
    rec.add_argument("-v", "--verbose", action="store_true", help="详细日志")
    rec.add_argument("-t", "--timeout", type=float, default=300, help="最大录制时长(秒, 默认300)")
    rec.add_argument("--idle", type=float, default=0, help="无操作自动停止(秒, 0=不自动停止, 默认0)")
    rec.add_argument("-o", "--output", default="uirecord_result.json", help="输出文件路径")
    rec.add_argument("-l", "--layout", action="store_true", help="每次操作后保存布局快照")

    # replay - 查看录制内容
    replay = subparsers.add_parser("replay", help="查看录制内容")
    replay.add_argument("-s", "--sn", default=None, help="设备SN")
    replay.add_argument("file", help="录制文件路径")

    # play - 回放
    play_cmd = subparsers.add_parser("play", help="在设备上回放录制")
    play_cmd.add_argument("-s", "--sn", default=None, help="设备SN (默认自动检测)")
    play_cmd.add_argument("--speed", type=float, default=1.0, help="回放速度倍率 (默认1.0)")
    play_cmd.add_argument("file", help="录制文件路径")

    # flow - UI树快照录制
    flow = subparsers.add_parser("flow", help="UI树快照录制 (DemoRecorder轮询)")
    flow.add_argument("-s", "--sn", default=None, help="设备SN (默认自动检测)")
    flow.add_argument("app_name", help="应用名称")
    flow.add_argument("package_name", help="应用包名")
    flow.add_argument("-o", "--output", default=None, help="输出文件路径")
    flow.add_argument("--poll-interval", type=float, default=2.0, help="轮询间隔(秒, 默认2.0)")

    # socket - 极速录制
    sock = subparsers.add_parser("socket", help="极速录制 (SocketRecorder v9)")
    sock.add_argument("-s", "--sn", default=None, help="设备SN (默认自动检测)")
    sock.add_argument("output", help="输出文件路径")
    sock.add_argument("--app-name", default="", help="应用名称")
    sock.add_argument("--package-name", default="", help="应用包名")
    sock.add_argument("--poll-interval", type=float, default=0.5, help="轮询间隔(秒, 默认0.5)")

    # hybrid - 混合录制（触控+跳转）
    hyb = subparsers.add_parser("hybrid", help="混合录制: 触控事件 + 页面跳转 (低延迟)")
    hyb.add_argument("-s", "--sn", default=None, help="设备SN (默认自动检测)")
    hyb.add_argument("-t", "--timeout", type=float, default=300, help="最大录制时长(秒, 默认300)")
    hyb.add_argument("--idle", type=float, default=0, help="无操作自动停止(秒, 0=不自动停止, 默认0)")
    hyb.add_argument("-o", "--output", default="hybrid_record.json", help="输出文件路径")
    hyb.add_argument("--csv-interval", type=float, default=0.5, help="CSV轮询间隔(秒, 默认0.5)")

    # clean - 清理
    cln = subparsers.add_parser("clean", help="清理残留进程")
    cln.add_argument("-s", "--sn", default=None, help="设备SN (默认自动检测)")

    # device - 端侧录制（N5：DeviceRecorder CLI 入口）
    dev = subparsers.add_parser("device", help="端侧录制 (DeviceRecorder, 高帧率)")
    dev.add_argument("-s", "--sn", default=None, help="设备SN (默认自动检测)")
    dev.add_argument("--app-name", default="", help="应用名称")
    dev.add_argument("--package-name", default="", help="应用包名")
    dev.add_argument("-o", "--output", default="device_recording", help="输出目录")

    # info - 查看设备状态
    inf = subparsers.add_parser("info", help="查看设备状态")
    inf.add_argument("-s", "--sn", default=None, help="设备SN (默认自动检测)")

    args = parser.parse_args()

    # 日志
    level = logging.DEBUG if getattr(args, 'verbose', False) else logging.INFO
    logging.basicConfig(level=level, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")

    if args.command == "record":
        sys.exit(cmd_record(args))
    elif args.command == "replay":
        sys.exit(cmd_replay(args))
    elif args.command == "play":
        sys.exit(cmd_play(args))
    elif args.command == "flow":
        sys.exit(cmd_flow(args))
    elif args.command == "socket":
        sys.exit(cmd_socket(args))
    elif args.command == "hybrid":
        sys.exit(cmd_hybrid(args))
    elif args.command == "clean":
        sys.exit(cmd_clean(args))
    elif args.command == "device":
        sys.exit(cmd_device(args))
    elif args.command == "info":
        sys.exit(cmd_info(args))
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
