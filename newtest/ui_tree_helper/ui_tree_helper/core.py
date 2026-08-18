"""UITreeHelper: 核心类 - 一次性 dump 控件树, 支持多次查询与操作"""

from __future__ import annotations
import logging
import time
from typing import Dict, List, Optional, Tuple

from .models import Bounds, Node, HierarchyResult
from .parser import HierarchyParser
from .finder import XPathLiteGenerator, NodeFinder
from .device import DeviceWrapper
from .utils import direction_to_coords

logger = logging.getLogger(__name__)


class UITreeHelper:
    """基于控件树的 UI 操作助手

    核心思路:
    1. 一次性 dump 控件树并缓存, 避免重复 dump
    2. 在缓存的树上做多次查询 (by_text, by_id, by_xpath_lite 等)
    3. 通过节点的 bounds 计算坐标进行点击/滑动
    4. 需要刷新时手动调用 refresh()

    用法:
        helper = UITreeHelper(device_serial="ABC123")
        helper.refresh()

        # 查找并点击
        node = helper.find.by_text("确定")
        helper.click_node(node)

        # XPathLite 定位
        xpath = helper.xpath_lite.generate(node._id)
        found = helper.find.by_xpath_lite(xpath)

        # 多个匹配
        nodes = helper.find.all_by_text("删除")
        for n in nodes:
            print(n.text, n.center)
    """

    def __init__(self, device: Optional[DeviceWrapper] = None,
                 serial: str = ""):
        if device:
            self._device = device
        elif serial:
            self._device = DeviceWrapper(serial)
        else:
            # 纯测试模式, 需要后续 inject
            self._device = DeviceWrapper("")

        self._result: Optional[HierarchyResult] = None
        self._finder: Optional[NodeFinder] = None
        self._xpath_gen: Optional[XPathLiteGenerator] = None
        self._parser = HierarchyParser()

    @property
    def device(self) -> DeviceWrapper:
        return self._device

    @property
    def result(self) -> Optional[HierarchyResult]:
        return self._result

    @property
    def find(self) -> NodeFinder:
        """获取节点查找器"""
        if self._finder is None:
            raise RuntimeError("控件树未加载, 请先调用 refresh()")
        return self._finder

    @property
    def xpath_lite(self) -> XPathLiteGenerator:
        """获取 XPathLite 生成器"""
        if self._xpath_gen is None:
            raise RuntimeError("控件树未加载, 请先调用 refresh()")
        return self._xpath_gen

    def inject_hierarchy(self, raw: dict, window_size: Tuple[int, int] = (0, 0),
                         package_name: str = "", activity_name: str = ""):
        """注入控件树数据 (测试用, 或从文件加载)"""
        self._device.set_mock_hierarchy(raw)
        self._device.set_mock_window_size(window_size)
        self._device.set_mock_current_app(package_name, activity_name)
        self._parse_and_build(raw, window_size, package_name, activity_name)

    def refresh(self, fast: bool = False) -> HierarchyResult:
        """重新从设备获取控件树

        Args:
            fast: 快速模式, 使用合并shell命令获取UI树, 跳过aa dump,
                  从UI树提取包名, 缓存分辨率。约快30-40%。
                  当 HdcSocket 可用时, 进一步并行执行 dumpLayout+hidumper+aa_dump,
                  总延迟从 ~2.8s 降至 ~1.4s。
        """
        if fast:
            # 快速模式: 判断是否可用 HdcSocket 并行
            if self._device._hdc_socket:
                return self._refresh_fast_parallel()
            else:
                return self._refresh_fast_sequential()
        else:
            raw = self._device.dump_hierarchy()
            window_size = self._device.get_window_size()
            pkg, page = self._device.current_app()
            # current_app 可能返回 (None, None) (app 在后台), 尝试从控件树提取
            if not pkg and raw:
                pkg = self._extract_package_from_tree(raw)
            return self._parse_and_build(raw, window_size, pkg or "", page or "")

    def _refresh_fast_sequential(self) -> HierarchyResult:
        """快速模式 - 串行 (subprocess 降级)"""
        raw = self._device.dump_hierarchy_fast()
        window_size = self._device.get_window_size()  # 缓存命中=0ms
        pkg = self._extract_package_from_tree(raw) or ""
        page = ""
        return self._parse_and_build(raw, window_size, pkg or "", page or "")

    def _refresh_fast_parallel(self) -> HierarchyResult:
        """快速模式 - 并行执行 (HdcSocket 可用时)

        将 dumpLayout+cat, hidumper, aa dump 三条独立命令并行执行，
        总时间取决于最慢的一条(通常 dumpLayout ~1.3s)。
        """
        import threading

        raw_result = [None]
        size_result = [None]
        app_result = [("", "")]

        def _dump():
            try:
                raw_result[0] = self._device.dump_hierarchy_fast()
            except Exception:
                raw_result[0] = {}

        def _size():
            try:
                size_result[0] = self._device.get_window_size()
            except Exception:
                size_result[0] = (0, 0)

        def _app():
            try:
                app_result[0] = self._device.current_app()
            except Exception:
                app_result[0] = ("", "")

        t1 = threading.Thread(target=_dump)
        t2 = threading.Thread(target=_size)
        t3 = threading.Thread(target=_app)
        t1.start()
        t2.start()
        t3.start()
        t1.join(timeout=25)
        t2.join(timeout=15)
        t3.join(timeout=10)

        raw = raw_result[0] or {}
        window_size = size_result[0] or (0, 0)
        pkg, page = app_result[0]

        # 从UI树提取包名 (补充 aa dump 可能返回空的情况)
        if not pkg:
            pkg = self._extract_package_from_tree(raw) or ""

        return self._parse_and_build(raw, window_size, pkg or "", page or "")

    def _parse_and_build(self, raw: dict, window_size: Tuple[int, int],
                         package_name: str, activity_name: str) -> HierarchyResult:
        """解析并构建查找索引"""
        self._result = self._parser.parse(
            raw, window_size, package_name, activity_name
        )
        self._finder = NodeFinder(self._result.flat_nodes)
        self._xpath_gen = XPathLiteGenerator(self._result.flat_nodes)
        node_count = len(self._result.flat_nodes)
        logger.info(f"控件树已加载: {node_count} 个节点")
        return self._result

    # --- 节点操作 ---

    def click_node(self, node: Node, offset_x: int = 0, offset_y: int = 0):
        """点击节点中心 (可加偏移)"""
        if not node.bounds:
            raise ValueError(f"节点 {node._type} 没有 bounds, 无法点击")
        x = node.bounds.center_x + offset_x
        y = node.bounds.center_y + offset_y
        self._device.tap(x, y)
        logger.info(f"点击节点: {node._type} text='{node.text}' @ ({x}, {y})")

    def long_click_node(self, node: Node, duration_ms: int = 1000):
        """长按节点中心（uitest uiInput longClick 不支持时长，duration_ms 暂忽略）"""
        if not node.bounds:
            raise ValueError(f"节点 {node._type} 没有 bounds, 无法长按")
        x = node.bounds.center_x
        y = node.bounds.center_y
        self._device._shell(f"uitest uiInput longClick {x} {y}")
        logger.info(f"长按节点: {node._type} text='{node.text}' @ ({x}, {y})")

    def double_click_node(self, node: Node):
        """双击节点中心"""
        if not node.bounds:
            raise ValueError(f"节点 {node._type} 没有 bounds, 无法双击")
        x = node.bounds.center_x
        y = node.bounds.center_y
        self._device._shell(f"uitest uiInput doubleClick {x} {y}")
        logger.info(f"双击节点: {node._type} text='{node.text}' @ ({x}, {y})")

    def input_text_on_node(self, node: Node, text: str):
        """在节点位置输入文本"""
        if not node.bounds:
            raise ValueError(f"节点 {node._type} 没有 bounds")
        x = node.bounds.center_x
        y = node.bounds.center_y
        self._device.input_text(x, y, text)
        logger.info(f"输入文本: '{text}' @ ({x}, {y})")

    def swipe_on_node(self, node: Node, direction: str, distance: int = 300,
                      speed: int = 1000):
        """在节点区域滑动

        direction: 'up', 'down', 'left', 'right'
        distance: 像素距离
        """
        if not node.bounds:
            raise ValueError(f"节点 {node._type} 没有 bounds, 无法滑动")
        x1, y1, x2, y2 = direction_to_coords(
            node.bounds.center_x, node.bounds.center_y, direction, distance
        )
        self._device.swipe(x1, y1, x2, y2, speed)
        logger.info(f"滑动: {direction} {distance}px @ 节点 {node._type}")

    # --- 内部辅助 ---

    @staticmethod
    def _extract_package_from_tree(raw: dict) -> Optional[str]:
        """从控件树 JSON 中尝试提取包名 (aa dump -l 可能返回 None)"""
        import re
        # 方法1: 从 WindowScene 的 id 提取 (如 session27 -> 无法提取)
        # 方法2: 从 mission name 格式提取, 如 [#com.jd.hm.mall:entry:EntryAbility]
        # 遍历树找带 bundleName 属性的节点
        def _walk(node: dict) -> Optional[str]:
            attrs = node.get("attributes", {})
            for key in ("bundleName", "bundle_name", "packageName", "package_name"):
                val = attrs.get(key, "")
                if val:
                    return val
            for child in node.get("children", []):
                result = _walk(child)
                if result:
                    return result
            return None

        return _walk(raw)

    # --- 调试辅助 ---

    def print_tree(self, node: Optional[Node] = None, indent: int = 0,
                   max_depth: int = 10):
        """打印控件树 (调试用)"""
        if node is None:
            if self._result and self._result.root:
                node = self._result.root
            else:
                print("(空树)")
                return
        if indent > max_depth:
            return
        prefix = "  " * indent
        info = f"{node._type}"
        if node.text:
            info += f" text='{node.text}'"
        if node.id:
            info += f" id='{node.id}'"
        if node.bounds:
            info += f" [{node.bounds.x},{node.bounds.y} {node.bounds.width}x{node.bounds.height}]"
        if node.clickable:
            info += " [clickable]"
        print(f"{prefix}{info}")
        for child in node.children:
            self.print_tree(child, indent + 1, max_depth)

    def node_info(self, node: Node) -> dict:
        """获取节点详细信息"""
        xpath = self._xpath_gen.generate(node._id) if self._xpath_gen else ""
        return {
            "type": node._type,
            "text": node.text,
            "id": node.id,
            "description": node.description,
            "bounds": f"[{node.bounds.x},{node.bounds.y}][{node.bounds.x+node.bounds.width},{node.bounds.y+node.bounds.height}]" if node.bounds else "",
            "center": node.center,
            "clickable": node.clickable,
            "scrollable": node.scrollable,
            "enabled": node.enabled,
            "xpath_lite": xpath,
        }
