# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""
ui_tree_bridge.py — 桥接 hypium 测试框架与感知调试工具

通用桥接：任何使用 hypium UiDriver 的测试工程，把本文件放入公共库目录，
在基类里加 self.safe 属性即可获得感知/失败快照能力（不绑定具体项目）。

关键设计：
- SafeAction 接收已有的 UiDriver 实例，不创建并行设备连接（避免 AAMS 冲突）
- 截图保存到 report_path/fail_snapshots/
- GBK 安全输出（Windows 控制台兼容）
- ui_tree_helper/debu 未安装时静默降级

使用方式（在任意测试基类中集成）：
    self.safe.safe_click("推荐")
    self.safe.capture_failure("case_step_1", str(e))
"""

import os
import sys
import time
import logging
from typing import Optional, Tuple, List, Dict

from ui_tree_helper.constants import DEFAULT_SCREEN_SIZE

logger = logging.getLogger(__name__)


def _safe_print(msg: str):
    """安全打印，处理 Windows GBK 编码问题"""
    try:
        sys.stdout.write(msg + '\n')
        sys.stdout.flush()
    except UnicodeEncodeError:
        sys.stdout.buffer.write(msg.encode('gbk', errors='replace') + b'\n')
        sys.stdout.buffer.flush()


def _sanitize_text(text: str, max_len: int = 50) -> str:
    """清理文本中的私有区域 Unicode 字符，防止 GBK 编码错误"""
    if not text:
        return ""
    return ''.join(c if ord(c) < 0xF000 else '?' for c in text[:max_len])


class _UiDriverAdapter:
    """将 UiDriver 适配为 DeviceOps 接口，供 PerceiveTool 使用

    不创建新的 DeviceOps/DeviceTool/UITreeHelper 实例，
    而是包装现有的 UiDriver，提供 PerceiveTool 所需的接口。

    这样避免了：
    1. AAMS 连接冲突（uitest uiRecord 与 hmdriver2 互斥）
    2. 重复创建设备连接的开销
    """

    def __init__(self, d, sn: str):
        self.d = d  # UiDriver 实例
        self.sn = sn
        self.helper = None
        self._screen_size = None
        self._tool = None
        self._dw = None
        try:
            from ui_tree_helper import UITreeHelper
            self.helper = UITreeHelper(serial=sn)
        except ImportError:
            pass

    def get_screen_size(self) -> Tuple[int, int]:
        """获取屏幕尺寸"""
        if self._screen_size is None:
            try:
                size = self.d.get_screen_size()
                if size and size[0] > 0 and size[1] > 0:
                    self._screen_size = (size[0], size[1])
            except Exception:
                pass
            if self._screen_size is None:
                self._screen_size = DEFAULT_SCREEN_SIZE
        return self._screen_size

    def screenshot(self, save_path: str = "") -> str:
        """截图保存"""
        try:
            from ui_tree_helper import DeviceWrapper
            if self._dw is None:
                self._dw = DeviceWrapper(self.sn)
            return self._dw.screenshot_fast(save_path)
        except Exception as e:
            logger.debug(f"截图失败: {e}")
            return ""

    def click_text(self, text: str, contains: bool = False, wait_time: float = 2.0,
                   stay_markers: list = None) -> bool:
        """通过文本点击（委托给 SafeAction.safe_click）"""
        # 此方法由 SafeAction 直接实现，此处仅作接口占位
        return False

    def click_point(self, x: int, y: int, wait_time: float = 2.0) -> bool:
        """坐标点击"""
        try:
            from ui_tree_helper.utils import hdc_shell
            hdc_shell(self.sn, f"uitest uiInput click {x} {y}", timeout=10)
            time.sleep(wait_time)
            return True
        except Exception as e:
            logger.debug(f"坐标点击失败: {e}")
            return False

    def swipe_up(self, count: int = 1, interval: float = 2.0, stay_markers: list = None) -> bool:
        """上滑"""
        for _ in range(count):
            try:
                from hypium.model import UiParam
                self.d.swipe(UiParam.UP, distance=40, start_point=(0.5, 0.7), swipe_time=0.2)
            except Exception:
                try:
                    from ui_tree_helper.utils import hdc_shell
                    w, h = self.get_screen_size()
                    hdc_shell(self.sn, f"uitest uiInput swipe {w//2} {h*7//10} {w//2} {h*3//10} 10000", timeout=10)
                except Exception:
                    pass
            time.sleep(interval)
        return True

    def swipe_down(self, count: int = 1, interval: float = 2.0, stay_markers: list = None) -> bool:
        """下滑"""
        for _ in range(count):
            try:
                from hypium.model import UiParam
                self.d.swipe(UiParam.DOWN, distance=40, start_point=(0.5, 0.3), swipe_time=0.2)
            except Exception:
                try:
                    from ui_tree_helper.utils import hdc_shell
                    w, h = self.get_screen_size()
                    hdc_shell(self.sn, f"uitest uiInput swipe {w//2} {h*3//10} {w//2} {h*7//10} 10000", timeout=10)
                except Exception:
                    pass
            time.sleep(interval)
        return True

    def dismiss_popups(self, extra_texts: list = None):
        """消除系统弹窗"""
        system_texts = ["仅充电", "允许", "同意", "允许一次", "始终允许", "知道了"]
        all_texts = system_texts + (extra_texts or [])
        for text in all_texts:
            try:
                from hypium import BY
                if self.d.find_component(BY.text(text)):
                    self.d.touch(BY.text(text), wait_time=1)
                    time.sleep(0.5)
            except Exception:
                pass

    def go_home(self):
        """回到桌面"""
        try:
            from ui_tree_helper.utils import hdc_shell
            hdc_shell(self.sn, "uitest uiInput keyEvent Home", timeout=10)
            time.sleep(1)
        except Exception:
            pass

    def swipe_to_back(self):
        """返回键"""
        try:
            from ui_tree_helper.utils import hdc_shell
            hdc_shell(self.sn, "uitest uiInput keyEvent Back", timeout=10)
            time.sleep(1)
        except Exception:
            pass

    def wait_for_text(self, text: str, timeout: float = 10.0, contains: bool = True) -> bool:
        """等待文本出现"""
        start = time.time()
        while time.time() - start < timeout:
            try:
                from hypium import BY
                if contains:
                    found = self.d.find_component(BY.text(text, 1))  # MatchPattern.CONTAINS=1
                else:
                    found = self.d.find_component(BY.text(text))
                if found:
                    return True
            except Exception:
                pass
            time.sleep(1)
        return False


class SafeAction:
    """安全操作助手 — 在 UiDriver 基础上增加感知能力

    为测试用例提供：
    1. safe_click — 先感知确认元素存在，再执行点击
    2. safe_find — 带超时的元素查找，支持模糊匹配
    3. capture_failure — 捕获失败快照 + 感知诊断
    4. perceive_and_verify — 感知当前页面并验证状态

    用法：
        safe = SafeAction(self.d, sn=self.d.sn, report_path=self.report_path)
        if not safe.safe_click("推荐"):
            safe.capture_failure("step1", "推荐按钮未找到")
    """

    def __init__(self, d, sn: str = None, report_path: str = None):
        """
        Args:
            d: UiDriver 实例（测试框架提供）
            sn: 设备序列号
            report_path: 报告路径，截图保存到其下的 fail_snapshots/
        """
        self.d = d
        self.sn = sn or ''
        if not self.sn:
            # N2：兼容 sn/device_sn/converted_sn 三种字段名
            for attr in ('sn', 'device_sn', 'converted_sn'):
                v = getattr(d, attr, None)
                if v:
                    self.sn = v
                    break
        self.report_path = report_path or "."
        self._adapter = None
        self._perceive_tool = None
        self._ui_tool = None

    @property
    def adapter(self):
        """懒加载 _UiDriverAdapter"""
        if self._adapter is None:
            self._adapter = _UiDriverAdapter(self.d, self.sn)
        return self._adapter

    @property
    def perceive(self):
        """懒加载 PerceiveTool（基于 _UiDriverAdapter）"""
        if self._perceive_tool is None:
            try:
                from debu.perceive_tool import PerceiveTool
                self._perceive_tool = PerceiveTool(self.adapter)
            except ImportError:
                _safe_print("[SafeAction] debu 未安装，感知功能不可用")
        return self._perceive_tool

    @property
    def ui_tool(self):
        """懒加载 DeviceTool（用于截图和高级查找）"""
        if self._ui_tool is None:
            try:
                from ui_tree_helper import DeviceTool
                snap_dir = os.path.join(self.report_path, "fail_snapshots")
                self._ui_tool = DeviceTool(serial=self.sn, snapshot_dir=snap_dir)
            except ImportError:
                _safe_print("[SafeAction] ui_tree_helper 未安装，快照功能不可用")
        return self._ui_tool

    def safe_click(self, text: str, contains: bool = False, wait: float = 2.0,
                   fallback_timeout: float = 8.0) -> bool:
        """安全点击：先尝试 Hypium 原生查找，再降级到感知工具

        Args:
            text: 目标文本
            contains: 是否模糊匹配（MatchPattern.CONTAINS）
            wait: 点击后等待时间
            fallback_timeout: 感知工具查找超时

        Returns:
            True=点击成功，False=元素未找到
        """
        # 第一优先：Hypium 原生查找
        try:
            from hypium import BY
            if contains:
                found = self.d.find_component(BY.text(text, 1))  # 1 = MatchPattern.CONTAINS
            else:
                found = self.d.find_component(BY.text(text))
            if found:
                if contains:
                    self.d.touch(BY.text(text, 1), wait_time=wait)
                else:
                    self.d.touch(BY.text(text), wait_time=wait)
                return True
        except Exception as e:
            logger.debug(f"Hypium 查找失败: {e}")

        # 第二优先：感知工具查找
        if self.perceive is not None:
            coords = self.perceive.find_with_fallback(
                text, contains=contains, timeout=fallback_timeout
            )
            if coords:
                self.perceive.coord_click(coords[0], coords[1], wait=wait)
                return True

        _safe_print(f"[SafeAction] 点击失败: '{_sanitize_text(text)}' 未找到")
        return False

    def safe_find(self, text: str, contains: bool = True, timeout: float = 8.0) -> Optional[Tuple[int, int]]:
        """安全查找：返回元素坐标，不执行点击

        Args:
            text: 目标文本
            contains: 是否模糊匹配
            timeout: 查找超时

        Returns:
            (x, y) 坐标元组，未找到返回 None
        """
        # Hypium 查找
        try:
            from hypium import BY
            start = time.time()
            while time.time() - start < timeout:
                if contains:
                    found = self.d.find_component(BY.text(text, 1))
                else:
                    found = self.d.find_component(BY.text(text))
                if found:
                    center = found.getBoundsCenter().to_tuple()
                    return (int(center[0]), int(center[1]))
                time.sleep(1)
        except Exception:
            pass

        # 感知工具查找
        if self.perceive is not None:
            return self.perceive.find_with_fallback(text, contains=contains, timeout=timeout)

        return None

    def capture_failure(self, step_name: str, error_msg: str) -> dict:
        """捕获失败快照和诊断信息

        在 _capture_step_failure() 中自动调用，记录：
        1. 屏幕截图
        2. 当前页面类型
        3. 可见文本列表
        4. 弹窗状态
        5. 可点击节点

        Args:
            step_name: 步骤名称（如 "case_step_1"）
            error_msg: 错误信息

        Returns:
            诊断结果 dict
        """
        snap_dir = os.path.join(self.report_path, "fail_snapshots")
        os.makedirs(snap_dir, exist_ok=True)
        ts = int(time.time())
        diag = {
            "step": step_name,
            "error": _sanitize_text(error_msg),
            "screenshot": "",
            "page_type": "unknown",
            "texts": [],
            "has_popup": False,
            "popup_texts": [],
            "clickable_nodes": [],
        }

        # 截图（N3：用 DeviceWrapper.screenshot_fast，DeviceTool 无 screenshot 方法）
        try:
            ss_path = os.path.join(snap_dir, f"{step_name}_{ts}.jpeg")
            if self.ui_tool is not None:
                self.ui_tool._helper.device.screenshot_fast(ss_path)
                diag["screenshot"] = ss_path
            elif self.adapter is not None:
                path = self.adapter.screenshot(ss_path)
                if path:
                    diag["screenshot"] = path
        except Exception as e:
            logger.debug(f"截图失败: {e}")

        # 感知诊断
        if self.perceive is not None:
            try:
                r = self.perceive.perceive(step_name)
                diag["page_type"] = r.page_type
                diag["texts"] = [_sanitize_text(t) for t in (r.texts or [])[:30]]
                diag["has_popup"] = r.has_popup
                diag["popup_texts"] = [_sanitize_text(t) for t in (r.popup_texts or [])]
                diag["clickable_nodes"] = [
                    {"type": n.get("type", ""), "text": _sanitize_text(n.get("text", "")),
                     "x": n.get("x", 0), "y": n.get("y", 0)}
                    for n in (r.clickable_nodes or [])[:20]
                ]
            except Exception as e:
                logger.debug(f"感知失败: {e}")

        # 保存诊断 JSON
        try:
            diag_path = os.path.join(snap_dir, f"{step_name}_{ts}_diagnosis.json")
            import json
            with open(diag_path, 'w', encoding='utf-8') as f:
                json.dump(diag, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

        _safe_print(f"[SafeAction] 失败快照: {diag['screenshot']}")
        _safe_print(f"[SafeAction] 页面类型: {diag['page_type']}, 弹窗: {diag['has_popup']}, "
                     f"可见文本数: {len(diag['texts'])}")

        return diag

    def perceive_and_verify(self, expected_markers: List[str], step_name: str = "",
                            timeout: float = 5.0) -> dict:
        """感知当前页面并验证标记

        供测试步骤调用的便捷方法，执行感知→验证闭环。

        Args:
            expected_markers: 期望出现的文本标记列表（任一匹配即通过）
            step_name: 步骤名称（用于日志）
            timeout: 验证超时

        Returns:
            {"ok": bool, "page_type": str, "found_markers": list, "missing_markers": list}
        """
        result = {
            "ok": False,
            "page_type": "unknown",
            "found_markers": [],
            "missing_markers": list(expected_markers),
        }

        if self.perceive is None:
            _safe_print("[SafeAction] 感知工具不可用，跳过验证")
            return result

        start = time.time()
        while time.time() - start < timeout:
            try:
                r = self.perceive.perceive(step_name)
                result["page_type"] = r.page_type
                texts = r.texts or []
                found = [m for m in expected_markers if any(m in t for t in texts)]
                missing = [m for m in expected_markers if m not in found]
                result["found_markers"] = found
                result["missing_markers"] = missing

                if found:  # 任一标记匹配即算通过
                    result["ok"] = True
                    return result
            except Exception as e:
                logger.debug(f"感知失败: {e}")
            time.sleep(1)

        _safe_print(f"[SafeAction] 验证失败: 缺少标记 {result['missing_markers']}")
        return result

    def dismiss_popup(self) -> bool:
        """消除当前弹窗

        Returns:
            True=成功消除弹窗，False=无弹窗或消除失败
        """
        if self.perceive is None:
            # 降级到 Hypium 方式
            return self.adapter.dismiss_popups()
        try:
            r = self.perceive.perceive("dismiss_popup")
            if r.has_popup:
                return self.perceive.dismiss_popup(r)
        except Exception as e:
            logger.debug(f"弹窗消除失败: {e}")
        return False

    def click(self, by_selector, step: str = "", wait: float = 2.0) -> bool:
        """按 BY 选择器点击（仅非 XComponent App）。失败返回 False，不抛异常。"""
        try:
            from hypium import BY
            if self.d.find_component(by_selector):
                self.d.touch(by_selector, wait_time=wait)
                return True
        except Exception as e:
            logger.debug(f"click 失败: {e}")
        _safe_print(f"[SafeAction] click 失败: '{_sanitize_text(str(by_selector))}'")
        return False

    def input_text(self, by_selector, text: str, step: str = "") -> bool:
        """在 BY 选择器定位的输入框输入文本。"""
        try:
            self.d.touch(by_selector, wait_time=1)
            self.d.input_text(by_selector, text)
            return True
        except Exception as e:
            logger.debug(f"input_text 失败: {e}")
            return False

    def long_press(self, by_selector, step: str = "") -> bool:
        """长按 BY 选择器。"""
        try:
            self.d.touch(by_selector, mode="long", wait_time=0.1)
            return True
        except Exception:
            return False

    def double_click(self, by_selector, step: str = "") -> bool:
        """双击 BY 选择器。"""
        try:
            self.d.touch(by_selector, mode="double", wait_time=0.1)
            return True
        except Exception:
            return False


def create_device_tool(sn: str, report_path: str = "."):
    """创建 DeviceTool 供 _capture_step_failure 使用

    这是 base class 中 _capture_step_failure() 需要的工厂函数。
    当 ui_tree_helper 未安装时返回 None，_capture_step_failure 会静默跳过。

    Args:
        sn: 设备序列号
        report_path: 报告路径

    Returns:
        DeviceTool 实例或 None
    """
    try:
        from ui_tree_helper import DeviceTool
        snap_dir = os.path.join(report_path, "fail_snapshots")
        return DeviceTool(serial=sn, snapshot_dir=snap_dir)
    except ImportError:
        logger.debug("ui_tree_helper 未安装，无法创建 DeviceTool")
        return None
