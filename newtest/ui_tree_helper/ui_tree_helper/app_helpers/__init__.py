"""兼容垫片: app_helpers/ → app_ops.py

此模块仅用于向后兼容。所有符号已迁移到 ui_tree_helper.app_ops 模块。
请使用 from ui_tree_helper.app_ops import ... 等新路径。
"""

import warnings

warnings.warn(
    "ui_tree_helper.app_helpers 包已合并为 ui_tree_helper.app_ops 模块, 请更新导入路径",
    DeprecationWarning,
    stacklevel=2,
)

from ..app_ops import (
    swipe_to_negativescreen, swipe_Control_Notify,
    TikTokstart_click, start_TikTok_cmd, TikTok_clickcomment,
    start_settings_cmd, start_settings_click, click_settingswifi,
    wechatstart_click, start_wechat_cmd, swipe_friendsdetail, swipe_friendsCircle,
)

__all__ = [
    "swipe_to_negativescreen",
    "swipe_Control_Notify",
    "TikTokstart_click",
    "start_TikTok_cmd",
    "TikTok_clickcomment",
    "start_settings_cmd",
    "start_settings_click",
    "click_settingswifi",
    "wechatstart_click",
    "start_wechat_cmd",
    "swipe_friendsdetail",
    "swipe_friendsCircle",
]
