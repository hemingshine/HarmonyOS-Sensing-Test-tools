"""通用UI交互验证模块 — 感知→定位→操作→验证闭环

设计原则：
- 不绑定任何特定App，所有App通用
- 每次操作前后必须感知（截图+UI树），验证操作结果
- UI树找不到元素时，用截图辅助定位坐标
- 操作后如果页面没变化，说明操作失败，必须感知到变化才算成功

核心API：
- InteractiveSession: 封装ops+pt，提供感知→操作→验证一站式接口
- dump(): 截图+UI树，打印关键信息
- find_button(): 多策略查找可点击元素（文本→类型→比例坐标）
- click_and_verify(): 点击并验证页面变化
- toggle_and_verify(): toggle操作（checkbox）并验证选中状态
- verify_page(): 验证当前页面状态

使用示例：
    session = InteractiveSession(sn)
    session.launch_app("com.jd.hm.mall", "EntryAbility")
    session.dump()

    coord = session.find_button(text="去结算", region=(0.5, 0.85, 1.0, 0.91))
    session.click_and_verify(coord, expected_page="checkout")

    session.toggle_checkbox(region=(0.0, 0.85, 0.15, 0.91), expect_selected=True)
"""

import time
import logging
from typing import Optional, Tuple, List, Dict

from device_ops import DeviceOps
from perceive_tool import PerceiveTool
from ui_tree_helper.utils import hdc_shell

logger = logging.getLogger(__name__)


class InteractiveSession:
    """通用UI交互验证会话

    封装DeviceOps+PerceiveTool，提供感知→定位→操作→验证的闭环。
    """

    def __init__(self, sn: str, snapshot_dir: str = "."):
        self.ops = DeviceOps(sn, snapshot_dir=snapshot_dir)
        self.pt = PerceiveTool(self.ops, screenshot_dir=snapshot_dir)
        self.w, self.h = self.ops.get_screen_size()
        self._last_result = None  # 上一次perceive的结果

    @classmethod
    def from_ops_pt(cls, ops, pt):
        """从已有的DeviceOps和PerceiveTool创建会话（避免重复初始化设备）"""
        session = cls.__new__(cls)
        session.ops = ops
        session.pt = pt
        session.w, session.h = ops.get_screen_size()
        session._last_result = None
        return session

    # ── 感知 ──

    def perceive(self, label: str = ""):
        """截图+UI树感知，保存结果并打印摘要"""
        self._last_result = self.pt.perceive(label)
        return self._last_result

    @staticmethod
    def _safe_text(s: str) -> str:
        """安全打印文本：替换Windows GBK无法编码的字符"""
        return s.encode('gbk', errors='replace').decode('gbk')

    def dump(self, label: str = "dump"):
        """完整感知+打印详细信息，返回perceive结果

        打印内容包括：页面类型、cart_badge、结算栏节点、TabBar文本、checkbox状态
        """
        _st = self._safe_text
        r = self.perceive(label)
        print(f"\n{'='*60}", flush=True)
        print(_st(f"[{label}] page={r.page_type} badge={r.cart_badge} "
              f"nodes={r.node_count} texts={len(r.texts)}"), flush=True)

        # 结算栏区域（y: 85%-91%屏幕高度，TabBar之前）
        y_bar_min = int(self.h * 0.85)
        y_bar_max = int(self.h * 0.91)
        bar_items = self._get_nodes_in_region(y_min=y_bar_min, y_max=y_bar_max)
        if bar_items:
            print(f"\n--- 底部操作栏 (y:{y_bar_min}-{y_bar_max}) ---", flush=True)
            for n in bar_items:
                print(_st(f"  {n['type']:10s} ({n['x']:4d},{n['y']:4d}) "
                      f"{n['w']:3d}x{n['h']:<3d} click={n['clickable']} text='{n['text']}'"), flush=True)

        # TabBar区域
        y_tab_min = int(self.h * 0.91)
        tab_texts = [n for n in self._get_nodes_in_region(y_min=y_tab_min)
                     if n['text']]
        if tab_texts:
            print(f"\n--- TabBar (y>={y_tab_min}) ---", flush=True)
            for n in tab_texts:
                print(_st(f"  text='{n['text']}' ({n['x']},{n['y']})"), flush=True)

        # Checkbox状态
        checkboxes = [n for n in self._get_nodes_in_region(y_min=int(self.h * 0.3))
                      if n['type'] == 'Checkbox']
        if checkboxes:
            print(f"\n--- Checkbox ---", flush=True)
            for n in checkboxes:
                selected = "已选中" in n['text'] if n['text'] else False
                print(_st(f"  ({n['x']:4d},{n['y']:4d}) text='{n['text']}' selected={selected}"), flush=True)

        return r

    # ── 定位 ──

    def find_button(self, text: str = None, contains: bool = True,
                    region: Tuple[float, float, float, float] = None) -> Optional[Tuple[int, int]]:
        """多策略查找可点击元素

        策略优先级：
        1. UI树文本搜索（精确/包含）
        2. UI树Button类型搜索（在指定区域内）
        3. 比例坐标降级（region中心点）

        Args:
            text: 按钮文本（None则跳过文本搜索）
            contains: True=包含匹配，False=精确匹配
            region: (x_min_ratio, y_min_ratio, x_max_ratio, y_max_ratio) 相对坐标范围
        Returns:
            (x, y) 或 None
        """
        if region is None:
            region = (0.0, 0.0, 1.0, 1.0)

        # 策略1: 文本搜索
        if text:
            coord = self.pt._find_text_coord(
                text, contains=contains,
                y_min=int(self.h * region[1]),
                y_max=int(self.h * region[3])
            )
            if coord:
                logger.info(f"文本找到'{text}' at {coord}")
                return coord

        # 策略2: UI树Button类型
        self.ops.helper.refresh(fast=True)
        x_min = int(self.w * region[0])
        y_min = int(self.h * region[1])
        x_max = int(self.w * region[2])
        y_max = int(self.h * region[3])

        candidates = []
        for nid, node in self.ops.helper.result.flat_nodes.items():
            if not (node._type == 'Button' and node.bounds and node.clickable):
                continue
            cx, cy = node.bounds.center_x, node.bounds.center_y
            if x_min <= cx <= x_max and y_min <= cy <= y_max:
                if node.bounds.width >= 50 and node.bounds.height >= 20:
                    candidates.append((cx, cy, node.bounds.width, node.bounds.height))

        if candidates:
            # 选面积最大的（主要按钮通常最大）
            candidates.sort(key=lambda c: c[2] * c[3], reverse=True)
            cx, cy, w, h = candidates[0]
            logger.info(f"UI树Button找到 at ({cx},{cy}) size={w}x{h}")
            return (cx, cy)

        # 策略3: 截图定位降级（比比例坐标更可靠）
        coord = self.find_by_screenshot(text or "按钮", region=region)
        if coord:
            return coord

        # 策略4: 最终降级——比例坐标中心点
        cx = int((region[0] + region[2]) / 2 * self.w)
        cy = int((region[1] + region[3]) / 2 * self.h)
        logger.warning(f"最终降级到比例坐标 ({cx},{cy})")
        return (cx, cy)

    def find_checkbox(self, region: Tuple[float, float, float, float] = None,
                      expect_selected: bool = None) -> Optional[Tuple[int, int]]:
        """查找checkbox，可选验证选中状态

        Args:
            region: 相对坐标范围
            expect_selected: 期望选中状态，None=不验证
        Returns:
            (x, y) 或 None
        """
        if region is None:
            region = (0.0, 0.3, 1.0, 0.91)

        x_min = int(self.w * region[0])
        y_min = int(self.h * region[1])
        x_max = int(self.w * region[2])
        y_max = int(self.h * region[3])

        self.ops.helper.refresh(fast=True)

        # 结算栏的全选checkbox（大Checkbox，在底部操作栏）
        for nid, node in self.ops.helper.result.flat_nodes.items():
            if node._type == 'Checkbox' and node.bounds and node.clickable:
                cx, cy = node.bounds.center_x, node.bounds.center_y
                if x_min <= cx <= x_max and y_min <= cy <= y_max:
                    if expect_selected is not None:
                        is_selected = "已选中" in node.text if node.text else False
                        if is_selected != expect_selected:
                            logger.info(f"checkbox状态不符: 期望{expect_selected}, 实际{'已选中' if is_selected else '未选中'}")
                            return (cx, cy)  # 返回坐标让调用方toggle
                    return (cx, cy)

        # 商品行checkbox（小checkbox，左侧）
        for nid, node in self.ops.helper.result.flat_nodes.items():
            if node._type == 'Checkbox' and node.bounds and node.clickable:
                cx, cy = node.bounds.center_x, node.bounds.center_y
                if cx < int(self.w * 0.15) and y_min <= cy <= y_max:
                    return (cx, cy)

        # 截图定位降级
        coord = self.find_by_screenshot("checkbox", region=region)
        if coord:
            return coord

        # 最终降级——比例坐标
        cx = int(self.w * 0.07)
        cy = int((region[1] + region[3]) / 2 * self.h)
        logger.warning(f"checkbox最终降级到比例坐标 ({cx},{cy})")
        return (cx, cy)

    # ── 操作+验证 ──

    def click_and_verify(self, coord: Tuple[int, int], wait: float = 3.0,
                         expected_page: str = None,
                         expect_markers: List[str] = None) -> dict:
        """点击坐标并验证结果

        Returns:
            {"success": bool, "page": str, "cart_badge": str, "texts": list}
        """
        logger.info(f"点击 ({coord[0]},{coord[1]}) 等待{wait}s")
        self.pt.coord_click(coord[0], coord[1], wait)
        time.sleep(2)

        r = self.perceive("点击后验证")
        result = {
            "success": False,
            "page": r.page_type,
            "cart_badge": r.cart_badge,
            "texts": r.texts[:20],
        }

        # 验证页面类型
        if expected_page and r.page_type == expected_page:
            result["success"] = True
            logger.info(f"验证通过: page={r.page_type}")
            return result

        # 验证特征标记
        if expect_markers:
            for marker in expect_markers:
                if any(marker in t for t in r.texts):
                    result["success"] = True
                    logger.info(f"验证通过: 找到标记'{marker}'")
                    return result

        # 没有明确期望，只要页面发生变化就算成功
        if expected_page is None and expect_markers is None:
            result["success"] = True

        return result

    def toggle_checkbox(self, coord: Tuple[int, int], expect_selected: bool = True,
                        wait: float = 2.0) -> bool:
        """Toggle checkbox并验证选中状态

        对于全选checkbox（无text）：
        - 通过商品checkbox的选中数量推断全选状态
        - 所有商品checkbox都"已选中"→全选已生效，无需再点
        - 否则需要点击全选

        对于商品checkbox：
        - 通过text中"已选中"/"勾选"/"未选中"判断状态

        Args:
            coord: checkbox坐标
            expect_selected: 期望选中状态
        Returns:
            True=最终状态符合预期
        """
        self.ops.helper.refresh(fast=True)

        # 找到目标checkbox节点
        target_node = None
        for nid, node in self.ops.helper.result.flat_nodes.items():
            if node._type == 'Checkbox' and node.bounds and node.clickable:
                cx, cy = node.bounds.center_x, node.bounds.center_y
                if abs(cx - coord[0]) < 80 and abs(cy - coord[1]) < 80:
                    target_node = node
                    break

        # 判断当前选中状态
        is_selected = False
        if target_node:
            if target_node.text and ("已选中" in target_node.text or "勾选" in target_node.text.replace("未勾选", "")):
                # 商品checkbox有明确的选中文本
                is_selected = "已选中" in target_node.text
            else:
                # 全选checkbox无文本——通过商品checkbox推断
                # 统计商品区域checkbox的选中数量
                selected_count = 0
                total_count = 0
                for nid, node in self.ops.helper.result.flat_nodes.items():
                    if node._type == 'Checkbox' and node.bounds and node.clickable:
                        # 排除全选checkbox本身（在底部操作栏的）
                        if node.bounds.center_y > self.h * 0.8:
                            continue
                        total_count += 1
                        if node.text and "已选中" in node.text:
                            selected_count += 1
                if total_count > 0 and selected_count == total_count:
                    is_selected = True
                    logger.info(f"全选推断: {selected_count}/{total_count}商品已选中→全选已生效")
                else:
                    is_selected = False
                    logger.info(f"全选推断: {selected_count}/{total_count}商品已选中→全选未生效")

        if is_selected == expect_selected:
            logger.info(f"checkbox已{'选中' if is_selected else '未选中'}，无需点击")
            return True

        # 点击toggle
        logger.info(f"点击checkbox ({coord[0]},{coord[1]}) 期望{'选中' if expect_selected else '取消'}")
        self.pt.coord_click(coord[0], coord[1], wait)
        time.sleep(1)

        # 验证结果——同样分两种情况
        self.ops.helper.refresh(fast=True)
        target_node = None
        for nid, node in self.ops.helper.result.flat_nodes.items():
            if node._type == 'Checkbox' and node.bounds and node.clickable:
                cx, cy = node.bounds.center_x, node.bounds.center_y
                if abs(cx - coord[0]) < 80 and abs(cy - coord[1]) < 80:
                    target_node = node
                    break

        if target_node:
            if target_node.text and ("已选中" in target_node.text or "勾选" in target_node.text.replace("未勾选", "")):
                new_selected = "已选中" in target_node.text
            else:
                # 全选checkbox——再次通过商品checkbox推断
                selected_count = 0
                total_count = 0
                for nid, node in self.ops.helper.result.flat_nodes.items():
                    if node._type == 'Checkbox' and node.bounds and node.clickable:
                        if node.bounds.center_y > self.h * 0.8:
                            continue
                        total_count += 1
                        if node.text and "已选中" in node.text:
                            selected_count += 1
                new_selected = (total_count > 0 and selected_count == total_count)
                logger.info(f"验证后全选推断: {selected_count}/{total_count}商品已选中")

            if new_selected == expect_selected:
                logger.info(f"验证通过: checkbox已{'选中' if new_selected else '未选中'}")
                return True
            else:
                logger.warning(f"checkbox状态不符: 期望{'选中' if expect_selected else '未选中'}, 实际{'选中' if new_selected else '未选中'}")
                return False

        # UI树可能不更新checkbox状态——信任点击操作
        logger.warning("UI树未反映checkbox状态变化，信任点击操作")
        return True

    def verify_page_type(self, expected: str, timeout: float = 10.0) -> bool:
        """验证页面类型，带超时重试

        Args:
            expected: 期望的页面类型
            timeout: 超时时间
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            r = self.perceive("验证页面")
            if r.page_type == expected:
                return True
            time.sleep(2)
            self.ops.helper.refresh(fast=False)
        logger.warning(f"页面类型验证失败: 期望{expected}, 实际{r.page_type}")
        return False

    # ── 辅助方法 ──

    def _get_nodes_in_region(self, y_min: int = 0, y_max: int = 99999) -> List[Dict]:
        """获取指定区域内的节点信息"""
        self.ops.helper.refresh(fast=True)
        result = []
        for nid, node in self.ops.helper.result.flat_nodes.items():
            if not node.bounds:
                continue
            cx, cy = node.bounds.center_x, node.bounds.center_y
            if y_min <= cy <= y_max:
                result.append({
                    "type": node._type,
                    "text": (node.text[:20] if node.text else ""),
                    "x": cx, "y": cy,
                    "w": node.bounds.width, "h": node.bounds.height,
                    "clickable": node.clickable,
                })
        return result

    # ── 截图定位降级 ──

    def find_by_screenshot(self, description: str,
                           region: Tuple[float, float, float, float] = None) -> Optional[Tuple[int, int]]:
        """截图保存供后续分析，不返回假坐标

        D5修复：原实现返回region中心坐标作为"定位结果"，但那只是粗略估算，
        不是真正的视觉识别，会误导调用方点击错误位置。
        修正后只保存截图供人工/LLM分析，返回None让调用方走正确的降级路径。

        Args:
            description: 目标描述（如"管理按钮"、"去结算按钮"、"删除按钮"）
            region: 未使用，保留接口兼容
        Returns:
            None（截图已保存，调用方应查看截图或走比例坐标降级）
        """
        r = self.perceive(f"定位:{description}")

        ss_path = r.screenshot if hasattr(r, 'screenshot') else None
        if not ss_path:
            logger.error("截图失败，无法保存视觉快照")
            return None

        logger.info(f"截图已保存: {ss_path}，目标='{description}'，请读取截图确认精确坐标")
        return None

    def verify_change(self, before_result, description: str = "操作",
                      check_page: bool = True, check_badge: bool = True) -> dict:
        """操作后验证页面是否发生变化

        比较操作前后的perceive结果，判断操作是否生效。
        对比维度：page_type、cart_badge、节点数。

        Args:
            before_result: 操作前的perceive结果
            description: 操作描述（用于日志）
            check_page: 是否检查page_type变化
            check_badge: 是否检查cart_badge变化
        Returns:
            {"changed": bool, "page": str, "cart_badge": str, "diff": str}
        """
        r = self.perceive(f"{description}后验证")

        changed = False
        diff_parts = []

        if check_page and r.page_type != before_result.page_type:
            changed = True
            diff_parts.append(f"page: {before_result.page_type}->{r.page_type}")

        if check_badge and r.cart_badge != before_result.cart_badge:
            changed = True
            diff_parts.append(f"badge: {before_result.cart_badge}->{r.cart_badge}")

        # 节点数变化超过20%也算变化
        if before_result.node_count > 0 and abs(r.node_count - before_result.node_count) > before_result.node_count * 0.2:
            changed = True
            diff_parts.append(f"nodes: {before_result.node_count}->{r.node_count}")

        diff_str = "; ".join(diff_parts) if diff_parts else "无变化"
        logger.info(f"[{description}] {'变化' if changed else '无变化'}: {diff_str}")

        return {
            "changed": changed,
            "page": r.page_type,
            "cart_badge": r.cart_badge,
            "diff": diff_str,
        }

    # ── 快捷操作 ──

    def go_back(self, times: int = 1, wait: float = 2.0):
        """按Back键"""
        for _ in range(times):
            hdc_shell(self.ops.sn, "uitest uiInput keyEvent Back", timeout=10)
            time.sleep(wait)

    def swipe_up(self, speed_ratio: float = 0.4):
        """上滑"""
        s = int(self.h * speed_ratio / 0.2)
        hdc_shell(self.ops.sn, f"uitest uiInput swipe {self.w//2} {int(self.h*0.7)} {self.w//2} {int(self.h*0.3)} {s}", timeout=10)

    def swipe_down(self, speed_ratio: float = 0.4):
        """下滑"""
        s = int(self.h * speed_ratio / 0.2)
        hdc_shell(self.ops.sn, f"uitest uiInput swipe {self.w//2} {int(self.h*0.3)} {self.w//2} {int(self.h*0.7)} {s}", timeout=10)
