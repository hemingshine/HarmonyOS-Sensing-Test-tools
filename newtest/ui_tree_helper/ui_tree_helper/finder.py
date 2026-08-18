"""XPathLite 生成器 + 节点查找器

借鉴 ui-viewer 的 XPathLite 策略:
1. 优先用唯一属性 (id, text, description) 锚定
2. 退而用结构路径 (type[index])
"""

from __future__ import annotations
from typing import Dict, List, Optional
from .models import Node


class XPathLiteGenerator:
    """为节点生成简洁的 XPathLite 定位表达式"""

    def __init__(self, flat_nodes: Dict[str, Node]):
        self.flat_nodes = flat_nodes
        # 构建 _type -> count 映射，用于判断属性唯一性
        self._text_index: Dict[str, List[str]] = {}
        self._id_index: Dict[str, List[str]] = {}
        self._desc_index: Dict[str, List[str]] = {}
        self._build_index()

    def _build_index(self):
        for nid, node in self.flat_nodes.items():
            if node.text:
                self._text_index.setdefault(node.text, []).append(nid)
            if node.id:
                self._id_index.setdefault(node.id, []).append(nid)
            if node.description:
                self._desc_index.setdefault(node.description, []).append(nid)

    def generate(self, node_id: str) -> str:
        """为指定节点生成 XPathLite 表达式"""
        node = self.flat_nodes.get(node_id)
        if not node:
            return ""

        # 策略1: 用唯一 id 锚定
        if node.id and len(self._id_index.get(node.id, [])) == 1:
            return f"//*[@id='{node.id}']"

        # 策略2: 用唯一 text 锚定
        if node.text and len(self._text_index.get(node.text, [])) == 1:
            return f"//*[@text='{node.text}']"

        # 策略3: 用唯一 description 锚定
        if node.description and len(self._desc_index.get(node.description, [])) == 1:
            return f"//*[@description='{node.description}']"

        # 策略4: 回退到结构路径
        return self._build_structural_path(node)

    def _build_structural_path(self, node: Node) -> str:
        """构建结构路径: /Root/Column[2]/Button[1]"""
        path_parts = []
        current = node
        while current:
            # 计算当前节点在同级兄弟中的索引(按同 type 计数)
            parent = self.flat_nodes.get(current._parentId) if current._parentId else None
            if parent:
                same_type_siblings = [
                    c for c in parent.children if c._type == current._type
                ]
                idx = 0
                for i, sib in enumerate(same_type_siblings):
                    if sib._id == current._id:
                        idx = i + 1
                        break
                part = f"{current._type or 'Node'}[{idx}]"
            else:
                part = current._type or "Root"
            path_parts.append(part)
            current = parent  # type: ignore

        path_parts.reverse()
        return "/" + "/".join(path_parts)


class NodeFinder:
    """在归一化控件树中查找节点"""

    def __init__(self, flat_nodes: Dict[str, Node]):
        self.flat_nodes = flat_nodes

    def by_text(self, text: str, index: int = 0) -> Optional[Node]:
        """按文本查找, 支持指定第几个匹配"""
        matches = [n for n in self.flat_nodes.values() if n.text == text]
        return matches[index] if index < len(matches) else None

    def by_text_contains(self, partial: str, index: int = 0) -> Optional[Node]:
        """按文本包含查找"""
        matches = [n for n in self.flat_nodes.values() if partial in n.text]
        return matches[index] if index < len(matches) else None

    def by_id(self, res_id: str) -> Optional[Node]:
        """按 resource-id / 组件ID 查找"""
        return next((n for n in self.flat_nodes.values() if n.id == res_id), None)

    def by_type(self, type_name: str, index: int = 0) -> Optional[Node]:
        """按控件类型查找"""
        matches = [n for n in self.flat_nodes.values() if n._type == type_name]
        return matches[index] if index < len(matches) else None

    def by_description(self, desc: str) -> Optional[Node]:
        """按 description 查找"""
        return next((n for n in self.flat_nodes.values() if n.description == desc), None)

    def by_clickable(self, index: int = 0) -> Optional[Node]:
        """查找可点击的节点"""
        matches = [n for n in self.flat_nodes.values() if n.clickable]
        return matches[index] if index < len(matches) else None

    def by_scrollable(self, index: int = 0) -> Optional[Node]:
        """查找可滚动的节点"""
        matches = [n for n in self.flat_nodes.values() if n.scrollable]
        return matches[index] if index < len(matches) else None

    def all_by_text(self, text: str) -> List[Node]:
        """返回所有匹配文本的节点"""
        return [n for n in self.flat_nodes.values() if n.text == text]

    def all_by_type(self, type_name: str) -> List[Node]:
        """返回所有匹配类型的节点"""
        return [n for n in self.flat_nodes.values() if n._type == type_name]

    def by_xpath_lite(self, xpath_lite: str) -> Optional[Node]:
        """按 XPathLite 表达式查找

        支持格式:
          //*[@id='btn_ok']         -> 按 id 查找
          //*[@text='确定']          -> 按 text 查找
          //*[@description='xxx']   -> 按 description 查找
          /Root/Column[2]/Button[1] -> 按结构路径查找
        """
        import re

        # 属性查找: //*[@attr='value']
        attr_match = re.match(r"//\*\[@(\w+)='([^']+)'\]", xpath_lite)
        if attr_match:
            attr_name, attr_value = attr_match.group(1), attr_match.group(2)
            attr_map = {"id": "id", "text": "text", "description": "description"}
            field = attr_map.get(attr_name)
            if field:
                return next(
                    (n for n in self.flat_nodes.values()
                     if getattr(n, field, "") == attr_value),
                    None,
                )

        # 结构路径查找: /Root/Column[2]/Button[1]
        if xpath_lite.startswith("/"):
            return self._find_by_structural_path(xpath_lite)

        return None

    def _find_by_structural_path(self, path: str) -> Optional[Node]:
        """按结构路径查找节点"""
        import re
        parts = [p for p in path.split("/") if p]
        if not parts:
            return None

        # 找根节点
        root_type = re.match(r"(\w+)", parts[0])
        if not root_type:
            return None
        root_type_name = root_type.group(1)

        # 找所有没有 parentId 的根节点
        roots = [n for n in self.flat_nodes.values()
                 if not n._parentId and n._type == root_type_name]
        if not roots:
            return None

        current_nodes: List[Node] = [roots[0]]

        for part in parts[1:]:
            type_match = re.match(r"(\w+)(?:\[(\d+)\])?", part)
            if not type_match:
                return None
            target_type = type_match.group(1)
            target_idx = int(type_match.group(2) or "1") - 1  # 1-based -> 0-based

            next_nodes = []
            for parent in current_nodes:
                matched = [c for c in parent.children if c._type == target_type]
                if target_idx < len(matched):
                    next_nodes.append(matched[target_idx])
            if not next_nodes:
                return None
            current_nodes = next_nodes

        return current_nodes[0] if current_nodes else None

    def by_point(self, x: int, y: int) -> Optional[Node]:
        """点击坐标查找: 返回包含该坐标的最小面积节点"""
        candidates = [
            n for n in self.flat_nodes.values()
            if n.bounds and n.bounds.contains_point(x, y)
        ]
        if not candidates:
            return None
        # 选面积最小的，最精确
        return min(candidates, key=lambda n: n.bounds.area)  # type: ignore

    def children_of(self, node_id: str) -> List[Node]:
        """获取子节点列表"""
        node = self.flat_nodes.get(node_id)
        return node.children if node else []

    def parent_of(self, node_id: str) -> Optional[Node]:
        """获取父节点"""
        node = self.flat_nodes.get(node_id)
        if not node or not node._parentId:
            return None
        return self.flat_nodes.get(node._parentId)

    def siblings_of(self, node_id: str) -> List[Node]:
        """获取兄弟节点 (同父节点下除自己外的其他节点)"""
        node = self.flat_nodes.get(node_id)
        if not node or not node._parentId:
            return []
        parent = self.flat_nodes.get(node._parentId)
        return [c for c in parent.children if c._id != node_id] if parent else []

    def nearby_clickable(self, node_id: str) -> Optional[Node]:
        """找到与指定节点最近的可点击祖先或自身

        典型场景: 文本节点本身不可点击, 但它的父节点/祖先节点可点击
        例如: '搜索' Text -> 搜索 Button
        """
        current = self.flat_nodes.get(node_id)
        while current:
            if current.clickable:
                return current
            if not current._parentId:
                break
            current = self.flat_nodes.get(current._parentId)
        return None

    def by_neighbor_text(self, text: str, direction: str = "same_parent",
                         index: int = 0) -> Optional[Node]:
        """通过相邻文本节点定位目标节点

        场景: 一个图标没有文字, 但它旁边/同层有文字标签
        direction:
            'same_parent'  - 同父节点下找可点击的兄弟 (最常用)
            'child_of'     - 找包含该文本的节点的可点击子节点
        """
        text_node = self.by_text(text)
        if not text_node:
            return None

        if direction == "same_parent":
            # 找同层的可点击兄弟
            siblings = self.siblings_of(text_node._id)
            clickable_siblings = [s for s in siblings if s.clickable]
            if index < len(clickable_siblings):
                return clickable_siblings[index]
            # 如果兄弟也不可点击, 找最近的可点击祖先
            return self.nearby_clickable(text_node._id)

        if direction == "child_of":
            # 找文本节点的可点击子节点
            clickable_children = [c for c in text_node.children if c.clickable]
            if index < len(clickable_children):
                return clickable_children[index]

        return None
