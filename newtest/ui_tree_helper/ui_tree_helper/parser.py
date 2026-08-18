"""层级解析器: 将 hmdriver2 dump_hierarchy() 返回的 JSON 转换为归一化 Node 树"""

from __future__ import annotations
import uuid
from typing import Dict, Optional
from .models import Bounds, Node, HierarchyResult


class HierarchyParser:
    """解析 hmdriver2 的 dump_hierarchy JSON 为归一化控件树

    hmdriver2 返回的 JSON 格式:
    {
        "attributes": {"type": "Root", "bounds": "[0,0][1080,2400]", ...},
        "children": [
            {"attributes": {...}, "children": [...]},
            ...
        ]
    }
    """

    def parse(self, raw: dict, window_size: tuple = (0, 0),
              package_name: str = "", activity_name: str = "") -> HierarchyResult:
        """解析原始 JSON 为 HierarchyResult"""
        flat_nodes: Dict[str, Node] = {}
        root = self._build_node(raw, "", flat_nodes) if raw else None
        return HierarchyResult(
            root=root,
            flat_nodes=flat_nodes,
            window_size=window_size,
            package_name=package_name,
            activity_name=activity_name,
        )

    def _build_node(self, raw_node: dict, parent_id: str,
                    flat_nodes: Dict[str, Node]) -> Optional[Node]:
        """递归构建 Node 树"""
        attrs = raw_node.get("attributes", {})
        node_id = uuid.uuid4().hex

        bounds = self._parse_bounds(attrs.get("bounds", ""))

        node = Node(
            _id=node_id,
            _parentId=parent_id,
            _type=attrs.get("type", ""),
            text=attrs.get("text", ""),
            id=attrs.get("id", ""),
            description=attrs.get("description", ""),
            bounds=bounds,
            clickable=self._parse_bool(attrs.get("clickable", "false")),
            enabled=self._parse_bool(attrs.get("enabled", "true")),
            focused=self._parse_bool(attrs.get("focused", "false")),
            scrollable=self._parse_bool(attrs.get("scrollable", "false")),
            checkable=self._parse_bool(attrs.get("checkable", "false")),
            checked=self._parse_bool(attrs.get("checked", "false")),
            long_clickable=self._parse_bool(attrs.get("longClickable", "false")),
            selected=self._parse_bool(attrs.get("selected", "false")),
            focusable=self._parse_bool(attrs.get("focusable", "false")),
            password=self._parse_bool(attrs.get("password", "false")),
            _raw_attributes=attrs,
        )

        flat_nodes[node_id] = node

        for child_raw in raw_node.get("children", []):
            child_node = self._build_node(child_raw, node_id, flat_nodes)
            if child_node:
                node.children.append(child_node)

        return node

    @staticmethod
    def _parse_bounds(bounds_str: str) -> Optional[Bounds]:
        """解析 bounds 字符串 '[left,top][right,bottom]' -> Bounds"""
        if not bounds_str:
            return None
        import re
        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds_str)
        if not m:
            return None
        left, top, right, bottom = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
        return Bounds(x=left, y=top, width=right - left, height=bottom - top)

    @staticmethod
    def _parse_bool(val: str) -> bool:
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.lower() == "true"
        return False
