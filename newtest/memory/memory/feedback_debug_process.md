---
name: Feedback - Debug Process
description: Must follow step-by-step screenshot workflow; only test failing cases; use uitest dumpLayout for coordinates in XComponent apps; include byapp data collection step
type: feedback
recallCount: 0
---

**Rule:** 必须一步一步截图感知后再修复，不要凭猜测改代码；修复阶段只跑失败的用例；全部通过后必须用byapp获取性能数据；记忆放在插件工程目录。

**Why:** 用户反复强调：
1. 修复阶段只跑失败的用例，不要每次都跑全量（浪费时间）
2. 必须一步一步截图观察实际界面，根据截图判断问题根因，而不是看错误消息就直接猜测修改
3. 记忆文件必须放在插件工程目录（`memory/memory/` 与 `memory/skills/`），不是current_test里面
4. 全部用例通过后，必须用byapp获取真实性能数据——debug模式( catch_app_mem_info_debug.py)用的是TEST_MODE=DEBUG,NO_DATA，不采集真实数据

**How to apply:**
- 设置testCaseList_base.xlsx只把失败的用例设RUN=Y（列B），其他设RUN=N
- 使用手动hdc命令逐步执行（比debug_perceive更灵活），**每步截图观察实际界面**
- **XComponent App必须用uitest dumpLayout获取精确坐标**，不能靠猜
- 根据截图和dumpLayout结果判断问题根因，再修改代码
- 修复后只跑该用例验证，确认通过后再处理下一个
- 不要跳过步骤——debug_perceive的--start跳过前置步骤会导致App未初始化
- **记忆文件必须存放在插件工程目录（`memory/memory/` 与 `memory/skills/`，相对工程根，随工程一起迁移）**
- **全部通过后必须跑byapp采集性能数据**，不是只跑debug版本就结束

**XComponent App关键要点：**
- BY.text/BY.key/find_component/find_all_components完全无效
- 截图是唯一可靠的验证手段
- uitest dumpLayout可以获取系统级元素的精确坐标（bounds字段：[x1,y1][x2,y2]，中心=(x1+x2)/2, (y1+y2)/2）
- Tab栏、按钮等位置必须从dumpLayout JSON中计算中心坐标，不能凭截图估算
- uitest uiInput click/swipe/keyEvent/inputText操作仍然有效
- inputText格式：`uitest uiInput inputText <x> <y> <text>`（坐标在文字前面）
- 键盘弹出后界面布局变化，发送按钮等位置会上移

**Flow JSON注意：**
- 现有flow JSON可能与.py用例的场景不匹配（如kuaishou_0040_flow.json是快手小店，但0040.py是评论场景）
- 需要创建匹配的flow JSON或使用手动hdc命令逐步执行

**完整流程（6个阶段）：**
1. 全量扫描（catch_app_mem_info_debug.py）→ 记录失败用例
2. 备份原始用例到 archive/original/
3. 逐步截图调试+修复（一个一个处理，只跑失败用例）
4. 全量验证（所有用例RUN=Y，确认全部通过）
5. **byapp获取性能数据**（必须！非debug模式）
6. 清理（截图、临时文件、force-stop App）
