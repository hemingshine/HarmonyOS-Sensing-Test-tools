---
name: e2e-test
description: 录制回放端到端测试全流程 — 从录制→生成→执行→debug→清理的完整闭环。用户触发："端到端测试"、"e2e测试"、"完整测试"、"录制回放"时触发该技能。
---

# 端到端测试全流程技能

**触发条件**：用户要求执行完整的录制→生成→执行→调试闭环时，必须遵循本技能规则。

**核心目标**：用户操作设备 → 录制操作 → 生成与current_test兼容的测试用例 → 感知执行验证 → 修正错误 → 清理。

---

## 完整流程总览

```
1. 清理设备 → 2. Hybrid录制 → 3. 用户操作 → 4. 停止录制 → 5. 生成测试用例
→ 6. 感知执行(debug_perceive) → 7. 修正问题 → 8. 清理
```

---

## 阶段1：初始化与录制

### 1.1 清理设备
```bash
python -m ui_tree_helper.record clean -s <SN>
```

### 1.2 启动Hybrid录制
```bash
python -u -m ui_tree_helper.record hybrid -s <SN> -o hybrid_test.json --csv-interval 0.5 -t 120
```

### 1.3 等待就绪
- 日志显示 **"uiRecord ready!"** 后告知用户 **"可以操作了"**
- 超时20s未出现则clean后重试

### 1.4 用户操作完成后停止
- 用户说"完成"/"好了"后：`touch hybrid_test.json.stop`

---

## 阶段2：生成测试用例

```bash
python tools/hybrid_to_flow.py hybrid_test.json --app <应用名> --pkg <包名> \
    --outdir "<current_test根>/perfModel/ResourceUsageCase/offload/changjing/base"
```

### 输出文件（在base/目录下）
- `PerformanceDynamic_<App>.py` — App基类
- `PerformanceDynamic_<App>_0010.py` — 测试用例
- `PerformanceDynamic_<App>_0010.json` — xdevice配置

### 验证生成结果
- 确认import路径正确（指向base/下的类）
- 确认launch_app含ability信息
- 确认tap含坐标+text

---

## 阶段3：感知执行测试用例

```bash
python tools/debug_perceive.py kuaishou_test2.json -s <SN>
```

### 执行原则
1. 每步执行后截图验证
2. UI树感知（XComponent App可能无内部节点）
3. 弹窗检测并关闭
4. 错误记录到errors列表
5. 设备端截图及时清理

### 关键验证点
- Step 1: App是否成功启动（pkg=目标包名）
- 中间步骤: 操作是否生效（节点数变化、截图变化）
- 最后步骤: 是否成功回到桌面（pkg=com.ohos.sceneboard）

---

## 阶段4：修正与迭代

- 发现问题直接修改base/下的原始.py文件
- 修改后重新执行debug_perceive验证
- 修复内容同步到工程记忆

---

## 阶段5：清理

```bash
# 回到桌面
hdc -t <SN> shell "uitest uiInput keyEvent Home"
# Force-stop App
hdc -t <SN> shell "aa force-stop <pkg>"
# 清理截图
rm -rf debug_screens
```

---

## XComponent App关键注意

- 截图是**唯一可靠的验证手段**
- uitest uiInput操作有效但dumpLayout无法获取内部节点
- 弹窗检测用find_component可能失败，需坐标fallback

## Windows环境注意

| 项目 | 解决方案 |
|---|---|
| hdc file recv路径 | Git Bash下必须设 `MSYS_NO_PATHCONV=1` |
| snapshot_display格式 | 后缀.jpeg |
| subprocess环境变量 | `env={**os.environ, 'MSYS_NO_PATHCONV': '1'}` |

## 与current_test的集成

- 测试用例输出到宿主 `<current_test根>/<deploy_root>/base/`（deploy_root 见 host_config.json）
- 生成后需从 base/ 复制到 deploy_root 根目录才能被 xDevice 发现
- Import路径（示例，实际应由 codegen 从 host_config 生成，见待修 D5/D14）：测试用例引用 `from <deploy_root_module>.base.PerformanceDynamic_<App> import ...`
- App基类引用 `from <deploy_root_module>.PerformanceDynamic_changjing import PerformanceDynamic_changjing`
