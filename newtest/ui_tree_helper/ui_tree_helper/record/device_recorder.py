"""端侧录制器：脚本在设备端运行，PC只做信号控制和数据拉取

相比DemoRecorder（PC端轮询3-5s/帧），DeviceRecorder将采集循环移到设备端，
帧率提升3-4倍（~1.15s/帧），PC端CPU占用极低。

架构：
  设备端: recorder.sh 循环 uitest dumpLayout → 去重 → 存本地
  PC端:   DeviceRecorder push脚本 → 启动 → 发STOP → 拉数据 → 解析

使用方式：
    rec = DeviceRecorder(sn="FMR0223C13000649", app_name="京东", package_name="com.jd.hm.mall")
    rec.start()          # 部署+启动设备端录制
    # ... 用户在设备上操作 ...
    rec.stop()           # 发送停止信号
    rec.pull("./recording")  # 拉取数据到PC
    flow = rec.parse("./recording")  # 解析为FlowDefinition
    # 或一键操作：
    flow = rec.record()  # start → 等待stop信号 → pull → parse
"""

import os
import json
import time
import logging
import subprocess
import re
from pathlib import Path
from typing import Optional, List, Dict, Any

from .models import ActionDefinition, StepDefinition, FlowDefinition
from .snapshot import (
    traverse_dump_layout,
    compute_snapshot_diff,
    is_significant_transition,
    summarize_diff,
    normalize_action,
    auto_verify_rules,
)
from ..utils import get_foreground_package, hdc_shell

logger = logging.getLogger(__name__)

# 设备端路径常量
_DEVICE_BASE = "/data/local/tmp/urec"
_DEVICE_SNAPSHOTS = f"{_DEVICE_BASE}/snapshots"
_DEVICE_META = f"{_DEVICE_BASE}/meta.log"
_DEVICE_STOP = f"{_DEVICE_BASE}/STOP"
_DEVICE_SCRIPT = f"{_DEVICE_BASE}/recorder.sh"


class DeviceRecorder:
    """端侧录制器

    将 recorder.sh 推送到设备端运行，PC端仅做信号控制和数据拉取。
    产出 FlowDefinition，与 DemoRecorder 完全兼容。
    """

    def __init__(self, sn: str, app_name: str = "", package_name: str = "",
                 poll_interval_ms: int = 800):
        """
        @param sn: 设备序列号
        @param app_name: 应用名称
        @param package_name: 应用包名
        @param poll_interval_ms: 端侧采集间隔(毫秒)，默认800
        """
        self.sn = sn
        self.app_name = app_name
        self.package_name = package_name
        self.poll_interval_ms = poll_interval_ms
        self._script_dir = Path(__file__).parent / "device_scripts"
        self._recording_dir = ""

    # ─────────────────────────────────────────────
    # 核心流程
    # ─────────────────────────────────────────────

    def start(self) -> bool:
        """部署脚本并启动设备端后台录制

        Returns: True 成功启动，False 失败
        """
        # 1. 清理旧数据
        self._hdc_shell(f"rm -rf {_DEVICE_BASE}")
        self._hdc_shell(f"mkdir -p {_DEVICE_SNAPSHOTS}")

        # 2. 推送 recorder.sh
        script_path = self._script_dir / "recorder.sh"
        if not script_path.exists():
            raise FileNotFoundError(f"录制脚本不存在: {script_path}")

        result = subprocess.run(
            f'hdc -t {self.sn} file send "{script_path}" {_DEVICE_SCRIPT}',
            shell=True, capture_output=True, text=True, timeout=10000
        )
        if result.returncode != 0:
            logger.error(f"推送脚本失败: {result.stderr}")
            return False

        # 3. 赋予执行权限
        self._hdc_shell(f"chmod 777 {_DEVICE_SCRIPT}")

        # 4. 后台启动录制
        self._hdc_shell(
            f"sh {_DEVICE_SCRIPT} {self.poll_interval_ms} >/dev/null 2>&1 &"
        )

        # 5. 等待一秒确认启动
        time.sleep(1)
        check = self._hdc_shell(f"cat {_DEVICE_META} 2>/dev/null")
        if "urec_meta_start" not in check:
            logger.warning("端侧录制可能未成功启动")
            return False

        logger.info(f"端侧录制已启动: {self.sn}, 间隔{self.poll_interval_ms}ms")
        return True

    def stop(self, timeout: float = 30) -> bool:
        """发送停止信号并等待设备端脚本退出

        @param timeout: 等待超时(秒)
        Returns: True 正常停止，False 超时
        """
        # 发送STOP信号
        self._hdc_shell(f"touch {_DEVICE_STOP}")

        # 等待脚本退出（STOP文件被删除表示脚本已退出）
        deadline = time.time() + timeout
        while time.time() < deadline:
            result = self._hdc_shell(f"ls {_DEVICE_STOP} 2>/dev/null")
            if not result.strip():
                # STOP文件已被删除，脚本已退出
                logger.info("端侧录制已停止")
                return True
            time.sleep(0.5)

        logger.warning("等待端侧录制停止超时")
        return False

    def pull(self, output_dir: str = "./device_recording") -> str:
        """拉取录制数据到PC

        @param output_dir: PC端保存目录
        Returns: 保存目录路径
        """
        os.makedirs(output_dir, exist_ok=True)
        snapshots_dir = os.path.join(output_dir, "snapshots")
        os.makedirs(snapshots_dir, exist_ok=True)

        # 拉取 meta.log
        meta_local = os.path.join(output_dir, "meta.log")
        subprocess.run(
            f'hdc -t {self.sn} file recv {_DEVICE_META} "{meta_local}"',
            shell=True, capture_output=True, text=True, timeout=30000
        )

        # 拉取所有snapshot文件
        # 先获取文件列表
        file_list = self._hdc_shell(f"ls {_DEVICE_SNAPSHOTS}/ 2>/dev/null")
        snapshot_files = [f.strip() for f in file_list.strip().split('\n')
                         if f.strip().startswith('snapshot_') and f.strip().endswith('.json')]

        for sf in snapshot_files:
            remote = f"{_DEVICE_SNAPSHOTS}/{sf}"
            local = os.path.join(snapshots_dir, sf)
            subprocess.run(
                f'hdc -t {self.sn} file recv {remote} "{local}"',
                shell=True, capture_output=True, text=True, timeout=30000
            )

        self._recording_dir = output_dir
        logger.info(f"拉取完成: {len(snapshot_files)}个快照 → {output_dir}")
        return output_dir

    def parse(self, recording_dir: str = None) -> FlowDefinition:
        """解析录制数据为FlowDefinition

        读取meta.log和snapshot JSON文件，复用现有的diff/transition检测逻辑。

        @param recording_dir: 录制数据目录（默认使用上次pull的目录）
        Returns: FlowDefinition
        """
        rec_dir = recording_dir or self._recording_dir
        if not rec_dir:
            raise ValueError("未指定录制数据目录")

        # 1. 解析meta.log
        meta_path = os.path.join(rec_dir, "meta.log")
        frames = self._parse_meta(meta_path)

        if not frames:
            logger.warning("无有效录制帧")
            return FlowDefinition(app_name=self.app_name, package_name=self.package_name)

        # 2. 逐帧读取JSON并构建snapshot
        snapshots = []
        for frame in frames:
            snap_path = os.path.join(rec_dir, "snapshots", f"snapshot_{frame['seq']}.json")
            if os.path.exists(snap_path):
                snapshot = self._parse_snapshot_file(snap_path, frame)
                snapshots.append(snapshot)
            else:
                logger.debug(f"跳过缺失的快照: {snap_path}")

        # 3. 检测显著跳转
        transitions = []
        for i in range(1, len(snapshots)):
            prev, curr = snapshots[i - 1], snapshots[i]
            diff = compute_snapshot_diff(prev, curr)
            if is_significant_transition(diff):
                transitions.append({
                    "index": len(transitions),
                    "from_snapshot": i - 1,
                    "to_snapshot": i,
                    "diff_summary": summarize_diff(diff),
                    "diff_detail": diff,
                })

        # 4. 为每个跳转创建StepDefinition
        steps = []
        device_info = {}
        if frames:
            # 从第一帧提取设备信息
            device_info = {
                "sn": self.sn,
                "display_size": frames[0].get("display_size", [0, 0]),
            }

        for t in transitions:
            from_idx = t["from_snapshot"]
            to_idx = t["to_snapshot"]
            pre = snapshots[from_idx] if from_idx < len(snapshots) else None
            post = snapshots[to_idx] if to_idx < len(snapshots) else None

            # 默认动作为tap（用户需要后续标注）
            action = ActionDefinition(
                action_type="tap",
                target={"by": "text", "value": ""},
                params={},
                normalized_params={}
            )
            action = normalize_action(action)

            verify = auto_verify_rules(pre or {}, post or {}, action) if (pre and post) else {}

            step = StepDefinition(
                index=len(steps) + 1,
                description=f"{len(steps) + 1}、{t['diff_summary']}",
                action=action,
                pre_snapshot=pre,
                post_snapshot=post,
                verify_rules=verify,
            )
            steps.append(step)

        return FlowDefinition(
            app_name=self.app_name,
            package_name=self.package_name,
            device_info=device_info,
            steps=steps,
        )

    def record(self, output_dir: str = None,
               on_started=None, on_stopping=None) -> FlowDefinition:
        """一键录制流程

        start → 等待用户操作（通过stop信号文件控制）→ stop → pull → parse

        @param output_dir: 录制输出目录
        @param on_started: 录制启动后的回调
        @param on_stopping: 准备停止前的回调
        Returns: FlowDefinition
        """
        rec_dir = output_dir or f"./device_recording_{time.strftime('%Y%m%d_%H%M%S')}"

        # 确保输出目录存在（stop文件需要写入）
        os.makedirs(rec_dir, exist_ok=True)

        # 启动
        if not self.start():
            raise RuntimeError("端侧录制启动失败")

        if on_started:
            on_started()

        # 等待停止信号（PC端创建 stop 文件）
        stop_file = os.path.join(rec_dir, ".stop")
        logger.info(f"端侧录制进行中... 创建 {stop_file} 文件停止录制")
        while not os.path.exists(stop_file):
            time.sleep(1)

        if on_stopping:
            on_stopping()

        # 停止
        self.stop()

        # 拉取+解析
        self.pull(rec_dir)
        return self.parse(rec_dir)

    # ─────────────────────────────────────────────
    # 元数据解析
    # ─────────────────────────────────────────────

    @staticmethod
    def _parse_meta(meta_path: str) -> List[Dict[str, Any]]:
        """解析meta.log，返回帧列表"""
        frames = []
        if not os.path.exists(meta_path):
            return frames

        with open(meta_path, 'r', encoding='utf-8', errors='replace') as f:
            for line in f:
                line = line.strip()
                if line.startswith('#') or not line:
                    continue
                # 格式: 0001|1234567890123456789|161261|com.jd.hm.mall|[0,0][1260,2720]
                parts = line.split('|')
                if len(parts) >= 4:
                    frame = {
                        "seq": parts[0],
                        "timestamp_ns": int(parts[1]) if parts[1].isdigit() else 0,
                        "size": int(parts[2]) if parts[2].isdigit() else 0,
                        "package": parts[3] if len(parts) > 3 else "",
                        "display_size": [],
                    }
                    # 解析屏幕尺寸
                    if len(parts) > 4:
                        m = re.match(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', parts[4])
                        if m:
                            frame["display_size"] = [int(m.group(3)), int(m.group(4))]
                    frames.append(frame)
        return frames

    @staticmethod
    def _parse_snapshot_file(filepath: str, frame: dict) -> dict:
        """解析设备端dump的JSON文件为snapshot格式

        与 capture_ui_tree_via_hdc() 产出相同格式，
        确保 compute_snapshot_diff / is_significant_transition 可复用。
        """
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                tree_data = json.load(f)
        except Exception:
            return {"timestamp": 0, "nodes": [], "package": "", "display_size": [0, 0]}

        # 使用 snapshot.traverse_dump_layout 解析控件树
        nodes, display_size = traverse_dump_layout(tree_data, frame.get("display_size", [0, 0]))

        timestamp_s = frame.get("timestamp_ns", 0) / 1e9 if frame.get("timestamp_ns") else 0

        return {
            "timestamp": timestamp_s,
            "nodes": nodes,
            "package": frame.get("package", ""),
            "display_size": display_size,
        }

    # ─────────────────────────────────────────────
    # 辅助方法
    # ─────────────────────────────────────────────

    def _hdc_shell(self, cmd: str, timeout: int = 15000) -> str:
        """执行hdc shell命令"""
        return hdc_shell(self.sn, cmd, timeout=timeout)

    def get_status(self) -> dict:
        """获取设备端录制状态"""
        meta = self._hdc_shell(f"cat {_DEVICE_META} 2>/dev/null")
        snapshot_count = 0
        for line in meta.strip().split('\n'):
            if line.strip() and not line.startswith('#'):
                snapshot_count += 1

        running = "urec_meta_start" in meta and "urec_meta_stop" not in meta

        return {
            "running": running,
            "snapshot_count": snapshot_count,
            "meta_content": meta,
        }

    def cleanup_device(self):
        """清理设备端录制数据"""
        self._hdc_shell(f"rm -rf {_DEVICE_BASE}")
