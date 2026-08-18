"""App专属UI操作集

合并自 app_helpers/launcher.py, tiktok.py, settings.py, wechat.py。
按App分类为类，同时保留原始函数名作为模块级导出以兼容旧代码。
"""

import time
from hypium import *
from hypium.model import *
from ui_tree_helper.actions import swipe


class LauncherHelper:
    """桌面/通知中心操作"""

    @staticmethod
    def swipe_to_negative_screen(d: UiExplorer):
        """桌面首页滑到负一屏（停留3s）"""
        d.press_home()
        d.swipe(UiParam.RIGHT, 60, start_point=(0.2, 0.6))
        time.sleep(3)

    @staticmethod
    def swipe_control_notify(d: UiExplorer):
        """屏幕上方右侧下滑--控制中心，上滑；左侧下滑--通知，上滑"""
        SystemUI.open_control_center(d)
        time.sleep(3)
        swipe(d, UiParam.UP, num=1, sleep=3)
        SystemUI.open_notification_center(d)
        time.sleep(3)
        swipe(d, UiParam.UP, num=1, sleep=3)


class TikTokHelper:
    """抖音(仿抖音)操作"""

    @staticmethod
    def start_click(d: UiExplorer, sleep=2):
        """滑动桌面查到仿抖音，并点击打开"""
        d.start_app(package_name="com.ss.android.ugc.aweme")
        time.sleep(sleep)

    @staticmethod
    def start_cmd(d: UiExplorer, flag, sleep=2):
        """命令启动仿抖音
        @param flag: 0 用包名启动，1 用应用名启动
        """
        if flag == 0:
            d.start_app(package_name="com.ss.android.ugc.aweme")
            time.sleep(sleep)
        elif flag == 1:
            d.start_app_by_name(app_name="仿抖音")
            time.sleep(sleep)

    @staticmethod
    def click_comment(d: UiExplorer):
        """仿抖音点击评论，上滑2次下滑2次，右侧滑动退出评论"""
        coordinates = d.to_abs_pos(0.89, 0.61)
        d.touch(coordinates, mode="normal")
        time.sleep(2)
        for i in range(2):
            d.swipe(UiParam.UP, 35, start_point=(0.5, 0.8))
            time.sleep(2)
        for i in range(2):
            d.swipe(UiParam.DOWN, 35, start_point=(0.5, 0.5))
            time.sleep(2)
        d.swipe_to_back(UiParam.RIGHT)
        time.sleep(2)


class SettingsHelper:
    """设置操作"""

    @staticmethod
    def start_cmd(d: UiExplorer, flag, sleep=2):
        """命令启动设置
        @param flag: 0 用包名启动，1 用应用名启动
        """
        if flag == 0:
            d.start_app(package_name="com.huawei.hmos.settings")
            time.sleep(sleep)
        elif flag == 1:
            d.start_app_by_name(app_name="设置")
            time.sleep(sleep)

    @staticmethod
    def start_click(d: UiExplorer, sleep):
        """在桌面查找设置，并点击启动"""
        d.start_app(package_name="com.huawei.hmos.settings")
        time.sleep(sleep)

    @staticmethod
    def click_wifi(d: UiExplorer, sleep):
        """点击设置，点击WiFi，上滑2次，下滑2次"""
        SettingsHelper.start_click(d, sleep)
        d.touch(BY.text("WLAN"))
        time.sleep(sleep)
        swipe(d, UiParam.UP, num=2, sleep=sleep)
        swipe(d, UiParam.DOWN, num=2, sleep=sleep)


class WeChatHelper:
    """微信(仿微信)操作"""

    @staticmethod
    def start_click(d: UiExplorer, sleep=2):
        """滑动桌面查到仿微信，并点击打开"""
        d.start_app(package_name="com.tencent.mm")
        time.sleep(sleep)

    @staticmethod
    def start_cmd(d: UiExplorer, flag, sleep=2):
        """命令启动仿微信
        @param flag: 0 用包名启动，1 用应用名启动
        """
        if flag == 0:
            d.start_app(package_name="com.tencent.mm")
            time.sleep(sleep)
        elif flag == 1:
            d.start_app_by_name(app_name="仿微信")
            time.sleep(sleep)

    @staticmethod
    def swipe_friends_detail(d: UiExplorer, swipe_num, sleep):
        """微信进入朋友详情界面,下滑swipe_num次、上滑swipe_num次,返回"""
        d.wait_for_component(BY.text("通讯录"))
        coordinates = d.to_abs_pos(0.12, 0.97)
        d.touch(coordinates)
        time.sleep(2)
        coordinates = d.to_abs_pos(0.29, 0.42)
        d.touch(coordinates)
        time.sleep(2)
        d.swipe_to_back()
        time.sleep(2)
        swipe(d, UiParam.DOWN, num=swipe_num, sleep=sleep)
        swipe(d, UiParam.UP, num=swipe_num, sleep=sleep)
        d.swipe_to_back()
        time.sleep(2)

    @staticmethod
    def swipe_friends_circle(d: UiExplorer, swipe_num, sleep):
        """微信进入发现,进入朋友圈,查看朋友圈图片,返回,浏览朋友圈,返回"""
        d.swipe(UiParam.LEFT, distance=80, start_point=(0.9, 0.5))
        time.sleep(2)
        d.swipe(UiParam.LEFT, distance=80, start_point=(0.9, 0.5))
        time.sleep(2)
        d.wait_for_component(BY.text("朋友圈")).click()
        time.sleep(2)
        coordinates = d.to_abs_pos(0.31, 0.55)
        d.touch(coordinates, mode="normal")
        time.sleep(4)
        d.swipe_to_back()
        time.sleep(2)
        swipe(d, UiParam.DOWN, num=swipe_num, sleep=sleep)
        swipe(d, UiParam.UP, num=swipe_num, sleep=sleep)
        d.swipe_to_back()
        time.sleep(2)
        swipe(d, UiParam.RIGHT, num=2, sleep=2)
        time.sleep(2)


# ═══════════════════════════════════════════════
# 向后兼容: 保留原始函数名作为模块级导出
# ═══════════════════════════════════════════════

# launcher
swipe_to_negativescreen = LauncherHelper.swipe_to_negative_screen
swipe_Control_Notify = LauncherHelper.swipe_control_notify

# tiktok
TikTokstart_click = TikTokHelper.start_click
start_TikTok_cmd = TikTokHelper.start_cmd
TikTok_clickcomment = TikTokHelper.click_comment

# settings
start_settings_cmd = SettingsHelper.start_cmd
start_settings_click = SettingsHelper.start_click
click_settingswifi = SettingsHelper.click_wifi

# wechat
wechatstart_click = WeChatHelper.start_click
start_wechat_cmd = WeChatHelper.start_cmd
swipe_friendsdetail = WeChatHelper.swipe_friends_detail
swipe_friendsCircle = WeChatHelper.swipe_friends_circle

# 兼容旧代码的 Launcher 引用（T1/N7：Launcher 已废弃，统一用 aa start）
Launcher = LauncherHelper
