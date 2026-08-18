"""控件树摘要生成器: 将原始 DOM 树压缩为模型可快速理解的屏幕描述

核心思路:
1. 只保留可交互节点 + 有内容叶子节点 (598 -> ~60)
2. 自动识别屏幕区域 (状态栏/顶部栏/内容区/底部导航)
3. 为无文字图形节点推断语义 (从兄弟/子节点文本聚合)
4. 输出结构化文本, 让模型一眼看懂当前屏幕
"""

from __future__ import annotations
from typing import Dict, List, Optional, Tuple
from .models import Node, HierarchyResult


class ScreenRegion:
    """屏幕区域定义"""
    def __init__(self, name: str, y_start: int, y_end: int):
        self.name = name
        self.y_start = y_start
        self.y_end = y_end

    def contains(self, y: int) -> bool:
        return self.y_start <= y <= self.y_end


class TreeSummarizer:
    """控件树 -> 屏幕摘要

    用法:
        summarizer = TreeSummarizer()
        summary = summarizer.summarize(helper.result)
        print(summary.to_text())     # 给模型看的文本
    """

    def __init__(self):
        self._regions: List[ScreenRegion] = []
        self._screen_h: int = 0

    def summarize(self, result: HierarchyResult) -> "ScreenSummary":
        """从 HierarchyResult 生成屏幕摘要"""
        W, H = result.window_size
        self._screen_h = H
        self._regions = self._detect_regions(result)

        # 筛选有意义的节点
        meaningful = self._filter_meaningful(result)

        # 为每个节点生成语义标签
        annotated = self._annotate_nodes(meaningful, result)

        # 按区域分组
        region_groups = self._group_by_region(annotated)

        return ScreenSummary(
            window_size=result.window_size,
            package_name=result.package_name,
            regions=region_groups,
            total_nodes=len(result.flat_nodes),
            meaningful_nodes=len(meaningful),
        )

    def _detect_regions(self, result: HierarchyResult) -> List[ScreenRegion]:
        """自动检测屏幕区域分界"""
        H = self._screen_h
        if H == 0:
            return [ScreenRegion("全屏", 0, 99999)]

        # 常见的 HarmonyOS 布局模式
        status_h = self._find_status_bar_height(result)
        topbar_h = self._find_topbar_height(result, status_h)
        bottom_h = self._find_bottom_nav_height(result)

        regions = [
            ScreenRegion("状态栏", 0, status_h),
            ScreenRegion("顶部栏", status_h + 1, topbar_h),
            ScreenRegion("内容区", topbar_h + 1, H - bottom_h - 1),
            ScreenRegion("底部栏", H - bottom_h, H),
        ]
        return regions

    def _find_status_bar_height(self, result: HierarchyResult) -> int:
        """查找状态栏高度"""
        for n in result.flat_nodes.values():
            if n.id and "statusbar" in n.id.lower():
                if n.bounds:
                    return n.bounds.y + n.bounds.height
            if n._type and "StatusBar" in n._type:
                if n.bounds:
                    return n.bounds.y + n.bounds.height
        # 默认 123px (常见 HarmonyOS 值)
        return 123

    def _find_topbar_height(self, result: HierarchyResult, status_h: int) -> int:
        """查找顶部栏底边"""
        # 找状态栏下方第一个有文本/ID的可交互区域的底部
        candidates = []
        for n in result.flat_nodes.values():
            if n.bounds and n.bounds.center_y > status_h:
                # 顶部 tab 或导航栏
                if n.clickable and n.bounds.y < status_h + 300:
                    candidates.append(n.bounds.y + n.bounds.height)
        if candidates:
            return max(candidates)
        return status_h + 150

    def _find_bottom_nav_height(self, result: HierarchyResult) -> int:
        """查找底部导航栏高度"""
        H = self._screen_h

        # 方法1: 通过 ID 关键字查找 tabbar/bottombar
        for n in result.flat_nodes.values():
            if n.id:
                id_lower = n.id.lower()
                if any(kw in id_lower for kw in
                       ("tabbar", "tab_bar", "bottombar", "navbar", "bottom_bar")):
                    if n.bounds:
                        return H - n.bounds.y

        # 方法2: 找底部带 tabBar_ 前缀 ID 的节点
        tab_nodes = [
            n for n in result.flat_nodes.values()
            if n.id and n.id.lower().startswith("tabbar_") and n.bounds
        ]
        if tab_nodes:
            min_y = min(n.bounds.y for n in tab_nodes)
            return H - min_y

        # 方法3: 在屏幕最底部 10% 找可点击节点
        threshold = H * 0.92
        bottom_clickables = [
            n for n in result.flat_nodes.values()
            if n.clickable and n.bounds and n.bounds.center_y > threshold
        ]
        if bottom_clickables:
            min_y = min(n.bounds.y for n in bottom_clickables)
            return H - min_y

        return 0

    def _filter_meaningful(self, result: HierarchyResult) -> List[Node]:
        """筛选有意义的节点: 可交互 + 有内容叶子"""
        H = self._screen_h
        meaningful = []

        for n in result.flat_nodes.values():
            if not n.bounds:
                continue
            # 只保留屏幕内的
            if n.bounds.center_y < 0 or n.bounds.center_y > H:
                continue
            # 太小的节点 (可能是装饰线等)
            if n.bounds.width < 5 and n.bounds.height < 5:
                continue

            is_interactive = n.clickable or n.scrollable
            has_content = bool(n.text.strip() or n.description.strip())
            is_leaf = len(n.children) == 0

            if is_interactive:
                meaningful.append(n)
            elif has_content and is_leaf:
                meaningful.append(n)

        return meaningful

    def _annotate_nodes(self, nodes: List[Node],
                        result: HierarchyResult) -> List[dict]:
        """为节点生成语义标签, 解决'(图形)'问题"""
        annotated = []
        flat = result.flat_nodes

        for n in nodes:
            label = self._infer_label(n, flat)
            annotated.append({
                "node": n,
                "label": label,
                "region": self._get_region_name(n),
            })
        return annotated

    def _infer_label(self, node: Node, flat: Dict[str, Node]) -> str:
        """推断节点的语义标签

        优先级: 自身文本 > 自身描述 > 子节点文本聚合 > 自身ID > 兄弟文本 > 区域位置
        """
        # 1. 自身有文本
        if node.text.strip():
            return node.text.strip()[:50]

        # 2. 自身有描述
        if node.description.strip():
            return node.description.strip()[:50]

        # 3. 子节点文本聚合 (最关键! 很多容器没有自身文本, 但子节点有)
        child_texts = self._collect_descendant_texts(node, max_count=3)
        if child_texts:
            return " | ".join(child_texts)

        # 4. 自身 ID 有语义
        if node.id.strip():
            meaningful_id = self._extract_meaningful_id(node.id)
            if meaningful_id:
                return meaningful_id

        # 5. 兄弟文本推断
        parent = flat.get(node._parentId) if node._parentId else None
        if parent:
            for sib in parent.children:
                if sib._id != node._id and sib.text.strip():
                    return f"({sib.text.strip()[:20]}的容器)"

        # 6. 位置推断
        if node.bounds:
            pos_hint = self._infer_from_position(node)
            if pos_hint:
                return pos_hint

        # 7. 类型兜底
        return f"[{node._type}]"

    def _collect_descendant_texts(self, node: Node,
                                   max_count: int = 3) -> List[str]:
        """收集后代中的文本, 聚合为标签"""
        texts = []

        def _walk(n: Node, depth: int):
            if depth > 5:  # 搜索更深以覆盖嵌套容器
                return
            if len(texts) >= max_count:
                return
            for child in n.children:
                t = child.text.strip()
                if t and t not in ("¥",):  # 过滤纯符号
                    texts.append(t[:30])
                if len(texts) >= max_count:
                    return
                _walk(child, depth + 1)

        _walk(node, 0)
        return texts

    def _extract_meaningful_id(self, raw_id: str) -> str:
        """从 ID 中提取有语义的部分

        合并了 _short_id 的逻辑：去除常见前缀和纯数字段，取最后3-4段有意义部分
        """
        if not raw_id or raw_id.strip().isdigit():
            return ""

        # 过滤 UUID 类
        if len(raw_id) > 40 and "-" in raw_id:
            return ""

        parts = raw_id.split("_")
        # 去除常见前缀和纯数字段
        skip_prefixes = {"jdmp", "tn", "com", "id"}
        meaningful = []
        for p in parts:
            if p.isdigit() or p.lower() in skip_prefixes:
                continue
            if len(p) <= 1:
                continue
            meaningful.append(p)

        if not meaningful:
            # 所有段都被过滤，回退到原始ID
            return raw_id[:50]

        # 如果有意义段超过3个，取最后3段
        if len(meaningful) > 3:
            meaningful = meaningful[-3:]
        return "_".join(meaningful)[:50]

    def _infer_from_position(self, node: Node) -> str:
        """根据位置推断节点用途"""
        if not node.bounds:
            return ""
        cx = node.bounds.center_x
        cy = node.bounds.center_y
        W_approx = max(node.bounds.x + node.bounds.width, 1080)
        H_approx = self._screen_h or 2720

        # 顶部右侧 -> 通常是设置/搜索
        if cy < H_approx * 0.1 and cx > W_approx * 0.8:
            return "[右上角图标]"

        # 顶部左侧 -> 返回按钮
        if cy < H_approx * 0.1 and cx < W_approx * 0.15:
            return "[左上角返回]"

        # 底部 -> tab
        if cy > H_approx * 0.85:
            return "[底部Tab]"

        return ""

    def _get_region_name(self, node: Node) -> str:
        """获取节点所属屏幕区域"""
        if not node.bounds:
            return "未知"
        y = node.bounds.center_y
        for region in self._regions:
            if region.contains(y):
                return region.name
        return "未知"

    def _group_by_region(self, annotated: List[dict]) -> Dict[str, List[dict]]:
        """按区域分组"""
        groups: Dict[str, List[dict]] = {}
        for item in annotated:
            region = item["region"]
            groups.setdefault(region, []).append(item)
        return groups


class ScreenSummary:
    """屏幕摘要结果"""

    def __init__(self, window_size: tuple, package_name: str,
                 regions: Dict[str, List[dict]], total_nodes: int,
                 meaningful_nodes: int):
        self.window_size = window_size
        self.package_name = package_name
        self.regions = regions
        self.total_nodes = total_nodes
        self.meaningful_nodes = meaningful_nodes

    def to_text(self, show_bounds: bool = False) -> str:
        """生成给模型看的文本摘要"""
        lines = []
        W, H = self.window_size
        lines.append(f"当前屏幕: {self.package_name} ({W}x{H})")
        lines.append(f"节点总数: {self.total_nodes}, 摘要: {self.meaningful_nodes}")
        lines.append("")

        region_order = ["状态栏", "顶部栏", "内容区", "底部栏", "全屏", "未知"]
        for region_name in region_order:
            items = self.regions.get(region_name, [])
            if not items:
                continue
            lines.append(f"┌─ {region_name} ─")

            # 先分交互类和展示类
            interactive = [i for i in items if i["node"].clickable or i["node"].scrollable]
            display = [i for i in items if not i["node"].clickable and not i["node"].scrollable]

            if interactive:
                for item in interactive:
                    node = item["node"]
                    label = item["label"]
                    flags = []
                    if node.clickable:
                        flags.append("可点击")
                    if node.scrollable:
                        flags.append("可滚动")
                    flag_str = " ".join(flags)

                    # 检查是否有可用 ID
                    id_str = f' id="{self._short_id(node.id)}"' if node.id.strip() and not node.text.strip() else ""

                    bounds_str = ""
                    if show_bounds:
                        b = node.bounds
                        bounds_str = f" @{b.center_x},{b.center_y}"

                    lines.append(f'│ [{node._type}{id_str}] "{label}" {flag_str}{bounds_str}')

            if display:
                # 合并同类文本 (避免太多纯文本行)
                text_labels = []
                for item in display:
                    label = item["label"]
                    node = item["node"]
                    text_labels.append(label)

                # 最多展示 8 个文本, 超过则省略
                if len(text_labels) <= 8:
                    for label in text_labels:
                        lines.append(f'│ 文本: "{label}"')
                else:
                    for label in text_labels[:6]:
                        lines.append(f'│ 文本: "{label}"')
                    lines.append(f'│ ... 还有 {len(text_labels) - 6} 个文本')

            lines.append(f"└─ {len(interactive)}个可交互, {len(display)}个文本")

        return "\n".join(lines)

    def to_compact(self) -> str:
        """极简版: 只保留可交互节点, 一行一个"""
        lines = []
        W, H = self.window_size
        lines.append(f"屏幕: {self.package_name} ({W}x{H})")
        lines.append("可交互节点:")

        region_order = ["状态栏", "顶部栏", "内容区", "底部栏"]
        for region_name in region_order:
            items = self.regions.get(region_name, [])
            interactive = [i for i in items if i["node"].clickable or i["node"].scrollable]
            if not interactive:
                continue
            for item in interactive:
                node = item["node"]
                label = item["label"]
                action = "点击" if node.clickable else "滚动"
                id_hint = f' (id:{self._short_id(node.id)})' if node.id.strip() and not node.text.strip() else ""
                lines.append(f"  [{region_name}] {action}: \"{label}\"{id_hint}")

        return "\n".join(lines)

    @staticmethod
    def _short_id(raw_id: str) -> str:
        """截取ID中有语义的部分，与 _extract_meaningful_id 使用相同逻辑"""
        if not raw_id or raw_id.strip().isdigit():
            return ""
        # 过滤 UUID 类
        if len(raw_id) > 40 and "-" in raw_id:
            return ""
        parts = raw_id.split("_")
        skip_prefixes = {"jdmp", "tn", "com", "id"}
        meaningful = [p for p in parts if not p.isdigit() and p.lower() not in skip_prefixes and len(p) > 1]
        if not meaningful:
            return raw_id[:50]
        if len(meaningful) > 3:
            meaningful = meaningful[-3:]
        return "_".join(meaningful)[:50]
