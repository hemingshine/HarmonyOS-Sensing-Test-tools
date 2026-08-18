"""测试脚本生成器: 从自然语言步骤生成 Hypium + UITreeHelper 测试脚本

⚠️ script_generator 为规则匹配占位实现，生成质量低。
推荐用 record/codegen.py (FlowCodeGen)。

用法:
    from ui_tree_helper.script_generator import TestScriptGenerator

    gen = TestScriptGenerator(
        app_name="Douyin",
        package_name="com.ss.android.ugc.aweme",
        steps=[
            "启动抖音",
            "等待首页加载",
            "向上滑动3次浏览视频",
            "点击搜索按钮",
            "搜索关键词'测试'",
        ]
    )
    script = gen.generate()
    gen.save(script, "PerformanceDynamic_Douyin_0010.py")
"""

from __future__ import annotations

import warnings
warnings.warn("script_generator 为规则匹配占位实现，生成质量低。"
              "推荐用 record/codegen.py (FlowCodeGen)。", DeprecationWarning, stacklevel=2)
import logging
import os
import textwrap
from typing import List, Optional

from .constants import KEYCODE_BACK

logger = logging.getLogger(__name__)


class TestScriptGenerator:
    """从自然语言步骤生成测试脚本"""

    def __init__(self, app_name: str, package_name: str,
                 ability_name: str = "EntryAbility",
                 steps: List[str] = None,
                 serial_var: str = "self.device_sn",
                 base_class: str = "ModelBase",
                 case_id: str = "0010"):
        self.app_name = app_name
        self.package_name = package_name
        self.ability_name = ability_name
        self.steps = steps or []
        self.serial_var = serial_var
        self.base_class = base_class
        self.case_id = case_id
        self._step_code_map = self._build_step_code_map()

    def generate(self) -> str:
        """生成完整测试脚本"""
        parts = []

        # 头部导入
        parts.append(self._gen_imports())

        # 类定义
        parts.append(self._gen_class_header())

        # setup
        parts.append(self._gen_setup())

        # test_step - 核心步骤
        parts.append(self._gen_test_step())

        # 尾部
        parts.append(self._gen_footer())

        return "\n".join(parts)

    def _gen_imports(self) -> str:
        return textwrap.dedent(f'''\
            """{self.app_name}性能测试用例 - 自动生成"""

            import time
            import logging
            from hypium import ModelBase, BY, UiDriver
            from ui_tree_helper import UITreeHelper, SafeFinder

            logger = logging.getLogger(__name__)''')

    def _gen_class_header(self) -> str:
        class_name = f"PerformanceDynamic_{self.app_name}_{self.case_id}"
        return textwrap.dedent(f'''\


            class {class_name}({self.base_class}):
                """{self.app_name}测试: {', '.join(self.steps[:3])}..."""''')

    def _gen_setup(self) -> str:
        return textwrap.dedent(f'''\

                def setup(self):
                    """初始化 UITreeHelper 和 SafeFinder"""
                    super().setup()
                    self.tree_helper = UITreeHelper(serial={self.serial_var})
                    self.safe = SafeFinder(self.tree_helper, snapshot_dir="./fail_snapshots")
                    self.tree_helper.refresh()''')

    def _gen_test_step(self) -> str:
        lines = []
        lines.append("")
        lines.append("    def test_step(self):")
        lines.append(f'        """{self.app_name}测试步骤"""')

        for i, step in enumerate(self.steps, 1):
            lines.append("")
            lines.append(f"        # --- 步骤 {i}: {step} ---")
            lines.append(f'        self.step_code_num = "0{i}00&{self.app_name}-{step}"')
            lines.append(self._step_to_code(i, step))

        return "\n".join(lines)

    def _step_to_code(self, index: int, step: str) -> str:
        """将自然语言步骤转换为代码 (基于关键词匹配)"""
        code = self._step_code_map.get(step)
        if code:
            return code

        # 关键词匹配
        step_lower = step.lower()

        if any(kw in step_lower for kw in ["启动", "打开", "运行"]):
            return self._code_launch()

        if any(kw in step_lower for kw in ["等待", "加载"]):
            return self._code_wait()

        if any(kw in step_lower for kw in ["滑动", "滑动", "滑", "上滑", "下滑", "左滑", "右滑", "刷"]):
            return self._code_swipe(step)

        if any(kw in step_lower for kw in ["点击", "按", "选择"]):
            return self._code_click(step)

        if any(kw in step_lower for kw in ["搜索", "输入", "查找"]):
            return self._code_input(step)

        if any(kw in step_lower for kw in ["返回", "回退", "回去"]):
            return self._code_back()

        # 无法匹配, 生成 TODO 占位
        return self._code_todo(index, step)

    def _build_step_code_map(self) -> dict:
        """步骤 → 代码的映射 (可由 Agent 填充)"""
        return {}

    def set_step_code(self, step: str, code: str):
        """手动设置步骤代码 (Agent 生成时使用)"""
        self._step_code_map[step] = code

    def _code_launch(self) -> str:
        return textwrap.dedent('''\
            self.tree_helper.device.start_app("''' + self.package_name + '''")
            self.tree_helper.wait_for_text("首页", timeout=15)
            logger.info("应用已启动")''')

    def _code_wait(self) -> str:
        return textwrap.dedent('''\
            self.tree_helper.refresh()
            time.sleep(3)  # 等待页面加载
            logger.info("等待加载完成")''')

    def _code_swipe(self, step: str) -> str:
        step_lower = step.lower()
        # 提取次数
        count = 3  # 默认
        import re
        m = re.search(r'(\d+)\s*次', step)
        if m:
            count = int(m.group(1))

        direction = "up"
        if any(kw in step_lower for kw in ["下", "向下"]):
            direction = "down"
        elif any(kw in step_lower for kw in ["左", "向左"]):
            direction = "left"
        elif any(kw in step_lower for kw in ["右", "向右"]):
            direction = "right"

        lines = []
        lines.append(f"        for i in range({count}):")
        lines.append(f'            self.tree_helper.refresh()')
        lines.append(f'            scroll_node = self.tree_helper.find.by_scrollable()')
        lines.append(f'            if scroll_node:')
        lines.append(f'                self.tree_helper.swipe_on_node(scroll_node, "{direction}", distance=500)')
        lines.append(f'            else:')
        lines.append(f'                self.tree_helper.device.swipe(630, 1800, 630, 600, 1000)')
        lines.append(f'            time.sleep(2)')
        return "\n".join(lines)

    def _code_click(self, step: str) -> str:
        # 提取点击目标
        import re
        target = ""
        for pattern in [r'点击[「「""](.+?)[」」""]', r'点击(.+?)$', r'按(.+?)$']:
            m = re.search(pattern, step)
            if m:
                target = m.group(1).strip()
                break

        if target:
            return (
                f'        self.tree_helper.refresh()\n'
                f'        self.safe.click_text("{target}", step_info="步骤{step}")'
            )
        return '        # TODO: 点击操作\n        pass'

    def _code_input(self, step: str) -> str:
        import re
        keyword = ""
        m = re.search(r"['\"](.+?)['\"]", step)
        if m:
            keyword = m.group(1)
        elif "搜索" in step:
            keyword = "关键词"

        return (
            f'        self.tree_helper.refresh()\n'
            f'        search_node = self.safe.find_by_text("搜索", step_info="查找搜索框")\n'
            f'        if search_node:\n'
            f'            self.tree_helper.click_node(search_node)\n'
            f'            time.sleep(1)\n'
            f'            self.tree_helper.refresh()\n'
            f'            input_node = self.tree_helper.find.by_type("TextInput") or self.tree_helper.find.by_type("SearchBar")\n'
            f'            if input_node:\n'
            f'                self.tree_helper.input_text_on_node(input_node, "{keyword}")\n'
            f'            logger.info("已输入: {keyword}")'
        )

    def _code_back(self) -> str:
        return (
            f'        self.tree_helper.device.send_key({KEYCODE_BACK})  # KEYCODE_BACK\n'
            '        time.sleep(1)\n'
            '        self.tree_helper.refresh()'
        )

    def _code_todo(self, index: int, step: str) -> str:
        return f'        # TODO: 步骤{index} - {step}\n        pass  # 需要手动实现或由 Agent 生成'

    def _gen_footer(self) -> str:
        return textwrap.dedent('''\


                def teardown(self):
                    """清理: 停止应用"""
                    try:
                        self.tree_helper.device.stop_app("''' + self.package_name + '''")
                    except Exception:
                        pass
                    super().teardown()''')

    def save(self, script: str, output_path: str):
        """保存脚本到文件"""
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(script)
        logger.info(f"脚本已保存: {output_path}")
