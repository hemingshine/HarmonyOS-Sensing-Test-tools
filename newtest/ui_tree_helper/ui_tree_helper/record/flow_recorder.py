"""UI自动化演示录制器 - 两阶段录制 (DemoRecorder)

阶段1：自动采集 — 用户在设备上自由操作，录制器每隔一定时间轮询UI树快照
阶段2：事后标注 — 录制完成后，识别关键状态跳转，由AI/用户标注每个跳转的动作
"""

import os
import time
import threading
from typing import Optional, List, Dict, Any

from .models import ActionDefinition, StepDefinition, FlowDefinition
from .snapshot import (
    capture_ui_tree_via_hdc,
    compute_snapshot_diff,
    is_significant_transition,
    summarize_diff,
    normalize_action,
    auto_verify_rules,
)


class DemoRecorder:
    """两阶段演示录制器"""

    def __init__(self, sn: str, app_name: str, package_name: str,
                 output_dir: str = "demo_recordings", poll_interval: float = 2.0):
        self.sn = sn
        self.app_name = app_name
        self.package_name = package_name
        self.output_dir = output_dir
        self.poll_interval = poll_interval

        self._snapshots: List[dict] = []
        self._steps: List[StepDefinition] = []
        self._undo_stack: List[StepDefinition] = []
        self._capture_running = False
        self._capture_thread: Optional[threading.Thread] = None
        self._device_info: dict = {}

    # --- 阶段1：自动采集 ---

    def start_capture(self) -> dict:
        """开始采集UI树快照。返回初始快照。"""
        self._snapshots = []
        self._steps = []
        self._undo_stack = []
        self._capture_running = True

        initial = capture_ui_tree_via_hdc(self.sn)
        self._snapshots.append(initial)
        self._device_info = {
            "sn": self.sn,
            "display_size": initial.get('display_size', [0, 0]),
        }

        self._capture_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._capture_thread.start()

        return initial

    def _poll_loop(self):
        """后台轮询UI树"""
        while self._capture_running:
            time.sleep(self.poll_interval)
            if not self._capture_running:
                break
            try:
                snapshot = capture_ui_tree_via_hdc(self.sn)
                if self._snapshots:
                    last = self._snapshots[-1]
                    if (snapshot.get('package') == last.get('package') and
                            len(snapshot.get('nodes', [])) == len(last.get('nodes', []))):
                        continue
                self._snapshots.append(snapshot)
            except Exception:
                pass

    def stop_capture(self) -> List[dict]:
        """停止采集，返回所有快照列表"""
        self._capture_running = False
        if self._capture_thread:
            self._capture_thread.join(timeout=5)
        return list(self._snapshots)

    def capture_ui_tree(self) -> dict:
        """手动捕获当前UI树（不通过轮询）"""
        return capture_ui_tree_via_hdc(self.sn)

    # --- 阶段2：事后标注 ---

    def get_transitions(self, snapshots: List[dict] = None) -> List[dict]:
        """从采集的快照中检测显著状态跳转"""
        if snapshots is None:
            snapshots = self._snapshots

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
        return transitions

    def build_step_from_transition(self, transition: dict,
                                   action_type: str, description: str,
                                   target: dict = None, params: dict = None) -> StepDefinition:
        """从跳转+标注创建步骤定义"""
        from_idx = transition['from_snapshot']
        to_idx = transition['to_snapshot']
        pre = self._snapshots[from_idx] if from_idx < len(self._snapshots) else None
        post = self._snapshots[to_idx] if to_idx < len(self._snapshots) else None

        if target is None:
            target = {}

        action = ActionDefinition(
            action_type=action_type,
            target=target,
            params=params or {},
            normalized_params={}
        )
        action = normalize_action(action)

        verify = auto_verify_rules(pre or {}, post or {}, action) if (pre and post) else {}

        step = StepDefinition(
            index=len(self._steps) + 1,
            description=description,
            action=action,
            pre_snapshot=pre,
            post_snapshot=post,
            verify_rules=verify,
        )
        self._steps.append(step)
        self._undo_stack.clear()
        return step

    def add_step(self, action_type: str, description: str,
                 target: dict = None, params: dict = None,
                 pre_snapshot: dict = None, post_snapshot: dict = None) -> StepDefinition:
        """直接添加一个步骤（不基于跳转检测，手动指定）"""
        action = ActionDefinition(
            action_type=action_type,
            target=target or {},
            params=params or {},
            normalized_params={}
        )
        action = normalize_action(action)

        verify = auto_verify_rules(pre_snapshot or {}, post_snapshot or {}, action) if (pre_snapshot and post_snapshot) else {}

        step = StepDefinition(
            index=len(self._steps) + 1,
            description=description,
            action=action,
            pre_snapshot=pre_snapshot,
            post_snapshot=post_snapshot,
            verify_rules=verify,
        )
        self._steps.append(step)
        self._undo_stack.clear()
        return step

    # --- Undo/Redo ---

    def undo(self) -> Optional[StepDefinition]:
        if not self._steps:
            return None
        step = self._steps.pop()
        self._undo_stack.append(step)
        self._reindex_steps()
        return step

    def redo(self) -> Optional[StepDefinition]:
        if not self._undo_stack:
            return None
        step = self._undo_stack.pop()
        step.index = len(self._steps) + 1
        self._steps.append(step)
        return step

    def replace_step(self, step_index: int, action_type: str,
                     description: str, target: dict = None,
                     params: dict = None) -> StepDefinition:
        if step_index < 1 or step_index > len(self._steps):
            return None

        old_step = self._steps[step_index - 1]
        action = ActionDefinition(
            action_type=action_type,
            target=target or {},
            params=params or {},
            normalized_params={}
        )
        action = normalize_action(action)

        verify = auto_verify_rules(
            old_step.pre_snapshot or {}, old_step.post_snapshot or {}, action
        ) if (old_step.pre_snapshot and old_step.post_snapshot) else {}

        new_step = StepDefinition(
            index=step_index,
            description=description,
            action=action,
            pre_snapshot=old_step.pre_snapshot,
            post_snapshot=old_step.post_snapshot,
            verify_rules=verify,
            is_redo=True,
        )
        self._steps[step_index - 1] = new_step
        return new_step

    def insert_step(self, after_index: int, action_type: str,
                    description: str, target: dict = None,
                    params: dict = None) -> StepDefinition:
        if after_index < 0 or after_index > len(self._steps):
            return None

        action = ActionDefinition(
            action_type=action_type,
            target=target or {},
            params=params or {},
            normalized_params={}
        )
        action = normalize_action(action)

        step = StepDefinition(
            index=after_index + 1,
            description=description,
            action=action,
            pre_snapshot=None,
            post_snapshot=None,
            verify_rules={},
        )
        self._steps.insert(after_index, step)
        self._reindex_steps()
        self._undo_stack.clear()
        return step

    def delete_step(self, step_index: int) -> Optional[StepDefinition]:
        if step_index < 1 or step_index > len(self._steps):
            return None
        step = self._steps.pop(step_index - 1)
        self._reindex_steps()
        self._undo_stack.clear()
        return step

    def _reindex_steps(self):
        for i, step in enumerate(self._steps):
            step.index = i + 1

    # --- 摘要与持久化 ---

    def get_summary(self) -> dict:
        return {
            "app_name": self.app_name,
            "package_name": self.package_name,
            "snapshot_count": len(self._snapshots),
            "step_count": len(self._steps),
            "undo_stack_size": len(self._undo_stack),
            "steps": [f"{s.index}. {s.description}" for s in self._steps],
        }

    def finish(self) -> FlowDefinition:
        return FlowDefinition(
            app_name=self.app_name,
            package_name=self.package_name,
            device_info=self._device_info,
            steps=list(self._steps),
            created_at=time.strftime("%Y%m%d_%H%M%S"),
        )

    def save(self, filename: str = None) -> str:
        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir, exist_ok=True)

        if filename is None:
            filename = f"{self.app_name}_{time.strftime('%Y%m%d_%H%M%S')}.json"

        filepath = os.path.join(self.output_dir, filename)
        flow = self.finish()
        flow.to_json(filepath)
        return filepath

    @classmethod
    def load(cls, filepath: str) -> 'DemoRecorder':
        flow = FlowDefinition.from_json(filepath)
        recorder = cls(
            sn=flow.device_info.get('sn', ''),
            app_name=flow.app_name,
            package_name=flow.package_name,
        )
        recorder._device_info = flow.device_info
        recorder._steps = list(flow.steps)
        recorder._snapshots = []
        seen_timestamps = set()
        for step in recorder._steps:
            for snap in [step.pre_snapshot, step.post_snapshot]:
                if snap and snap.get('timestamp') not in seen_timestamps:
                    recorder._snapshots.append(snap)
                    seen_timestamps.add(snap.get('timestamp'))
        return recorder
