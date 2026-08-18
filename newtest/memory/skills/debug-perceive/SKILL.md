---
name: debug-perceive
description: 逐步感知执行FlowDefinition测试用例，截图验证+弹窗处理+初始化清理。用户触发："执行测试"、"运行测试"、"debug"、"调试用例"时触发该技能。
---

# 逐步感知执行测试用例技能

**触发条件**：用户要求执行测试用例、调试用例、运行FlowDefinition时，必须遵循本技能规则。

---

## 〇、前置检查（每次执行前必做）

### 1. 确认current_test目录
宿主 current_test 的路径从 `host_examples/current_test/host_config.json` 的 `deploy_root` 字段读取，或由用户通过 `UI_TEST_HOST_CONFIG` 环境变量指定宿主配置文件。不要硬编码绝对路径——不同机器路径不同。

### 2. 自动检测设备信息
```bash
# 获取设备SN
hdc list targets

# 获取ROM版本
hdc -t <SN> shell param get const.ohos.fullname.release

# 获取屏幕分辨率
hdc -t <SN> shell "dumpsys display | grep baseDisplay"
```
记录设备SN和屏幕分辨率，坐标基于分辨率，不同设备需调整。

### 3. 检查bridge文件
确认宿主 `current_test/aw/common/ui_tree_bridge.py` 存在（从本工程的 `bridge/ui_tree_bridge.py` 复制，详见 `host_examples/current_test/migrate.md` 第3步），不存在则提示用户。

---

## 一、执行命令

```bash
python tools/debug_perceive.py <flow.json> -s <SN> [--start N] [--end M]
```

**示例**：
```bash
# 全部步骤（用工程内任意 *_flow.json 替换 <your_flow.json>）
python tools/debug_perceive.py <your_flow.json> -s <SN>

# 指定步骤范围（从第3步开始）
python tools/debug_perceive.py <your_flow.json> -s <SN> --start 3
```

---

## 二、完整调试工作流（核心）

> **两条 debug 链路的边界（务必分清，勿再混淆）**
> - **原生用例链路**：宿主 `current_test/catch_app_mem_info_debug.py`（xdevice + TEST_MODE=DEBUG）跑 `*.py` 原生用例——这是**阶段1 全量扫描失败用例的正解入口**，位于宿主工程内，不在本工程。详见 `docs/debug_knowledge.md §一`。
> - **FlowDefinition 链路**（本 skill 主题）：本工程 `tools/debug_perceive.py` 跑 `*_flow.json`，用于逐步截图验证本工具生成的用例。`tools/catch_debug.py` 是它的批量入口，**不是**阶段1的全量扫描入口。
> - 标准流程：先用原生用例链路扫出失败用例 → 对失败用例用本 FlowDefinition 链路逐步截图定位 → 改 `*.py` → 回原生链路验证。

### 阶段0：FlowDefinition 批量冒烟（可选，catch_debug）
用 `tools/catch_debug.py` 依次跑所有 `*_flow.json`，记录哪些通过、哪些失败。
- 仅用于快速验证本工具生成的 FlowDefinition 是否能跑通，**不替代**原生用例的全量扫描。
- 不需要仔细看截图，只需记录每个用例的通过/失败状态和失败步骤

### 阶段1：逐个修复失败用例
对每个失败用例，**一个一个处理**：
1. **备份原始文件**：`cp xxx.py xxx.py.bak`
2. 用`--start N`从失败步骤开始执行，截图观察该步骤的实际效果
3. 根据截图判断问题：坐标不对？页面未加载？弹窗阻挡？
4. 修改用例或FlowDefinition，再次执行验证
5. 修复后**从头跑一遍整个用例**，确认每步都符合测试用例的原始目的
6. 确认完全通过后，再处理下一个失败用例
7. **告知用户修改了哪些文件**

### 阶段2：全量验证
所有用例修复完成后，再次全量跑一遍确认全部通过

### 阶段3：byapp取数据
全部用例通过后，用byapp获取性能数据

### 阶段4：清理
- 删除本地`debug_screens/`目录下所有截图
- 清理设备端临时文件
- force-stop App

---

## 三、逐步执行细节

### 初始化
- `hdc -t <sn> shell "aa force-stop <pkg>"` — 确保App干净状态
- 清理设备端临时文件: `rm -f /data/local/tmp/layout_*.json /data/local/tmp/record.csv`
- 清理本地截图目录 `debug_screens/`

### 每步执行
1. 执行操作（uitest uiInput click/swipe/keyEvent/inputText）
2. wait等待（2-4秒）
3. **截图验证**（截图优先于UI树）
4. UI树感知（capture_ui_tree_via_hdc）
5. 弹窗检测并关闭
6. 检查errors列表，记录异常

### 清理
- 回到桌面: `uitest uiInput keyEvent Home`
- force-stop App

---

## 四、核心原则

### 1. 截图优先（最重要的验证手段）
- **优先用截图去debug**，截图比UI树更可靠（尤其XComponent App）
- 每步执行后必须截图确认操作效果
- 没看到变化 = 操作没生效
- 模型限流（429错误）就等一会，等待10-30秒后重试，不要放弃

### 2. 京东用例不debug
- 京东测试用例不走debug流程，全量扫描时跳过京东相关用例
- 只处理非京东的失败用例

### 3. 无法修复的用例可跳过
- 如果某用例反复失败且确认无法修复（如App版本/ROM差异），标记为**"跳过: <原因>"**
- 跳过后继续处理下一个用例，不要卡住
- 跳过的用例必须在最终输出中明确列出

### 4. 操作间隔
- 每个操作后wait(2)，确保页面加载完成
- launch_app后wait(4)，XComponent App渲染需要更长时间

### 5. 弹窗处理
- 弹窗关键词: `知道了、允许、始终允许、同意、以后再说、跳过、拒绝、关闭、不再提醒、登录此账号、登录`
- 从UI树节点查找弹窗按钮并点击关闭
- XComponent App的find_component可能失败，需坐标fallback

### 6. 错误追踪
- 执行异常 → 记录到errors列表
- UI树为空 → 记录（可能XComponent App）
- 最终汇总所有错误

### 7. 设备端清理
- 截图后立即`rm -f /data/local/tmp/xxx.jpeg`避免积累
- 执行结束必须force-stop App + 回桌面

---

## 五、XComponent App特殊处理

快手、拼多多等XComponent渲染的App：
- `capture_ui_tree_via_hdc`获取的pkg可能显示`com.ohos.sceneboard`（桌面框架）
- nodes可能只有桌面元素，不包含App内部UI（快手通常~250个节点）
- **uitest uiInput click/swipe/keyEvent/inputText操作仍然有效**（OS层面执行）
- **BY.text/BY.type/find_component/find_all_components完全无效**
- 弹窗检测用find_component可能失败
- **截图是唯一可靠的验证手段**
- 文本输入：先点击输入框坐标，再用`uitest uiInput inputText <text>`

### 快手App坐标参考（1260x2720屏幕）
- 底部导航: 首页(126,2612) / 精选(378,2612) / +(630,2580) / 消息(882,2612) / 我(1134,2612)
- 视频右侧按钮: 评论(920,1050) / 赞(990,1050) / 收藏(990,1170) / 分享(990,1290)
- 搜索图标: (1160,130) / 三横线菜单: (80,130) / 直播榜: (630,200)

---

## 六、Windows环境注意

| 项目 | 解决方案 |
|---|---|
| hdc file recv路径 | Git Bash下必须设 `MSYS_NO_PATHCONV=1` |
| snapshot_display格式 | 后缀必须是.jpeg不是.png |
| subprocess传环境变量 | `subprocess.run(..., env={**os.environ, 'MSYS_NO_PATHCONV': '1'})` |
| print中文崩溃 | 必须用`safe_print()`替代`print()` |

---

## 七、修复原则

- **修改前先备份原始文件**（`cp xxx.py xxx.py.bak`）
- 发现问题直接修改原始.py文件，不重写独立脚本
- 修改后重新执行验证
- 修复内容同步到本工程 `memory/project_docs/patches_README.md`
- 修改完成后告知用户修改了哪些文件

---

## 八、输出格式

执行完毕后输出：
```
=== Step N: <描述> ===
  [stepN] pkg=<包名> nodes=<节点数> texts=[...]
  [stepN] 截图已保存: debug_screens/stepN.jpeg

--- 清理 ---
  清理完成

N个问题: (如有)
  - Step X 执行失败: <错误>
  - Step X UI树为空（可能XComponent App）

所有步骤执行完毕，请检查截图验证结果
```

---

## 九、迁移说明

宿主 current_test 迁移到新电脑后（本工程随仓库一起 clone 即可，无需特殊处理）：
1. 将本工程 `bridge/ui_tree_bridge.py` 复制到宿主 `current_test/aw/common/ui_tree_bridge.py`
2. 按照本工程 `memory/project_docs/patches_README.md` 修改宿主 `PerformanceDynamic_changjing.py`
3. 按照 patches_README.md 修改快手测试用例
4. 每次执行前确认宿主 current_test 目录（读 host_config.json）和设备 SN
