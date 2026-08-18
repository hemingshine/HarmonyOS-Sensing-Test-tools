"""
增强UI操作库

提供比 publicsAW.py 更完善的UI操作封装：
- 滑动：支持速度/距离/起点控制
- 触摸：长按/双击/控件点击
- 滚动查找：滑动查找控件并点击
- 文本输入：基于Hypium原生输入法，不依赖屏幕坐标
- 拖拽/缩放：拖拽、捏合、放大
- 弹窗处理：通用弹窗关闭

与 publicsAW.py 完全向后兼容，现有代码无需修改。
"""

import time
import re
import logging

from hypium import *
from hypium.model import *

from .constants import POPUP_ALLOW_TEXTS, POPUP_DENY_TEXTS
from .utils import poll_until

logger = logging.getLogger(__name__)

# 默认滑动起点（与 publicsAW.py 保持一致）
_DEFAULT_SWIPE_START = {
    UiParam.UP: (0.5, 0.7),
    UiParam.DOWN: (0.5, 0.3),
    UiParam.LEFT: (0.8, 0.5),
    UiParam.RIGHT: (0.2, 0.5),
}

# 默认滑动距离（与 publicsAW.py 保持一致）
_DEFAULT_SWIPE_DISTANCE = {
    UiParam.UP: 40,
    UiParam.DOWN: 40,
    UiParam.LEFT: 60,
    UiParam.RIGHT: 60,
}


# ============================================================
# 滑动操作
# ============================================================

def swipe(d, direction, num=1, distance=None, swipe_time=0.2,
          speed=None, start_point=None, sleep=0):
    """
    通用滑动操作
    @param d: UiExplorer / UiDriver 实例
    @param direction: 滑动方向 UiParam.UP / DOWN / LEFT / RIGHT
    @param num: 滑动次数，默认1
    @param distance: 滑动距离(1-100)，默认按方向取值(上下40, 左右60)
    @param swipe_time: 滑动时长(秒)，0.1=快速，0.2=正常，0.5=慢速
    @param speed: deprecated，等价 swipe_time（旧调用兼容）
    @param start_point: 滑动起点(相对坐标)，默认按方向取屏幕中间位置
    @param sleep: 每次滑动后等待时间(秒)
    """
    if speed is not None:
        swipe_time = speed  # 兼容旧调用
    dist = distance if distance is not None else _DEFAULT_SWIPE_DISTANCE.get(direction, 40)
    pt = start_point or _DEFAULT_SWIPE_START.get(direction, (0.5, 0.5))
    for _ in range(num):
        d.swipe(direction, distance=dist, start_point=pt, swipe_time=swipe_time)
        if sleep:
            time.sleep(sleep)


def swipe_fast(d, direction, num=1, distance=None, start_point=None, sleep=0):
    """快速滑动 (speed=0.1)"""
    swipe(d, direction, num=num, distance=distance, speed=0.1,
          start_point=start_point, sleep=sleep)


def swipe_slow(d, direction, num=1, distance=None, start_point=None, sleep=0):
    """慢速滑动 (speed=0.5)"""
    swipe(d, direction, num=num, distance=distance, speed=0.5,
          start_point=start_point, sleep=sleep)


# ============================================================
# 触摸操作
# ============================================================

def long_press(d, target, duration=1.0, wait_time=0.1):
    """
    长按操作
    @param d: UiExplorer / UiDriver 实例
    @param target: BY选择器 / UiComponent / 坐标tuple
    @param duration: 长按时间(秒)，默认1s
    @param wait_time: 长按后等待时间(秒)
    """
    d.touch(target=target, mode="long", wait_time=wait_time)


def double_click(d, target, wait_time=0.1):
    """
    双击操作
    @param d: UiExplorer / UiDriver 实例
    @param target: BY选择器 / UiComponent / 坐标tuple
    @param wait_time: 双击后等待时间(秒)
    """
    d.touch(target=target, mode="double", wait_time=wait_time)


def click_component(d, by, wait_time=0.1, scroll_target=None):
    """
    按BY选择器点击控件
    @param d: UiExplorer / UiDriver 实例
    @param by: BY选择器
    @param wait_time: 点击后等待时间(秒)
    @param scroll_target: 在可滚动控件中搜索目标
    """
    d.touch(target=by, wait_time=wait_time, scroll_target=scroll_target)


# ============================================================
# 滚动查找
# ============================================================

def scroll_to_find(d, by, direction=UiParam.UP, max_swipes=10,
                   distance=None, speed=0.2, sleep=1.0):
    """
    滑动查找控件，找到返回UiComponent，未找到返回None
    @param d: UiExplorer / UiDriver 实例
    @param by: BY选择器
    @param direction: 滑动方向，默认UP
    @param max_swipes: 最大滑动次数，默认10
    @param distance: 每次滑动距离
    @param speed: 滑动速度(秒)
    @param sleep: 每次滑动后等待时间(秒)
    @return: UiComponent 或 None
    """
    for _ in range(max_swipes):
        elem = d.find_component(by)
        if elem:
            return elem
        swipe(d, direction, num=1, distance=distance, speed=speed, sleep=sleep)
    return None


def scroll_and_click(d, by, direction=UiParam.UP, max_swipes=10,
                     wait_time=0.1, **kwargs):
    """
    滑动查找控件并点击
    @param d: UiExplorer / UiDriver 实例
    @param by: BY选择器
    @param direction: 滑动方向
    @param max_swipes: 最大滑动次数
    @param wait_time: 点击后等待时间(秒)
    @return: True 成功点击，False 未找到
    """
    elem = scroll_to_find(d, by, direction=direction,
                          max_swipes=max_swipes, **kwargs)
    if elem:
        d.touch(target=by, wait_time=wait_time)
        return True
    return False


# ============================================================
# 文本输入
# ============================================================

def input_text(d, by, text, click_first=True, wait_time=1):
    """
    在输入框中输入文本（基于Hypium原生输入法，不依赖屏幕坐标）
    @param d: UiExplorer / UiDriver 实例
    @param by: 输入框的BY选择器
    @param text: 要输入的文本
    @param click_first: 是否先点击输入框获取焦点，默认True
    @param wait_time: 输入后等待时间(秒)
    """
    if click_first:
        d.touch(target=by, wait_time=wait_time)
    d.input_text(by, text)
    d.wait(wait_time)


def input_text_at_pos(d, pos, text, wait_time=1):
    """
    在指定坐标位置输入文本
    @param d: UiExplorer / UiDriver 实例
    @param pos: 坐标tuple，支持相对坐标(0.5, 0.5)
    @param text: 要输入的文本
    @param wait_time: 输入后等待时间(秒)
    """
    d.input_text(pos, text)
    d.wait(wait_time)


# ============================================================
# 拖拽 / 缩放
# ============================================================

def drag(d, start, end, press_time=0.5):
    """
    拖拽操作（从start拖到end）
    @param d: UiExplorer / UiDriver 实例
    @param start: 起始坐标 tuple，支持相对坐标
    @param end: 结束坐标 tuple
    @param press_time: 按住时间(秒)，默认0.5
    """
    d.drag(start, end, press_time=press_time)


def pinch_in(d, area=None, scale=0.5, direction="vertical"):
    """
    缩小（捏合）操作
    @param d: UiExplorer / UiDriver 实例
    @param area: 指定缩放区域，BY选择器或UiComponent，默认全屏
    @param scale: 缩放比例，默认0.5
    @param direction: 方向 "vertical" / "horizontal"
    """
    kwargs = {"scale": scale, "direction": direction}
    if area:
        kwargs["area"] = area
    d.pinch_in(**kwargs)


def pinch_out(d, area=None, scale=2, direction="vertical"):
    """
    放大（展开）操作
    @param d: UiExplorer / UiDriver 实例
    @param area: 指定缩放区域，BY选择器或UiComponent，默认全屏
    @param scale: 缩放比例，默认2
    @param direction: 方向 "vertical" / "horizontal"
    """
    kwargs = {"scale": scale, "direction": direction}
    if area:
        kwargs["area"] = area
    d.pinch_out(**kwargs)


# ============================================================
# 弹窗处理
# ============================================================

# 常见弹窗按钮文本 — 来自 constants.py
_DEFAULT_ALLOW_TEXTS = POPUP_ALLOW_TEXTS
_DEFAULT_DENY_TEXTS = POPUP_DENY_TEXTS


def dismiss_popups(d, popup_list=None, allow_texts=None, deny_texts=None,
                   max_attempts=3, sn=None):
    """
    检测并关闭弹窗（权限请求、协议等）。

    XComponent App：BY.text 失效，用 UI 树 bounds 中心点坐标（记忆文件 §四）。
    @param d: UiExplorer / UiDriver 实例
    @param popup_list: 要点击关闭的文本列表（优先级最高，设置后忽略allow/deny）
    @param allow_texts: 允许按钮文本列表
    @param deny_texts: 拒绝/关闭按钮文本列表
    @param max_attempts: 最大尝试轮数，默认3
    @param sn: 设备序列号（XComponent App 坐标降级时需要，N9：内部自取）
    """
    if sn is None:
        # N9：复用 scenarios._get_sn 兜底多字段名
        from .scenarios import _get_sn
        sn = _get_sn(d)
    if popup_list:
        texts_to_click = popup_list
    else:
        texts_to_click = (allow_texts or _DEFAULT_ALLOW_TEXTS) + (deny_texts or _DEFAULT_DENY_TEXTS)

    for _ in range(max_attempts):
        found = False
        # 路径1：hypium find_component（非 XComponent App）
        for text in texts_to_click:
            try:
                elem = d.find_component(BY.text(text))
                if elem:
                    d.touch(BY.text(text), wait_time=1)
                    found = True
                    break
            except Exception:
                continue
        # 路径2：UI 树坐标降级（XComponent App）
        if not found and sn:
            try:
                from ui_tree_helper.record.snapshot import capture_ui_tree_via_hdc
                tree = capture_ui_tree_via_hdc(sn)
                for n in tree.get('nodes', []):
                    t = n.get('text', '').strip()
                    if t in texts_to_click:
                        m = re.findall(r'\[(\d+),(\d+)\]', n.get('bounds', ''))
                        if len(m) >= 2:
                            cx = (int(m[0][0]) + int(m[1][0])) // 2
                            cy = (int(m[0][1]) + int(m[1][1])) // 2
                            d.touch((cx, cy))
                            found = True
                            break
            except Exception:
                pass
        if not found:
            break
        time.sleep(0.5)


# ============================================================
# 控件查找增强
# ============================================================

def find_and_click(d, by, timeout=10, interval=1.5, wait_time=0.1):
    """
    轮询等待控件出现后点击，超时返回None
    @param d: UiExplorer / UiDriver 实例
    @param by: BY选择器
    @param timeout: 总等待时间(秒)，默认10
    @param interval: 轮询间隔(秒)，默认1.5
    @param wait_time: 点击后等待时间(秒)
    @return: UiComponent 或 None
    """
    result = poll_until(
        lambda: _try_find_and_click(d, by, wait_time),
        timeout=timeout, interval=interval
    )
    return result


def _try_find_and_click(d, by, wait_time=0.1):
    """尝试查找并点击控件，成功返回UiComponent，失败返回None"""
    try:
        elem = d.find_component(by)
        if elem:
            d.touch(target=by, wait_time=wait_time)
            return elem
    except Exception:
        pass
    return None


def wait_for_component(d, by, timeout=10, interval=1.5):
    """
    等待控件出现，超时返回None
    @param d: UiExplorer / UiDriver 实例
    @param by: BY选择器
    @param timeout: 总等待时间(秒)
    @param interval: 轮询间隔(秒)
    @return: UiComponent 或 None
    """
    return poll_until(
        lambda: _try_find_component(d, by),
        timeout=timeout, interval=interval
    )


def _try_find_component(d, by):
    """尝试查找控件，成功返回UiComponent，失败返回None"""
    try:
        return d.find_component(by)
    except Exception:
        return None


# ============================================================
# 像素级滑动（XComponent App 友好）
# ============================================================

def swipe_px(d, direction, distance=1200, velocity=2000, sn=None, sleep=2):
    """像素级滑动（XComponent App 友好，符合记忆文件 §七）。

    通过 uitest uiInput 直接发送坐标 swipe，绕过 hypium 的 swipe_time(秒) 语义。
    Args:
        d: UiDriver（仅用于获取 sn 和 wait）
        direction: 'UP'/'DOWN'/'LEFT'/'RIGHT'
        distance: 像素距离，≥1200
        velocity: px/s，swipe≥2000, fling≥4000
        sn: 设备序列号（d.sn 不可靠时显式传入）
        sleep: 操作后等待时间(秒)
    """
    import subprocess
    from .constants import DEFAULT_SCREEN_SIZE
    sn = sn or getattr(d, 'sn', '')
    # 屏幕中心作起点
    cx, cy = DEFAULT_SCREEN_SIZE[0] // 2, DEFAULT_SCREEN_SIZE[1] // 2
    dx, dy = {'UP': (0,-1),'DOWN':(0,1),'LEFT':(-1,0),'RIGHT':(1,0)}[direction]
    x1, y1 = cx, cy
    x2, y2 = cx + dx*distance, cy + dy*distance
    subprocess.run(
        f'hdc -t {sn} shell "uitest uiInput swipe {x1} {y1} {x2} {y2} {velocity}"',
        shell=True, capture_output=True, timeout=10)
    d.wait(sleep)
