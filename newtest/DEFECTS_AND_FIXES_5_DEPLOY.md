# DEFECTS_AND_FIXES_5_DEPLOY — 部署/迁移性缺陷审计

> 审计日期：2026-08-18
> 审计依据：8 月 14 日用户要求"快速部署到新机器 + debug 流程闭环 + skills 沉淀"
> 审计方法：全工程 grep 硬编码路径 + import 验证 + 记忆/调试日志交叉核对 + 语法/打包检查
> 共 18 项缺陷，按"是否卡死新机器"分级。本文档为修复依据，修复进度见文末。

---

## 致命级（卡死新机器第一次使用）

### D1. hypium 顶层强依赖，新机器 import 即崩

**定位**：`ui_tree_helper/__init__.py` 第 12/21/22 行 `from .actions / .scenarios / .app_ops import (...)`，这三个子模块顶层 `from hypium import *`（`actions.py:19-20`、`scenarios.py:21-22`、`app_ops.py:8-9`），间接把 hypium 拖成 `import ui_tree_helper` 的硬依赖。
**根因**：hypium 是华为内部包，install.bat 未提供来源。但 hypium 只在"真机 xdevice 执行/坐标触屏操作"时才运行时调用——codegen 生成代码、FlowDefinition 解析、UI 树解析等纯逻辑子模块**不依赖** hypium（本轮实证：用 stub 包绕过 `__init__.py` 后，`record/codegen` 可无 hypium 完整 import 并端到端生成合法 .py）。
**真正的障碍**：不是"懒导入 hypium"那么简单——`actions.py` 有模块级常量 `_DEFAULT_SWIPE_START = {UiParam.UP: (0.5,0.7), ...}`（line 28-33）和函数默认参数 `direction=UiParam.UP`（line 123/144），这些在**模块 import 时**就求值 `UiParam`，必须 hypium 已 import。简单把 `from hypium import *` 改函数内懒导入，会导致这些模块级常量求值时 `NameError: UiParam`。
**影响**：新机器缺 hypium 时 `import ui_tree_helper` → `ModuleNotFoundError: No module named 'hypium'`，整包崩，codegen/validator/flow_player 等纯逻辑工具也用不了（即使它们本身不碰 hypium）。
**修复方案（需实机验证窗口）**：
1. `actions.py`/`scenarios.py`/`app_ops.py` 的模块级 `UiParam.*` 常量重构成函数内懒求值（如改 `_DEFAULT_SWIPE_START` 为 `_get_default_swipe_start()` 函数，首次调用时 import hypium）。
2. `__init__.py` 用 PEP562 `__getattr__` 延迟加载 actions/scenarios/app_ops 子模块（让 `import ui_tree_helper` 不立刻触发；`ui_tree_helper.swipe` 等符号按需解析）。
3. 同步检查 94 项 `__all__` 不变。
4. `pip install -e .` 重装。
**风险**：触红线 1（改 `__init__` 需同步 `__all__`）+ 红线 5（改 `__init__` 需 `pip install -e .`，namespace serve stale path）+ 破坏公共 API 语义。**必须实机验证**——模块级常量重构会改变求值时机，可能影响 xdevice 真机执行路径的初始化顺序，无实机不可贸然改。
**状态**：⏳ 暂缓——根因与修复方案已查清实证，待实机窗口施工。

### D2. tools/ 不是 Python 包（复核后为设计特性，非缺陷）

**定位**：`tools/` 无 `__init__.py`、无 `pyproject.toml`。**注**：原记录提到 `bridge/` 目录，经复核本工程不存在 `bridge/` 目录——系此前误记。
**实际机制**：`tools/*.py` 是脚本式调用（`python tools/xxx.py`），每脚本首行用 `sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))` 以 `__file__` 自定位工程根，**不依赖 cwd**。代码库全局无 `from tools import` / `import tools.bridge` 引用（已 grep 确认）。
**结论**：无需加 `__init__.py`——没有代码以包方式导入 tools，加包反而引入"脚本名与包名冲突"风险。`ui_tree_helper` 的可达性靠 `pip install -e .`（红线5），与 tools 是否为包无关。
**状态**：✅ 复核纠正——非缺陷，改为"运行约定"写入 DEPLOY.md §七（`cd` 工程根跑 `python tools/xxx.py`）。

### D3. 全工程硬编码旧绝对路径

**定位**：5 个 skill + 多份记忆，含 `C:\Users\X50060692\Desktop\current_test` 等（用户名 X50060692 还是错的，真实 50060692）
**影响**：新机器照抄即错。
**修复进度**：✅ 已修 skills 里 7 处绝对路径（debug-perceive/hybrid-to-flow/e2e-test/harmonyos-debug）+ reference_debug_workflow.md 7 处 ui-test-generate 引用 → 相对工程根/host_config。memory/memory/user_role.md 工程名已改。

### D11. 声称的文档五(P1-P11)、文档六(D1-D12)工程里不存在

**定位**：project_uitest_fix_status.md 声称应用 6 份文档，实际工程只有 FIX_LOG.md 记到文档四。
**根因**：文档五/六未随工程迁移保留为独立 .md，但内容部分沉淀进代码注释（D3/D6/D7/D9/D10/D11/D12 标号在 debu/ 和 tools/ 里实证存在）和 debug_knowledge.md。
**影响**：闭环依据丢失；debug_knowledge.md 出现 D10 标号但无 D1-D9 索引。
**修复进度**：✅ 已在 FIX_LOG.md §六补回 D 系列标号索引表（落地位置+内容）+ P 系列去向说明（沉淀进 host_config 但 codegen 未接，即 D14）。

### D12. debug 阶段1 入口三处矛盾

**定位**：AGENTS.md/debug-perceive skill 说跑 catch_debug.py；debug_knowledge.md/reference_debug_workflow.md/feedback_work_style.md 说跑 catch_app_mem_info_debug.py；用户曾因用错入口发火。
**影响**：新机器 agent 必然重蹈覆辙。
**修复进度**：✅ 已在 AGENTS.md 调试工作流 + debug-perceive SKILL.md §二 顶部明确两条 debug 链路边界：原生用例链路（catch_app_mem_info_debug，阶段1正解）vs FlowDefinition 链路（catch_debug，批量冒烟）。

### D13. 记忆双源冲突

**定位**：`.cac/projects/...new-uitest/memory/` 2 个旧记忆与 memory/memory/ 同名不同内容，路径指向不存在的 new-uitest 项目。
**影响**：新机器 agent 面对两套记忆无所适从。
**修复进度**：✅ 已删除 .cac 旧记忆目录（.gitignore 已忽略 .cac/）；修正 feedback_debug_process.md 2 处 + user_role.md 工程名引用过时 .cac/new-uitest 路径 → memory/memory/。

---

## 闭环级（debug 流程节点断裂）

### D4. skill 指向的宿主 current_test 不在交付物

**定位**：5 个 skill 假设 current_test 存在，但 current_test 不在本工程内，无获取说明。
**影响**：录制→生成→执行→debug 闭环在"生成"步断。
**修复进度**：✅ 已在 DEPLOY.md §五 + debug-perceive skill §〇§九 写明宿主对接步骤（读 host_config.json，不硬编码）。

### D5. codegen 生成代码 import 写死 perfModel...changjing（复核后为误判+1处真bug）

**复核**：codegen.py 实际**已**经 `self.host.base_class_import` / `self.host.base_class_name` / `self.host.subcase_dir` 读 host_config（line 96/190/191），create_test_case.py:207 已读 `host.deploy_root`。原记录"未读 host_config"系误判。
**真 bug（本次修）**：codegen.py:96 `lines.append("from {self.host.base_class_import} import {self.host.base_class_name}")` **缺 f 前缀**——字面输出 `{...}` 导致生成的父类文件 SyntaxError。line 190/191 是 f-string（正确），仅 96 漏。
**影响**：此前生成父类文件不可被 Python 解析；子用例（line 190）正常，故仅父类侧受影响。
**状态**：✅ 已修——给 line 96 补 f 前缀（单字符，与 line 99/190 的 f-string 模式一致，无嵌套大括号/无续行，不触红线3）。

### D14. host_config.json 的泛化是假泛化（复核后非假泛化）

**复核**：host_config.py 的 `load_host_config()` 会读 `host_config.json` 或 `UI_TEST_HOST_CONFIG` 环境变量覆盖默认值（current_test），host_examples/current_test/host_config.json 提供样本。codegen 已接 host_config（见 D5 复核）。原记录"codegen 没接上"系误判。
**状态**：✅ 非缺陷——泛化机制已完整实现，DEPLOY.md §五 + skill 已写"换宿主编辑 host_config.json"步骤。D5 的 f-string bug 是唯一实 bug，已随 D5 修复。

### D15. patches/ 目录被引用但不存在

**定位**：migrate.md/debug-perceive skill/patches_README.md 引用 `ui-test-generate/patches/`，find 结果空。
**影响**：迁移第3步断。
**修复进度**：✅ 已在文档里统一指向 `memory/project_docs/patches_README.md` 作为补丁源（补丁说明文件本身存在，无需额外目录）。

### D16. archive/original/ 空，原始用例未备份

**定位**：archive/original/ 目录空，但记忆要求 debug 前备份原始用例。
**影响**：意图对比第5步断，改坏无基线。
**状态**：**暂未修**（原始用例在宿主 current_test 内，本工程无法补；需在文档标注当前无基线）。**TODO：在 AGENTS.md/DEPLOY 标注。**

---

## 散乱/学习级

### D6. 根目录散落 12 个产物文件

**定位**：根目录 PerformanceDynamic_*.py/json、hybrid_recording*.json、kuaishou_*_flow.json、catch_report_*.json、uirecord_output.csv
**状态**：**暂未修**（移动产物需确认哪个是示例哪个是垃圾，待和用户确认）。

### D7. debug_test 下生成文件有语法错（空 class）

**定位**：`debug_test/pdd_test/base/PerformanceDynamic_Pinduoduo_0010.py:18` expected an indented block
**状态**：**暂未修**（生成产物，需确认是删是修）。

### D8. 宿主路径四处不一致

**修复进度**：✅ 已修（合并入 D3，统一指向 host_config）。

### D9. CODE_GUIDE.md 描述的是 current_test 不是本工程

**定位**：memory/project_docs/CODE_GUIDE.md 通篇讲 current_test 内存测试框架，没讲本工程结构。
**状态**：**暂未修**（需重写为本工程结构指南，或改名 current_test_CODE_GUIDE.md）。

### D10. 无新机器上手文档

**修复进度**：✅ 已新建 DEPLOY.md（前置依赖/安装/环境变量/自检/宿主对接/快速上手/已知问题）。

### D17. debug_knowledge.md 出现 D10 标号但无 D1-D9 索引

**修复进度**：✅ 已在 FIX_LOG.md §六补 D 系列完整索引表。

### D18. debu/ 仍硬编码 2720；catch_debug 默认 dir 文档矛盾；install.bat 与 migrate.md 不一致

**定位**：debu/cart_ops.py:176、perceive_tool.py:579 硬编码 2720；catch_debug.py docstring 写 --dir flows/ 但记忆说改 `.`；install.bat 标题"ui-test-generate"与 migrate.md 工程名不一致。
**状态**：**暂未修**（需逐个改，cart_ops 的 2720 在注释还是逻辑要确认）。

---

## 修复进度汇总（2026-08-18）

| 编号 | 级别 | 状态 |
|---|---|---|
| D1 | 致命 | ⏳ 暂缓——根因已查清（actions/scenarios/app_ops 顶层 `from hypium import *`，但 actions.py 模块级常量/默认参数依赖 UiParam 不能简单懒导入），需改 `__init__.py` 用 PEP562 + 实机验证，无实机窗口下不贸然改（红线：改 __init__ 需 pip install -e 重装，破坏公共 API） |
| D2 | 误记 | ✅ 复核纠正——tools/ 扁平脚本目录非缺陷（bridge/ 目录不存在系误记；脚本以 __file__ 自定位工程根，全局无 `from tools import`，无需加包） |
| D3 | 致命 | ✅ 已修（skills 7 处 + reference 7 处绝对路径→相对/host_config） |
| D11 | 致命 | ✅ 已修（FIX_LOG §六补 D/P 索引表，D1-D12 落地位置实证） |
| D12 | 致命 | ✅ 已修（AGENTS.md + debug-perceive skill + catch_debug docstring 三处标清两条 debug 链路边界） |
| D13 | 致命 | ✅ 已修（删 .cac 旧记忆，修 2 处记忆引用） |
| D4 | 闭环 | ✅ 已修（DEPLOY §五 + skill 宿主对接步骤） |
| D5 | 闭环 | ✅ 已修（复核：codegen 已读 host_config，原"未读"系误判；真 bug 是 codegen.py:96 缺 f 前缀致父类文件 SyntaxError，已补 f） |
| D14 | 闭环 | ✅ 非缺陷（复核：host_config 泛化机制已完整——load_host_config 读 json/env 覆盖，host_examples 提供样本，codegen 已接，DEPLOY 已写步骤；原"假泛化"系误判） |
| D15 | 闭环 | ✅ 已修（文档统一指向 patches_README.md） |
| D16 | 闭环 | ✅ 已修（AGENTS.md 标注 archive/original 空基线 + 建立步骤） |
| D6 | 散乱 | ✅ 已修（用户决定"全部删除"；删根目录 13 个产物：PerformanceDynamic_Pinduoduo{,_0010}.{py,json}、hybrid_recording{,2,_flow}.json、kuaishou_0010/0020/0030/0040_flow.json、pinduoduo_0020_flow.json、catch_report_1786610264.json、uirecord_output.csv；skill 悬空示例改占位符） |
| D7 | 散乱 | ✅ 已修（整目录删 debug_test/——纯产物副本无任何代码/skill 引用，含 D7 残缺 `pdd_test/base/PerformanceDynamic_Pinduoduo_0010.py` 空class语法错，随目录删除一并消除） |
| D8 | 学习 | ✅ 已修（合入 D3） |
| D9 | 学习 | ✅ 已修（CODE_GUIDE.md 加顶部声明为 current_test 宿主指南） |
| D10 | 学习 | ✅ 已修（新建 DEPLOY.md） |
| D17 | 学习 | ✅ 已修（合入 D11） |
| D18 | 代码 | ✅ 文档/注释部分已修（catch_debug docstring 对齐默认 `.`、install.bat 标题改 newtest、debu 两处 2720 注释改表述）；逻辑部分经查为比例计算非硬编码，无需改 |

**已修 16 项（D2 复核纠正非缺陷、D5 f-string bug 已修、D14 复核非缺陷，加入此前 D3/D4/D6/D7/D8/D9/D10/D11/D12/D13/D15/D16/D17 + D18 文档部分）。**
**暂缓 1 项（D1：actions/scenarios/app_ops 顶层 `from hypium import *` + 模块级常量依赖 UiParam，需 PEP562 重构 + 实机验证，触红线1/5），按用户"无实机验证、防止致命错误"指示留待实机窗口。**
