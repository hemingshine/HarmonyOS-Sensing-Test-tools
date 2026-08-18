---
name: Reference - Debug Workflow
description: Complete debug workflow for current_test: initial scan, backup, screenshot-debug, fix, verify, byapp data, cleanup
type: reference
recallCount: 0
---

## Debug完整流程（经验证版）

### 0. 前置信息
- current_test 位置: 由 `host_examples/current_test/host_config.json` 的 deploy_root 决定，或 `UI_TEST_HOST_CONFIG` 环境变量指定（勿硬编码绝对路径，换机器会失效）
- 原始用例: `<current_test根>/<deploy_root>/base/`（默认 `perfModel/ResourceUsageCase/offload/changjing/base/`）
- 文件格式: `PerformanceDynamic_<AppName>.py` (父类) + `PerformanceDynamic_<AppName>_NNNN.py/.json` (子用例)
- 设备SN: 用 `hdc list targets` 自动检测（勿硬编码），屏幕分辨率用 `dumpsys display` 读取

---

### 阶段1：全量扫描（识别失败用例）

运行 `current_test/catch_app_mem_info_debug.py`
- 这是 xdevice 框架的调试入口，**不是** `tools/catch_debug.py`
- 通过 `config/testCaseList_base.xlsx` 的 **RUN列(列B)** 控制跑哪些用例
- 注意：testCaseList_base.xlsx 中用例默认 RUN=N，需先改为 Y
- 注意：`config/package_name.json` 需要有对应 app 的包名映射（single section）
- 注意：app_info sheet 中的版本号需与设备实际版本一致
- **先全量跑一遍，记录每个用例的通过/失败状态和失败步骤**
- **测试结果到 `current_test/reports/<timestamp>/result/*.xml` 查看，不看后台输出**

### 阶段2：备份原始用例

将 `changjing/base/` 中的原始用例复制到 `archive/original/<app_name>/`
- 备份 .py 和 .json 文件
- 修改时直接改 `changjing/base/` 中的文件，备份仅用于对比

### 阶段3：逐个修复失败用例（核心）

对每个失败用例，**一个一个处理**：

#### 3.1 准备匹配的 Flow JSON
- 检查工程根下已有的 `*_flow.json` 是否与 .py 用例场景匹配
- 如果不匹配，需新建匹配的 flow JSON（步骤描述、坐标等要对应 .py 的 case_step）
- 快手XComponent App坐标参考（1260x2720屏幕）：
  - 底部导航: 首页(126,2612) / 精选(378,2612) / +(630,2580) / 消息(882,2612) / 我(1134,2612)
  - "我"页面Tab栏: 作品(138,1211) / 私密(453,1211) / 收藏(768,1211) / 赞(1083,1211)
  - 视频右侧: 评论约(1163,1900) / 收藏约(1163,2200) / 分享(1163,2431)
  - 评论输入框(评论面板): (477,2542) / 发送按钮(键盘弹出时): (1127,1629)

#### 3.2 逐步截图调试
**必须一步一步截图观察实际界面后再修改代码，不要凭猜测改代码！**

两种方式（优先手动hdc，更灵活）：

**方式A：手动hdc命令（推荐）**
```bash
# 1. 初始化
hdc -t <SN> shell "aa force-stop <pkg>"
hdc -t <SN> shell "rm -f /data/local/tmp/layout_*.json"

# 2. 启动App
hdc -t <SN> shell "aa start -a EntryAbility -b <pkg>"
sleep 5

# 3. 截图
hdc -t <SN> shell "snapshot_display -f /data/local/tmp/s1.jpeg"
cd <debug_screens_dir> && MSYS_NO_PATHCONV=1 hdc -t <SN> file recv /data/local/tmp/s1.jpeg s1.jpeg
hdc -t <SN> shell "rm -f /data/local/tmp/s1.jpeg"

# 4. 获取精确坐标（关键！）
hdc -t <SN> shell "uitest dumpLayout -p /data/local/tmp/layout.json"
cd <debug_screens_dir> && MSYS_NO_PATHCONV=1 hdc -t <SN> file recv /data/local/tmp/layout.json layout.json
# 解析layout.json找目标元素的bounds

# 5. 执行点击
hdc -t <SN> shell "uitest uiInput click <x> <y>"
sleep 2

# 6. 输入文字（注意格式：坐标在文字前面）
hdc -t <SN> shell "uitest uiInput inputText <x> <y> <text>"
```

**方式B：debug_perceive.py**
```bash
python tools/debug_perceive.py <flow.json> -s <SN> --start 1
# 注意：--start N 会跳过前N-1步，但初始化会force-stop App
# 所以如果从中间步骤开始，App可能不在正确状态
# 建议：始终从步骤1开始，或在手动初始化App状态后再用--start
```

#### 3.3 根据截图修改代码
- XComponent App（快手、拼多多等）：`BY.text`/`BY.key`/`get_component_pos` 完全无效
- 必须用 `uitest dumpLayout` 获取精确坐标后，在.py中改用绝对坐标
- 修改后设置 testCaseList_base.xlsx 只设该失败用例为 RUN=Y
- 修复后**只跑该用例验证**，确认通过后再处理下一个

#### 3.4 意图对比
- 将修改后的文件与 `archive/original/` 中的原始对比
- 确认只有定位方式改变（BY→坐标），测试意图未偏移

### 阶段4：全量验证

所有用例修复完成后：
- 设置 testCaseList_base.xlsx 所有Kuaishou用例为 RUN=Y
- 运行 catch_app_mem_info_debug.py 全量跑一遍
- 确认全部通过（查看 reports/ 下的 XML 报告）

### 阶段5：byapp获取性能数据（必须！）

**全部用例通过后，必须用byapp获取真实性能数据！**

```bash
# byapp命令获取性能数据
# 具体命令格式取决于项目配置，通常为：
cd current_test
python catch_app_mem_info.py  # 注意：不是debug版本，是正式版本
# 或使用项目中的byapp工具
```

**Why:** debug流程使用的是 `catch_app_mem_info_debug.py`（TEST_MODE=DEBUG,NO_DATA），
它跳过了重启和等待，仅用于验证用例逻辑。正式性能数据必须通过非debug模式或byapp工具采集。

### 阶段6：清理

- 删除 `debug_screens/` 目录下所有截图
- 清理设备端临时文件: `hdc shell "rm -f /data/local/tmp/layout_*.json /data/local/tmp/record.csv"`
- force-stop App: `hdc -t <SN> shell "aa force-stop <pkg>"`
- 回到桌面: `hdc -t <SN> shell "uitest uiInput keyEvent Home"`

---

## 关键路径汇总
- 原始用例: `current_test/perfModel/ResourceUsageCase/offload/changjing/base/`
- 调试入口: `current_test/catch_app_mem_info_debug.py`（xdevice框架，TEST_MODE=DEBUG,NO_DATA）
- 正式数据: `current_test/catch_app_mem_info.py`（采集真实性能数据）
- 用例列表: `current_test/config/testCaseList_base.xlsx` (RUN=Y/N，列B)
- 包名映射: `current_test/config/package_name.json` (single section)
- 备份目录: `archive/original/<app>/`
- Flow JSON: `*_flow.json`（可能与.py不匹配，需检查）
- 截图目录: `debug_screens/`
- 测试报告: `current_test/reports/<timestamp>/result/*.xml`

## 已知配置陷阱
- **用例列表是 testCaseList_base.xlsx，不是 testCaseList.xlsx**
- testCaseList_base.xlsx 中用例默认 RUN=N，不修改则不会执行
- **RUN列在列B**（第二列），不是列A
- package_name.json 如果缺少 app 映射，xdevice 会找不到包名（需添加到 single section）
- app_info sheet 版本号必须与设备实际版本一致（如13.8.31 vs 14.6.11）
- catch_app_mem_info_debug.py 自动设 TEST_MODE=DEBUG,NO_DATA，跳过重启和等待
- **测试结果要到 reports/ 目录下查看XML报告，不要只看后台输出**
- **Flow JSON 可能与 .py 用例场景不匹配**，需检查并创建匹配的flow JSON
- **debug_perceive --start N 会跳过前置步骤导致App未初始化**

## XComponent App调试要点
- `uitest dumpLayout -p /data/local/tmp/layout.json` 获取UI树JSON
- JSON结构: `{attributes: {text, bounds, id}, children: [...]}`
- bounds格式: `[x1,y1][x2,y2]`，中心 = ((x1+x2)/2, (y1+y2)/2)
- `uitest uiInput click <x> <y>` / `swipe <x1> <y1> <x2> <y2> <velocity>` / `keyEvent <key>` / `inputText <x> <y> <text>` 仍然有效
- 截图: `hdc shell snapshot_display -f /data/local/tmp/name.jpeg` + `MSYS_NO_PATHCONV=1 hdc -t <SN> file recv`
- **BY.text / BY.key / get_component_pos 在XComponent App中完全无效**
- **截图是唯一可靠的验证手段**
- 键盘弹出后，界面布局会变化（如发送按钮位置上移）

## 修复原则
- **修改前先备份原始文件**（已有archive/original/）
- 发现问题直接修改 changjing/base/ 中的 .py 文件
- 修改后只跑失败用例验证，不跑全量
- 修复内容仅改变定位方式（BY→坐标），测试意图不变
- 京东用例不走debug流程，全量扫描时跳过
- 无法修复的用例标记为"跳过: <原因>"
