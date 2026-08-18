"""UI自动化流程代码生成器

将FlowDefinition转换为Hypium兼容的测试用例代码。

生成的文件结构：
- PerformanceDynamic_{AppName}.py     — 应用基类（setup_testsuite, start_xxx, back_to_mainpage）
- PerformanceDynamic_{AppName}_0010.py — 子用例（@step_method装饰的步骤方法）
- PerformanceDynamic_{AppName}_0010.json — xdevice配置

使用方式：
    flow = FlowDefinition.from_json("demo_recordings/淘宝_20260730.json")
    codegen = FlowCodeGen(flow)
    files = codegen.generate("perfModel/ResourceUsageCase/offload/changjing/base/")
"""

import os
from typing import List

from .models import ActionDefinition, StepDefinition, FlowDefinition
from ..utils import app_name_to_class_name


class FlowCodeGen:
    """流程代码生成器"""

    def __init__(self, flow: FlowDefinition, host_config=None):
        self.flow = flow
        from ..host_config import load_host_config, HostConfig
        self.host = host_config or load_host_config()
        self._app_class_name = self._make_class_name(flow.app_name)
        self._case_class_name = f"{self._app_class_name}_0010"

    @staticmethod
    def _make_class_name(app_name: str) -> str:
        """将中文应用名转换为类名：淘宝 → Taobao"""
        return app_name_to_class_name(app_name)

    def generate(self, output_dir: str) -> List[str]:
        """生成测试用例文件，返回创建的文件路径列表。

        目录结构（与导入路径假设一致，T4）：
          output_dir/PerformanceDynamic_{App}.py            # 父类
          output_dir/base/PerformanceDynamic_{App}_0010.py  # 子用例
          output_dir/base/PerformanceDynamic_{App}_0010.json # 配置
        """
        base_dir = os.path.join(output_dir, "base")
        os.makedirs(base_dir, exist_ok=True)
        created_files = []

        # 父类 → output_dir/
        base_path = os.path.join(output_dir, f"PerformanceDynamic_{self._app_class_name}.py")
        with open(base_path, 'w', encoding='utf-8') as f:
            f.write(self._gen_app_base())
        created_files.append(base_path)

        # 子用例 + JSON → output_dir/base/
        case_path = os.path.join(base_dir, f"PerformanceDynamic_{self._case_class_name}.py")
        with open(case_path, 'w', encoding='utf-8') as f:
            f.write(self._gen_sub_case())
        created_files.append(case_path)

        json_path = os.path.join(base_dir, f"PerformanceDynamic_{self._case_class_name}.json")
        with open(json_path, 'w', encoding='utf-8') as f:
            f.write(self._gen_json_config())
        created_files.append(json_path)

        return created_files

    # --- 应用基类 ---

    def _gen_app_base(self) -> str:
        """生成应用基类代码"""
        # 提取启动应用步骤（通常是第一个launch_app步骤）
        launch_step = None
        for step in self.flow.steps:
            if step.action.action_type == 'launch_app':
                launch_step = step
                break

        # 获取 AppProfile（T7）
        from ..app_profiles import get_profile
        profile = get_profile(self.flow.package_name)

        lines = []
        lines.append("# !/usr/bin/env python")
        lines.append("# coding: utf-8")
        lines.append("")
        lines.append("import os")
        lines.append("import sys")
        lines.append("sys.path.append(")
        lines.append("    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))")
        lines.append(")")
        lines.append("")
        lines.append("from ui_tree_helper.actions import swipe, dismiss_popups")
        lines.append("from ui_tree_helper.scenarios import launch_app")
        lines.append(f"from {self.host.base_class_import} import {self.host.base_class_name}")
        lines.append("")
        lines.append("")
        lines.append(f"class PerformanceDynamic_{self._app_class_name}({self.host.base_class_name}):")

        # setup_testsuite（T12：加 report_path）
        lines.append("    def setup_testsuite(self):")
        lines.append(f'        self.app_name = "{self.flow.app_name}"')
        lines.append(f'        self.package_name = "{self.flow.package_name}"')
        lines.append("        self.app_list = [self.package_name]")
        lines.append("        import os")
        lines.append("        self.report_path = os.getcwd()  # SafeAction 依赖")
        lines.append("")

        # start_xxx 方法（T2：坐标优先弹窗；T1：aa start）
        method_name = f"start_{self._app_class_name.lower()}"
        lines.append(f"    def {method_name}(self):")
        if launch_step:
            lines.append(f'        launch_app(self.d, app_name=self.app_name, package_name=self.package_name)')
            lines.append("        self.d.wait(4)")
            # T2：关闭弹窗（坐标优先，XComponent 友好）
            lines.append("        # 关闭弹窗（坐标优先，XComponent 友好）")
            lines.append("        from ui_tree_helper.actions import dismiss_popups")
            lines.append("        for _ in range(3):")
            lines.append("            dismiss_popups(self.d)  # sn 内部自取（N9）")
            lines.append("            self.d.wait(1)")
            # T7：注入 AppProfile TabBar 坐标注释
            if profile and profile.tabbar_coords:
                lines.append("        # TabBar 坐标参考（来自 AppProfile）：")
                for text, coord in profile.tabbar_coords.items():
                    lines.append(f"        #   {text}: ({coord[0]}, {coord[1]})")
        else:
            lines.append(f'        self.d.start_app(package_name=self.package_name)')
            lines.append("        self.d.wait(3)")
        lines.append("")

        # back_to_mainpage 方法（T5：收尾回桌面+force-stop）
        lines.append("    def back_to_mainpage(self):")
        lines.append("        import subprocess, time")
        lines.append("        for _ in range(3):")
        lines.append("            try:")
        lines.append("                self.d.press_home()")
        lines.append("                self.d.wait(1)")
        lines.append("            except Exception:")
        lines.append('                subprocess.run(\'hdc shell "uitest uiInput keyEvent Home"\', '
                     'shell=True, capture_output=True, timeout=5)')
        lines.append("                time.sleep(1)")
        lines.append(f'        subprocess.run(\'hdc shell "aa force-stop {self.flow.package_name}"\', '
                     'shell=True, capture_output=True, timeout=10)')
        lines.append("")

        # test_step_last_testsuite（T14）
        lines.append("    def test_step_last_testsuite(self):")
        lines.append("        self.back_to_mainpage()")
        lines.append("")

        # teardown_testsuite_by_fail（T14）
        lines.append("    def teardown_testsuite_by_fail(self):")
        lines.append("        self.back_to_mainpage()")
        lines.append("")

        return "\n".join(lines)

    # --- 子用例 ---

    def _gen_sub_case(self) -> str:
        """生成子用例代码"""
        lines = []
        lines.append("# !/usr/bin/env python")
        lines.append("# coding: utf-8")
        lines.append("")
        lines.append("import os")
        lines.append("import sys")
        lines.append("sys.path.append(")
        lines.append("    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))")
        lines.append(")")
        lines.append("")
        lines.append("from hypium.model import By")

        # 收集需要的import
        imports_needed = set()
        for step in self.flow.steps:
            atype = step.action.action_type
            if atype in ('swipe', 'fling'):
                imports_needed.add("swipe_px")
            if atype == 'scroll_to_find':
                imports_needed.add("scroll_and_click")

        if imports_needed:
            lines.append(f"from ui_tree_helper.actions import {', '.join(sorted(imports_needed))}")
        # UiParam用于swipe/fling方向
        if any(s.action.action_type in ('swipe', 'fling') for s in self.flow.steps):
            lines.append("from hypium import UiParam")

        lines.append(f"from {self.host.base_class_import.rsplit('.',1)[0]}.{self.host.subcase_dir}.PerformanceDynamic_{self._app_class_name} import \\")
        lines.append(f"    PerformanceDynamic_{self._app_class_name} as testsuite")
        lines.append("")

        # 模块docstring：步骤概览
        lines.append('"""')
        for step in self.flow.steps:
            lines.append(step.description)
        lines.append('"""')
        lines.append("")
        lines.append("")

        # 类定义
        lines.append(f"class PerformanceDynamic_{self._case_class_name}(testsuite):")

        for step in self.flow.steps:
            lines.append(f"    @testsuite.step_method")
            lines.append(f"    def case_step_{step.index}(self):")
            lines.append(f'        """')
            lines.append(f"        {step.description}")
            lines.append(f'        """')

            # 生成动作代码
            action_lines = self._action_to_code(step.action, step)
            for al in action_lines:
                lines.append(f"        {al}")
            lines.append("")

        return "\n".join(lines)

    def _action_to_code(self, action: ActionDefinition, step: StepDefinition = None) -> List[str]:
        """将ActionDefinition转换为Python代码行"""
        atype = action.action_type
        params = action.normalized_params or action.params
        target = action.target

        # 判断是否 XComponent App（坐标优先）
        is_xc = self.flow.device_info.get('is_xcomponent', False)

        if atype == 'launch_app':
            method_name = f"self.start_{self._app_class_name.lower()}"
            return [method_name + "()"]

        elif atype == 'tap':
            # XComponent App（快手/拼多多/抖音）BY.text 完全无效，坐标优先（记忆文件 §二）
            x, y = target.get('x', 0), target.get('y', 0)
            text_val = target.get('text', target.get('value', ''))
            if x and y:
                code = [f"self.d.touch(({x}, {y}))", "self.d.wait(2)"]
                if text_val:
                    code.append(f"# 控件文本: {text_val}")
                return code
            # 无坐标才降级到 self.safe.click（仅非 XComponent App 可用）
            by_code = self._target_to_by_code(target)
            if by_code:
                return [f'self.safe.click({by_code}, step="{step.description if step else ""}")',
                        "self.d.wait(2)"]
            return [f"# tap 无坐标且无 text，target={target}"]

        elif atype == 'swipe' or atype == 'fling':
            direction = params.get('direction', 'UP').upper()
            vel = params.get('velocity_px_s', 2000)
            dist = params.get('distance_px', 1200)
            # 生成坐标 swipe（记忆文件 §七：≥1200px, ≥2000px/s）
            return [f"swipe_px(self.d, UiParam.{direction}, distance={dist}, velocity={vel})",
                    "self.d.wait(2)"]

        elif atype == 'input_text':
            by_code = self._target_to_by_code(target)
            text = params.get('text', '')
            lines = []
            if by_code:
                lines.append(f"self.safe.input_text({by_code}, \"{text}\", step=\"输入: {text}\")")
            else:
                lines.append(f"# 输入文本: {text}")
                lines.append(f"# 请确认输入框选择器")
            return lines

        elif atype == 'long_press':
            by_code = self._target_to_by_code(target)
            if by_code:
                return [f"self.safe.long_press({by_code}, step=\"长按: {target.get('value', '')}\")"]
            return [f"# 长按操作，请确认目标选择器"]

        elif atype == 'double_click':
            by_code = self._target_to_by_code(target)
            if by_code:
                return [f"self.safe.double_click({by_code}, step=\"双击: {target.get('value', '')}\")"]
            return [f"# 双击操作，请确认目标选择器"]

        elif atype == 'back':
            return [
                "try:",
                "    self.d.swipe_to_back()",
                "except Exception:",
                "    import subprocess",
                '    subprocess.run(\'hdc shell "uitest uiInput keyEvent Back"\', shell=True, capture_output=True, timeout=5)',
                "self.d.wait(2)",
            ]

        elif atype == 'home':
            return [
                "try:",
                "    self.d.press_home()",
                "except Exception:",
                "    import subprocess",
                '    subprocess.run(\'hdc shell "uitest uiInput keyEvent Home"\', shell=True, capture_output=True, timeout=5)',
                "self.d.wait(2)",
            ]

        elif atype == 'scroll_to_find':
            by_code = self._target_to_by_code(target)
            direction = params.get('direction', 'DOWN')
            max_swipes = params.get('max_swipes', 10)
            if by_code:
                return [f"scroll_and_click(self.d, {by_code}, direction=UiParam.{direction.upper()}, max_swipes={max_swipes})"]
            return [f"# 滚动查找，请确认目标选择器"]

        elif atype == 'recent':
            return [
                "try:",
                "    import subprocess",
                '    subprocess.run(\'hdc shell "uitest uiInput keyEvent Recent"\', shell=True, capture_output=True, timeout=5)',
                "except Exception:",
                "    self.d.press_home()",
                "self.d.wait(2)",
            ]

        else:
            return [f"# 未知动作类型: {atype}"]

    def _target_to_by_code(self, target: dict) -> str:
        """将target字典转换为BY选择器代码字符串"""
        if not target:
            return ""
        by_type = target.get('by', '')
        value = target.get('value', '')
        if by_type == 'text' and value:
            return f'By.text("{value}")'
        elif by_type == 'key' and value:
            return f'By.key("{value}")'
        return ""

    def _gen_json_config(self) -> str:
        """生成xdevice JSON配置文件（T3：与 create_test_case.py 对齐，xdevice 标准）"""
        import json
        from ..app_profiles import get_profile
        profile = get_profile(self.flow.package_name)
        py_file = f"PerformanceDynamic_{self._case_class_name}.py"
        config = {
            # xdevice 标准字段
            "description": f"{self.flow.app_name}测试场景",
            "environment": [{"type": "device", "label": "phone"}],
            "driver": {
                "type": "DeviceTest",
                "py_file": [py_file],
            },
            "kits": [],
            # 业务字段（xdevice 忽略，供 debug_perceive/诊断用）
            "app_name": self.flow.app_name,
            "package_name": self.flow.package_name,
            "class_name": f"PerformanceDynamic_{self._case_class_name}",
            "test_suite": f"PerformanceDynamic_{self._app_class_name}",
            "steps": len(self.flow.steps),
            "ability": profile.ability if profile else "EntryAbility",  # T11
        }
        return json.dumps(config, ensure_ascii=False, indent=2)
