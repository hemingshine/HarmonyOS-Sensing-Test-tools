# Patches for current_test Migration

迁移到新电脑后，current_test会被替换为原始版本，以下补丁需要重新应用。

## 1. PerformanceDynamic_changjing.py 补丁

文件路径: `perfModel\ResourceUsageCase\offload\changjing\PerformanceDynamic_changjing.py`

### 修改1: 添加 _safe_action 属性初始化
在 `__init__` 方法中添加：
```python
# 安全操作助手（延迟初始化，首次访问时创建）
self._safe_action = None
```

### 修改2: step_method装饰器中添加失败快照
在 `step_method` 的 `step_func` 中，`func(self, *args, **kwargs)` 的 try 块内添加：
```python
except Exception as e:
    # 步骤失败时自动捕获快照
    self._capture_step_failure(case_step, str(e))
    raise
```

### 修改3: 添加 safe 属性和 _capture_step_failure 方法
在类中添加：
```python
@property
def safe(self):
    """安全操作助手（带失败快照），首次访问时初始化"""
    if self._safe_action is None:
        from aw.common.ui_tree_bridge import SafeAction
        self._safe_action = SafeAction(
            self.d, sn=self.d.sn, report_path=self.report_path
        )
    return self._safe_action

def _capture_step_failure(self, step_name, error_msg):
    """步骤失败时捕获UI快照（可选，不影响主流程）"""
    try:
        from ui_tree_helper import DeviceTool
        if not hasattr(self, '_ui_tool') or self._ui_tool is None:
            from aw.common.ui_tree_bridge import create_device_tool
            self._ui_tool = create_device_tool(
                self.d.sn, self.report_path
            )
        if self._ui_tool:
            self._ui_tool.refresh()
            self._ui_tool.capture_snapshot(
                error_message=error_msg,
                step_info=f"{self.TAG}.{step_name}"
            )
    except ImportError:
        pass
    except Exception:
        pass
```

### 修改4: 安装 ui_tree_bridge.py
将 `ui-test-generate/bridge/ui_tree_bridge.py` 复制到 `current_test/aw/common/ui_tree_bridge.py`

---

## 2. XComponent App 测试用例补丁

快手等XComponent App的测试用例中，所有 `BY.text()`/`BY.type()`/`BY.key()` 无效，需替换为坐标touch。

### PerformanceDynamic_Kuaishou_0010.py
- `self.safe.click(By.text("首页"), step="浏览快手视频内容")` → `self.d.touch((126, 2612))`
- 删除 `from hypium.model import By` 导入

### PerformanceDynamic_Kuaishou_0020.py
- `self.d.touch(BY.text('首页'), wait_time=2)` → `self.d.touch((126, 2612), wait_time=2)`
- `self.d.touch(BY.text('商城'), wait_time=2)` → `self.d.touch((378, 2612), wait_time=2)`
- `self.d.touch(BY.text('关注'), wait_time=2)` → `self.d.touch((380, 200), wait_time=2)`
- `self.d.touch(BY.text('精选'), wait_time=3)` → `self.d.touch((630, 200), wait_time=3)`
- `self.d.touch(BY.text('消息'), wait_time=1)` → `self.d.touch((882, 2612), wait_time=1)`
- `self.d.touch(BY.text('互动消息'), wait_time=1)` → `self.d.touch((630, 400), wait_time=1)`

### PerformanceDynamic_Kuaishou_0030.py
- `self.d.touch(BY.text('我'), wait_time=2)` → `self.d.touch((1134, 2612), wait_time=2)`
- `self.d.touch(BY.text('关注'), wait_time=2)` → `self.d.touch((380, 700), wait_time=2)`
- `self.d.touch(BY.text('胡锡进'), wait_time=2)` → `self.d.touch((630, 900), wait_time=2)`

### PerformanceDynamic_Kuaishou_0040.py
- `self.d.touch(BY.text('我'), wait_time=2)` → `self.d.touch((1134, 2612), wait_time=2)`
- `self.d.touch(BY.text('收藏'), wait_time=2)` → `self.d.touch((630, 700), wait_time=2)`
- `self.d.touch(BY.type('GridItem'), wait_time=2)` → `self.d.touch((320, 900), wait_time=2)`
- `x, y = self.d.get_component_pos(BY.text('分享'))` + `self.d.touch((x, y - 591), ...)` → `self.d.touch((920, 1050), wait_time=2)`
- `self.d.touch((0.38, 0.94), wait_time=2)` → `self.d.touch((479, 2557), wait_time=2)` (保持不变，相对坐标可用)
- `self.d.input_text(BY.key('comment_input_area'), '大好河山')` → `subprocess.run(f'hdc -t {self.d.sn} shell "uitest uiInput inputText 大好河山"', shell=True, capture_output=True, timeout=10)`
- `self.d.touch(BY.text('发送'), wait_time=2)` → `self.d.touch((1130, 2557), wait_time=2)`
- 添加 `import subprocess`

---

## 3. 坐标说明（基于1260x2720屏幕）

快手App布局：
- 底部导航栏: 首页(126,2612) / 精选(378,2612) / +(630,2580) / 消息(882,2612) / 我(1134,2612)
- 视频右侧按钮: 评论(920,1050) / 赞(990,1050) / 收藏(990,1170) / 分享(990,1290)
- 顶部区域: 搜索图标(1160,130) / 三横线菜单(80,130) / 直播榜(630,200)
- 个人页内tab: 关注(380,700) / 收藏(630,700) / 粉丝(630,700)
