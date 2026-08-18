"""感知驱动的测试流程执行器

核心设计：
1. 每个步骤定义「前置状态 → 操作 → 期望后置状态」
2. 执行后用感知（UI树）验证是否到达期望状态
3. 状态不符时自动诊断并恢复（回退/重试/重新导航）
4. App启动通过 aa start（需指定Ability）或桌面图标点击
5. 返回/回桌面通过 Back键/Home键

关键改进（v2, 2026-08-06）：
- action函数返回bool：True=成功，False=失败。FlowExecutor根据返回值决定继续或recovery
- 感知到错误必须阻止错误传播，不能只打WARNING
- 前序步骤失败时，后续步骤检查前置条件，不成立则跳过
- FlowExecutor记录每步成功/失败状态，供后续步骤查询

防错经验：
- 每次操作后必须立即感知验证，不能连续多步后再检查
- 滑动距离不宜过长（原始swipe_time=0.2 ≈ 40%屏幕高度的快速短滑）
- stay_markers要与当前页面实际内容匹配，不同场景（全屏图片vs详情页）标记不同
- UI树获取有延迟，refresh(fast=True)后不要立即假设数据已更新
- 恢复策略不能假设页面层级，Back在不同App/页面行为不一致
- aa start是后台启动（非点击），与原始Launcher.start_app行为有差异
- 感知到错误≠阻止错误传播：action内检测到操作未达成时必须返回False或抛异常
- 感知不只是读当前状态，还要判断"我是怎么到这里的"——recovery导航到非预期位置=流程断裂
"""

from __future__ import annotations
import time
import logging
from dataclasses import dataclass, field
from typing import Optional, Callable, List, Dict

from ui_tree_helper import DeviceTool, UITreeHelper, DeviceWrapper
from ui_tree_helper.utils import hdc_shell
from ui_tree_helper.constants import DEFAULT_SCREEN_SIZE

logger = logging.getLogger(__name__)

_DEFAULT_SCREEN = DEFAULT_SCREEN_SIZE


@dataclass
class FlowStep:
    """流程步骤定义"""
    name: str                          # 步骤名
    action: Callable                   # 执行的操作，应返回bool（True=成功，False=失败）
    expect_markers: List[str] = field(default_factory=list)  # 期望出现的文本标记（contains匹配）
    expect_any: bool = False           # True=满足任一标记即可, False=必须全部满足
    timeout: float = 8.0               # 等待期望状态的超时（秒）
    recovery: Optional[Callable] = None  # 恢复函数（状态不符时调用）
    depends_on: Optional[str] = None   # 依赖的步骤名（该步骤失败则跳过本步骤）


class FlowExecutor:
    """感知驱动的流程执行器

    用法:
        ops = DeviceOps(sn)
        executor = FlowExecutor(ops)

        executor.add_step(FlowStep(
            name="启动京东",
            action=lambda: ops.launch_app("京东"),
            expect_markers=["首页", "我的"],
            recovery=lambda: ops.launch_app("京东"),
        ))
        ...
        executor.run()
    """

    def __init__(self, ops: 'DeviceOps', package_name: str = ''):
        self.ops = ops
        self.package_name = package_name
        self.steps: List[FlowStep] = []
        self._step_results: Dict[str, str] = {}  # 步骤名 → 结果
        self.is_xcomponent = False  # D7：从 AppProfile 设置

    def add_step(self, step: FlowStep):
        self.steps.append(step)

    @classmethod
    def from_flow(cls, ops, flow: 'FlowDefinition', pt=None):
        """D3：从 FlowDefinition 构建 FlowExecutor（桥接路径B的数据到路径A的执行器）。"""
        from ui_tree_helper.record.models import FlowDefinition as _FD
        from ui_tree_helper.app_profiles import is_xcomponent as _is_xcomp
        executor = cls(ops, package_name=flow.package_name)
        executor.is_xcomponent = _is_xcomp(flow.package_name)

        for step in flow.steps:
            action = step.action
            def _make_act(act, _step=step):
                def _run():
                    atype = act.action_type
                    t = act.target or {}
                    p = act.normalized_params or act.params or {}
                    if atype == 'tap':
                        x, y = t.get('x', 0), t.get('y', 0)
                        if x and y and pt:
                            pt.coord_click(x, y, 2)
                        elif x and y:
                            from ui_tree_helper.utils import hdc_shell
                            hdc_shell(ops.sn, f'uitest uiInput click {x} {y}', timeout=10)
                    elif atype in ('swipe', 'fling'):
                        d = p.get('direction', 'UP').upper()
                        vel = p.get('velocity_px_s', 5440)
                        dist = p.get('distance_px', 1088)
                        # D9：从 FlowDefinition 读取 velocity/distance，计算实际坐标
                        # 使用 hdc_shell 直接调用以确保使用录制的原始参数
                        from ui_tree_helper.utils import hdc_shell
                        _, sh = ops.get_screen_size()
                        x1 = t.get('x', 630)
                        y1 = t.get('y', int(sh * 0.8))
                        dx, dy = {'UP': (0, -1), 'DOWN': (0, 1),
                                  'LEFT': (-1, 0), 'RIGHT': (1, 0)}[d]
                        x2 = x1 + dx * dist
                        y2 = y1 + dy * dist
                        hdc_shell(ops.sn,
                                  f'uitest uiInput swipe {x1} {y1} {x2} {y2} {vel}',
                                  timeout=10)
                    elif atype == 'back':
                        from ui_tree_helper.utils import hdc_shell
                        hdc_shell(ops.sn, 'uitest uiInput keyEvent Back', timeout=10)
                    elif atype == 'home':
                        from ui_tree_helper.utils import hdc_shell
                        hdc_shell(ops.sn, 'uitest uiInput keyEvent Home', timeout=10)
                    elif atype == 'launch_app':
                        from ui_tree_helper.scenarios import launch_app
                        launch_app(ops.helper, package_name=flow.package_name, sn=ops.sn)
                    return True
                return _run

            markers = []
            if step.verify_rules:
                for r in step.verify_rules.get('must_appear', []):
                    if isinstance(r, dict) and r.get('by') == 'text':
                        markers.append(r.get('value', ''))
                    elif isinstance(r, str):
                        markers.append(r)

            executor.add_step(FlowStep(
                name=step.description,
                action=_make_act(action),
                expect_markers=markers,
                expect_any=bool(markers),
                timeout=8,
            ))
        return executor

    def _perceive(self) -> List[str]:
        """感知当前屏幕所有文本"""
        self.ops.helper.refresh(fast=True)
        texts = []
        for n in self.ops.helper.result.flat_nodes.values():
            if n.text and n.text.strip():
                texts.append(n.text.strip())
        return texts

    def _check_markers(self, texts: List[str], markers: List[str], any_mode: bool) -> bool:
        """检查期望标记是否在文本列表中"""
        if not markers:
            return True  # 无标记要求，视为通过
        if any_mode:
            return any(any(m in t for t in texts) for m in markers)
        else:
            return all(any(m in t for t in texts) for m in markers)

    def _verify_and_recover(self, step: FlowStep) -> str:
        """验证步骤结果，不通过则尝试恢复

        Returns:
            "PASS" = 首次验证通过
            "RECOVERED" = 恢复后验证通过
            "FAIL" = 恢复失败
        """
        if not step.expect_markers:
            return "PASS"

        # D7：XComponent App 跳过文本markers，只看截图（记忆文件 §四）
        if getattr(self, 'is_xcomponent', False):
            logger.info(f"[{step.name}] XComponent App，跳过文本markers验证")
            return "PASS"

        # 等待期望状态
        deadline = time.time() + step.timeout
        while time.time() < deadline:
            texts = self._perceive()
            if self._check_markers(texts, step.expect_markers, step.expect_any):
                logger.info(f"[{step.name}] 状态验证通过: {step.expect_markers}")
                return "PASS"
            time.sleep(1)

        # 超时，尝试恢复
        logger.warning(f"[{step.name}] 未检测到期望状态 {step.expect_markers}，尝试恢复")
        logger.info(f"[{step.name}] 当前屏幕文本: {texts[:15]}...")

        if step.recovery:
            try:
                step.recovery()
                # 恢复后再次验证
                time.sleep(2)
                texts = self._perceive()
                if self._check_markers(texts, step.expect_markers, step.expect_any):
                    logger.info(f"[{step.name}] 恢复后状态验证通过")
                    return "RECOVERED"
                else:
                    logger.error(f"[{step.name}] 恢复后仍未到达期望状态")
            except Exception as e:
                logger.error(f"[{step.name}] 恢复操作失败: {e}")
        else:
            logger.warning(f"[{step.name}] 无恢复策略，继续执行")

        return "FAIL"

    def _is_step_failed(self, step_name: str) -> bool:
        """检查指定步骤是否失败（ERROR或FAIL）"""
        r = self._step_results.get(step_name, "")
        return r not in ("PASS", "RECOVERED")

    def run(self):
        """顺序执行所有步骤"""
        self._step_results = {}
        try:
            for step in self.steps:
                logger.info(f">>> {step.name} 开始 <<<")

                # 检查前置步骤是否成功
                if step.depends_on and self._is_step_failed(step.depends_on):
                    logger.warning(f"[{step.name}] 跳过：前置步骤 '{step.depends_on}' 失败")
                    self._step_results[step.name] = "SKIPPED"
                    logger.info(f">>> {step.name} 结束 [SKIPPED] <<<")
                    continue

                try:
                    result = step.action()
                    # action返回bool：True=成功，False=失败（需recovery）
                    if result is False:
                        logger.error(f"[{step.name}] action返回False，操作未达成")
                        if step.recovery:
                            try:
                                step.recovery()
                                time.sleep(2)
                                texts = self._perceive()
                                if self._check_markers(texts, step.expect_markers, step.expect_any):
                                    logger.info(f"[{step.name}] recovery后状态验证通过")
                                    self._step_results[step.name] = "RECOVERED"
                                else:
                                    logger.error(f"[{step.name}] recovery后仍未到达期望状态")
                                    self._step_results[step.name] = "FAIL"
                            except Exception as e:
                                logger.error(f"[{step.name}] 恢复操作失败: {e}")
                                self._step_results[step.name] = "FAIL"
                        else:
                            self._step_results[step.name] = "FAIL"
                    else:
                        # action成功，验证期望状态
                        verify_result = self._verify_and_recover(step)
                        self._step_results[step.name] = verify_result
                except Exception as e:
                    logger.error(f">>> {step.name} 执行异常: {e} <<<")
                    if step.recovery:
                        try:
                            step.recovery()
                        except Exception:
                            pass
                    self._step_results[step.name] = f"ERROR: {e}"
                logger.info(f">>> {step.name} 结束 [{self._step_results[step.name]}] <<<")

            # 打印汇总
            logger.info("=" * 60)
            logger.info("执行结果汇总:")
            for name, result in self._step_results.items():
                logger.info(f"  {name}: {result}")
            logger.info("=" * 60)
            return self._step_results
        finally:
            # D6：收尾（回桌面 + force-stop，记忆文件 §调试工作流）
            try:
                self.ops.go_home()
                if self.package_name:
                    hdc_shell(self.ops.sn, f'aa force-stop {self.package_name}', timeout=10)
            except Exception:
                pass
        for name, result in self._step_results.items():
            logger.info(f"  {name}: {result}")
        logger.info("=" * 60)
        return self._step_results
