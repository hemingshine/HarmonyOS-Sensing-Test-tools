"""兼容垫片: flow/ → record/

此模块仅用于向后兼容。所有符号已迁移到 ui_tree_helper.record 包。
请使用 from ui_tree_helper import DemoRecorder 等新路径。
"""

import warnings

warnings.warn(
    "ui_tree_helper.flow 已迁移到 ui_tree_helper.record, 请更新导入路径",
    DeprecationWarning,
    stacklevel=2,
)

from ..record import (
    ActionDefinition, StepDefinition, FlowDefinition,
    FlowPlayer, PlayResult, StepResult, VerifyResult,
    FlowCodeGen, DemoRecorder, DeviceRecorder,
)

__all__ = [
    "ActionDefinition",
    "StepDefinition",
    "FlowDefinition",
    "FlowPlayer",
    "PlayResult",
    "StepResult",
    "VerifyResult",
    "FlowCodeGen",
    "DemoRecorder",
    "DeviceRecorder",
]
