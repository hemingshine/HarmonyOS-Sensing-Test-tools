# 新机器部署指南

> 目标：一台干净 Windows 机器，5 分钟内把本工程跑起来，agent 能立即开始录制/生成/debug。
> 本文档是部署唯一入口，install.bat 只装包，本文档管全链路。

---

## 一、前置依赖（手动确认，不可跳过）

| 依赖 | 来源 | 验证命令 |
|---|---|---|
| Python ≥ 3.10 | python.org | `python --version` |
| hdc 命令行工具 | HarmonyOS SDK，加入 PATH | `hdc list targets` 能看到设备 SN |
| HarmonyOS 设备 | USB 连接，开发者模式 | `hdc list targets` 输出 SN |
| hmdriver2 ≥ 1.4.0 | **华为内部包**，需配内部 PyPI 或手动装 | `python -c "import hmdriver2"` 不报错 |
| hypium | **华为内部包**，仅生成用例代码 + 真机 xdevice 执行时需要 | `python -c "import hypium"` 不报错 |

⚠️ **hmdriver2 / hypium 是华为内部包**，公开 PyPI 装不到。必须先配内部 PyPI 源或从内部渠道拿到 whl 手动装。
**好消息**：感知、录制、debug 主链路（`debug_perceive` / `record` / `catch_debug`）**不依赖 hypium**——只有 `hybrid_to_flow` 生成代码和真机跑 xdevice 用例时才需要。若只做录制/debug，hypium 缺失不影响。

---

## 二、安装工程

```bat
:: 在工程根目录执行
install.bat
```

`install.bat` 会：
1. 检查 Python ≥ 3.10
2. `pip install -e ./ui_tree_helper`（核心包）
3. `pip install -e ./debu`（可选，感知驱动调试）

> 注：`tools/`、`bridge/` 不是独立 pip 包，靠脚本内 `sys.path.insert(0, _project_root)` 导入，**必须从工程根目录运行脚本**（如 `python tools/debug_perceive.py ...`），换 cwd 会失效。这是待修缺陷 D2。

---

## 三、环境变量（按需设置）

| 变量 | 用途 | 默认 |
|---|---|---|
| `UI_TEST_SN` | 设备 SN，不传则 `hdc list targets` 自动取第一个 | 空 |
| `UI_TEST_HOST_CONFIG` | 宿主配置文件路径 | `host_examples/current_test/host_config.json` |
| `MSYS_NO_PATHCONV` | Git Bash 下 hdc file recv 路径转换（设 1 关闭） | 未设 |

```bat
:: Windows
set UI_TEST_SN=你的SN
```

---

## 四、自检（装完必跑，确认链路通）

```bat
:: 1. 设备连通
hdc list targets

:: 2. 核心包导入（不应报错；若报 No module named 'hypium'，见下方"已知问题"）
python -c "from ui_tree_helper import DeviceWrapper; print('ok')"

:: 3. record 模块自检（不连设备也能跑 CLI 帮助）
python -m ui_tree_helper.record info

:: 4. 工具脚本帮助（确认 tools/ 能找到 ui_tree_helper）
python tools/debug_perceive.py --help
python tools/hybrid_to_flow.py --help
```

四步全过 = 部署成功。第 2 步若报 hypium，说明你装了 hypium 但版本/路径有问题；若只是做 debug 可暂时跳过（见下方已知问题 D1）。

---

## 五、宿主 current_test 对接（可选，做生成 + 真机 xdevice 才需要）

本工程是插件，生成的测试用例要落到宿主 current_test。对接步骤见 `host_examples/current_test/migrate.md`：
1. 把 `host_examples/current_test/` 复制到宿主 `.ui_test/`，编辑 `host_config.json` 确认 deploy_root
2. 复制 `bridge/ui_tree_bridge.py` 到宿主 `aw/common/`
3. 按 `memory/project_docs/patches_README.md` 改宿主 `PerformanceDynamic_changjing.py`

---

## 六、快速上手命令（部署成功后第一条该跑什么）

```bat
:: 录制一段操作
python -m ui_tree_helper.record clean -s <SN>
python -u -m ui_tree_helper.record hybrid -s <SN> -o hybrid_test.json --csv-interval 0.5 -t 120

:: 生成测试用例（需 hypium）
python tools/hybrid_to_flow.py hybrid_test.json --app 快手 --pkg com.kuaishou.hmapp --outdir <outdir>

:: debug 逐步执行（不依赖 hypium）
python tools/debug_perceive.py <flow.json> -s <SN>
```

完整流程见 `memory/skills/e2e-test/SKILL.md`。

---

## 七、已知部署问题（截至 2026-08-18，待修）

| 编号 | 问题 | 临时绕过 |
|---|---|---|
| D1 | `ui_tree_helper/__init__.py` 间接经 actions/scenarios/app_ops 顶层 `from hypium import *` 拖入 hypium 依赖，新机器缺 hypium 时整包导入崩 | 暂装 hypium；根因已查清（3 个子模块顶层 `from hypium import *`，但 actions.py 模块级常量/默认参数依赖 UiParam 不能简单懒导入），修复需改 `__init__.py` 用 PEP562 懒加载 + 实机验证，暂缓 |
| D2 运行约定 | `tools/` 是扁平脚本目录（非包），必须 `cd` 到工程根用 `python tools/xxx.py` 运行（非 `from tools import`） | 始终 cd 到工程根再跑脚本——这是设计特性，非缺陷 |

完整缺陷清单见 `DEFECTS_AND_FIXES_5_DEPLOY.md`。
