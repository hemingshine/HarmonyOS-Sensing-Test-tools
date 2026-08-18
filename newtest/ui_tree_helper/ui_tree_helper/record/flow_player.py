"""UI自动化流程回放器

从FlowDefinition加载录制流程，逐步回放，支持：
- 动作执行（通过DeviceTool / UiDriver）
- 状态验证（前后快照对比）
- 弹窗自动处理
- 智能等待策略
- 失败重试与恢复

⚠️ FlowPlayer 依赖 find_component(BY.text)，对 XComponent App（快手/拼多多）失效。
请改用 tools/debug_perceive.py（坐标优先+截图验证）。
FlowPlayer 保留仅用于非 XComponent App（京东等）。

使用方式：
    flow = FlowDefinition.from_json("demo_recordings/淘宝_20260730.json")
    player = FlowPlayer(flow, sn="FMR0223C13000649")
    result = player.play()
"""

import os
import time
import logging
import warnings
from typing import Optional, List, Dict, Any, Callable
from dataclasses import dataclass, field

warnings.warn(
    "FlowPlayer 依赖 find_component(BY.text)，对 XComponent App（快手/拼多多）失效。"
    "请改用 tools/debug_perceive.py（坐标优先+截图验证）。"
    "FlowPlayer 保留仅用于非 XComponent App（京东等）。",
    DeprecationWarning,
    stacklevel=2
)

from .models import ActionDefinition, StepDefinition, FlowDefinition
from ..utils import get_foreground_package
from ..constants import POPUP_ALLOW_TEXTS, POPUP_DENY_TEXTS

logger = logging.getLogger(__name__)


# ============ 结果数据类 ============

@dataclass
class VerifyResult:
    """验证结果"""
    passed: bool
    checks: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class StepResult:
    """单步执行结果"""
    step_index: int
    success: bool
    action_result: bool
    verify_result: Optional[VerifyResult] = None
    error: Optional[str] = None
    snapshot_path: Optional[str] = None
    retry_count: int = 0
    popup_count: int = 0


@dataclass
class PlayResult:
    """整体回放结果"""
    total_steps: int
    passed: int
    failed: int
    skipped: int
    step_results: List[StepResult] = field(default_factory=list)


# ============ 弹窗处理 ============

# 常见中文弹窗按钮（权限、广告、升级等），来自 constants.py
DEFAULT_POPUP_TEXTS = POPUP_ALLOW_TEXTS + POPUP_DENY_TEXTS


class FlowPlayer:
    """流程回放器

    从FlowDefinition加载流程，逐步执行并验证。
    使用 ui_tree_helper.DeviceTool 作为操作底层。
    """

    def __init__(self, flow: FlowDefinition, sn: str, report_path: str = None):
        self.flow = flow
        self.sn = sn
        self.report_path = report_path or f"./playback_{time.strftime('%Y%m%d_%H%M%S')}"

        self._d = None  # UiDriver, 延迟初始化
        self._tool = None  # DeviceTool, 延迟初始化
        self._max_retries = 3
        self._retry_interval = 2.0
        self._popup_texts = list(DEFAULT_POPUP_TEXTS)

    def _init_driver(self):
        """延迟初始化UiDriver和DeviceTool

        互斥说明：
        - FlowPlayer依赖uitest daemon（8012端口），与uitest uiRecord互斥
        - 如果uiRecord正在运行，需要先停止
        """
        if self._d is not None:
            return

        # 互斥检测：uiRecord运行时无法启动UiDriver
        from .process import is_uirecord_running
        if is_uirecord_running(self.sn):
            logger.warning("设备端uitest uiRecord正在运行，FlowPlayer需要先停止uiRecord")
            from .process import ProcessManager
            pm = ProcessManager(self.sn)
            pm.kill_device_uittest()
            time.sleep(1)

        try:
            from hypium import UiDriver
            import subprocess

            class _SimpleDevice:
                def __init__(self, sn):
                    self.sn = sn
                    self.device_sn = sn
                    self.converted_sn = sn
                    self._agent_mode = "hap"
                    self._uitest_version = "4.1.4.5"
                    # hypium create_atomic_driver 需要此属性
                    try:
                        from xdevice import DeviceOsType
                        self.device_os_type = DeviceOsType.default
                    except ImportError:
                        self.device_os_type = "default"
                    try:
                        from xdevice import DeviceConnectorType
                        self.usb_type = DeviceConnectorType.hdc
                    except ImportError:
                        self.usb_type = "hdc"
                    self.host = None
                    self.port = None
                    self.is_oh = True
                    self.label = "phone"
                    self.test_device_state = None

                def execute_shell_command(self, cmd, timeout=30000):
                    r = subprocess.run(f'hdc -t {self.sn} shell {cmd}',
                                       shell=True, capture_output=True, text=True, timeout=timeout)
                    return r.stdout

                def execute_connector_command(self, cmd, timeout=30000):
                    return self.execute_shell_command(cmd, timeout)

                def pull_file(self, remote, local, timeout=30000):
                    subprocess.run(f'hdc -t {self.sn} file recv {remote} {local}',
                                   shell=True, capture_output=True, text=True, timeout=timeout)

                def push_file(self, local, remote):
                    subprocess.run(f'hdc -t {self.sn} file send {local} {remote}',
                                   shell=True, capture_output=True, text=True)

                def model(self):
                    return ""

                @property
                def proxy(self):
                    return self

                @property
                def log(self):
                    import logging
                    return logging.getLogger(__name__)

            device = _SimpleDevice(self.sn)
            self._d = UiDriver(device)

            # 创建 DeviceTool 实例（替代原来的 SafeAction）
            from ui_tree_helper import DeviceTool
            snapshot_dir = os.path.join(self.report_path, "fail_snapshots") if self.report_path else "./fail_snapshots"
            self._tool = DeviceTool(serial=self.sn, snapshot_dir=snapshot_dir)

        except ImportError as e:
            raise RuntimeError(f"无法初始化UiDriver，请确认hypium已安装: {e}")

    # --- 核心回放 ---

    def play(self, step_range: tuple = None,
             on_step_complete: Callable[[int, StepResult], None] = None) -> PlayResult:
        """执行流程

        Args:
            step_range: (start, end) 执行步骤范围，None表示全部
            on_step_complete: 每步完成后的回调
        """
        self._init_driver()

        steps = self.flow.steps
        if step_range:
            start, end = step_range
            steps = steps[start - 1:end]

        play_result = PlayResult(total_steps=len(steps), passed=0, failed=0, skipped=0)
        abort = False

        for step in steps:
            if abort:
                play_result.skipped += 1
                sr = StepResult(step_index=step.index, success=False, action_result=False, error="跳过（前序步骤失败）")
                play_result.step_results.append(sr)
                if on_step_complete:
                    on_step_complete(step.index, sr)
                continue

            sr = self.play_step(step)
            play_result.step_results.append(sr)

            if sr.success:
                play_result.passed += 1
            else:
                play_result.failed += 1
                action = self.handle_failure(step, Exception(sr.error or "未知错误"))
                if action == "ABORT":
                    abort = True

            if on_step_complete:
                on_step_complete(step.index, sr)

        return play_result

    def play_step(self, step: StepDefinition) -> StepResult:
        """执行单个步骤

        流程：执行动作 → 智能等待 → 弹窗处理 → 状态验证
        """
        retry_count = 0
        last_error = None

        for attempt in range(self._max_retries):
            try:
                # 1. 执行动作
                action_ok = self.execute_action(step.action)
                if not action_ok:
                    last_error = f"动作执行失败: {step.action.action_type}"
                    retry_count += 1
                    if attempt < self._max_retries - 1:
                        time.sleep(self._retry_interval)
                        continue
                    break

                # 2. 智能等待
                self.smart_wait(step.action)

                # 3. 处理弹窗
                popup_count = self.dismiss_popups()

                # 4. 状态验证
                verify = self.verify_step(step)

                if verify.passed:
                    return StepResult(
                        step_index=step.index,
                        success=True,
                        action_result=True,
                        verify_result=verify,
                        retry_count=retry_count,
                        popup_count=popup_count,
                    )
                else:
                    last_error = f"验证失败: {verify.checks}"
                    retry_count += 1
                    if attempt < self._max_retries - 1:
                        time.sleep(self._retry_interval)
                        continue

            except Exception as e:
                last_error = str(e)
                retry_count += 1
                if attempt < self._max_retries - 1:
                    time.sleep(self._retry_interval)
                    continue

        # 所有重试都失败
        return StepResult(
            step_index=step.index,
            success=False,
            action_result=False,
            error=last_error,
            retry_count=retry_count,
        )

    # --- 动作执行 ---

    def execute_action(self, action: ActionDefinition) -> bool:
        """将ActionDefinition映射到具体的UiDriver/DeviceTool调用"""
        atype = action.action_type
        params = action.normalized_params or action.params
        target = action.target

        try:
            if atype == 'tap':
                # 坐标优先（XComponent App 友好）
                x, y = target.get('x', 0), target.get('y', 0)
                if x and y:
                    self._d.touch(target=(x, y))
                    return True
                # 降级 BY.text（仅非 XComponent App）
                by = self._build_by_selector(target)
                if by:
                    return self._tool.safe_click(text=target.get('value', ''), step=target.get('value', ''))
                return False

            elif atype == 'swipe':
                from ui_tree_helper.actions import swipe_px
                from hypium import UiParam
                direction_map = {
                    'UP': UiParam.UP, 'DOWN': UiParam.DOWN,
                    'LEFT': UiParam.LEFT, 'RIGHT': UiParam.RIGHT,
                }
                direction = direction_map.get(params.get('direction', 'UP'), UiParam.UP)
                vel = params.get('velocity_px_s', 2000)
                dist = params.get('distance_px', 1200)
                swipe_px(self._d, direction, distance=dist, velocity=vel, sn=self._sn)
                return True

            elif atype == 'input_text':
                by = self._build_by_selector(target)
                text = params.get('text', '')
                if by:
                    self._d.touch(target=by, wait_time=1)
                    self._d.input_text(by, text)
                    self._d.wait(1)
                    return True
                return False

            elif atype == 'long_press':
                by = self._build_by_selector(target)
                if by:
                    self._d.touch(target=by, mode="long", wait_time=0.1)
                    return True
                return False

            elif atype == 'double_click':
                by = self._build_by_selector(target)
                if by:
                    self._d.touch(target=by, mode="double", wait_time=0.1)
                    return True
                return False

            elif atype == 'back':
                self._d.swipe_to_back()
                return True

            elif atype == 'home':
                self._d.press_home()
                return True

            elif atype == 'launch_app' or atype == 'navigate':
                pkg = params.get('package_name', params.get('package', self.flow.package_name))
                # 优先使用hdc shell启动（hypium start_app依赖xdevice环境可能失败）
                try:
                    self._d.start_app(package_name=pkg)
                except Exception:
                    import subprocess
                    subprocess.run(f'hdc -t {self.sn} shell "aa start -a EntryAbility -b {pkg}"',
                                   shell=True, capture_output=True, text=True, timeout=10)
                time.sleep(2)
                self.dismiss_popups()
                return True

            elif atype == 'scroll_to_find':
                from ui_tree_helper.actions import scroll_and_click
                from hypium import UiParam, BY
                by = self._build_by_selector(target)
                direction_map = {
                    'UP': UiParam.UP, 'DOWN': UiParam.DOWN,
                    'LEFT': UiParam.LEFT, 'RIGHT': UiParam.RIGHT,
                }
                direction = direction_map.get(params.get('direction', 'DOWN'), UiParam.DOWN)
                if by:
                    scroll_and_click(self._d, by, direction=direction,
                                     max_swipes=params.get('max_swipes', 10))
                    return True
                return False

            else:
                logger.warning(f"未知的动作类型: {atype}")
                return False

        except Exception as e:
            logger.error(f"执行动作 {atype} 失败: {e}")
            return False

    def _build_by_selector(self, target: dict):
        """从target字典构建BY选择器"""
        if not target:
            return None
        from hypium.model import BY
        by_type = target.get('by', '')
        value = target.get('value', '')
        if by_type == 'text' and value:
            return BY.text(value)
        elif by_type == 'key' and value:
            return BY.key(value)
        return None

    # --- 状态验证 ---

    def verify_step(self, step: StepDefinition) -> VerifyResult:
        """验证当前设备状态是否符合预期"""
        rules = step.verify_rules or {}
        checks = []
        all_passed = True

        # must_appear: 指定元素必须存在
        for sel in rules.get('must_appear', []):
            by = self._build_by_selector(sel)
            found = False
            if by:
                try:
                    comp = self._d.find_component(by)
                    found = comp is not None
                except Exception:
                    pass
            checks.append({
                "rule": "must_appear",
                "selector": sel,
                "expected": "存在",
                "actual": "存在" if found else "不存在",
                "pass": found,
            })
            if not found:
                all_passed = False

        # must_disappear: 指定元素必须不存在
        for sel in rules.get('must_disappear', []):
            by = self._build_by_selector(sel)
            found = False
            if by:
                try:
                    comp = self._d.find_component(by)
                    found = comp is not None
                except Exception:
                    pass
            checks.append({
                "rule": "must_disappear",
                "selector": sel,
                "expected": "不存在",
                "actual": "存在" if found else "不存在",
                "pass": not found,
            })
            if found:
                all_passed = False

        # current_package: 前台应用包名
        expected_pkg = rules.get('current_package')
        if expected_pkg:
            actual_pkg = get_foreground_package(self.sn)
            match = expected_pkg in actual_pkg
            checks.append({
                "rule": "current_package",
                "expected": expected_pkg,
                "actual": actual_pkg,
                "pass": match,
            })
            if not match:
                all_passed = False

        return VerifyResult(passed=all_passed, checks=checks)

    # --- 弹窗处理 ---

    def dismiss_popups(self, popup_selectors: List[dict] = None) -> int:
        """自动关闭弹窗

        依次检查常见弹窗按钮，找到可点击的则点击关闭。
        返回关闭的弹窗数量。
        """
        dismissed = 0
        texts = popup_selectors or self._popup_texts

        for text in texts:
            try:
                from hypium.model import BY
                comp = self._d.find_component(BY.text(text))
                if comp:
                    self._d.touch(target=BY.text(text), wait_time=0.5)
                    dismissed += 1
                    time.sleep(0.5)
            except Exception:
                pass

        return dismissed

    # --- 智能等待 ---

    def smart_wait(self, action: ActionDefinition, timeout: float = 10) -> bool:
        """智能等待策略

        根据动作类型调整等待方式：
        - launch_app: 等待目标包名成为前台应用
        - tap: 等待1-2秒让页面加载
        - swipe: 等待0.5-1秒让滑动稳定
        - input_text: 等待0.5秒让键盘和输入框响应
        - back: 等待1秒让页面切换完成
        """
        atype = action.action_type
        params = action.normalized_params or action.params

        if atype == 'launch_app' or atype == 'navigate':
            return self._wait_for_package(params.get('package_name', params.get('package', self.flow.package_name)), timeout)

        elif atype == 'tap':
            time.sleep(1.5)
            return True

        elif atype == 'swipe':
            time.sleep(1.0)
            return True

        elif atype == 'input_text':
            time.sleep(0.5)
            return True

        elif atype in ('back', 'home'):
            time.sleep(1.0)
            return True

        elif atype == 'scroll_to_find':
            time.sleep(0.5)
            return True

        else:
            time.sleep(0.5)
            return True

    def _wait_for_package(self, package: str, timeout: float = 10) -> bool:
        """等待指定包名成为前台应用"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                actual_pkg = get_foreground_package(self.sn)
                if package in actual_pkg:
                    return True
            except Exception:
                pass
            time.sleep(0.5)
        return False

    # --- 失败处理 ---

    def handle_failure(self, step: StepDefinition, error: Exception) -> str:
        """根据失败类型决定处理策略

        Returns:
            "RETRY" | "SKIP" | "ABORT"
        """
        error_str = str(error)

        # 元素未找到：尝试滑动后重试
        if "未找到" in error_str or "not found" in error_str.lower() or "控件查找超时" in error_str:
            return "RETRY"

        # 验证失败：中止
        if "验证失败" in error_str:
            return "ABORT"

        # 其他错误：重试一次后中止
        return "ABORT"
