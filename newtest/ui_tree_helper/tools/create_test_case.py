# !/usr/bin/env python
# -*- coding: utf-8 -*-
"""
测试用例脚手架生成器（手写路径，T8）。

若已有录制数据，请用 record/codegen.py (FlowCodeGen) 自动生成真实步骤代码。
本工具生成空壳供手写，JSON schema 已与 codegen 对齐（xdevice 标准）。

快速创建新的App测试用例，自动生成以下文件：

快速创建新的App测试用例，自动生成以下文件：
1. PerformanceDynamic_<AppName>.py — App父类
2. PerformanceDynamic_<AppName>_0010.py — 子用例（使用@step_method Pattern B）
3. PerformanceDynamic_<AppName>_0010.json — xdevice配置
4. 更新 config/package_name.json

用法：
    python tools/create_test_case.py --app 抖音 --package com.ss.android.ugc.aweme --steps 5
    python tools/create_test_case.py --app 微信 --package com.tencent.mm --steps 3 --outdir perfModel/ResourceUsageCase/offload/changjing
"""

import argparse
import json
import os
import sys
import re

from ui_tree_helper.utils import app_name_to_class_name


def pascal_case(name):
    """将中文名或英文名转为PascalCase（用于类名），委托给共享工具函数"""
    result = app_name_to_class_name(name)
    if result == "App" and name not in ("App", ""):
        # app_name_to_class_name 降级返回 "App"，回退到首字母大写
        if re.match(r'^[a-zA-Z]', name):
            return name[0].upper() + name[1:]
        print(f"警告: '{name}' 不在预定义映射中，请使用 --name-en 参数指定英文名")
        return name
    return result


def generate_parent_class(app_name, app_name_en, package_name, base_dir):
    """生成App父类文件内容"""
    template = '''# !/usr/bin/env python
# coding: utf-8
import sys, os
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from ui_tree_helper.actions import *
from ui_tree_helper.scenarios import *
from {base_import}.{base_class_name} import {base_class_name}


class PerformanceDynamic_{app_name_en}({base_class_name}):
    """{app_name} 测试基类"""

    def setup_testsuite(self):
        self.app_name = "{app_name}"
        self.package_name = "{package_name}"
        self.app_list = [self.package_name]

    def back_to_mainpage(self):
        """返回应用首页"""
        self.step_code_num = "返回应用首页"
        self.record_test_step_meminfo_start()
        for i in range(5):
            if self.d.find_component(BY.text("{app_name}")):
                self.d.touch(BY.text("{app_name}"), wait_time=1)
                break
            self.d.swipe_to_back()
            self.d.wait(1)
        self.record_test_step_meminfo_end()

    def test_step_last_testsuite(self):
        self.back_to_mainpage()

    def teardown_testsuite_by_fail(self):
        self.back_to_mainpage()

    def start_{app_name_en_lower}(self, sleep=5):
        """启动{app_name}"""
        launch_app(self.d, app_name=self.app_name, package_name=self.package_name, sleep=sleep)
        # 关闭权限弹窗
        dismiss_popups(self.d)
'''
    rel_path = os.path.relpath(
        os.path.join(os.getcwd(), base_dir),
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ).replace(os.sep, '.')

    return template.format(
        app_name=app_name,
        app_name_en=app_name_en,
        app_name_en_lower=app_name_en[0].lower() + app_name_en[1:],
        package_name=package_name,
        base_import=rel_path,
    )


def generate_sub_case(app_name, app_name_en, num_steps, base_dir):
    """生成子用例文件内容"""
    steps_code = []
    for i in range(1, num_steps + 1):
        if i == 1:
            step_desc = f"1、冷启动{app_name}(停留5s)"
            step_body = f"        self.start_{app_name_en[0].lower() + app_name_en[1:]}(sleep=5)"
        elif i == 2 and num_steps > 2:
            step_desc = f"2、滑动浏览：上滑5次（间隔3s），下滑5次（间隔3s）"
            step_body = f"        browse_feed_up_down(self.d, num=5, sleep=3)"
        else:
            step_desc = f"{i}、步骤{i}描述(停留2s)"
            step_body = f"        # TODO: 填写测试步骤\n        self.d.wait(2)"
        steps_code.append(
            f'''    @PerformanceDynamic_{app_name_en}.step_method
    def case_step_{i}(self):
        """{step_desc}"""
{step_body}'''
        )

    template = '''# !/usr/bin/env python
# coding: utf-8
"""
{app_name}内存测试场景

前置条件：
{preconditions}
"""
import sys, os
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from ui_tree_helper.actions import *
from ui_tree_helper.scenarios import *
from PerformanceDynamic_{app_name_en} import PerformanceDynamic_{app_name_en}


class PerformanceDynamic_{app_name_en}_0010(PerformanceDynamic_{app_name_en}):

{steps}
'''
    preconditions = "\n".join(
        [f"  {i}. 步骤{i}描述" for i in range(1, num_steps + 1)]
    )

    return template.format(
        app_name=app_name,
        app_name_en=app_name_en,
        preconditions=preconditions,
        steps="\n\n".join(steps_code),
    )


def generate_json(app_name_en):
    """生成JSON配置文件"""
    return json.dumps({
        "description": f"{app_name_en}测试场景",
        "environment": [{"type": "device", "label": "phone"}],
        "driver": {
            "type": "DeviceTest",
            "py_file": [f"PerformanceDynamic_{app_name_en}_0010.py"]
        },
        "kits": []
    }, indent=4, ensure_ascii=False)


def update_package_name_json(app_name, app_name_en, package_name, config_dir):
    """更新 package_name.json"""
    json_path = os.path.join(config_dir, "package_name.json")
    if not os.path.exists(json_path):
        print(f"警告: {json_path} 不存在，跳过更新")
        return

    with open(json_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    case_name = f"PerformanceDynamic_{app_name_en}_0010"
    if case_name not in data:
        data[case_name] = {
            "package_name": package_name,
            "app_name": app_name
        }

    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
    print(f"已更新: {json_path}")


def main():
    parser = argparse.ArgumentParser(description='测试用例模板生成器')
    parser.add_argument('--app', required=True, help='App中文名（如：抖音）')
    parser.add_argument('--package', required=True, help='App包名（如：com.ss.android.ugc.aweme）')
    parser.add_argument('--name-en', default=None, help='App英文名（如：Douyin），用于类名生成')
    parser.add_argument('--steps', type=int, default=5, help='测试步骤数（默认5）')
    parser.add_argument('--outdir', default=None,
                        help='输出目录（默认: 从 HostConfig.deploy_root 读取）')
    parser.add_argument('--config-dir', default='config',
                        help='配置目录（默认: config）')

    args = parser.parse_args()

    app_name = args.app
    package_name = args.package
    app_name_en = args.name_en or pascal_case(app_name)
    num_steps = args.steps
    from ui_tree_helper.host_config import load_host_config
    host = load_host_config()
    base_dir = args.outdir or host.deploy_root
    config_dir = args.config_dir

    print(f"App名称: {app_name} -> {app_name_en}")
    print(f"包名: {package_name}")
    print(f"步骤数: {num_steps}")
    print(f"输出目录: {base_dir}")
    print()

    os.makedirs(base_dir, exist_ok=True)

    files = {
        f"PerformanceDynamic_{app_name_en}.py": generate_parent_class(
            app_name, app_name_en, package_name, base_dir
        ),
        f"PerformanceDynamic_{app_name_en}_0010.py": generate_sub_case(
            app_name, app_name_en, num_steps, base_dir
        ),
        f"PerformanceDynamic_{app_name_en}_0010.json": generate_json(
            app_name_en
        ),
    }

    for filename, content in files.items():
        filepath = os.path.join(base_dir, filename)
        if os.path.exists(filepath):
            print(f"跳过（文件已存在）: {filepath}")
            continue
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(content)
        print(f"已创建: {filepath}")

    update_package_name_json(app_name, app_name_en, package_name, config_dir)

    print()
    print("生成完成！接下来请：")
    print(f"  1. 编辑 {base_dir}/PerformanceDynamic_{app_name_en}.py 补充back_to_mainpage逻辑")
    print(f"  2. 编辑 {base_dir}/PerformanceDynamic_{app_name_en}_0010.py 填写测试步骤")
    print(f"  3. 确认 config/package_name.json 中的映射")


if __name__ == '__main__':
    main()
