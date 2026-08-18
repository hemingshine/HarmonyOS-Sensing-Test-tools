"""
通用场景操作集

提供不绑定具体App的可复用UI操作片段，适用于各类应用测试。
与 app_helpers/ 中的app-specific helpers不同，这些操作可跨应用复用。

用法示例：
    from ui_tree_helper.scenarios import browse_feed, navigate_to_tab

    # 浏览Feed流
    browse_feed(d, UiParam.UP, num=5, sleep=2)

    # 点击底部Tab
    navigate_to_tab(d, "发现")
"""

import time
import logging
import subprocess

from hypium import *
from hypium.model import *
from ui_tree_helper.actions import swipe, dismiss_popups
from .utils import poll_until

logger = logging.getLogger(__name__)


def browse_feed(d, direction=UiParam.UP, num=5, sleep=2,
                speed=0.2, distance=None):
    """
    通用Feed流浏览：按指定方向滑动N次
    @param d: UiExplorer / UiDriver 实例
    @param direction: 滑动方向，默认UP
    @param num: 滑动次数，默认5
    @param sleep: 每次停留时间(秒)，默认2
    @param speed: 滑动速度(秒)，默认0.2
    @param distance: 滑动距离，默认按方向取值
    """
    swipe(d, direction, num=num, distance=distance, speed=speed, sleep=sleep)


def browse_feed_up_down(d, num=5, sleep=2, speed=0.2):
    """
    上下浏览Feed流：上滑N次 + 下滑N次
    @param d: UiExplorer / UiDriver 实例
    @param num: 每个方向滑动次数，默认5
    @param sleep: 每次停留时间(秒)，默认2
    @param speed: 滑动速度(秒)，默认0.2
    """
    browse_feed(d, UiParam.UP, num=num, sleep=sleep, speed=speed)
    browse_feed(d, UiParam.DOWN, num=num, sleep=sleep, speed=speed)


def browse_feed_left_right(d, num=5, sleep=2, speed=0.2):
    """
    左右浏览Feed流：左滑N次 + 右滑N次
    @param d: UiExplorer / UiDriver 实例
    @param num: 每个方向滑动次数，默认5
    @param sleep: 每次停留时间(秒)，默认2
    @param speed: 滑动速度(秒)，默认0.2
    """
    browse_feed(d, UiParam.LEFT, num=num, sleep=sleep, speed=speed)
    browse_feed(d, UiParam.RIGHT, num=num, sleep=sleep, speed=speed)


def enter_and_browse(d, entry_by=None, direction=UiParam.UP,
                     num=5, sleep=2, wait_time=2, speed=0.2,
                     coord=None, sn=None):
    """点击进入子页面后浏览，然后返回（T6：XComponent App 传 coord）。

    Args:
        d: UiExplorer / UiDriver 实例
        entry_by: 入口控件BY选择器（非 XComponent）
        direction: 浏览滑动方向，默认UP
        coord: 入口坐标 (x, y) — XComponent App 用坐标点击
        sn: 设备序列号
    """
    if coord:
        sn = sn or _get_sn(d)
        subprocess.run(f'hdc -t {sn} shell "uitest uiInput click {coord[0]} {coord[1]}"',
                      shell=True, capture_output=True, timeout=10)
        time.sleep(wait_time)
    elif entry_by:
        d.touch(target=entry_by, wait_time=wait_time)
    browse_feed(d, direction, num=num, sleep=sleep, speed=speed)
    d.swipe_to_back()
    d.wait(1)


def navigate_to_tab(d, tab_text=None, coord=None, timeout=10, sn=None):
    """点击底部Tab导航（T6：XComponent App 传 coord，非 XComponent 传 tab_text）。

    Args:
        d: UiExplorer / UiDriver 实例
        tab_text: Tab文字（如"首页"/"我的"/"发现"）— 非 XComponent App
        coord: Tab 坐标 (x, y) — XComponent App 用坐标点击
        timeout: 查找超时(秒)，默认10
        sn: 设备序列号
    """
    if coord:
        sn = sn or _get_sn(d)
        subprocess.run(f'hdc -t {sn} shell "uitest uiInput click {coord[0]} {coord[1]}"',
                      shell=True, capture_output=True, timeout=10)
        return True

    # 非 XComponent：BY.text
    def _try_tab():
        try:
            elem = d.find_component(BY.text(tab_text))
            if elem:
                d.touch(BY.text(tab_text), wait_time=1)
                return True
        except Exception:
            pass
        return None

    result = poll_until(_try_tab, timeout=timeout, interval=1.0)
    return result is not None


def go_back_until(d, condition_by=None, max_attempts=5, wait=1,
                  coord=None, sn=None):
    """持续返回直到找到目标页面（T6：XComponent App 传 coord 点击返回）。

    Args:
        d: UiExplorer / UiDriver 实例
        condition_by: 目标页面的标志性控件BY选择器（非 XComponent）
        max_attempts: 最大返回次数，默认5
        coord: 目标页面Tab坐标 (x,y) — XComponent App 点击坐标返回
        sn: 设备序列号
    """
    for _ in range(max_attempts):
        if condition_by:
            try:
                if d.find_component(condition_by):
                    return True
            except Exception:
                pass
        elif coord:
            # XComponent：检查当前是否有目标文本（通过 UI 树）
            pass  # 无法用 BY 检测，直接按 back
        d.swipe_to_back()
        d.wait(wait)
    return False


def _get_sn(d):
    """从 UiDriver 取 sn，兼容 sn/device_sn/converted_sn 三种字段名（N2）。"""
    for attr in ('sn', 'device_sn', 'converted_sn'):
        v = getattr(d, attr, None)
        if v:
            return v
    return ''


def launch_app(d, app_name=None, package_name=None, ability="EntryAbility",
               sleep=5, dismiss_popups_flag=True, sn=None):
    """启动App并关闭弹窗（XComponent 友好，T1/N2）。

    统一用 aa start -a {ability} -b {package}（记忆文件 §二：桌面图标 clickable=False，点击不启动）。
    Args:
        d: UiDriver 实例（用于 dismiss_popups；aa start 不依赖 d）
        app_name: 应用名（仅日志，不用于桌面查找）
        package_name: 包名
        ability: Ability 名，默认 EntryAbility
        sn: 设备序列号（d.sn 不可靠时显式传）
        sleep: 启动后等待时间(秒)
        dismiss_popups_flag: 是否自动关闭权限弹窗
    """
    sn = sn or _get_sn(d)
    if package_name and sn:
        subprocess.run(
            f'hdc -t {sn} shell "aa start -a {ability} -b {package_name}"',
            shell=True, capture_output=True, timeout=10)
        time.sleep(sleep)
    elif package_name:
        # 降级：hypium start_app（依赖 xdevice 环境）
        try:
            d.start_app(package_name=package_name)
            time.sleep(sleep)
        except Exception:
            logger.warning("d.start_app 失败，无 sn 无法 aa start")
    if dismiss_popups_flag:
        dismiss_popups(d, sn=sn)


def search_and_enter(d, search_entry_by, text, search_by=None,
                     click_first=True, wait_time=2):
    """
    通用搜索操作：点击搜索入口 → 输入关键词 → 触发搜索
    @param d: UiExplorer / UiDriver 实例
    @param search_entry_by: 搜索入口控件BY选择器
    @param text: 搜索关键词
    @param search_by: 搜索按钮BY选择器（可选，有些App输入后自动搜索）
    @param click_first: 是否先点击搜索入口获取焦点
    @param wait_time: 每步等待时间(秒)
    """
    from ui_tree_helper.actions import input_text
    if click_first:
        d.touch(target=search_entry_by, wait_time=wait_time)
    input_text(d, search_entry_by, text, click_first=False, wait_time=wait_time)
    if search_by:
        d.touch(target=search_by, wait_time=wait_time)
