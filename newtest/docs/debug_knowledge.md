# UI自动化测试工程知识库

本文档是ui-test-generate项目的工程知识汇总，包含调试方法论、录制回放流程、XComponent特殊处理、迁移指南等。
迁移到新电脑时，此文件随项目一起迁移，不依赖CodeAgent记忆系统。

---

## 一、调试工作流（核心）

### 完整流程

#### 第一步：跑原始测试用例（catch_app_mem_info_debug.py）

用 current_test 宿主项目自带的调试入口跑 xdevice 框架下的原生测试用例，看哪些失败：

> 注意：`catch_app_mem_info_debug.py` 位于 current_test 宿主项目中，不在 ui-test-generate 内。

```bash
cd <current_test路径>
python catch_app_mem_info_debug.py
```

**前提条件**：
- `config/testCaseList.xlsx` 中目标用例的 `RUN` 列必须为 `Y`（默认可能是 `N`）
- `config/package_name.json` 必须有对应 app 的包名映射（如 `PerformanceDynamic_Kuaishou_0010` → `com.kuaishou.hmapp`）
- 该脚本自动设置 `TEST_MODE=DEBUG,NO_DATA`：跳过重启手机和等待，不采集数据

#### 第二步：备份原始用例

将 `current_test/perfModel/ResourceUsageCase/offload/changjing/base/` 中的原始用例复制到
`ui-test-generate/archive/original/<app_name>/`，包含 `.py` 和 `.json` 文件。

**原始用例不直接修改**，修改后的文件在 current_test 原位置，备份是为了后续意图对比。

#### 第三步：逐步调试失败用例

用 `tools/debug_perceive.py` 对 FlowDefinition 逐步执行截图验证：
- 用 `--start N` 从失败步骤开始
- 截图观察实际效果，判断问题根因（坐标不对？页面未加载？弹窗阻挡？）

#### 第四步：修改测试用例

直接修改 `current_test/perfModel/ResourceUsageCase/offload/changjing/base/` 中的用例文件，
修改后就是最终可用版本。
- 修改后从头跑一遍整个用例确认修复
- 确认完全通过后，再处理下一个失败用例

#### 第五步：意图对比

将 current_test 中修改后的用例与 `archive/original/` 中的原始用例对比，
确认测试意图没有被大幅偏移（步骤顺序、操作对象、验证目标是否一致）。

#### 第六步：全量验证+清理

- 再次全量跑一遍确认全部通过
- 清理截图和临时文件

### 优先级和排除规则
- **京东用例不debug**：全量扫描时跳过京东相关用例
- **无法修复的用例可跳过**：反复失败且确认无法修复（如App版本/ROM差异），标记"跳过: <原因>"，继续下一个
- **优先用截图debug**：截图是第一验证手段，UI树只是辅助
- **模型限流就等**：遇到429错误等10-30秒重试，不要放弃

---

## 二、XComponent App特殊处理

快手、拼多多等XComponent渲染的App中，Hypium框架的所有BY选择器完全无效：
- `BY.text('xxx')` → 无法找到任何元素
- `BY.type('xxx')` → 无法找到任何元素
- `find_component()` / `find_all_components()` → 返回None/空列表
- `get_component_pos(BY.text('xxx'))` → 抛异常
- `self.d.input_text(BY.key('xxx'), text)` → 无法定位输入框
- `self.d.touch(BY.text('xxx'))` → 触摸失败

**原因**：XComponent App使用自绘渲染引擎，uitest dumpLayout只获取到sceneboard外壳节点（~250个），不含App内部UI节点。

**解决方案**：
- 所有XComponent App内交互必须用坐标touch：`self.d.touch((x, y))`
- 文本输入：先点击输入框坐标，再用`uitest uiInput inputText <text>`通过hdc shell输入
- 滑动操作：`d.swipe()`和`swipes_up_down()`等使用相对坐标的滑动仍然有效
- 截图是XComponent App唯一可靠的验证手段
- 弹窗检测：系统级弹窗BY.text可能能找到；App内弹窗无法通过BY检测

### 快手App坐标参考（1260x2720屏幕）
- 底部导航: 首页(126,2612) / 精选(378,2612) / +(630,2580) / 消息(882,2612) / 我(1134,2612)
- 视频右侧按钮: 评论(920,1050) / 赞(990,1050) / 收藏(990,1170) / 分享(990,1290)
- 顶部区域: 搜索图标(1160,130) / 三横线菜单(80,130) / 直播榜(630,200)

---

## 三、录制回放完整工作流

### 录制阶段
```bash
# 清理残留进程
python -m ui_tree_helper.record clean -s <SN>

# 启动录制（-u unbuffered，后台运行）
python -u -m ui_tree_helper.record hybrid -s <SN> -o output.json --csv-interval 0.5 -t 120

# 等待 "uiRecord ready!" 后告知用户"可以操作了"
# 用户操作完成后，创建stop文件停止
touch output.json.stop

# 等待 "已保存到" 后确认完成
```

### 生成阶段
```bash
python tools/hybrid_to_flow.py output.json -o flow.json
```

### 执行阶段
```bash
python tools/debug_perceive.py flow.json -s <SN> [--start N] [--end M]
```

---

## 四、核心原则

### 截图优先
- UI树可能不完整（尤其XComponent App），截图是唯一可靠的验证手段
- 每步执行后必须截图确认操作效果
- 没看到变化 = 操作没生效

### 操作间隔
- 每个操作后wait(2)，确保页面加载完成
- launch_app后wait(4)，XComponent App渲染需要更长时间

### 弹窗处理
- 弹窗关键词：知道了、允许、始终允许、同意、以后再说、跳过、拒绝、关闭、不再提醒、登录此账号、登录
- 从UI树节点查找弹窗按钮并点击关闭
- XComponent App的find_component可能失败，需坐标fallback

### 错误追踪
- 执行异常 → 记录到errors列表
- UI树为空 → 记录（可能XComponent App）
- 最终汇总所有错误

### 设备端清理
- 截图后立即`rm -f /data/local/tmp/xxx.jpeg`避免积累
- 执行结束必须force-stop App + 回桌面

### setenforce 0 副作用（D10）
- `setenforce 0` 会关闭 SELinux 强制模式，可能导致：
  - 安全审计日志不再记录拒绝事件，掩盖权限问题
  - 部分App依赖 SELinux enforce 模式运行，关闭后行为可能变化
  - 设备重启后恢复 enforce 模式
- **建议**：仅在有明确需要时使用（如 uitest/dumpLayout 需要 permissive 模式），
  测试完成后不主动恢复（避免影响设备其他用途），但应在文档中标注

### 修复原则
- **原始用例备份到 ui-test-generate 内部**：开始debug前，将 current_test 中的原始用例复制到 `ui-test-generate/archive/original/`，按用例名存放
- **测试工程中直接修改**：在 current_test 原位置修改用例，修改后的就是最终可用版本
- 修改后重新执行验证
- 修改完成后告知用户修改了哪些文件
- **意图对比**：debug完成后，将 current_test 中的修改后用例与 `archive/original/` 中的原始用例对比，
  确认测试意图没有被大幅偏移（如步骤顺序、操作对象、验证目标是否一致）

---

## 五、Windows环境注意

| 项目 | 解决方案 |
|---|---|
| hdc file recv路径 | Git Bash下必须设 `MSYS_NO_PATHCONV=1` |
| snapshot_display格式 | 后缀必须是.jpeg不是.png |
| subprocess传环境变量 | `subprocess.run(..., env={**os.environ, 'MSYS_NO_PATHCONV': '1'})` |
| print中文崩溃 | 必须用`safe_print()`替代`print()` |

---

## 六、GBK编码修复

Windows控制台默认GBK编码，widget text可能包含私有区域Unicode字符（如U+F000+，不间断空格\xa0等），导致`UnicodeEncodeError: 'gbk' codec can't encode character`。

- 所有输出可能包含非ASCII字符的print()调用，必须替换为`safe_print()`（来自`ui_tree_helper.utils`）
- `sanitize_text()`可预先过滤私有区域字符(ord>=0xF000)替换为'?'

---

## 七、滑动距离和速度规则

- **swipe距离**：必须≥1200px才能有效触发滚动（800px在多数App中不够）
- **swipe速度**：最小2000 px/s，从`params.speed`转换
- **fling距离**：1200px，速度从`params.speed`转换（velocity = speed*2000，最小4000 px/s）
- **滑动坐标**：使用录制的原始from_point作为起始点

---

## 八、迁移指南

迁移到新宿主项目时，参考 `host_examples/<proj>/migrate.md`（宿主记忆外置文件）。
通用经验保留在本文档，项目特定配置在 host_config.json 和 patches/ 目录。

---

## 九、关键路径速查

| 项目 | 路径 |
|------|------|
| 原始测试用例 | `current_test/perfModel/ResourceUsageCase/offload/changjing/base/` |
| 调试入口脚本 | `current_test/catch_app_mem_info_debug.py` |
| 用例运行列表 | `current_test/config/testCaseList_base.xlsx`（RUN=Y/N） |
| 包名映射 | `current_test/config/package_name.json` |
| 原始备份目录 | `ui-test-generate/archive/original/<app>/` |
| FlowDefinition | `ui-test-generate/*_flow.json` |
| debug_perceive截图 | `ui-test-generate/debug_screens/` |
| debu运行截图 | `ui-test-generate/debu/snapshots/<case_id>/` |
| 测试结果报告 | `current_test/reports/<timestamp>/` （xdevice框架生成的XML报告） |

### 配置陷阱
- **用例列表是 `testCaseList_base.xlsx`，不是 `testCaseList.xlsx`**
- testCaseList_base.xlsx 中用例默认 RUN=N，不修改则不会执行
- `package_name.json` 如果缺少 app 映射，xdevice 会找不到包名
- `catch_app_mem_info_debug.py` 自动设 `TEST_MODE=DEBUG,NO_DATA`，跳过重启和等待

### 环境变量

| 变量 | 用途 | 默认值 | 使用位置 |
|------|------|--------|----------|
| `UI_TEST_SN` | 设备序列号 | 空（必须设置或用 -s 传入） | run_*.py, app_ops_jd.py, debug_cart.py, device_ops.py, host_config.py |
| `UI_TEST_HOST_CONFIG` | 宿主配置文件路径 | `host_config.json` | host_config.py |
| `UI_TEST_PROFILES` | App Profile JSON路径 | `ui_tree_helper/app_profiles.json` | app_profiles.py |
| `TEST_MODE` | catch_app_mem_info_debug专用 | 无 | catch_app_mem_info_debug.py |

### 新电脑前置依赖
1. Python >= 3.10
2. `hdc` 命令行工具在 PATH 中
3. `hmdriver2>=1.4.0`（华为内部包，需配置内部 PyPI 或手动安装）
4. 连接 HarmonyOS 设备，`hdc list targets` 能看到 SN
