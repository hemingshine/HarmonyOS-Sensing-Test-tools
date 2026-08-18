"""录制/回放/代码生成统一框架

合并自原 flow/ 和 uirecord/ 包，提供:
- flow录制: DemoRecorder, DeviceRecorder, SocketRecorder
- 事件录制: UIRecorder (uitest uiRecord)
- 混合录制: HybridRecorder (触控+跳转并行)
- 回放: FlowPlayer, UIPlayer
- 代码生成: FlowCodeGen
- 进程管理: ProcessManager
- 数据模型: ActionDefinition, StepDefinition, FlowDefinition, WidgetInfo, UIEvent
"""

from .models import ActionDefinition, StepDefinition, FlowDefinition, WidgetInfo, UIEvent
from .flow_recorder import DemoRecorder
from .device_recorder import DeviceRecorder
from .socket_recorder import SocketRecorder
from .hybrid_recorder import HybridRecorder
from .flow_player import FlowPlayer, PlayResult, StepResult, VerifyResult
from .event_parser import ConsoleParser, CSVParser, merge_events
from .event_recorder import UIRecorder
from .event_player import UIPlayer
from .process import ProcessManager, ensure_clean_state
from .codegen import FlowCodeGen
from .snapshot import (
    traverse_dump_layout, capture_ui_tree_via_hdc,
    compute_snapshot_diff, is_significant_transition,
    summarize_diff, normalize_action, auto_verify_rules,
)

__all__ = [
    # 数据模型
    "ActionDefinition",
    "StepDefinition",
    "FlowDefinition",
    "WidgetInfo",
    "UIEvent",
    # flow 录制
    "DemoRecorder",
    "DeviceRecorder",
    "SocketRecorder",
    # 混合录制
    "HybridRecorder",
    # 回放
    "FlowPlayer",
    "PlayResult",
    "StepResult",
    "VerifyResult",
    # 事件录制/回放
    "UIRecorder",
    "UIPlayer",
    "ConsoleParser",
    "CSVParser",
    "merge_events",
    # 进程管理
    "ProcessManager",
    "ensure_clean_state",
    # 代码生成
    "FlowCodeGen",
    # 快照工具
    "traverse_dump_layout",
    "capture_ui_tree_via_hdc",
    "compute_snapshot_diff",
    "is_significant_transition",
    "summarize_diff",
    "normalize_action",
    "auto_verify_rules",
]
