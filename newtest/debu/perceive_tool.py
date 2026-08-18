"""复用感知工具 — 截图优先 + UI树辅助 + 弹窗检测

核心设计：
1. 截图感知优先：每次感知都截图，debug时可查看截图确认实际页面
2. UI树辅助：提供节点/文本信息用于坐标定位和自动化决策
3. 智能弹窗检测：检测弹窗覆盖层（而非遍历文本点击），有弹窗才关闭
4. 页面状态判断：综合截图+UI树判断当前在哪个页面，而非简单文本匹配

用法：
    from perceive_tool import PerceiveTool
    pt = PerceiveTool(ops)
    result = pt.perceive("步骤2后")
    # result.screenshot, result.texts, result.page_type, result.has_popup, ...

全量泛化经验（v9，2026-08-06，两周debug去重合并）：
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

【一、感知层】
- 截图0.5s信息全(布局+颜色+图标+弹窗)但推理慢；UI树1.7s结构化但信息有损
  → 最优：截图做主感知，UI树提供坐标/clickable用于操作
- detect_page_type最特定页面优先：checkout→cart→channel_overlay→频道页→desktop→通用首页
- UI树刷新有延迟(动画未完成→节点骤降)，操作后等1-2s再refresh
- 中文文本可能乱码："购物车"→乱码，"¥"→"\xa5"/"楼"，搜索时检查¥/￥/\xa5
- 仅靠控件树不够：京东等App大量内容不在accessibility树中，需辅以截图

【二、操作层】
- 坐标点击优先于node ID点击：uitest uiInput click x y比hmdriver2 click(nid)可靠
- 滑动距离不宜过长：原始swipe_time=0.2(40%屏幕高度)，过长会跳过控件
- 用Back键(keyEvent Back)而非左边缘滑动手势
- 桌面图标clickable=False，点击不启动App，用aa start -a EntryAbility
- App启动后可能恢复旧页面而非首页，需验证+Back恢复

【三、导航层】
- 金刚区直接点击 > overlay路径（后者加载时序/坐标偏移不稳定）
- overlay搜索频道项排除y<200的header区域；找到后直接坐标点击不刷新UI树
- TabBar结构因页面不同：首页有"购物车"文本，超市页可能无文本
  → 定位策略：文本搜索 → 等宽Stack列排序(第4列) → 固定比例(w*0.7, h*0.955)
- "去结算"常不在UI树文本中 → 搜索区域排除TabBar(y>0.94h)
- 购物车商品默认未选中 → 先点checkbox("未选中")再点"去结算"
- 分类页dump不完整(~274节点) → 用Stack节点规律导航

【四、验证层 — 最重要的元教训】
- FlowExecutor PASS ≠ 操作实际成功！marker检查通过≠操作意图达成
- 每次单次操作后必须感知验证(即使成组操作也不能批量后感知)
- 多信号验证优先级：toast > 角标 > 页面跳转，不依赖单一信号
- cart_badge在超市页不显示，不能作为唯一加购验证
- 多文本匹配必须分析位置(y坐标区分tab/内容区/导航栏)
- 错误页面及时退出，不在里面反复尝试
- 小弹窗(定位提示/Toast)直接忽略，只处理阻塞操作的弹窗

【五、异常处理】
- CAPTCHA：检测"验证"文本→Back跳过→多次失败则force-stop重启
- 删除前检查cart_badge为0则跳过
- 屏幕解锁幂等：检查屏幕已亮再按电源键

【六、加购特定经验】
- 电商商品列表页上方是运营位，商品卡片在中下部，加购前必须先下滑
- "加号"不一定是Image类型，超市是Column(65x65)→搜索30-120px可点击+价格文本
"""

import sys
import os
import io
import time
import logging
from dataclasses import dataclass, field
from typing import Optional, List, Tuple

sys.path.insert(0, os.path.dirname(__file__))

from ui_tree_helper.utils import hdc_shell
from ui_tree_helper.constants import DEFAULT_SCREEN_SIZE

logger = logging.getLogger(__name__)


@dataclass
class PerceiveResult:
    """感知结果"""
    screenshot: str = ""                # 截图路径
    node_count: int = 0                 # 节点数
    texts: List[str] = field(default_factory=list)  # 所有文本
    clickable_nodes: List[dict] = field(default_factory=list)  # 可点击节点
    sidebar_stacks: List[dict] = field(default_factory=list)   # 左侧导航Stack
    page_type: str = "unknown"          # 页面类型判定
    has_popup: bool = False             # 是否有弹窗
    popup_texts: List[str] = field(default_factory=list)  # 弹窗文本
    package: str = ""                   # 前台包名
    screen_size: Tuple[int, int] = DEFAULT_SCREEN_SIZE
    # 关键坐标信息（用于截图对应和操作验证）
    text_coords: List[dict] = field(default_factory=list)       # 文本节点坐标 [{text, x, y}, ...]
    important_nodes: List[dict] = field(default_factory=list)   # 重要可操作节点 [{type, text, x, y, w, h}, ...]
    # 购物车角标信息
    cart_badge: str = ""                # 购物车角标数字（空=无角标）


class PerceiveTool:
    """截图优先感知工具"""

    # 页面类型
    PAGE_JD_HOME = "jd_home"            # 京东首页
    PAGE_JD_SUPERMARKET = "jd_supermarket"  # 京东超市
    PAGE_CATEGORY = "category"          # 分类页（侧边栏）
    PAGE_CHANNEL_OVERLAY = "channel_overlay"  # 全部频道overlay（有"返回"按钮）
    PAGE_PRODUCT_LIST = "product_list"  # 商品列表
    PAGE_CART = "cart"                  # 购物车
    PAGE_CHECKOUT = "checkout"          # 结算页
    PAGE_DESKTOP = "desktop"            # 桌面
    PAGE_UNKNOWN = "unknown"

    # 弹窗指示文本（只在检测到这些文本时才认为有弹窗）
    POPUP_INDICATOR_TEXTS = [
        "京东超市，查收返礼",   # 京东超市欢迎弹窗
        "再看看",              # 弹窗关闭按钮
        "知道了",              # 通用弹窗
        "暂不升级",            # 升级提示
        "不再提醒",            # 提醒弹窗
        "残忍拒绝",            # 推广弹窗
        "验证一下",            # 验证码弹窗
        "快速验证",            # 验证码按钮
    ]

    # 弹窗关闭按钮（优先点击这些来关闭弹窗）
    POPUP_CLOSE_TEXTS = ["再看看", "知道了", "暂不升级", "不再提醒", "残忍拒绝", "关闭", "跳过"]

    def __init__(self, ops, screenshot_dir=None):
        self.ops = ops
        self.sn = ops.sn
        self.screenshot_dir = screenshot_dir or os.path.join(os.path.dirname(__file__), "perceive_snapshots")
        os.makedirs(self.screenshot_dir, exist_ok=True)
        self._w, self._h = 0, 0

    @property
    def screen_size(self):
        if self._w == 0:
            self._w, self._h = self.ops.get_screen_size()
        return self._w, self._h

    def perceive(self, label="") -> PerceiveResult:
        """完整感知：截图 + UI树 + 页面判断 + 弹窗检测"""
        r = PerceiveResult()
        r.screen_size = self.screen_size
        w, h = r.screen_size

        # 1. 刷新UI树
        self.ops.helper.refresh(fast=True)
        r.node_count = len(self.ops.helper.result.flat_nodes)
        r.package = self.ops.helper.result.package_name

        # 2. 截图（始终做，记忆文件 §四：截图唯一可靠）
        safe_label = label.replace("/", "_").replace("\\", "_")
        fname = f"{safe_label}_{int(time.time())}.jpeg"
        ss_path = os.path.join(self.screenshot_dir, fname)
        try:
            r.screenshot = self.ops.screenshot(ss_path)
        except Exception as e:
            logger.warning(f"截图失败: {e}")
            r.screenshot = ""

        # 3. 判断是否 XComponent（配合 AppProfile）
        from ui_tree_helper.app_profiles import is_xcomponent
        from ui_tree_helper.utils import get_foreground_package
        pkg = get_foreground_package(self.sn)
        is_xc = is_xcomponent(pkg)

        if not is_xc:
            # 非 XComponent：完整提取文本/坐标/页面类型（原逻辑）
            r.texts = [n.text.strip() for n in self.ops.helper.result.flat_nodes.values()
                        if n.text and n.text.strip()]
            r.clickable_nodes = [
                {
                    "type": n._type,
                    "text": (n.text[:20] if n.text else ""),
                    "x": n.bounds.center_x if n.bounds else 0,
                    "y": n.bounds.center_y if n.bounds else 0,
                    "w": n.bounds.width if n.bounds else 0,
                    "h": n.bounds.height if n.bounds else 0,
                }
                for n in self.ops.helper.result.flat_nodes.values()
                if n.clickable and n.bounds
            ]
            r.text_coords = [
                {"text": n.text.strip()[:30], "x": n.bounds.center_x, "y": n.bounds.center_y}
                for n in self.ops.helper.result.flat_nodes.values()
                if n.text and n.text.strip() and n.bounds
            ]
            r.important_nodes = [
                {
                    "type": n._type,
                    "text": (n.text[:25] if n.text else ""),
                    "x": n.bounds.center_x,
                    "y": n.bounds.center_y,
                    "w": n.bounds.width,
                    "h": n.bounds.height,
                    "clickable": n.clickable,
                }
                for n in self.ops.helper.result.flat_nodes.values()
                if n.bounds and n.bounds.width > 0 and n.bounds.height > 0
                and (n.clickable or n._type in ('Button', 'image', 'Tab', 'ListItem'))
            ]
            r.sidebar_stacks = [
                {"x": n.bounds.center_x, "y": n.bounds.center_y,
                 "w": n.bounds.width, "h": n.bounds.height}
                for n in self.ops.helper.result.flat_nodes.values()
                if n._type == 'Stack' and n.bounds
                and n.bounds.center_x < 300 and n.bounds.height > 100
            ]
            # 购物车角标检测
            r.cart_badge = ""
            for n in self.ops.helper.result.flat_nodes.values():
                if (n.text and n.text.strip().isdigit()
                        and n.bounds and n.bounds.center_y > h * 0.85
                        and n.bounds.width < 100 and n.bounds.height < 100):
                    r.cart_badge = n.text.strip()
                    break
            r.page_type = self._detect_page_type(r)
            r.has_popup, r.popup_texts = self._detect_popup(r)
        else:
            # XComponent：跳过文本遍历（反正为空），只留截图+节点数
            r.page_type = "xcomponent"
            r.has_popup = False

        # 打印摘要
        logger.info(f"[感知:{label}] page={r.page_type} nodes={r.node_count} "
                     f"texts={len(r.texts)} popup={r.has_popup} "
                     f"cart_badge='{r.cart_badge}' ss={r.screenshot}")
        if r.popup_texts:
            logger.info(f"  弹窗文本: {r.popup_texts}")

        return r

    def _detect_page_type(self, r: PerceiveResult) -> str:
        """综合判断页面类型

        检测顺序原则：最特定页面优先，最通用页面在后。
        关键经验（来自诊断run 2026-08-06）：
        - 京东超市页面可能只有~150节点且无"京东"文本，被误判为desktop
          → 必须在desktop前检测超市指标（粮油调味馆等）
        - "全部频道"overlay有"返回"+"全部频道"，也会被误判为desktop（86节点）
          → 必须在desktop前检测
        - 购物车底部导航有"首页""我的"文本，会被误判为jd_home
          → 必须在jd_home前检测
        - 购物车页面"去结算"可能不在UI树中，需用"未选中"+"购物车"组合判断
        """
        texts = r.texts
        nc = r.node_count
        w, h = r.screen_size

        # 1. 结算页（最特定）：有"提交订单"/"收货地址"/"确认订单"
        if any("提交订单" in t for t in texts) or any("收货地址" in t for t in texts) or any("确认订单" in t for t in texts):
            return self.PAGE_CHECKOUT

        # 1b. 结算页（降级）：京东App结算页不暴露accessibility节点，UI树只有状态栏
        #   特征：nodes>100 + texts<=8 + 无TabBar特征文本("首页"/"我的"/"购物车")
        #   这是京东App的特殊行为，结算页组件不在accessibility树中
        has_tabbar_texts = any(t in texts for t in ["首页", "我的", "购物车"])
        if nc > 100 and len(texts) <= 8 and not has_tabbar_texts:
            return self.PAGE_CHECKOUT

        # 2. 购物车（特定）：
        #   标准：有"购物车"和"去结算"
        #   降级：有"未选中"/"未勾选"+"购物车"（无"去结算"但明显在购物车）
        #   必须在京东首页前检测，因为购物车底部导航有"首页""我的"
        has_cart_text = any("购物车" in t for t in texts)
        has_checkout = any("去结算" in t for t in texts)
        has_unselected = any(t in ("未选中", "未勾选") for t in texts)
        if has_cart_text and has_checkout:
            return self.PAGE_CART
        if has_cart_text and has_unselected:
            return self.PAGE_CART

        # 3. 购物车（降级）：标题栏有"购物车"但无"去结算"/"未选中"
        #   购物车页标题栏有"购物车(X)"文本，TabBar有"首页""我的"
        #   必须在jd_home前检测，否则会被TabBar的"首页""我的"误判
        if has_cart_text:
            # 3a. 检查"购物车"是否在标题栏区域(y < 0.3h)，而非TabBar(y > 0.85h)
            cart_in_title = any(
                n.text and "购物车" in n.text and n.bounds and n.bounds.center_y < h * 0.3
                for n in self.ops.helper.result.flat_nodes.values()
            )
            if cart_in_title:
                return self.PAGE_CART
            # 3b. UI树可能不含购物车标题（京东App标题不在accessibility树中）
            # 降级信号：有"购物车"Tab文本 + cart_badge非空 + 文本数少(<30)
            # jd_home通常40+文本，cart页通常<25文本
            if r.cart_badge and len(texts) < 30:
                return self.PAGE_CART

        # 4. "全部频道"overlay（关键！必须在jd_supermarket和desktop前检测）
        #   特征：有"返回"按钮 + "全部频道"标题文字
        #   这个页面也有"京东超市"等channel文字，但不是京东超市页面！
        has_back_btn = any(t == "返回" for t in texts)
        has_channel_title = any("全部频道" in t for t in texts)
        if has_back_btn and has_channel_title:
            return self.PAGE_CHANNEL_OVERLAY

        # 4. 京东超市：必须在desktop前检测！
        #   超市页可能只有~150节点且无"京东"文本，会被desktop规则误判
        #   最可靠指标：有"粮油调味馆"tab
        if any("粮油调味馆" in t for t in texts):
            return self.PAGE_JD_SUPERMARKET
        # 京东超市页也可能只有"京东超市"在顶部tab（需排除overlay）
        jdcs_top = [t for t in texts if t == "京东超市"]
        if jdcs_top and nc < 400:
            return self.PAGE_JD_SUPERMARKET
        # 超市页还可能有"食用油"/"大米"等分类文本+TabBar
        if nc < 400 and any(t in texts for t in ["食用油", "大米", "方便速食"]) and nc > 100:
            return self.PAGE_JD_SUPERMARKET

        # 5. 桌面：节点少(200左右)，无京东特征文本
        #   注意：必须在超市/overlay检测之后！
        if nc < 250 and not any("京东" in t for t in texts):
            return self.PAGE_DESKTOP

        # 6. 分类页（侧边栏）：大量左侧Stack，文本极少
        #   分类页UI树dump不完整，只有状态栏时间文本和Stack节点
        if len(r.sidebar_stacks) >= 8 and len(texts) <= 10:
            return self.PAGE_CATEGORY

        # 7. 京东首页（通用）：有"首页"和"我的"
        #   排除了购物车/结算页/overlay后，此处"首页""我的"才可靠
        if any("首页" in t for t in texts) and any("我的" in t for t in texts):
            return self.PAGE_JD_HOME

        # 8. 商品列表：有价格符号
        if nc > 300 and any('¥' in t for t in texts):
            return self.PAGE_PRODUCT_LIST
        if any('¥' in t for t in texts) and nc > 100:
            return self.PAGE_PRODUCT_LIST

        return self.PAGE_UNKNOWN

    def _detect_popup(self, r: PerceiveResult) -> Tuple[bool, List[str]]:
        """检测是否有弹窗

        策略：只检查明确的弹窗指示文本，避免误判
        """
        found = []
        for indicator in self.POPUP_INDICATOR_TEXTS:
            if any(indicator in t for t in r.texts):
                found.append(indicator)

        return len(found) > 0, found

    def dismiss_popup(self, r: PerceiveResult = None) -> bool:
        """智能关闭弹窗

        只在检测到弹窗时才尝试关闭。
        优先点击关闭按钮，其次Back关闭。

        Returns: True=有弹窗并处理了, False=没有弹窗
        """
        if r is None:
            r = self.perceive("弹窗检测")

        if not r.has_popup:
            return False

        logger.info(f"检测到弹窗: {r.popup_texts}，尝试关闭")

        # 1. 尝试点击关闭按钮
        for close_text in self.POPUP_CLOSE_TEXTS:
            coord = self._find_text_coord(close_text)
            if coord:
                logger.info(f"点击弹窗关闭按钮'{close_text}' at ({coord[0]},{coord[1]})")
                self._coord_click(coord[0], coord[1], 2)
                return True

        # 2. Back关闭
        logger.info("未找到关闭按钮，尝试Back关闭")
        self.ops.swipe_to_back()
        time.sleep(2)
        return True

    def ensure_page(self, expected_page: str, max_attempts: int = 3) -> bool:
        """确保在指定页面，不在则尝试导航

        Args:
            expected_page: 期望的页面类型
            max_attempts: 最大尝试次数
        """
        for attempt in range(max_attempts):
            r = self.perceive(f"确保页面_{expected_page}_{attempt}")
            if r.page_type == expected_page:
                return True
            if r.has_popup:
                self.dismiss_popup(r)
                continue
            logger.warning(f"不在{expected_page}(当前={r.page_type})，尝试Back({attempt+1}/{max_attempts})")
            hdc_shell(self.sn, "uitest uiInput keyEvent Back", timeout=10)
            time.sleep(2)

        return False

    def _find_text_coord(self, text, contains=True, y_min=0, y_max=99999):
        """查找文本坐标"""
        self.ops.helper.refresh(fast=True)
        for nid, node in self.ops.helper.result.flat_nodes.items():
            if node.text and (text in node.text if contains else node.text == text):
                if node.bounds and y_min <= node.bounds.center_y <= y_max:
                    return (node.bounds.center_x, node.bounds.center_y)
        return None

    def _coord_click(self, x, y, wait=2.0):
        """坐标点击"""
        hdc_shell(self.sn, f"uitest uiInput click {x} {y}", timeout=10)
        time.sleep(wait)

    def find_and_click(self, text, contains=True, y_min=0, y_max=99999, wait=2.0) -> bool:
        """查找文本并坐标点击"""
        coord = self._find_text_coord(text, contains, y_min, y_max)
        if coord:
            logger.info(f"点击'{text}' at ({coord[0]},{coord[1]})")
            self._coord_click(coord[0], coord[1], wait)
            return True
        logger.warning(f"未找到'{text}'")
        return False

    def find_image_btn(self, y_min=0, y_max=99999):
        """查找超市商品列表中的"加号"按钮

        关键发现（2026-08-06诊断）：
        - 超市页面的"加号"是Column(65x65)类型，不是Image类型
        - 加号按钮在价格文本附近（右侧偏下）
        - 还有其他Column不是加号，必须靠"靠近价格"来筛选

        策略：
        1. 在商品区域找小型可点击节点（30-120px）
        2. 筛选附近有价格文本（¥/￥/含小数点的数字）的候选
        3. 优先选最上方的（第一个可见商品）
        """
        self.ops.helper.refresh(fast=True)
        w, h = self.screen_size

        candidates = []
        for nid, node in self.ops.helper.result.flat_nodes.items():
            if not (node.clickable and node.bounds
                    and 30 < node.bounds.width < 120 and 30 < node.bounds.height < 120
                    and y_min <= node.bounds.center_y <= y_max):
                continue
            # 检查附近是否有价格文本
            near_price = False
            for cid, cn in self.ops.helper.result.flat_nodes.items():
                if not (cn.text and cn.bounds):
                    continue
                dx = abs(cn.bounds.center_x - node.bounds.center_x)
                dy = abs(cn.bounds.center_y - node.bounds.center_y)
                if dx < 600 and dy < 200:
                    t = cn.text.strip()
                    if '¥' in t or '￥' in t or '\xa5' in t:
                        near_price = True
                        break
            if near_price:
                candidates.append((node.bounds.center_x, node.bounds.center_y))

        if candidates:
            candidates.sort(key=lambda c: c[1])  # 最上方的优先
            logger.info(f"找到加号候选: {candidates[:3]}")
            return candidates[0]

        # 降级：找任意小型可点击节点（不要求靠近价格）
        for nid, node in self.ops.helper.result.flat_nodes.items():
            if (node.clickable and node.bounds
                    and 30 < node.bounds.width < 120 and 30 < node.bounds.height < 120
                    and y_min <= node.bounds.center_y <= y_max):
                logger.info(f"降级：找到小型可点击 {node._type} at ({node.bounds.center_x},{node.bounds.center_y})")
                return (node.bounds.center_x, node.bounds.center_y)
        return None

    def verify_action(self, before: PerceiveResult, action_desc: str,
                     expected_page: str = None,
                     expect_cart_change: bool = False,
                     timeout: float = 5.0) -> dict:
        """验证操作后的状态变化

        核心功能：对比操作前后的感知结果，确认操作是否生效。

        Args:
            before: 操作前的感知结果
            action_desc: 操作描述（用于日志）
            expected_page: 期望操作后的页面类型（None=不检查）
            expect_cart_change: 是否期望购物车角标变化
            timeout: 等待超时

        Returns:
            dict: {
                'page_changed': bool, 页面是否变了
                'page_type': str, 当前页面类型
                'cart_badge_before': str, 操作前角标
                'cart_badge_after': str, 操作后角标
                'cart_changed': bool, 角标是否变化
                'ok': bool, 综合判断操作是否成功
            }
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            after = self.perceive(f"验证_{action_desc}")

            page_changed = (before.page_type != after.page_type)
            cart_changed = (before.cart_badge != after.cart_badge)

            result = {
                'page_changed': page_changed,
                'page_type': after.page_type,
                'cart_badge_before': before.cart_badge,
                'cart_badge_after': after.cart_badge,
                'cart_changed': cart_changed,
                'ok': True,
            }

            # 如果期望页面变化但还没变，继续等
            if expected_page and after.page_type != expected_page:
                if time.time() < deadline:
                    time.sleep(1)
                    continue
                else:
                    result['ok'] = False

            # 如果期望购物车变化但还没变
            if expect_cart_change and not cart_changed:
                if time.time() < deadline:
                    time.sleep(1)
                    continue
                else:
                    result['ok'] = False

            logger.info(f"验证结果[{action_desc}]: page={after.page_type} "
                        f"cart={before.cart_badge}->{after.cart_badge} ok={result['ok']}")
            return result

        return {'page_changed': False, 'page_type': 'timeout',
                'cart_badge_before': before.cart_badge, 'cart_badge_after': '',
                'cart_changed': False, 'ok': False}

    def find_cart_tab_and_click(self, wait: float = 10.0) -> bool:
        """在底部TabBar中找到购物车tab并点击

        京东App的TabBar结构（2026-08-06诊断确认）：
        - 首页/超市页TabBar均为5列: 首页/分类/消息/购物车/我的
        - 购物车固定在第4列（x ≈ w*0.7，即882/1260）
        - 首页: 购物车tab有"购物车"文本
        - 超市页: TabBar文本可能编码错误（乱码），需通过位置判断

        策略：
        1. 先找"购物车"文本（首页可靠）
        2. 找TabBar Row中的5个Stack列，取第4列（超市/首页均可靠）
        3. 降级：按固定比例 x≈0.7*w, y≈0.95*h 点击
        """
        self.ops.helper.refresh(fast=True)
        w, h = self.screen_size

        # 方法1：找"购物车"文本（首页TabBar有文本）
        for nid, node in self.ops.helper.result.flat_nodes.items():
            if node.text and "购物车" in node.text and node.bounds:
                if node.bounds.center_y > h * 0.85:
                    logger.info(f"点击'购物车' tab at ({node.bounds.center_x},{node.bounds.center_y})")
                    self._coord_click(node.bounds.center_x, node.bounds.center_y, wait)
                    return True

        # 方法2：TabBar中找5列等宽Stack（宽≈w/5），按x排序取第4列
        # 关键：只收集"合理TabBar列"——宽度在150-300之间，高度在100-300之间
        tab_columns = []
        for nid, node in self.ops.helper.result.flat_nodes.items():
            if (node.clickable and node.bounds
                    and node.bounds.center_y > h * 0.9
                    and 150 < node.bounds.width < 350
                    and 100 < node.bounds.height < 350):
                tab_columns.append((node.bounds.center_x, node.bounds.center_y))

        if len(tab_columns) >= 4:
            tab_columns.sort(key=lambda p: p[0])
            x, y = tab_columns[3]  # 第4列（购物车）
            logger.info(f"点击TabBar第4列 at ({x},{y})，共{len(tab_columns)}列")
            self._coord_click(x, y, wait)
            return True

        # 方法3：固定比例点击（降级，适用于TabBar渲染异常）
        fallback_x = int(w * 0.7)   # 882 on 1260 width
        fallback_y = int(h * 0.955)  # 比例值，适配任意分辨率（默认 1260×2720 屏约 2597）
        logger.info(f"降级：固定比例点击购物车 at ({fallback_x},{fallback_y})")
        self._coord_click(fallback_x, fallback_y, wait)
        return True

    def swipe_up(self, count=1, interval=2.0, verify_page=None):
        """上滑，每次滑后可选验证页面状态

        Args:
            count: 滑动次数
            interval: 间隔秒数
            verify_page: 如果指定，每次滑后验证是否仍在该页面，不在则停止
        """
        w, h = self.screen_size
        speed = int(h * 0.4 / 0.2)
        for i in range(count):
            hdc_shell(self.sn, f"uitest uiInput swipe {w//2} {int(h*0.7)} {w//2} {int(h*0.3)} {speed}", timeout=10)
            time.sleep(interval)
            if verify_page:
                r = self.perceive(f"滑动验证_{i}")
                if r.has_popup:
                    self.dismiss_popup(r)
                if r.page_type != verify_page:
                    logger.warning(f"滑动后页面变为{r.page_type}，停止滑动")
                    return False
        return True

    def swipe_down(self, count=1, interval=2.0, verify_page=None):
        """下滑，每次滑后可选验证页面状态"""
        w, h = self.screen_size
        speed = int(h * 0.4 / 0.2)
        for i in range(count):
            hdc_shell(self.sn, f"uitest uiInput swipe {w//2} {int(h*0.3)} {w//2} {int(h*0.7)} {speed}", timeout=10)
            time.sleep(interval)
            if verify_page:
                r = self.perceive(f"滑动验证_{i}")
                if r.has_popup:
                    self.dismiss_popup(r)
                if r.page_type != verify_page:
                    logger.warning(f"滑动后页面变为{r.page_type}，停止滑动")
                    return False
        return True

    def coord_click(self, x, y, wait=2.0):
        """坐标点击（公开接口）"""
        self._coord_click(x, y, wait)

    def find_with_fallback(self, text: str, contains: bool = True,
                           y_min: int = 0, y_max: int = 99999,
                           timeout: float = 8.0) -> Optional[Tuple[int, int]]:
        """带截图回退的查找——UI树优先，失败后等待截图感知

        策略：
        1. 先用UI树快速查找（~1.7s，结构化信息）
        2. 如果UI树找不到，等待更长时间再试（可能页面加载未完成）
        3. 最终降级：返回None，调用方应查看截图做人工/LLM判断

        适用于：UI树可能不包含目标文本（如"去结算"不在UI树中）

        Args:
            text: 目标文本
            contains: 是否模糊匹配
            y_min, y_max: y坐标范围
            timeout: 总超时
        Returns: (x, y) 或 None
        """
        deadline = time.time() + timeout
        # 第一轮：UI树快速查找
        coord = self._find_text_coord(text, contains, y_min, y_max)
        if coord:
            return coord

        # 第二轮：等待后重试（页面可能加载中）
        while time.time() < deadline:
            time.sleep(1.5)
            self.ops.helper.refresh(fast=True)
            coord = self._find_text_coord(text, contains, y_min, y_max)
            if coord:
                return coord

        # 第三轮：UI树彻底找不到——返回None，调用方需用截图判断
        logger.warning(f"UI树未找到'{text}'，需用截图感知确认")
        return None

    def print_detail(self, r: PerceiveResult):
        """打印详细感知信息（含坐标，用于截图对应）"""
        logger.info(f"页面类型: {r.page_type}  包名: {r.package}  "
                     f"节点数: {r.node_count}  文本数: {len(r.texts)}  "
                     f"弹窗: {r.has_popup} {r.popup_texts if r.has_popup else ''}  "
                     f"截图: {r.screenshot}")
        for tc in r.text_coords[:40]:
            logger.info(f"  ({tc['x']:4d},{tc['y']:4d}) {tc['text']}")
        if r.sidebar_stacks:
            for i, s in enumerate(r.sidebar_stacks[:8]):
                logger.info(f"  Stack[{i}] ({s['x']:4d},{s['y']:4d}) {s['w']}x{s['h']}")
        for n in r.important_nodes[:20]:
            click_mark = "★" if n['clickable'] else " "
            logger.info(f"  {click_mark} {n['type']:10s} ({n['x']:4d},{n['y']:4d}) "
                         f"{n['w']:3d}x{n['h']:<3d} '{n['text']}'")
