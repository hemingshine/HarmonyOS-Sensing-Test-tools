"""App 配置档案：结构化记录 XComponent 标志、屏幕、TabBar 坐标、弹窗文本。

知识来源：docs/debug_knowledge.md §二、debu/perceive_tool.py 全量泛化经验。
供 codegen/debug_perceive/hybrid_to_flow 消费，替代散落硬编码。

App 坐标等记忆外置到 app_profiles.json（随设备/版本改，不碰代码）。
可通过 UI_TEST_PROFILES 环境变量指定自定义 JSON 路径。
"""
from dataclasses import dataclass, field
from typing import Dict, Optional
import json
import os


@dataclass
class AppProfile:
    package: str = ""
    app_name_cn: str = ""
    app_name_en: str = ""
    is_xcomponent: bool = True               # True=坐标优先（快手/拼多多/抖音），未知包名默认True（N6）
    screen_default: tuple = (1260, 2720)
    ability: str = "EntryAbility"
    tabbar_coords: Dict[str, tuple] = field(default_factory=dict)  # {文本:(x,y)}
    popup_texts: list = field(default_factory=list)  # App 特有弹窗
    home_markers: list = field(default_factory=lambda: ["首页", "我的"])


def load_profiles(path: str = None) -> Dict[str, AppProfile]:
    """从 JSON 加载所有 App profile。"""
    path = path or os.environ.get('UI_TEST_PROFILES',
                                  os.path.join(os.path.dirname(__file__), 'app_profiles.json'))
    profiles = {}
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for pkg, cfg in json.load(f).items():
                profiles[pkg] = AppProfile(package=pkg, **cfg)
    return profiles


_PROFILES = load_profiles()


def get_profile(package: str) -> Optional[AppProfile]:
    return _PROFILES.get(package)


def is_xcomponent(package: str) -> bool:
    p = get_profile(package)
    return p.is_xcomponent if p else True  # 未知包名默认坐标优先（对非 XComponent 也安全，N6）
