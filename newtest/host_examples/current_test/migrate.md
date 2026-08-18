# current_test 迁移指南

本文档记录将 ui-test-generate 工具链集成到 current_test 宿主项目的步骤。

## 前置条件

- Python 3.9+
- hdc 命令行工具可用
- 设备已通过 hdc 连接

## 步骤

### 1. 安装 ui_tree_helper

```bash
cd ui-test-generate
pip install -e ./ui_tree_helper
pip install -e ./debu  # 可选：感知驱动调试
```

### 2. 配置宿主

```bash
# 复制宿主配置模板
cp -r host_examples/current_test/ <current_test_root>/.ui_test/

# 编辑 host_config.json，确认部署路径和基类名正确
```

### 3. 桥接 SafeAction

将 `bridge/ui_tree_bridge.py` 复制到 current_test 的公共库目录，
在 `PerformanceDynamic_changjing.py` 基类中添加：

```python
from ui_tree_bridge import SafeAction

class PerformanceDynamic_changjing:
    def setup_testsuite(self):
        # ... 已有代码 ...
        self.safe = SafeAction(self.d, sn=self._sn, report_path=self.report_path)

    def _capture_step_failure(self, step_name, error_msg):
        self.safe.capture_failure(step_name, error_msg)
```

### 4. 设置环境变量

```bash
export UI_TEST_SN=<设备序列号>
```

### 5. 生成测试用例

```bash
python tools/hybrid_to_flow.py recording.json --app 快手 --pkg com.kuaishou.hmapp --outdir output/
```

### 6. Debug 流程

```bash
# 全量扫描
python tools/catch_debug.py -s <SN> --dir flows/ --skip 京东

# 单步调试
python tools/debug_perceive.py flow.json -s <SN> --start 4
```

## 补丁记录

对 current_test/PerformanceDynamic_changjing.py 的修改记录见 `patches/` 目录。
