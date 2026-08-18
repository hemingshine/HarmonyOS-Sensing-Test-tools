"""兼容垫片: uirecord/ → record/

此模块仅用于向后兼容。所有符号已迁移到 ui_tree_helper.record 包。
请使用 from ui_tree_helper import UIRecorder 等新路径。
"""

import warnings

warnings.warn(
    "ui_tree_helper.uirecord 已迁移到 ui_tree_helper.record, 请更新导入路径",
    DeprecationWarning,
    stacklevel=2,
)

from ..record import (
    WidgetInfo, UIEvent, ConsoleParser, CSVParser, merge_events,
    UIRecorder, UIPlayer, ProcessManager, ensure_clean_state,
)

__all__ = [
    "WidgetInfo",
    "UIEvent",
    "ConsoleParser",
    "CSVParser",
    "merge_events",
    "UIRecorder",
    "UIPlayer",
    "ProcessManager",
    "ensure_clean_state",
]
