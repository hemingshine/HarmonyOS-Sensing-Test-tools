"""统一弹窗检测与关闭（坐标优先，XComponent 友好）。"""
import re
import time
import logging
from .constants import POPUP_ALLOW_TEXTS, POPUP_DENY_TEXTS

logger = logging.getLogger(__name__)
# 合并所有弹窗关键词（单一来源）
POPUP_KEYWORDS = list(dict.fromkeys(
    ['知道了', '允许', '始终允许', '同意', '以后再说', '跳过', '拒绝', '关闭',
     '不再提醒', '暂不升级', '残忍拒绝', '登录此账号', '登录', '仅充电']
    + POPUP_ALLOW_TEXTS + POPUP_DENY_TEXTS
))

def dismiss_popup(tree: dict, dw) -> bool:
    """从 UI 树 nodes 找弹窗按钮，坐标点击关闭。

    Args:
        tree: capture_ui_tree_via_hdc 返回的 dict（含 nodes）
        dw: DeviceWrapper
    Returns: True=关闭了一个弹窗
    """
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
                dw.tap(cx, cy)
                logger.info(f"弹窗关闭: {t} at ({cx},{cy})")
                time.sleep(1)
                return True
    return False
