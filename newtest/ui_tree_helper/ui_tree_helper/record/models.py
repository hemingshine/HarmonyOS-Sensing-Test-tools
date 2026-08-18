"""
录制框架数据模型

合并自 flow/model.py 和 uirecord/event_parser.py 的数据类。
- flow 系列: ActionDefinition, StepDefinition, FlowDefinition
- uirecord 系列: WidgetInfo, UIEvent
"""

from dataclasses import dataclass, field, asdict
from typing import Optional, List, Dict, Any
import json
import time


# ═══════════════════════════════════════════════
# flow 数据模型
# ═══════════════════════════════════════════════

@dataclass
class ActionDefinition:
    """动作定义：描述单个UI操作"""
    action_type: str  # "tap" | "swipe" | "input_text" | "long_press" | "double_click" | "back" | "home" | "launch_app" | "scroll_to_find"
    target: Dict[str, Any]  # {"by": "text", "value": "搜索"} or {"by": "key", "value": "id_xxx"} or {"by": "coord", "x": 540, "y": 200}
    params: Dict[str, Any] = field(default_factory=dict)  # 原始参数
    normalized_params: Dict[str, Any] = field(default_factory=dict)  # 归一化后的回放参数

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> 'ActionDefinition':
        return cls(
            action_type=data['action_type'],
            target=data.get('target', {}),
            params=data.get('params', {}),
            normalized_params=data.get('normalized_params', {})
        )


@dataclass
class StepDefinition:
    """步骤定义：一个完整的操作步骤，包含动作、前后状态和验证规则"""
    index: int  # 1-based 步骤编号
    description: str  # 步骤描述，如 "1、点击搜索框"
    action: ActionDefinition  # 执行的动作
    pre_snapshot: Optional[Dict[str, Any]] = None  # 动作前的UI树快照
    post_snapshot: Optional[Dict[str, Any]] = None  # 动作后的UI树快照（预期状态）
    verify_rules: Optional[Dict[str, Any]] = None  # 验证规则
    is_redo: bool = False  # 是否为修正步骤

    def to_dict(self) -> dict:
        result = {
            'index': self.index,
            'description': self.description,
            'action': self.action.to_dict(),
            'is_redo': self.is_redo,
        }
        if self.pre_snapshot is not None:
            result['pre_snapshot'] = self.pre_snapshot
        if self.post_snapshot is not None:
            result['post_snapshot'] = self.post_snapshot
        if self.verify_rules is not None:
            result['verify_rules'] = self.verify_rules
        return result

    @classmethod
    def from_dict(cls, data: dict) -> 'StepDefinition':
        action = ActionDefinition.from_dict(data['action'])
        return cls(
            index=data['index'],
            description=data['description'],
            action=action,
            pre_snapshot=data.get('pre_snapshot'),
            post_snapshot=data.get('post_snapshot'),
            verify_rules=data.get('verify_rules'),
            is_redo=data.get('is_redo', False)
        )


@dataclass
class FlowDefinition:
    """流程定义：完整的测试用例流程"""
    app_name: str  # 应用名称，如 "淘宝"
    package_name: str  # 包名，如 "com.taobao.taobao"
    device_info: Dict[str, Any] = field(default_factory=dict)  # 设备信息 {"sn": "...", "display_size": [1080, 2400]}
    steps: List[StepDefinition] = field(default_factory=list)  # 步骤列表
    created_at: str = field(default_factory=lambda: time.strftime("%Y%m%d_%H%M%S"))  # 创建时间
    version: str = "1.0"

    def to_dict(self) -> dict:
        return {
            'app_name': self.app_name,
            'package_name': self.package_name,
            'device_info': self.device_info,
            'steps': [s.to_dict() for s in self.steps],
            'created_at': self.created_at,
            'version': self.version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'FlowDefinition':
        steps = [StepDefinition.from_dict(s) for s in data.get('steps', [])]
        return cls(
            app_name=data['app_name'],
            package_name=data['package_name'],
            device_info=data.get('device_info', {}),
            steps=steps,
            created_at=data.get('created_at', ''),
            version=data.get('version', '1.0')
        )

    def to_json(self, filepath: str):
        """保存为JSON文件"""
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)

    @classmethod
    def from_json(cls, filepath: str) -> 'FlowDefinition':
        """从JSON文件加载"""
        with open(filepath, 'r', encoding='utf-8') as f:
            return cls.from_dict(json.load(f))


# ═══════════════════════════════════════════════
# uirecord 数据模型
# ═══════════════════════════════════════════════

@dataclass
class WidgetInfo:
    """控件信息"""
    id: str = ""
    type: str = ""
    text: str = ""
    bounds: str = ""
    hier: str = ""


@dataclass
class UIEvent:
    """UI操作事件"""
    # 基础信息
    op_type: str = ""          # click / swipe / fling / back / key / doubleClick / longClick
    finger_number: int = 1
    pc_recv_time: float = 0.0  # PC端接收到的时间戳
    event_index: int = 0       # 事件序号

    # 控件信息 (from)
    from_widget: WidgetInfo = field(default_factory=WidgetInfo)
    from_point: tuple = (0, 0)  # (x, y)

    # 控件信息 (to)
    to_widget: WidgetInfo = field(default_factory=WidgetInfo)
    to_point: tuple = (0, 0)    # (x, y)

    # 运动信息
    speed: float = 0.0
    step_length: int = 0
    direction: tuple = (0.0, 0.0)  # (dx, dy)

    # CSV字段
    bundle: str = ""
    ability: str = ""
    duration_ms: float = 0.0   # 手势持续时长(ms)

    # 原始数据
    raw_console: str = ""
    raw_csv: dict = field(default_factory=dict)
