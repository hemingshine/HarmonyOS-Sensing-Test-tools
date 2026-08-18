"""DeviceTool: Agent 统一调用接口

一个类封装所有设备感知和操作能力, 作为 Agent harness 的 tool 层。
Agent 只需要调用这一个类的方法, 不需要了解内部实现。

用法:
    tool = DeviceTool(serial="FMR0223926019319")

    # 感知
    summary = tool.get_screen_summary()       # -> "屏幕: 京东 (1260x2720)\\n[顶部栏] 点击: '首页' ..."
    node_id = tool.find_node(text="搜索")      # -> "abc123" or None

    # 操作
    tool.click(node_id)                        # 点击节点
    tool.swipe("up")                           # 向上滑
    tool.type_text("hello")                    # 输入文本

    # 失败处理
    tool.safe_click(text="WLAN", step="步骤3")  # 找不到时自动捕获快照
    report = tool.diagnose_last_failure()       # 诊断最近的失败
"""

from __future__ import annotations
import logging
from typing import Optional

from .core import UITreeHelper
from .fail_snapshot import SafeFinder, FailureSnapshot
from .diagnosis import DiagnosisEngine, DiagnosisResult
from .screen_summary import TreeSummarizer
from .models import Node
from .utils import direction_to_coords, poll_until
from .constants import KEYCODE_BACK, KEYCODE_HOME, DEFAULT_SCREEN_SIZE

logger = logging.getLogger(__name__)


class DeviceTool:
    """Agent 设备操作 Tool

    统一入口, 封装:
    - 屏幕感知 (控件树 + 摘要)
    - 节点查找 (text/id/坐标)
    - 设备操作 (点击/滑动/输入)
    - 失败捕获 + 诊断
    """

    def __init__(self, serial: str = "", snapshot_dir: str = "./fail_snapshots"):
        self._helper = UITreeHelper(serial=serial)
        self._safe = SafeFinder(self._helper, snapshot_dir=snapshot_dir)
        self._snapshot_dir = snapshot_dir
        self._last_summary: str = ""
        self._last_error: str = ""

    # ─────────────────────────────────────────────
    # 感知: Agent 用这些方法"看"屏幕
    # ─────────────────────────────────────────────

    def refresh(self) -> dict:
        """刷新控件树, 返回基本信息

        Returns:
            {"package": "com.jd.hm.mall", "window_size": [1260, 2720],
             "node_count": 486, "clickable_count": 59}
        """
        result = self._helper.refresh(fast=True)
        summarizer = TreeSummarizer()
        summary = summarizer.summarize(result)
        self._last_summary = summary.to_compact()

        clickable = len([n for n in result.flat_nodes.values() if n.clickable])
        return {
            "package": result.package_name,
            "window_size": list(result.window_size),
            "node_count": len(result.flat_nodes),
            "clickable_count": clickable,
        }

    def get_screen_summary(self) -> str:
        """获取当前屏幕摘要 (给 Agent 看的文本)

        Returns:
            屏幕摘要文本, 如:
            "屏幕: 京东 (1260x2720)
             可交互节点:
               [顶部栏] 点击: '特价'  点击: '首页'  点击: '搜索'
               [内容区] 点击: '秒杀'  点击: '7.99|补贴价'
               [底部栏] 点击: '购物车|1'  点击: '我的'"
        """
        if not self._last_summary:
            self.refresh()
        return self._last_summary

    def get_full_summary(self) -> str:
        """获取完整摘要 (含文本节点, 比 get_screen_summary 更详细)"""
        if not self._helper.result:
            self.refresh()
        summarizer = TreeSummarizer()
        summary = summarizer.summarize(self._helper.result)
        return summary.to_text()

    # ─────────────────────────────────────────────
    # 查找: Agent 用这些方法定位控件
    # ─────────────────────────────────────────────

    def find_node(self, text: str = "", id: str = "",
                  index: int = 0, contains: bool = False) -> Optional[str]:
        """查找控件, 返回 node_id (字符串, 后续操作用)

        Args:
            text: 按文本查找
            id: 按ID查找
            index: 同名第几个 (0-based)
            contains: 是否模糊匹配文本

        Returns:
            node_id 字符串, 找不到返回 None
        """
        if not self._helper.result:
            self.refresh()

        node = None
        if id:
            node = self._helper.find.by_id(id)
        elif text and contains:
            node = self._helper.find.by_text_contains(text, index)
        elif text:
            node = self._helper.find.by_text(text, index)

        return node._id if node else None

    def find_node_at_point(self, x: int, y: int) -> Optional[str]:
        """按坐标查找控件, 返回该位置最小面积节点的 node_id"""
        if not self._helper.result:
            self.refresh()
        node = self._helper.find.by_point(x, y)
        return node._id if node else None

    def get_node_info(self, node_id: str) -> Optional[dict]:
        """获取节点详细信息"""
        if not self._helper.result:
            return None
        node = self._helper.result.flat_nodes.get(node_id)
        if not node:
            return None
        return self._helper.node_info(node)

    def list_nodes(self, clickable_only: bool = True,
                   region: str = "") -> list:
        """列出节点, 返回 [{text, type, id, center, clickable}, ...]"""
        if not self._helper.result:
            self.refresh()

        nodes = list(self._helper.result.flat_nodes.values())
        if clickable_only:
            nodes = [n for n in nodes if n.clickable]
        if region:
            summarizer = TreeSummarizer()
            summarizer._screen_h = self._helper.result.window_size[1] or 2720
            summarizer._regions = summarizer._detect_regions(self._helper.result)
            nodes = [n for n in nodes if summarizer._get_region_name(n) == region]

        result = []
        for n in nodes[:50]:  # 限制返回数量
            result.append({
                "node_id": n._id,
                "text": n.text[:50],
                "type": n._type,
                "id": n.id[:50],
                "center": list(n.center) if n.center else None,
                "clickable": n.clickable,
            })
        return result

    # ─────────────────────────────────────────────
    # 操作: Agent 用这些方法控制设备
    # ─────────────────────────────────────────────

    def click(self, node_id: str, offset_x: int = 0, offset_y: int = 0) -> bool:
        """点击节点

        Args:
            node_id: find_node 返回的节点ID
            offset_x, offset_y: 点击偏移 (像素)
        """
        node = self._get_node(node_id)
        if not node:
            self._last_error = f"节点不存在: {node_id}"
            return False
        try:
            self._helper.click_node(node, offset_x, offset_y)
            return True
        except Exception as e:
            self._last_error = str(e)
            return False

    def long_click(self, node_id: str) -> bool:
        """长按节点"""
        node = self._get_node(node_id)
        if not node:
            return False
        try:
            self._helper.long_click_node(node)
            return True
        except Exception as e:
            self._last_error = str(e)
            return False

    def swipe(self, direction: str, distance: int = 500,
              speed: int = 1000) -> bool:
        """滑动屏幕

        Args:
            direction: "up" / "down" / "left" / "right"
            distance: 像素距离
        """
        W, H = self._helper.result.window_size if (self._helper.result and self._helper.result.window_size[0] > 0) else DEFAULT_SCREEN_SIZE
        cx, cy = W // 2, H // 2
        try:
            x1, y1, x2, y2 = direction_to_coords(cx, cy, direction, distance)
        except ValueError:
            self._last_error = f"无效方向: {direction}"
            return False
        self._helper.device.swipe(x1, y1, x2, y2, speed)
        return True

    def swipe_on_node(self, node_id: str, direction: str,
                      distance: int = 300) -> bool:
        """在节点区域滑动"""
        node = self._get_node(node_id)
        if not node:
            return False
        try:
            self._helper.swipe_on_node(node, direction, distance)
            return True
        except Exception as e:
            self._last_error = str(e)
            return False

    def type_text(self, text: str) -> bool:
        """输入文本 (需要先点击输入框)"""
        # 简单实现: 通过 hmdriver2 input_text
        # 需要知道焦点位置, 这里用屏幕中心作为fallback
        self._helper.device.input_text(0, 0, text)  # hmdriver2 忽略坐标
        return True

    def press_key(self, key_code: int) -> bool:
        """发送按键事件"""
        self._helper.device.send_key(key_code)
        return True

    def press_back(self) -> bool:
        """按返回键"""
        return self.press_key(KEYCODE_BACK)

    def press_home(self) -> bool:
        """按 Home 键"""
        return self.press_key(KEYCODE_HOME)

    def start_app(self, package: str, ability: str = "") -> bool:
        """启动应用"""
        self._helper.device.start_app(package, ability)
        return True

    def stop_app(self, package: str) -> bool:
        """停止应用"""
        self._helper.device.stop_app(package)
        return True

    # ─────────────────────────────────────────────
    # 安全操作: 失败时自动捕获快照
    # ─────────────────────────────────────────────

    def safe_click(self, text: str = "", id: str = "",
                   step: str = "") -> bool:
        """安全点击: 找不到时自动捕获快照, 不抛异常

        Args:
            text: 按文本查找并点击
            id: 按ID查找并点击
            step: 步骤描述 (用于快照)
        """
        if id:
            return self._safe.click_id(id, step_info=step)
        if text:
            return self._safe.click_text(text, step_info=step)
        self._last_error = "需要指定 text 或 id"
        return False

    def safe_find(self, text: str = "", id: str = "",
                  step: str = "") -> Optional[str]:
        """安全查找: 找不到时自动捕获快照, 返回 node_id 或 None"""
        if id:
            node = self._safe.find_by_id(id, step_info=step)
        elif text:
            node = self._safe.find_by_text(text, step_info=step)
        else:
            return None
        return node._id if node else None

    def wait_for(self, text: str = "", id: str = "",
                 timeout: float = 10.0) -> Optional[str]:
        """等待元素出现，返回 node_id 或 None"""
        if not text and not id:
            return None

        def _find() -> Optional[str]:
            self._helper.refresh(fast=True)
            if text:
                n = self._helper.find.by_text(text)
            else:
                n = self._helper.find.by_id(id)
            return n._id if n else None

        return poll_until(_find, timeout=timeout, interval=1.0)

    # ─────────────────────────────────────────────
    # 诊断: Agent 读取失败现场并分析
    # ─────────────────────────────────────────────

    def get_failures(self) -> list:
        """获取所有失败捕获记录"""
        return self._safe.failures

    def diagnose_last_failure(self) -> Optional[DiagnosisResult]:
        """诊断最近一次失败"""
        if not self._safe.failures:
            return None
        last = self._safe.failures[-1]
        engine = DiagnosisEngine()
        return engine.diagnose(last["path"])

    def diagnose_failure(self, snapshot_dir: str) -> DiagnosisResult:
        """诊断指定快照目录"""
        engine = DiagnosisEngine()
        return engine.diagnose(snapshot_dir)

    def capture_snapshot(self, error_message: str = "",
                         step_info: str = "") -> str:
        """手动捕获当前屏幕快照, 返回保存路径"""
        snapshot = FailureSnapshot.capture(
            self._helper,
            error_message=error_message,
            step_info=step_info,
        )
        return snapshot.save(self._snapshot_dir)

    # ─────────────────────────────────────────────
    # 脚本生成
    # ─────────────────────────────────────────────

    def generate_script(self, app_name: str, package_name: str,
                        steps: list, output_path: str = "") -> str:
        """从自然语言步骤生成测试脚本

        Args:
            app_name: 应用名 (如 "Douyin")
            package_name: 包名
            steps: 自然语言步骤列表
            output_path: 保存路径 (可选)

        Returns:
            生成的脚本代码
        """
        from .script_generator import TestScriptGenerator
        gen = TestScriptGenerator(
            app_name=app_name,
            package_name=package_name,
            steps=steps,
        )
        script = gen.generate()
        if output_path:
            gen.save(script, output_path)
        return script

    # ─────────────────────────────────────────────
    # 内部辅助
    # ─────────────────────────────────────────────

    def _get_node(self, node_id: str) -> Optional[Node]:
        if not self._helper.result:
            return None
        return self._helper.result.flat_nodes.get(node_id)

    @property
    def last_error(self) -> str:
        return self._last_error
