"""数据模型: Bounds, Node, HierarchyResult"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class Bounds:
    """控件边界矩形"""
    x: int
    y: int
    width: int
    height: int

    @property
    def center_x(self) -> int:
        return self.x + self.width // 2

    @property
    def center_y(self) -> int:
        return self.y + self.height // 2

    @property
    def area(self) -> int:
        return self.width * self.height

    def contains_point(self, px: int, py: int) -> bool:
        return (self.x <= px <= self.x + self.width and
                self.y <= py <= self.y + self.height)

    def contains_rect(self, other: "Bounds") -> bool:
        return (self.x <= other.x and self.y <= other.y and
                self.x + self.width >= other.x + other.width and
                self.y + self.height >= other.y + other.height)


@dataclass
class Node:
    """归一化控件节点"""
    _id: str                              # 唯一标识 (UUID)
    _parentId: str                         # 父节点ID, 根节点为空串
    _type: str                             # 控件类型 (Button, Text, Column 等)
    text: str = ""                         # 文本内容
    id: str = ""                           # resource-id / 组件ID
    description: str = ""                  # 无障碍描述
    bounds: Optional[Bounds] = None        # 边界矩形
    clickable: bool = False
    enabled: bool = True
    focused: bool = False
    scrollable: bool = False
    checkable: bool = False
    checked: bool = False
    long_clickable: bool = False
    selected: bool = False
    focusable: bool = False
    password: bool = False
    children: List["Node"] = field(default_factory=list)
    # 原始属性保留，用于扩展查询
    _raw_attributes: Dict[str, str] = field(default_factory=dict)

    @property
    def center(self) -> Optional[tuple]:
        if self.bounds:
            return (self.bounds.center_x, self.bounds.center_y)
        return None


@dataclass
class HierarchyResult:
    """控件树查询结果"""
    root: Optional[Node]                   # 根节点
    flat_nodes: Dict[str, Node]            # _id -> Node 扁平映射
    window_size: tuple = (0, 0)            # 设备分辨率 (width, height)
    package_name: str = ""                 # 应用包名
    activity_name: str = ""                # 页面名
