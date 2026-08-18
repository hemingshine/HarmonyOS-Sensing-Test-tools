# AGENTS.md

## Project Overview

**ui_tree_helper** — HarmonyOS UI控件树感知与操作工具，支持Agent自动化测试。

Pip安装包 (`pip install -e .`)，基于 `hmdriver2` 和 `uitest` 双通道设备交互，提供：
- UI树获取、解析、查询（XPathLite）
- 屏幕智能摘要（590节点→50关键节点）
- Agent工具接口（DeviceTool）
- 失败快照与诊断
- UI操作录制/回放/代码生成（统一 record/ 框架）

## Package Structure

```
ui_tree_helper/
├── __init__.py               # 公共API导出
├── constants.py              # 共享常量（键码、方向映射、App中英映射、弹窗文本）
├── utils.py                  # 共享工具函数（方向坐标、轮询、hdc_shell等）
├── models.py                 # Bounds, Node, HierarchyResult
├── parser.py                 # HierarchyParser: JSON → Node树
├── finder.py                 # XPathLiteGenerator + NodeFinder
├── core.py                   # UITreeHelper: 核心编排
├── device.py                 # DeviceWrapper + list_devices
├── screen_summary.py         # TreeSummarizer + ScreenSummary
├── fail_snapshot.py          # FailureSnapshot + SafeFinder + capture_on_fail
├── script_generator.py       # TestScriptGenerator
├── diagnosis.py              # DiagnosisEngine + DiagnosisResult
├── device_tool.py            # DeviceTool: Agent统一工具接口
├── actions.py                # 增强UI操作 (Hypium)
├── scenarios.py              # 通用场景助手
├── app_ops.py                # App专属UI操作（Launcher/TikTok/Settings/WeChat）
├── record/                   # 统一录制/回放/代码生成框架
│   ├── __init__.py           # 桶式导出
│   ├── models.py             # ActionDefinition, StepDefinition, FlowDefinition, WidgetInfo, UIEvent
│   ├── snapshot.py           # 共享快照工具（capture_ui_tree_via_hdc, traverse_dump_layout, diff等）
│   ├── flow_recorder.py      # DemoRecorder (PC轮询录制)
│   ├── device_recorder.py    # DeviceRecorder (设备端录制)
│   ├── socket_recorder.py    # SocketRecorder (v9 socket录制)
│   ├── flow_player.py        # FlowPlayer + PlayResult/StepResult/VerifyResult
│   ├── event_parser.py       # ConsoleParser + CSVParser + merge_events
│   ├── event_recorder.py     # UIRecorder (uitest uiRecord录制)
│   ├── event_player.py       # UIPlayer (uitest uiInput回放)
│   ├── process.py            # ProcessManager + ensure_clean_state
│   ├── codegen.py            # FlowCodeGen → Hypium测试代码
│   ├── cli.py                # CLI: record/replay/play/flow/socket/clean/info
│   ├── __main__.py           # python -m ui_tree_helper.record
│   └── device_scripts/
│       └── recorder.sh
├── flow/__init__.py           # 兼容垫片（DeprecationWarning）
├── uirecord/__init__.py       # 兼容垫片（DeprecationWarning）
└── app_helpers/__init__.py    # 兼容垫片（DeprecationWarning）
```

## Architecture Layers

### 1. Tree Layer (models, parser, finder, device, core)
- 原始UI树获取: `hmdriver2.dump_hierarchy()` → JSON
- 解析: `HierarchyParser` → 归一化 `Node` 树 (UUID, parent-child)
- 查询: `NodeFinder` → by_text, by_id, by_point, by_xpath_lite, nearby_clickable
- 编排: `UITreeHelper` → dump一次, 缓存, 暴露 find/click/swipe API

### 2. Intelligence Layer (screen_summary, fail_snapshot, diagnosis, device_tool)
- 屏幕摘要: 590节点 → ~50交互节点, 区域检测, 语义推断
- 失败处理: DOM树+截图+上下文自动捕获
- 诊断引擎: 根因分类, 模糊匹配建议替代选择器
- DeviceTool: Agent统一接口 (感知/查找/操作/诊断)

### 3. Automation Layer (actions, scenarios, app_ops, record)
- Hypium操作: swipe/long_press/double_click/scroll_to_find/drag/pinch
- 通用场景: browse_feed/enter_and_browse/navigate_to_tab/go_back_until
- App助手: Launcher/TikTok/Settings/WeChat (app_ops.py)
- **录制框架**: 统一在 record/ 下，支持两种录制模式：
  - **Flow录制**: UI树快照录制 → FlowDefinition → 回放/Hypium代码生成
  - **Event录制**: uitest uiRecord原生触控事件录制 → 回放/分析

## Shared Infrastructure

### constants.py
- `KEYCODE_BACK=2`, `KEYCODE_HOME=3`, `KEYCODE_RECENT=10` — 替代各处硬编码
- `DIRECTION_OFFSETS` — 统一方向到坐标偏移映射
- `APP_CN_TO_EN` — 34条中文→英文App名映射
- `POPUP_ALLOW_TEXTS` / `POPUP_DENY_TEXTS` — 弹窗文本常量
- `PLAYBACK_SWIPE_VELOCITY=10000`, `PLAYBACK_FLING_STEP=4`, `PLAYBACK_SWIPE_DISTANCE_MULTIPLIER=1`, `PLAYBACK_DEFAULT_INTERVAL=2.0`, `PLAYBACK_SCREEN_MAX=(1260,2720)` — 回放标准化参数

### utils.py
- `direction_to_coords(cx, cy, direction, distance)` — 方向→坐标转换
- `poll_until(predicate, timeout, interval)` — 通用轮询等待
- `get_foreground_package(sn)` — 获取前台包名
- `wait_for_stop_signal(stop_file, poll_interval)` — 等待停止信号
- `hdc_shell(sn, cmd, timeout)` — hdc shell 命令封装
- `app_name_to_class_name(app_name)` — 中文App名→PascalCase类名

## Key Conventions

- **语言**: 所有代码注释、变量名、日志消息均为中文
- **设备命令**: 统一使用 `hdc` (HarmonyOS Device Connector)
- **UI操作**: `uitest uiInput click/swipe/fling/keyEvent` (非 `input tap/swipe`)
- **UI树**: `hmdriver2.dump_hierarchy()` 或 `uitest dumpLayout` (两者互斥)
- **进程管理**: uiRecord启动前必须清理残留uitest/cat进程，否则AAMS连接阻塞
- **数据双源**: 控制台(-c true)实时流 + CSV增量拉取(每2秒), merge_events合并
- **CSV增量拉取**: 替代不可靠的控制台流，每2秒pull设备端CSV获取事件
- **click坐标**: 在 `to_point` (控制台格式: `to Point(x,y)`)
- **swipe/fling坐标**: 在 `from_point`/`to_point` (来自CSV的X_POSI/Y_POSI)
- **兼容垫片**: flow/, uirecord/, app_helpers/ 保留 __init__.py 垫片，发出 DeprecationWarning

## Device Interaction

### uitest uiRecord (录制)
```bash
# 启动录制
hdc -t {sn} shell "uitest uiRecord record -c true -W true"

# 控制台输出格式
click , fingerNumber:1 , finger1:click:  at Widget( id: xxx, text: 推荐, type: Text) ; from Widget(...) ; to Point(x:253, y:477) ;
swipe , fingerNumber:1 , finger1:from Widget(id: xxx, type: Stack, text: ) ; to Widget(id: xxx, type: Image, text: ) ; Off-hand speed:0.261298, Step length:0;
```

### uitest uiInput (回放)
```bash
hdc -t {sn} shell "uitest uiInput click {x} {y}"
hdc -t {sn} shell "uitest uiInput swipe {x1} {y1} {x2} {y2} {velocity}"
hdc -t {sn} shell "uitest uiInput fling {x1} {y1} {x2} {y2} {velocity} {step}"
hdc -t {sn} shell "uitest uiInput keyEvent Back"
```

### hmdriver2 (UI树获取)
```python
from hmdriver2 import HdcWrapper, Driver
hdc = HdcWrapper(serial)
tree = hdc.dump_hierarchy()  # ~3秒/次
driver = Driver(serial)
obj = driver(text="推荐")    # 查找+操作
```

## Known Issues

### hmdriver2 v1.4.4
- `display_size()` 返回 (0,0): 正则大小写不匹配, DeviceWrapper已修复
- `current_app()` 返回 (None,None): APP在BACKGROUND时不匹配, UITreeHelper有fallback

### uitest uiRecord
- 只捕获真实触控, 不捕获uinput注入事件
- 与dumpLayout互斥, 不能同时运行
- 残留uitest/cat进程会阻塞AAMS连接
- GetPointerItem Fail是偶发非致命错误
- CSV在Ctrl+C时可能flush不完整 → 双源合并策略

## Running

```bash
# 安装
pip install -e .

# 录制/回放 (统一CLI)
python -m ui_tree_helper.record record -s FMR0223926019319
python -m ui_tree_helper.record replay result.json
python -m ui_tree_helper.record play result.json --speed 1.5
python -m ui_tree_helper.record clean
python -m ui_tree_helper.record info

# Flow录制
python -m ui_tree_helper.record flow -s FMR0223926019319

# Socket录制
python -m ui_tree_helper.record socket -s FMR0223926019319

# 创建测试用例
python tools/create_test_case.py --app 抖音 --package com.ss.android.ugc.aweme --steps 5
```
