"""公共设备操作模块

封装 HarmonyOS 设备的通用操作，供所有测试用例共享：
- 唤醒屏幕 + 解锁
- 消除系统弹窗
- 回到桌面
- 清理后台应用
- 启动应用（支持包名+Ability）
- 查找桌面应用并启动
- 方向滑动（还原 publicsAW.py 的 swipes_* 系列函数）
- 坐标点击
- 等待页面加载

全量泛化经验（v9，2026-08-06，两周debug去重合并）：
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

【工具链层】
- hdc CLI每次subprocess调用~1.4s，用HdcSocket直连(8710)绕过，refresh从9s→1.7s
- adb虽快98x但HarmonyOS不可用(uitest/dumpsys/wm size全返回空)
- hmdriver2已知bug：display_size()返回(0,0)，current_app()返回(None,None)
- uitest dumpLayout不带-p时stdout只输出路径非JSON；必须 -p {tmp} && cat {tmp}
- -a参数(字体属性)慢4倍，千万别用；-b只省0.07s；接受1.5-1.7s硬限制
- Windows上hdc命令不用text=True；print()需flush=True；binary+UTF-8 decode
- hdc交互式shell不可用("Not support stdio TTY mode")

【操作层】
- 坐标点击 > node ID点击：uitest uiInput click x y 比 hmdriver2 click(nid)可靠
- 滑动距离：原始swipe_time=0.2(40%屏幕高度)→h*0.4/0.2，过长会跳过控件
- Back键(keyEvent Back) > 左边缘滑动手势(后者不可靠)
- 桌面图标clickable=False，点击不启动App → aa start -a EntryAbility
- App启动后可能恢复旧页面而非首页，需验证+Back最多5次恢复
- aa force-stop后App可能恢复旧状态（HarmonyOS用aa而非am）

【验证层 — 元教训】
- FlowExecutor PASS ≠ 操作实际成功！marker检查≠操作意图达成
- 每次单次操作后必须感知验证(成组操作中每次迭代也要感知)
- 多信号验证：toast > 角标 > 页面跳转，不依赖单一信号
- cart_badge在部分页面不显示，不能作唯一验证
- 多文本匹配必须分析位置；错误页面及时退出；小弹窗忽略
- popup_text列表保持最小化和系统特定

【京东特定】
- 京东必须 -a EntryAbility 启动；底部导航栏无text/description属性
- 评价页面Back直接退出App到桌面，需aa start重启
- Node模型ID字段是 _id(不是 node_id)
"""

from __future__ import annotations
import os
import time
import logging
from typing import Optional, Tuple

from ui_tree_helper import DeviceTool, UITreeHelper, DeviceWrapper
from ui_tree_helper.utils import hdc_shell
from ui_tree_helper.constants import KEYCODE_BACK, KEYCODE_HOME, DEFAULT_SCREEN_SIZE

logger = logging.getLogger(__name__)

# 默认屏幕分辨率回退值
_DEFAULT_SCREEN_SIZE = DEFAULT_SCREEN_SIZE

# 常见系统弹窗文本
POPUP_TEXTS = ["仅充电", "允许", "同意", "允许一次", "始终允许", "知道了", "好的", "取消"]


class DeviceOps:
    """HarmonyOS 设备通用操作

    用法:
        ops = DeviceOps(os.environ.get('UI_TEST_SN', ''))
        ops.wake_and_unlock()
        ops.dismiss_popups()
        ops.go_home()
        ops.start_app("com.jd.hm.mall", "EntryAbility")
    """

    def __init__(self, sn: str, snapshot_dir: str = "./fail_snapshots"):
        self.sn = sn
        self.tool = DeviceTool(serial=sn, snapshot_dir=snapshot_dir)
        self.dw = DeviceWrapper(sn)
        self.helper = UITreeHelper(serial=sn)
        self._screen_size: Optional[Tuple[int, int]] = None

    # ─────────────────────────────
    # 屏幕尺寸
    # ─────────────────────────────

    def get_screen_size(self) -> Tuple[int, int]:
        """获取屏幕尺寸（缓存结果）"""
        if self._screen_size is not None:
            return self._screen_size
        try:
            size = self.dw.get_window_size()
            if size and size[0] > 0 and size[1] > 0:
                self._screen_size = size
                return size
        except Exception:
            pass
        return _DEFAULT_SCREEN_SIZE

    # ─────────────────────────────
    # 唤醒 + 解锁
    # ─────────────────────────────

    def wake_and_unlock(self):
        """唤醒屏幕并解锁

        先检测屏幕是否已亮，未亮则按电源键唤醒，然后上滑解锁。
        """
        # 检查屏幕状态：尝试获取UI树，如果节点很少说明屏幕未亮/锁屏
        self.helper.refresh(fast=True)
        node_count = len(self.helper.result.flat_nodes) if self.helper.result else 0
        is_screen_on = node_count > 10  # 锁屏通常只有几个节点

        if not is_screen_on:
            logger.info(f"屏幕未亮（节点数={node_count}），按电源键唤醒")
            hdc_shell(self.sn, "uitest uiInput keyEvent 26", timeout=10)
            time.sleep(2)
        else:
            logger.info(f"屏幕已亮（节点数={node_count}），跳过唤醒")

        # 检查是否在锁屏界面（锁屏界面通常有"双击"、"滑动"等提示文本）
        self.helper.refresh(fast=True)
        lock_hints = ["单指双击", "双击即可", "滑动解锁"]
        is_locked = any(self.tool.find_node(text=h, contains=True) is not None for h in lock_hints)

        if is_locked:
            logger.info("检测到锁屏，上滑解锁")
            w, h = self.get_screen_size()
            hdc_shell(self.sn, f"uitest uiInput swipe {w // 2} {h * 2 // 3} {w // 2} {h // 3} 10000", timeout=10)
            time.sleep(2)

        # 消除可能出现的弹窗
        self.dismiss_popups()

    # ─────────────────────────────
    # 弹窗消除
    # ─────────────────────────────

    def dismiss_popups(self, extra_texts: list[str] = None):
        """消除系统弹窗

        仅消除明确的系统弹窗文本，避免误点App内的正常按钮。

        Args:
            extra_texts: 额外的弹窗文本列表（App特有的弹窗）
        """
        # 系统级弹窗文本（安全，不会与App正常按钮冲突）
        system_texts = ["仅充电", "允许", "同意", "允许一次", "始终允许", "知道了"]
        texts = system_texts[:]
        if extra_texts:
            texts.extend(extra_texts)

        self.helper.refresh(fast=True)
        for text in texts:
            nid = self.tool.find_node(text=text)
            if nid:
                logger.info(f"发现弹窗'{text}'，点击消除")
                self.tool.click(nid)
                time.sleep(1)
                self.helper.refresh(fast=True)

    # ─────────────────────────────
    # 回到桌面
    # ─────────────────────────────

    def go_home(self):
        """回到桌面

        使用uitest uiInput keyEvent Home，比hmdriver2的send_key更可靠。
        """
        logger.info("回桌面（Home键）")
        hdc_shell(self.sn, "uitest uiInput keyEvent Home", timeout=10)
        time.sleep(2)

    def swipe_to_back(self):
        """返回（还原 d.swipe_to_back()）

        原始测试的 swipe_to_back 等效于 Back 键。
        """
        hdc_shell(self.sn, "uitest uiInput keyEvent Back", timeout=10)
        time.sleep(1)

    def swipe_to_home(self):
        """回桌面手势（还原 d.swipe_to_home()）

        HarmonyOS: 从底部中央短上滑回桌面。
        """
        w, h = self.get_screen_size()
        # 短上滑（底部85%→60%），避免触发最近任务
        hdc_shell(self.sn, f"uitest uiInput swipe {w // 2} {int(h * 0.85)} {w // 2} {int(h * 0.6)} 10000", timeout=10)
        time.sleep(1)

    # ─────────────────────────────
    # 清理后台应用
    # ─────────────────────────────

    def clear_recent_apps(self):
        """清理所有后台应用

        进入多任务界面 → 点击清理按钮
        对应原始 publicsAW.py 的 clear_recent_tasks()
        """
        logger.info("清理后台应用")
        # 进入多任务界面（上滑到最近任务）
        w, h = self.get_screen_size()
        # 从底部上滑进入最近任务（与解锁类似但更大幅度）
        hdc_shell(self.sn, f"uitest uiInput swipe {w // 2} {int(h * 0.85)} {w // 2} {int(h * 0.15)} 10000", timeout=10)
        time.sleep(2)

        # 尝试点击"清除全部"或垃圾桶图标
        # 不同系统的清理按钮文本不同
        clear_texts = ["清除全部", "清理", "删除全部"]
        clicked = False
        for text in clear_texts:
            nid = self.tool.find_node(text=text, contains=True)
            if nid:
                self.tool.click(nid)
                clicked = True
                logger.info(f"点击清理按钮'{text}'")
                break

        if not clicked:
            # 尝试点击屏幕底部的清理按钮坐标（华为常见位置）
            # 清理按钮通常在底部中央偏上
            self.helper.refresh(fast=True)
            # 查找可点击的底部区域
            for node_info in self.tool.list_nodes(clickable_only=True):
                if node_info.get("text") in ("清除全部", "清理", "垃圾桶"):
                    self.tool.click(node_info["node_id"])
                    clicked = True
                    break

        if not clicked:
            # 最后手段：使用固定坐标点击清理按钮
            # 华为设备多任务界面的清理按钮通常在 (630, 2450) 附近
            hdc_shell(self.sn, f"uitest uiInput click {w // 2} {int(h * 0.9)}", timeout=10)
            logger.info("使用默认坐标点击清理按钮")

        time.sleep(2)
        self.go_home()

    # ─────────────────────────────
    # 启动应用
    # ─────────────────────────────

    def start_app(self, package: str, ability: str = "", wait_time: float = 5.0):
        """启动应用

        Args:
            package: 包名
            ability: Ability名（部分应用必须指定，如京东的EntryAbility）
            wait_time: 启动后等待时间
        """
        logger.info(f"启动应用 {package}/{ability or 'default'}")
        self.tool.start_app(package, ability)
        logger.info(f"等待 {wait_time}s...")
        time.sleep(wait_time)
        self.dismiss_popups()

    def start_app_from_launcher(self, app_name: str, wait_time: float = 5.0):
        """从桌面查找并启动应用

        在桌面查找指定App名称并点击启动，适用于无法通过包名启动的情况。
        对应原始 publicsAW.py 的 start_app_click()

        Args:
            app_name: 应用名称（桌面上显示的文本）
            wait_time: 启动后等待时间
        """
        logger.info(f"从桌面启动应用: {app_name}")
        self.go_home()

        # 在桌面查找应用
        self.helper.refresh(fast=True)
        nid = self.tool.find_node(text=app_name)
        if not nid:
            nid = self.tool.find_node(text=app_name, contains=True)

        if nid:
            self.tool.click(nid)
            logger.info(f"点击桌面图标'{app_name}'")
        else:
            # 尝试在桌面多页中查找
            logger.info(f"桌面未找到'{app_name}'，尝试翻页查找")
            found = False
            for _ in range(3):
                w, h = self.get_screen_size()
                hdc_shell(self.sn, f"uitest uiInput swipe {int(w * 0.8)} {h // 2} {int(w * 0.2)} {h // 2} 10000", timeout=10)
                time.sleep(1)
                self.helper.refresh(fast=True)
                nid = self.tool.find_node(text=app_name)
                if not nid:
                    nid = self.tool.find_node(text=app_name, contains=True)
                if nid:
                    self.tool.click(nid)
                    found = True
                    break
            if not found:
                logger.warning(f"翻页后仍未找到'{app_name}'")

        time.sleep(wait_time)
        self.dismiss_popups()

    # ─────────────────────────────
    # 返回应用首页
    # ─────────────────────────────

    def back_to_app_home(self, home_markers: list[str] = None, max_attempts: int = 5):
        """返回应用首页

        通过循环返回手势/按键，检测首页标志性元素来判断是否回到首页。
        如果多次返回仍找不到首页，则回桌面重新启动应用。

        Args:
            home_markers: 首页标志性文本列表（如 ["首页", "我的"]）
            max_attempts: 最大返回尝试次数
        """
        if home_markers is None:
            home_markers = ["首页", "我的"]

        logger.info(f"返回应用首页，检测标记: {home_markers}")
        for i in range(max_attempts):
            self.helper.refresh(fast=True)
            all_found = all(
                self.tool.find_node(text=m, contains=True) is not None
                for m in home_markers
            )
            if all_found:
                logger.info("已到达应用首页")
                return True
            # 还原原始测试的 d.swipe_to_back() + d.wait(1)
            self.swipe_to_back()
            time.sleep(1)

        logger.warning(f"{max_attempts}次返回后仍未找到应用首页")
        return False

    # ─────────────────────────────
    # 方向滑动（还原 publicsAW.py）
    # ─────────────────────────────

    def swipe_up(self, count: int = 1, interval: float = 2.0,
                 stay_markers: list[str] = None):
        """向上滑动 count 次，每次间隔 interval 秒

        还原 swipes_up: UiParam.UP, distance=40, start_point=(0.5, 0.7), swipe_time=0.2
        每次滑动后如果提供了 stay_markers，会感知验证当前页面，不匹配则停止滑动。

        Args:
            count: 滑动次数
            interval: 间隔秒数
            stay_markers: 页面驻留标记（如["商品详情"]），滑动后验证是否仍在目标页面
        """
        w, h = self.get_screen_size()
        x = int(w * 0.5)
        y1 = int(h * 0.7)
        y2 = int(y1 - h * 0.4)
        speed = int(h * 0.4 / 0.2)
        for i in range(count):
            hdc_shell(self.sn, f"uitest uiInput swipe {x} {y1} {x} {y2} {speed}", timeout=10)
            if stay_markers:
                time.sleep(0.5)
                if not self._quick_check_markers(stay_markers):
                    logger.warning(f"上滑第{i+1}次后页面不匹配标记{stay_markers}，停止滑动")
                    return False
            if i < count - 1:
                time.sleep(interval)
        return True

    def swipe_down(self, count: int = 1, interval: float = 2.0,
                   stay_markers: list[str] = None):
        """向下滑动 count 次

        还原 swipes_down: UiParam.DOWN, distance=40, start_point=(0.5, 0.3), swipe_time=0.2
        """
        w, h = self.get_screen_size()
        x = int(w * 0.5)
        y1 = int(h * 0.3)
        y2 = int(y1 + h * 0.4)
        speed = int(h * 0.4 / 0.2)
        for i in range(count):
            hdc_shell(self.sn, f"uitest uiInput swipe {x} {y1} {x} {y2} {speed}", timeout=10)
            if stay_markers:
                time.sleep(0.5)
                if not self._quick_check_markers(stay_markers):
                    logger.warning(f"下滑第{i+1}次后页面不匹配标记{stay_markers}，停止滑动")
                    return False
            if i < count - 1:
                time.sleep(interval)
        return True

    def swipe_left(self, count: int = 1, interval: float = 2.0,
                   stay_markers: list[str] = None):
        """向左滑动 count 次

        还原 swipes_left: UiParam.LEFT, distance=60, start_point=(0.8, 0.5), swipe_time=0.2
        """
        w, h = self.get_screen_size()
        x1 = int(w * 0.8)
        y = int(h * 0.5)
        x2 = int(x1 - w * 0.6)
        speed = int(w * 0.6 / 0.2)
        for i in range(count):
            hdc_shell(self.sn, f"uitest uiInput swipe {x1} {y} {x2} {y} {speed}", timeout=10)
            if stay_markers:
                time.sleep(0.5)
                if not self._quick_check_markers(stay_markers):
                    logger.warning(f"左滑第{i+1}次后页面不匹配标记{stay_markers}，停止滑动")
                    return False
            if i < count - 1:
                time.sleep(interval)
        return True

    def swipe_right(self, count: int = 1, interval: float = 2.0,
                    stay_markers: list[str] = None):
        """向右滑动 count 次

        还原 swipes_right: UiParam.RIGHT, distance=60, start_point=(0.2, 0.5), swipe_time=0.2
        """
        w, h = self.get_screen_size()
        x1 = int(w * 0.2)
        y = int(h * 0.5)
        x2 = int(x1 + w * 0.6)
        speed = int(w * 0.6 / 0.2)
        for i in range(count):
            hdc_shell(self.sn, f"uitest uiInput swipe {x1} {y} {x2} {y} {speed}", timeout=10)
            if stay_markers:
                time.sleep(0.5)
                if not self._quick_check_markers(stay_markers):
                    logger.warning(f"右滑第{i+1}次后页面不匹配标记{stay_markers}，停止滑动")
                    return False
            if i < count - 1:
                time.sleep(interval)
        return True

    def _quick_check_markers(self, markers: list[str]) -> bool:
        """快速检查当前页面是否包含指定标记文本（任一匹配即可）"""
        self.helper.refresh(fast=True)
        texts = [n.text.strip() for n in self.helper.result.flat_nodes.values() if n.text and n.text.strip()]
        return any(any(m in t for t in texts) for m in markers)

    def perceive(self, screenshot: bool = True) -> dict:
        """综合感知当前屏幕状态：UI树 + 截图（并行获取）

        UI树获取(~1.4s)和截图获取(~0.5s)并行执行，总耗时约1.5s。
        截图分辨率=设备分辨率，坐标1:1映射。

        返回:
            {
                "package": str,          # 当前包名
                "texts": list[str],      # 所有文本
                "node_count": int,       # 节点数
                "clickable_count": int,  # 可点击节点数
                "screenshot_path": str,  # 截图路径（如果screenshot=True）
            }
        """
        import threading

        result_holder = [None]
        screenshot_holder = [""]

        def _refresh_tree():
            try:
                self.helper.refresh(fast=True)
                result_holder[0] = self.helper.result
            except Exception:
                result_holder[0] = None

        def _take_screenshot():
            if screenshot:
                try:
                    screenshot_holder[0] = self.screenshot()
                except Exception:
                    screenshot_holder[0] = ""

        # 并行执行UI树获取和截图
        t1 = threading.Thread(target=_refresh_tree)
        t2 = threading.Thread(target=_take_screenshot)
        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=10)

        result = result_holder[0]
        if result is None:
            # 降级：重新获取
            self.helper.refresh(fast=True)
            result = self.helper.result

        texts = [n.text.strip() for n in result.flat_nodes.values() if n.text and n.text.strip()]
        clickable = [n for n in result.flat_nodes.values() if n.clickable]

        return {
            "package": result.package_name,
            "texts": texts,
            "node_count": len(result.flat_nodes),
            "clickable_count": len(clickable),
            "screenshot_path": screenshot_holder[0],
        }

    def swipe_up_down(self, count: int, interval: float = 2.0,
                      stay_markers: list[str] = None):
        """上滑count次 + 下滑count次"""
        ok = self.swipe_up(count, interval, stay_markers=stay_markers)
        if not ok and stay_markers:
            return False
        return self.swipe_down(count, interval, stay_markers=stay_markers)

    def swipe_left_right(self, count: int, interval: float = 2.0,
                         stay_markers: list[str] = None):
        """左滑count次 + 右滑count次"""
        ok = self.swipe_left(count, interval, stay_markers=stay_markers)
        if not ok and stay_markers:
            return False
        return self.swipe_right(count, interval, stay_markers=stay_markers)

    # ─────────────────────────────
    # 坐标点击
    # ─────────────────────────────

    def click_point(self, x: int, y: int, wait_time: float = 2.0,
                    stay_markers: list[str] = None):
        """坐标点击，使用 uitest uiInput click

        对应原始测试的 d.touch((x, y), wait_time=2)
        点击后如果提供了 stay_markers，会验证是否仍在目标页面。
        """
        hdc_shell(self.sn, f"uitest uiInput click {x} {y}", timeout=10)
        time.sleep(wait_time)
        if stay_markers:
            if not self._quick_check_markers(stay_markers):
                logger.warning(f"点击({x},{y})后页面不匹配标记{stay_markers}")
                return False
        return True

    def click_text(self, text: str, contains: bool = False, wait_time: float = 2.0,
                   stay_markers: list[str] = None):
        """按文本查找并点击

        Args:
            text: 目标文本
            contains: 是否模糊匹配
            wait_time: 点击后等待时间
            stay_markers: 点击后验证页面驻留标记
        """
        nid = self.tool.find_node(text=text, contains=contains)
        if nid:
            self.tool.click(nid)
            logger.info(f"点击'{text}'成功")
            time.sleep(wait_time)
            if stay_markers and not self._quick_check_markers(stay_markers):
                logger.warning(f"点击'{text}'后页面不匹配标记{stay_markers}")
                return False
            return True
        else:
            logger.warning(f"未找到文本'{text}'")
            return False

    # ─────────────────────────────
    # 截图感知
    # ─────────────────────────────

    def screenshot(self, save_path: str = "") -> str:
        """快速截屏并保存到本地（~0.8-2s）

        优先使用 HdcSocket（~0.8s），回退到单次subprocess（~2s）。
        截图分辨率=设备分辨率，坐标1:1映射。

        Args:
            save_path: 保存路径，为空则自动生成

        Returns:
            保存的文件路径
        """
        return self.dw.screenshot_fast(save_path)

    # ─────────────────────────────
    # 等待页面加载
    # ─────────────────────────────

    def wait_for_text(self, text: str, timeout: float = 10.0, contains: bool = True) -> bool:
        """等待指定文本出现在屏幕上

        Args:
            text: 等待的文本
            timeout: 超时时间（秒）
            contains: 是否模糊匹配

        Returns:
            是否在超时前找到文本
        """
        logger.info(f"等待文本'{text}'出现（超时{timeout}s）")
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.helper.refresh(fast=True)
            nid = self.tool.find_node(text=text, contains=contains)
            if nid:
                logger.info(f"文本'{text}'已出现")
                return True
            time.sleep(1)
        logger.warning(f"等待文本'{text}'超时")
        return False

    # ─────────────────────────────
    # 一站式设备初始化
    # ─────────────────────────────

    def full_setup(self, clear_recent: bool = False):
        """完整的设备初始化流程

        包含：唤醒解锁 → 消除弹窗 → (可选)清理后台 → 回桌面 → setenforce 0

        注意(D10)：setenforce 0 会关闭SELinux强制模式，可能掩盖权限问题。
        设备重启后自动恢复enforce。仅在有明确需要时使用。

        Args:
            clear_recent: 是否清理后台应用
        """
        logger.info("=== 设备初始化开始 ===")
        self.wake_and_unlock()
        if clear_recent:
            self.clear_recent_apps()
        hdc_shell(self.sn, "setenforce 0", timeout=10)
        self.go_home()
        logger.info("=== 设备初始化完成 ===")
