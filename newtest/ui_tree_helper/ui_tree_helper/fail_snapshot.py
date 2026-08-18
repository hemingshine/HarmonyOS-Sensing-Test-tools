"""失败快照捕获: 测试失败时自动保存 DOM 树 + 截图 + 上下文

核心作用: 为 Agent Phase 3 (诊断修复) 提供标准化的失败现场数据

用法:
    from ui_tree_helper.fail_snapshot import FailureSnapshot, capture_on_fail

    # 方式1: 手动捕获
    snapshot = FailureSnapshot.capture(helper, step_info="步骤3: 点击搜索按钮")
    snapshot.save("./fail_snapshots/")

    # 方式2: 装饰器自动捕获
    @capture_on_fail(serial="FMR0223926019319")
    def test_step_3(helper):
        helper.click_text("搜索")
"""

from __future__ import annotations
import json
import os
import time
import traceback
import logging
from dataclasses import dataclass, field
from typing import Optional

from .core import UITreeHelper
from .screen_summary import TreeSummarizer

logger = logging.getLogger(__name__)


@dataclass
class FailureSnapshot:
    """失败现场快照

    包含:
    - dom_tree.json: 完整 DOM 树 (可被 UITreeHelper 重新加载)
    - screen_summary.txt: 屏幕摘要 (给 Agent 看的)
    - screenshot.jpeg: 设备截图 (如有，后缀必须 .jpeg)
    - context.json: 失败上下文 (步骤, 错误信息, 时间等)
    """
    # 必需
    dom_tree: dict                                    # 原始 dump_hierarchy 数据
    screen_summary: str                               # 屏幕摘要文本
    error_message: str                                # 错误信息
    # 可选
    package_name: str = ""                            # 当前应用
    window_size: tuple = (0, 0)                       # 分辨率
    step_info: str = ""                               # 当前步骤描述
    step_index: int = -1                              # 当前步骤序号
    traceback_str: str = ""                           # Python traceback
    selector_used: str = ""                           # 失败时使用的选择器
    screenshot_path: str = ""                         # 截图路径
    timestamp: float = 0.0                            # 时间戳
    extra: dict = field(default_factory=dict)         # 扩展字段

    @classmethod
    def capture(cls, helper: UITreeHelper,
                error_message: str = "",
                step_info: str = "",
                step_index: int = -1,
                selector_used: str = "",
                screenshot_dir: str = "",
                extra: dict = None) -> "FailureSnapshot":
        """从 UITreeHelper 捕获当前失败现场"""
        result = helper.result

        # 生成屏幕摘要
        summarizer = TreeSummarizer()
        summary = summarizer.summarize(result) if result else None

        # 截图（.jpeg！socket 版 ~0.8s）
        ss_path = ""
        if screenshot_dir:
            try:
                ts = int(time.time())
                ss_path = os.path.join(screenshot_dir, f"fail_screenshot_{ts}.jpeg")
                # 用 fast 版（socket），避免 dump_hierarchy 互斥
                helper.device.screenshot_fast(ss_path)
            except Exception as e:
                logger.warning(f"截图失败: {e}")
                ss_path = ""

        # dom_tree：用 dump_hierarchy_fast（socket，不与 uiRecord 互斥）
        raw_dom = {}
        try:
            raw_dom = helper.device.dump_hierarchy_fast()
        except Exception as e:
            logger.debug(f"dump_hierarchy_fast 失败: {e}")

        return cls(
            dom_tree=raw_dom,
            screen_summary=summary.to_compact() if summary else "(无控件树)",
            error_message=error_message,
            package_name=result.package_name if result else "",
            window_size=result.window_size if result else (0, 0),
            step_info=step_info,
            step_index=step_index,
            traceback_str=traceback.format_exc(),
            selector_used=selector_used,
            screenshot_path=ss_path,
            timestamp=time.time(),
            extra=extra or {},
        )

    def save(self, output_dir: str) -> str:
        """保存快照到目录, 返回保存路径"""
        snap_dir = os.path.join(output_dir, f"fail_{int(self.timestamp)}")
        os.makedirs(snap_dir, exist_ok=True)

        # DOM 树 JSON
        with open(os.path.join(snap_dir, "dom_tree.json"), "w", encoding="utf-8") as f:
            json.dump(self.dom_tree, f, ensure_ascii=False, indent=2)

        # 屏幕摘要
        with open(os.path.join(snap_dir, "screen_summary.txt"), "w", encoding="utf-8") as f:
            f.write(self.screen_summary)

        # 上下文
        context = {
            "error_message": self.error_message,
            "package_name": self.package_name,
            "window_size": list(self.window_size),
            "step_info": self.step_info,
            "step_index": self.step_index,
            "traceback": self.traceback_str,
            "selector_used": self.selector_used,
            "screenshot_path": self.screenshot_path,
            "timestamp": self.timestamp,
            "extra": self.extra,
        }
        with open(os.path.join(snap_dir, "context.json"), "w", encoding="utf-8") as f:
            json.dump(context, f, ensure_ascii=False, indent=2)

        logger.info(f"失败快照已保存: {snap_dir}")
        return snap_dir

    @classmethod
    def load(cls, snap_dir: str) -> "FailureSnapshot":
        """从目录加载快照"""
        with open(os.path.join(snap_dir, "dom_tree.json"), "r", encoding="utf-8") as f:
            dom_tree = json.load(f)

        with open(os.path.join(snap_dir, "screen_summary.txt"), "r", encoding="utf-8") as f:
            screen_summary = f.read()

        with open(os.path.join(snap_dir, "context.json"), "r", encoding="utf-8") as f:
            context = json.load(f)

        return cls(
            dom_tree=dom_tree,
            screen_summary=screen_summary,
            error_message=context.get("error_message", ""),
            package_name=context.get("package_name", ""),
            window_size=tuple(context.get("window_size", [0, 0])),
            step_info=context.get("step_info", ""),
            step_index=context.get("step_index", -1),
            traceback_str=context.get("traceback", ""),
            selector_used=context.get("selector_used", ""),
            screenshot_path=context.get("screenshot_path", ""),
            timestamp=context.get("timestamp", 0),
            extra=context.get("extra", {}),
        )

    def to_agent_context(self) -> str:
        """生成给 Agent 的诊断上下文文本"""
        lines = []
        lines.append("=" * 50)
        lines.append("失败现场报告")
        lines.append("=" * 50)
        lines.append(f"应用: {self.package_name}")
        lines.append(f"分辨率: {self.window_size}")
        lines.append(f"失败步骤: [{self.step_index}] {self.step_info}")
        lines.append(f"使用选择器: {self.selector_used}")
        lines.append(f"错误信息: {self.error_message}")
        if self.traceback_str:
            lines.append(f"Traceback:\n{self.traceback_str}")
        lines.append("")
        lines.append("当前屏幕摘要:")
        lines.append(self.screen_summary)
        if self.extra:
            lines.append("")
            lines.append("额外信息:")
            for k, v in self.extra.items():
                lines.append(f"  {k}: {v}")
        return "\n".join(lines)


def capture_on_fail(serial: str = "", snapshot_dir: str = "./fail_snapshots"):
    """装饰器: 测试步骤失败时自动捕获快照

    用法:
        @capture_on_fail(serial="FMR0223926019319")
        def test_step_3(helper):
            # helper 是 UITreeHelper, 由装饰器自动创建
            helper.click_text("搜索")

    失败时自动保存 DOM 树 + 截图 + 上下文到 snapshot_dir
    """
    def decorator(func):
        def wrapper(*args, **kwargs):
            helper = None
            # 检查是否已有 helper 参数
            if args and isinstance(args[0], UITreeHelper):
                helper = args[0]
                args = args[1:]
            elif "helper" in kwargs:
                helper = kwargs.pop("helper")
            else:
                helper = UITreeHelper(serial=serial)

            if not helper.result:
                helper.refresh()

            step_info = func.__doc__ or func.__name__
            try:
                return func(helper, *args, **kwargs)
            except Exception as e:
                logger.error(f"步骤失败: {step_info} - {e}")
                snapshot = FailureSnapshot.capture(
                    helper,
                    error_message=str(e),
                    step_info=step_info,
                    screenshot_dir=snapshot_dir,
                )
                snapshot.save(snapshot_dir)
                raise
        return wrapper
    return decorator


class SafeFinder:
    """安全查找器: 查找失败时自动捕获快照, 不抛异常

    用法:
        helper = UITreeHelper(serial="FMR0223926019319")
        helper.refresh()
        sf = SafeFinder(helper, snapshot_dir="./fail_snapshots")

        # 不会抛异常, 找不到时自动捕获快照
        node = sf.find_by_text("WLAN", step_info="步骤3: 点击WLAN设置")
        if node:
            sf.click(node)
    """

    def __init__(self, helper: UITreeHelper, snapshot_dir: str = "./fail_snapshots"):
        self.helper = helper
        self.snapshot_dir = snapshot_dir
        self._failed_captures: list = []

    def find_by_text(self, text: str, index: int = 0,
                     step_info: str = "", retry_with_refresh: bool = True) -> Optional[object]:
        """按文本查找, 失败时捕获快照"""
        if not self.helper.result:
            self.helper.refresh()
        node = self.helper.find.by_text(text, index)
        if node:
            return node

        # 重试: 刷新控件树
        if retry_with_refresh:
            self.helper.refresh()
            node = self.helper.find.by_text(text, index)
            if node:
                return node

        # 捕获失败快照
        self._capture_failure(
            error_message=f"未找到文本 '{text}' (index={index})",
            step_info=step_info,
            selector_used=f'by_text("{text}", index={index})',
        )
        return None

    def find_by_id(self, res_id: str, step_info: str = "",
                   retry_with_refresh: bool = True) -> Optional[object]:
        """按 ID 查找, 失败时捕获快照"""
        if not self.helper.result:
            self.helper.refresh()
        node = self.helper.find.by_id(res_id)
        if node:
            return node

        if retry_with_refresh:
            self.helper.refresh()
            node = self.helper.find.by_id(res_id)
            if node:
                return node

        self._capture_failure(
            error_message=f"未找到 ID '{res_id}'",
            step_info=step_info,
            selector_used=f'by_id("{res_id}")',
        )
        return None

    def click_text(self, text: str, index: int = 0,
                   step_info: str = "") -> bool:
        """按文本点击, 失败时捕获快照"""
        if not self.helper.result:
            self.helper.refresh()
        node = self.find_by_text(text, index, step_info=step_info, retry_with_refresh=False)
        if node:
            self.helper.click_node(node)
            return True
        return False

    def click_id(self, res_id: str, step_info: str = "") -> bool:
        """按 ID 点击, 失败时捕获快照"""
        node = self.find_by_id(res_id, step_info=step_info)
        if node:
            self.helper.click_node(node)
            return True
        return False

    @property
    def failures(self) -> list:
        """获取所有失败捕获记录"""
        return self._failed_captures

    def _capture_failure(self, error_message: str, step_info: str = "",
                         selector_used: str = ""):
        """捕获失败快照"""
        snapshot = FailureSnapshot.capture(
            self.helper,
            error_message=error_message,
            step_info=step_info,
            selector_used=selector_used,
            screenshot_dir=self.snapshot_dir,
        )
        snap_path = snapshot.save(self.snapshot_dir)
        self._failed_captures.append({
            "error": error_message,
            "step": step_info,
            "selector": selector_used,
            "path": snap_path,
        })
