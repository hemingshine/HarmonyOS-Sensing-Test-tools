---
name: Project - newtest Fix Status
description: 8-13/14 六份缺陷文档+快手调试完成；8-18 移植性复审 D1-D18，16 项已修/非缺陷，仅 D1 暂缓待实机；产物已清
type: project
recallCount: 0
---

**8-18 移植性复审（DEFECTS_AND_FIXES_5_DEPLOY.md，18 项 D1-D18）：**

**已修/纠正 16 项**：
- D3/D4/D8/D9/D10/D11/D12/D13/D15/D16/D17/D18：文档/路径/注释/索引类，无实机安全，已全部落地。
- D6：用户决定"全部删除"——删根目录 13 个产物（PerformanceDynamic_Pinduoduo{,_0010}.{py,json}、hybrid_recording{,2,_flow}.json、kuaishou_0010/0020/0030/0040_flow.json、pinduoduo_0020_flow.json、catch_report_1786610264.json、uirecord_output.csv）；skill 悬空示例改占位符。
- D7：整目录删 debug_test/（纯产物副本、无引用、含残缺空class语法错）。
- D2：复核纠正为"非缺陷"——tools/ 扁平脚本目录 + `__file__` 自定位工程根，全局无 `from tools import`；原 `bridge/` 目录系误记，本工程不存在。
- D5：codegen.py:96 缺 f 前缀致生成父类文件 SyntaxError，已补 f。**实证**：用 stub 包绕过 `__init__.py`（避免触发 hypium）后端到端跑 `FlowCodeGen.generate()`，生成的父类文件 `from perfModel...changjing.PerformanceDynamic_changjing import ...` 正确插值，`ast.parse` PASS（修前该行字面输出 `{self.host.base_class_import}` 是 SyntaxError）。子用例 line 190/191 原本就带 f 前缀正常。
- D14：复核为"非缺陷"——host_config 泛化机制已完整（load_host_config 读 json/env 覆盖，host_examples 提供样本，codegen 已接 host）。

**暂缓 1 项（待实机窗口）**：
- D1：`ui_tree_helper/__init__.py` → actions/scenarios/app_ops 顶层 `from hypium import *`，新机器缺 hypium 时整包导入崩。根因：actions.py 模块级常量 `_DEFAULT_SWIPE_START = {UiParam.UP:...}` 与函数默认参数 `direction=UiParam.UP` 在 import 时求值，不能简单懒导入 UiParam。修复需 `__init__.py` 用 PEP562 `__getattr__` + 把模块级常量重构为函数内懒求值，触红线1（改 __init__ 需 pip install -e .）+ 红线5（破坏公共 API），**必须实机验证**，无实机窗口下不贸然改。
- **D1 实证补充（本轮）**：用 `types.ModuleType` stub 包绕过 `__init__.py` 后，`from ui_tree_helper.record import codegen` 可无 hypium 完整 import 并端到端生成合法 .py。**结论**：record（含 codegen/models/flow_player）依赖链是纯逻辑的，hypium 只经 actions/scenarios/app_ops 拖入——实机窗口施工时**只需隔离这 3 个子模块**，不必动 record/utils/parser 等主链路。

**8-13/14 旧状态（历史，仅供对照）：**

All 6 defect documents applied, real-device tested (SN=FMR0223926019319), full portability audit completed, and **all 6 Kuaishou test cases passing** as of 2026-08-14.

**Documents applied (2026-08-13):**
1. DEFECTS_AND_FIXES.md (1-15): Structural defects
2. DEFECTS_AND_FIXES_2_LOOP.md (L1-L16): Loop reliability
3. DEFECTS_AND_FIXES_3_CONTRACT.md (T1-T14): Contract consistency
4. DEFECTS_AND_FIXES_4_VERIFICATION.md (N1-N13): Regression fixes
5. DEFECTS_AND_FIXES_5_PLUGIN.md (P1-P11): Plugin generalization
6. DEBUG_WORKFLOW_MEMORY.md (D1-D12): Debug workflow

**Portability audit fixes (2026-08-13):**
- `run_interactive_demo.py`: hardcoded SN → `os.environ.get('UI_TEST_SN', '')`
- `ui_tree_helper/pyproject.toml`: Python>=3.9 → >=3.10
- `debug_knowledge.md`: clarified catch_app_mem_info_debug.py is in current_test, not ui-test-generate
- `.gitignore`: added `debu/snapshots/`, `catch_report_*.json`, `.cac/`
- `install.bat`: added Python version check + hmdriver2 dependency warning
- `archive/original/` files: added ARCHIVED warning comments
- `catch_debug.py`: default --dir changed from `flows/` to `.`, removed unused import
- `debug_perceive.py`: SCREENSHOT_DIR changed to absolute path based on `_project_root`
- `flow_executor.py`: from_flow swipe hardcoded `2720` → `ops.get_screen_size()`
- `debu/` all run_*.py: `archive/` → `snapshots/` for runtime screenshots

**Kuaishou debug completed (2026-08-14):**
- PerformanceDynamic_Kuaishou_0040 (评论场景) fixed via step-by-step screenshot debugging
- Root cause: XComponent App中 BY.text/BY.key/get_component_pos 无法定位内部组件
- Fix: replaced with absolute coordinates verified by uitest dumpLayout + screenshot
- Key coordinates (1260x2720 screen): "我"=(1134,2612), "收藏" tab=(768,1211), comment btn=(1163,1900), comment input=(477,2542), send btn=(1127,1629)
- Flow JSON mismatch: kuaishou_0040_flow.json was for 快手小店场景 not 评论场景; created kuaishou_0040_comment_flow.json（注：8-18 已删根目录这些产物副本，原文件在宿主 current_test 内仍保留）
- All 6 Kuaishou cases: **6/6 Passed**

**待办：byapp性能数据采集**
- 全量验证通过了，但只用了debug模式（TEST_MODE=DEBUG,NO_DATA）
- 正式性能数据必须通过非debug模式（catch_app_mem_info.py）或byapp工具采集
- **Why:** debug模式跳过重启和等待，不采集真实性能数据
- **How to apply:** 下次处理任何app测试时，全部通过后必须追加byapp数据采集步骤

**Why:** User required complete debugging and verification of all Kuaishou test cases on real device, plus byapp data collection.
**How to apply:** Future conversations must: 1) verify all test cases pass on real device; 2) run byapp data collection after passing; 3) follow complete 6-phase workflow from reference_debug_workflow.md
