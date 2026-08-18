# UI Test Generate - Project Guide

## 项目概述
HarmonyOS UI自动化测试工具链，包含录制、生成、执行、调试的完整闭环。

## 目录结构
```
ui-test-generate/
├── tools/
│   ├── debug_perceive.py       # 逐步感知执行FlowDefinition（截图验证+弹窗处理）
│   └── hybrid_to_flow.py      # 录制数据→FlowDefinition→Hypium测试用例
├── bridge/
│   └── ui_tree_bridge.py      # Hypium框架与感知工具的桥接（SafeAction）
├── patches/
│   └── README.md              # 对current_test的修改记录（迁移后重新应用）
├── ui_tree_helper/            # UI树采集和录制核心模块
├── docs/
│   └── debug_knowledge.md     # 工程知识库（调试/录制/XComponent/迁移）
└── debu/                      # 感知调试工具
```

## 关键约束

### XComponent App（快手、拼多多等）
- BY.text/BY.type/find_component/find_all_components **完全无效**
- 所有交互必须用坐标touch：`self.d.touch((x, y))`
- 文本输入：先点击输入框坐标，再`uitest uiInput inputText <text>`
- **截图是唯一可靠的验证手段**

### Windows环境
- print中文必须用`safe_print()`（ui_tree_helper.utils）
- hdc file recv需设`MSYS_NO_PATHCONV=1`
- 截图文件后缀必须是.jpeg

### 滑动参数
- swipe距离≥1200px，速度≥2000px/s
- fling距离1200px，速度≥4000px/s
- 使用录制的原始坐标和速度

## 调试工作流
1. 全量扫描失败用例→逐个修复→全量验证→byapp取数据→清理截图
   - **阶段1入口是 `current_test/catch_app_mem_info_debug.py`**（xdevice 跑原生 .py 用例，TEST_MODE=DEBUG）。它位于宿主 current_test 内，不在本工程。
   - **不要**用 `tools/catch_debug.py` 当阶段1入口——它只对本工具生成的 `*_flow.json` 做批量冒烟，是 debug_perceive 的批量入口，不是原生用例的调试器。
2. 京东用例不debug
3. 无法修复的用例可跳过但须标注原因
4. 优先用截图debug，模型限流就等一会
5. 修改前备份原始文件到 `archive/original/<app>/`，修改后告知改了哪些文件
   - ⚠️ **当前 `archive/original/` 为空**（原始用例在宿主 current_test 内，本工程未拉取基线）。首次 debug 前，先从宿主 `<current_test根>/<deploy_root>/base/` 复制原始 .py/.json 到 `archive/original/<app>/` 建立基线，否则无法做意图对比。

## 详见
- 完整工程知识：`docs/debug_knowledge.md`
- 迁移补丁：`patches/README.md`
