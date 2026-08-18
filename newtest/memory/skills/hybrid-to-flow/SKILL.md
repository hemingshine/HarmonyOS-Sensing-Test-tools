---
name: hybrid-to-flow
description: Hybrid录制数据 → FlowDefinition → Hypium测试用例生成，输出到current_test项目。用户触发："生成用例"、"生成测试用例"、"转换录制"、"hybrid转flow"时触发该技能。
---

# Hybrid录制 → 测试用例生成技能

**触发条件**：用户要求从录制数据生成测试用例、转换hybrid录制结果时，必须遵循本技能规则。

**核心目标**：生成的测试用例必须与current_test项目格式兼容，能被xDevice框架正常引用执行。

---

## 一、生成命令

```bash
python tools/hybrid_to_flow.py <recording.json> --app <应用名> --pkg <包名> --outdir <输出目录>
```

**输出目录由宿主 host_config 的 deploy_root 决定**（默认 `perfModel/ResourceUsageCase/offload/changjing/base`，相对于宿主 current_test 根）。新机器无需硬编码绝对路径，工具读取 `host_examples/current_test/host_config.json`：
```bash
python tools/hybrid_to_flow.py hybrid_test.json --app 快手 --pkg com.kuaishou.hmapp \
    --outdir "<current_test根>/perfModel/ResourceUsageCase/offload/changjing/base"
```

---

## 二、current_test项目结构（宿主示例，路径由 host_config 决定）

> 下面的 `perfModel/ResourceUsageCase/offload/changjing` 是 current_test 宿主的示例结构，对应 `host_examples/current_test/host_config.json` 的 `deploy_root` 字段。换宿主时改 host_config 即可，不应改 skill。codegen 应从 host_config 读取这些路径（见待修缺陷 D5/D14，当前 codegen 仍写死，待修复）。

```
<current_test根>/<deploy_root>/   # 默认 perfModel/ResourceUsageCase/offload/changjing/
├── PerformanceDynamic_changjing.py     ← 根基类(TestCase)
├── PerformanceDynamic_<App>.py         ← App基类（从base/复制或直接生成）
├── PerformanceDynamic_<App>_<NNNN>.py  ← 测试用例（@step_method）
├── PerformanceDynamic_<App>_<NNNN>.json ← xdevice配置
└── base/                               ← 生成输出目录
    ├── PerformanceDynamic_<App>.py
    ├── PerformanceDynamic_<App>_<NNNN>.py
    └── PerformanceDynamic_<App>_<NNNN>.json
```

### 三级类继承体系
```
Level 1: PerformanceDynamic_changjing (extends TestCase)
Level 2: PerformanceDynamic_Kuaishou (extends PerformanceDynamic_changjing)
Level 3: PerformanceDynamic_Kuaishou_0010 (extends PerformanceDynamic_Kuaishou)
```

### Import格式（必须严格遵循）

**App基类** (`PerformanceDynamic_<App>.py`):
```python
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from perfModel.ResourceUsageCase.offload.changjing.PerformanceDynamic_changjing import PerformanceDynamic_changjing
```

**测试用例** (`PerformanceDynamic_<App>_<NNNN>.py`):
```python
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from perfModel.ResourceUsageCase.offload.changjing.base.PerformanceDynamic_Kuaishou import \
    PerformanceDynamic_Kuaishou as testsuite
```

**JSON配置** (`PerformanceDynamic_<App>_<NNNN>.json`):
```json
{
    "description": "<测试描述>",
    "environment": [{"type": "device", "label": "phone"}],
    "driver": {
        "type": "DeviceTest",
        "py_file": ["PerformanceDynamic_Kuaishou_0010.py"]
    },
    "kits": []
}
```

---

## 三、生成流程

1. **确认录制文件**: 读取hybrid录制JSON，检查events和transitions
2. **运行生成命令**: 指定输出到current_test的base/目录
3. **验证生成的文件**:
   - FlowDefinition JSON
   - App基类 (含正确import路径)
   - 子用例 (含正确import路径和@step_method)
   - JSON配置
4. **将base/中的文件复制到changjing/目录**（如果用户确认）
5. **展示步骤摘要给用户确认**

---

## 四、转换逻辑

| 录制事件 | 生成的ActionDefinition | 说明 |
|---|---|---|
| `op_type='click'` | `action_type='tap'` | target同时保留text和坐标 |
| `op_type='swipe'` | `action_type='swipe'` | direction从(dx,dy)推断 |
| `op_type='fling'` | `action_type='fling'` | 同swipe，speed保留 |
| `op_type='back'` | `action_type='back'` | 生成try swipe_to_back + hdc降级 |
| `op_type='home'` | `action_type='home'` | 生成try press_home + hdc降级 |
| 第一个click+bundle非空 | `action_type='launch_app'` | 保留package_name和ability |

### target格式
```python
# tap: 同时保留坐标和text
{'by': 'coord', 'x': 341, 'y': 1002, 'text': '推荐'}
# swipe/fling: 坐标
{'by': 'coord', 'x': 825, 'y': 2119}
```

---

## 五、生成的代码特性

- **start_xxx**: wait(4)，弹窗处理用try/except包裹find_component
- **back_to_mainpage**: press_home + hdc shell keyEvent Home降级 + force-stop
- **每个操作后**: self.d.wait(2) 确保页面加载
- **back/home**: try标准方法 + except hdc shell降级
- **XComponent App**: text字段可能不是可见文本，必须用坐标

---

## 六、XComponent App注意事项

快手、游戏等XComponent渲染的App：
- `uitest dumpLayout`无法获取内部UI节点
- `uitest uiInput click/swipe/keyEvent`操作仍然有效
- 生成的代码**必须使用坐标操作**，不能用By.text()
- 截图是唯一可靠的验证手段

---

## 七、Windows环境注意

| 项目 | 解决方案 |
|---|---|
| hdc file recv路径 | Git Bash下必须设 `MSYS_NO_PATHCONV=1` |
| snapshot_display格式 | 后缀必须是.jpeg不是.png |
| Python import路径 | ui_tree_helper在项目根下，需`sys.path.insert(0, '.')` |
