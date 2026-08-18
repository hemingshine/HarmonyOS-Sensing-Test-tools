---
name: hybrid-recording
description: HarmonyOS UI操作混合录制（触控事件+页面跳转），基于uitest uiRecord CSV采集+事件推断跳转检测。用户触发："录制"、"开始录制"、"hybrid录制"、"启动录制"时触发该技能。
---

# HarmonyOS UI混合录制技能

**触发条件**：用户要求录制设备操作、启动hybrid录制、或涉及录制回放验证时，必须遵循本技能规则。

---

## 一、录制命令

```bash
# 标准录制命令（csv-interval 0.5s，timeout 120s）
python -m ui_tree_helper.record hybrid -s <SN> -o <output.json> --csv-interval 0.5 -t 120

# 停止录制：创建stop文件
touch <output.json>.stop

# 清理残留进程（录制前必须执行）
python -m ui_tree_helper.record clean -s <SN>
```

---

## 二、录制流程（标准操作步骤）

1. **清理**: `python -m ui_tree_helper.record clean -s <SN>`
2. **启动**: 
   ```bash
   python -u -m ui_tree_helper.record hybrid -s <SN> -o hybrid_test.json --csv-interval 0.5 -t 120
   ```
   - 必须用 `-u` (unbuffered) 和 `run_in_background=true`
3. **等待就绪**: 日志显示 "uiRecord ready!" 后告知用户 **"可以操作了"**
4. **用户操作**: 用户在设备上操作
5. **停止**: 用户说"完成"/"好了"后，创建 `<output>.stop` 文件
6. **等待保存**: 日志显示 "已保存到" 后确认完成
7. **分析结果**: 读取JSON文件，展示事件序列和跳转

---

## 三、关键约束（必须遵守）

### 1. uitest uiRecord 互斥关系
- uiRecord与dumpLayout互斥，不能同时运行
- uiRecord与daemon互斥，不能同时运行
- 残留uitest进程会阻塞AAMS连接，录制前必须clean

### 2. Windows GBK编码问题
- widget text含私有Unicode字符时，必须用 `_safe_print()` 或 `_sanitize_text()`
- `_sanitize_text()`: 过滤 `ord(c) >= 0xF000` 的字符替换为 `?`

### 3. CSV轮询与stop文件
- 默认0.5s间隔，0.1s步进检测stop文件
- **后台任务无法Ctrl+C**，必须用stop文件停止
- 停止后自动保存，合并实时事件+最终CSV（去重）

### 4. 触控事件仅捕获物理操作
- uitest uiRecord只捕获物理触控，不捕获远程操作(hdc注入)
- 远程操作场景需用UITreeHelper fast轮询(0.5s)替代

---

## 四、录制数据结构

```json
{
  "recorder": "hybrid",
  "device_sn": "FMR0223926019319",
  "touch_event_count": 12,
  "transition_count": 2,
  "events": [
    {
      "index": 1,
      "op_type": "click|fling|swipe|back|home",
      "bundle": "com.kuaishou.hmapp",
      "ability": "EntryAbility",
      "duration_ms": 87,
      "speed": 0.0,
      "from_widget": {"id": "", "type": "Image", "text": "", "bounds": "[x1,y1][x2,y2]"},
      "to_widget": {"id": "", "type": "Text", "text": "", "bounds": "[x1,y1][x2,y2]"},
      "from_point": [x1, y1],
      "to_point": [x2, y2]
    }
  ],
  "transitions": [
    {"type": "app_switch", "from_bundle": "", "to_bundle": "com.kuaishou.hmapp"},
    {"type": "page_transition", "diff_summary": "页面跳转: -> xxx"}
  ]
}
```

---

## 五、已知限制

- CSV写入有设备端延迟（0.5-1s），无法做到真正实时
- uitest uiRecord与dumpLayout互斥，不能同时运行
- uitest uiRecord只捕获物理触控，不捕获远程操作
- uiRecord ready超时后可能仍在工作，可clean后重试
