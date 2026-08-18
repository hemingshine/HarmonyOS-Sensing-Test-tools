"""宿主项目配置（记忆文件，随宿主项目迁移时改这里或传 --host-config）。

代码 = 通用能力（不依赖任何宿主项目）；
记忆 = 项目相关配置（外置文件，随宿主迁移）。

用法:
    # 默认加载 host_config.json（或 UI_TEST_HOST_CONFIG 环境变量指向的文件）
    host = load_host_config()

    # 显式指定配置文件
    host = load_host_config("my_project/host_config.json")
"""
from dataclasses import dataclass
from typing import Optional
import json
import os


@dataclass
class HostConfig:
    """宿主测试工程的配置（与具体项目相关，非通用）。"""
    name: str = "current_test"                      # 宿主名（仅标识）
    base_class_name: str = "PerformanceDynamic_changjing"   # 基类名
    base_class_import: str = "perfModel.ResourceUsageCase.offload.changjing.PerformanceDynamic_changjing"
    subcase_dir: str = "base"                       # 子用例相对父类的子目录
    case_prefix: str = "PerformanceDynamic"         # 用例类名前缀
    default_sn: str = ""                            # 默认设备 SN（环境变量优先）
    deploy_root: str = "perfModel/ResourceUsageCase/offload/changjing"  # 部署根目录
    setenforce_zero: bool = True                    # full_setup 是否 setenforce 0


def load_host_config(path: str = None) -> HostConfig:
    """从 JSON 加载宿主配置，找不到用默认 current_test。"""
    path = path or os.environ.get('UI_TEST_HOST_CONFIG', 'host_config.json')
    if path and os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
            return HostConfig(**data)
    # 默认 current_test（兼容现状）
    return HostConfig(default_sn=os.environ.get('UI_TEST_SN', ''))
