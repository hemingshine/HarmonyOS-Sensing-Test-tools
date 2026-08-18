from .models import Bounds, Node, HierarchyResult
from .parser import HierarchyParser
from .finder import XPathLiteGenerator, NodeFinder
from .core import UITreeHelper
from .device import DeviceWrapper, list_devices
from .screen_summary import TreeSummarizer, ScreenSummary
from .fail_snapshot import FailureSnapshot, SafeFinder, capture_on_fail
from .script_generator import TestScriptGenerator
from .diagnosis import DiagnosisEngine, DiagnosisResult
from .device_tool import DeviceTool
from .host_config import HostConfig, load_host_config
from .actions import (
    swipe, swipe_fast, swipe_slow,
    long_press, double_click, click_component,
    scroll_to_find, scroll_and_click,
    input_text, input_text_at_pos,
    drag, pinch_in, pinch_out,
    dismiss_popups, find_and_click, wait_for_component,
    swipe_px,
)
from .scenarios import browse_feed, enter_and_browse, navigate_to_tab, go_back_until
from .app_ops import LauncherHelper, TikTokHelper, SettingsHelper, WeChatHelper
from .constants import (
    KEYCODE_BACK, KEYCODE_HOME, KEYCODE_RECENT,
    DIRECTION_OFFSETS,
    APP_CN_TO_EN,
    POPUP_ALLOW_TEXTS, POPUP_DENY_TEXTS,
    PLAYBACK_SWIPE_VELOCITY, PLAYBACK_FLING_STEP,
    PLAYBACK_SWIPE_DISTANCE_MULTIPLIER,
    PLAYBACK_DEFAULT_INTERVAL, PLAYBACK_SCREEN_MAX,
    DEFAULT_SCREEN_SIZE,
)
from .utils import (
    direction_to_coords, poll_until, get_foreground_package,
    wait_for_stop_signal, hdc_shell, app_name_to_class_name,
)
from .record import (
    ActionDefinition, StepDefinition, FlowDefinition,
    WidgetInfo, UIEvent,
    FlowPlayer, PlayResult, StepResult, VerifyResult,
    FlowCodeGen, DemoRecorder, DeviceRecorder, SocketRecorder,
    ConsoleParser, CSVParser, merge_events,
    UIRecorder, UIPlayer,
    ProcessManager, ensure_clean_state,
    traverse_dump_layout, capture_ui_tree_via_hdc,
    compute_snapshot_diff, is_significant_transition,
    summarize_diff, normalize_action, auto_verify_rules,
)
from .popup_utils import dismiss_popup, POPUP_KEYWORDS
from .app_profiles import AppProfile, get_profile, is_xcomponent

__all__ = [
    # 核心模型
    "Bounds",
    "Node",
    "HierarchyResult",
    "HierarchyParser",
    "XPathLiteGenerator",
    "NodeFinder",
    "UITreeHelper",
    "DeviceWrapper",
    "list_devices",
    # 屏幕摘要
    "TreeSummarizer",
    "ScreenSummary",
    # 失败处理
    "FailureSnapshot",
    "SafeFinder",
    "capture_on_fail",
    # 脚本生成
    "TestScriptGenerator",
    # 诊断
    "DiagnosisEngine",
    "DiagnosisResult",
    # 设备工具
    "DeviceTool",
    # 增强UI操作
    "swipe",
    "swipe_fast",
    "swipe_slow",
    "long_press",
    "double_click",
    "click_component",
    "scroll_to_find",
    "scroll_and_click",
    "input_text",
    "input_text_at_pos",
    "drag",
    "pinch_in",
    "pinch_out",
    "dismiss_popups",
    "find_and_click",
    "wait_for_component",
    "swipe_px",
    # 通用场景
    "browse_feed",
    "enter_and_browse",
    "navigate_to_tab",
    "go_back_until",
    # App专属操作
    "LauncherHelper",
    "TikTokHelper",
    "SettingsHelper",
    "WeChatHelper",
    # 常量
    "KEYCODE_BACK",
    "KEYCODE_HOME",
    "KEYCODE_RECENT",
    "DIRECTION_OFFSETS",
    "APP_CN_TO_EN",
    "POPUP_ALLOW_TEXTS",
    "POPUP_DENY_TEXTS",
    "PLAYBACK_SWIPE_VELOCITY",
    "PLAYBACK_FLING_STEP",
    "PLAYBACK_SWIPE_DISTANCE_MULTIPLIER",
    "PLAYBACK_DEFAULT_INTERVAL",
    "PLAYBACK_SCREEN_MAX",
    "DEFAULT_SCREEN_SIZE",
    # 工具函数
    "direction_to_coords",
    "poll_until",
    "get_foreground_package",
    "wait_for_stop_signal",
    "hdc_shell",
    "app_name_to_class_name",
    # 录制/回放框架 (统一 record 包)
    "ActionDefinition",
    "StepDefinition",
    "FlowDefinition",
    "WidgetInfo",
    "UIEvent",
    "FlowPlayer",
    "PlayResult",
    "StepResult",
    "VerifyResult",
    "FlowCodeGen",
    "DemoRecorder",
    "DeviceRecorder",
    "SocketRecorder",
    # uitest uiRecord 录制/回放
    "ConsoleParser",
    "CSVParser",
    "merge_events",
    "UIRecorder",
    "UIPlayer",
    "ProcessManager",
    "ensure_clean_state",
    # 快照工具
    "traverse_dump_layout",
    "capture_ui_tree_via_hdc",
    "compute_snapshot_diff",
    "is_significant_transition",
    "summarize_diff",
    "normalize_action",
    "auto_verify_rules",
    # 弹窗工具
    "dismiss_popup",
    "POPUP_KEYWORDS",
    # App配置档案
    "AppProfile",
    "get_profile",
    "is_xcomponent",
    # 宿主配置
    "HostConfig",
    "load_host_config",
]
