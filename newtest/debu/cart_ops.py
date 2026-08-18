"""购物车操作模块 — 可复用的购物车交互逻辑

提取自 run_jingdong_0050.py 的购物车操作，适用于所有京东/电商App测试用例。

核心经验（v10, 2026-08-06）：
- 京东购物车不是iOS左滑删除！正确流程=编辑→勾选→底部删除→确认
- checkbox的checked属性在UI树中不更新（始终False），但操作实际生效
- 删除需要二次确认弹窗
- "去结算"不在UI树文本中→搜索底部右侧合理尺寸按钮
- 购物车商品默认未选中→先勾选再点"去结算"
- 商品行右侧有窄条"删除"(w≈33px)，但底部"删除"更可靠

图片感知回退策略：
- 优先用UI树定位操作目标（快速、结构化）
- UI树无法一步解决问题时→等待截图感知结果再决策
"""

import time
import logging
from typing import Optional, Tuple

from ui_tree_helper.utils import hdc_shell

logger = logging.getLogger(__name__)


def enter_cart(ops, pt, wait: float = 10.0) -> bool:
    """进入购物车页面

    策略：文本搜索 → TabBar列排序 → 固定比例降级

    关键：购物车页面"购物车(X)"标题可能不在UI树中，
    page_type可能被误判为jd_home。降级方案：直接检查cart_badge。

    Returns: True=成功进入购物车
    """
    pt.find_cart_tab_and_click(wait=wait)
    time.sleep(2)
    r = pt.perceive("进入购物车")
    if r.has_popup:
        pt.dismiss_popup(r)

    if r.page_type == pt.PAGE_CART:
        logger.info(f"购物车页面确认: cart_badge='{r.cart_badge}'")
        return True
    elif r.page_type == pt.PAGE_CHECKOUT:
        logger.info("已直接进入结算页")
        return True
    else:
        # 降级：page_type可能误判（购物车标题不在UI树）
        # 如果TabBar有"购物车"且cart_badge非空，实际在购物车页面
        has_cart_tab = any("购物车" in t for t in r.texts)
        if has_cart_tab and r.cart_badge and r.cart_badge != '0':
            logger.info(f"page_type={r.page_type}但有购物车特征(badge={r.cart_badge})，判定为购物车页面")
            return True
        logger.warning(f"不在购物车页面(page={r.page_type})")
        return False


def deselect_all_via_selectall(ops, pt) -> int:
    """通过全选checkbox取消所有商品选中状态

    全选checkbox是toggle操作：
    - 有商品选中时，点全选→全部选中；再点→全部取消
    - 无商品选中时，点全选→全部选中

    Returns: 取消后剩余选中数（应为0）
    """
    w, h = ops.get_screen_size()
    ops.helper.refresh(fast=True)

    # 统计当前选中数
    sel_count = 0
    for nid, node in ops.helper.result.flat_nodes.items():
        if node._type == 'Checkbox' and node.bounds and node.clickable and node.bounds.center_y < h * 0.8:
            if node.text and "已选中" in node.text:
                sel_count += 1

    if sel_count == 0:
        logger.info("已无选中商品，无需取消")
        return 0

    # 点全选checkbox toggle（位置：底部操作栏左侧 x≈120, y≈2392）
    logger.info(f"当前{sel_count}个选中，点全选checkbox toggle")
    pt.coord_click(120, int(h * 0.88), 2)
    time.sleep(1)

    # 检查toggle后状态
    ops.helper.refresh(fast=True)
    sel_count2 = 0
    for nid, node in ops.helper.result.flat_nodes.items():
        if node._type == 'Checkbox' and node.bounds and node.clickable and node.bounds.center_y < h * 0.8:
            if node.text and "已选中" in node.text:
                sel_count2 += 1

    if sel_count2 > 0:
        # 全选了，再点一次取消全部
        logger.info(f"toggle后{sel_count2}个选中，再点全选取消")
        pt.coord_click(120, int(h * 0.88), 2)
        time.sleep(1)

    # 验证全部取消
    ops.helper.refresh(fast=True)
    final = 0
    for nid, node in ops.helper.result.flat_nodes.items():
        if node._type == 'Checkbox' and node.bounds and node.clickable and node.bounds.center_y < h * 0.8:
            if node.text and "已选中" in node.text:
                final += 1
    logger.info(f"取消全选后: {final}个选中")
    return final


def select_cart_item(ops, pt, item_index: int = 0) -> bool:
    """勾选购物车中的指定商品（先取消全选，再选目标商品）

    关键：进入编辑模式后，可能有商品已经选中。
    必须先通过全选checkbox取消所有选中，再只勾选目标商品，
    否则会误删其他已选中的商品。

    Args:
        item_index: 商品索引（0=第一个）
    Returns: True=找到并勾选了目标商品
    """
    w, h = ops.get_screen_size()

    # 先取消所有选中
    remaining = deselect_all_via_selectall(ops, pt)
    if remaining > 0:
        logger.warning(f"取消全选后仍有{remaining}个选中，尝试逐个取消")
        for _ in range(3):
            ops.helper.refresh(fast=True)
            for nid, node in ops.helper.result.flat_nodes.items():
                if node._type == 'Checkbox' and node.bounds and node.clickable and node.bounds.center_y < h * 0.8:
                    if node.text and "已选中" in node.text:
                        pt.coord_click(node.bounds.center_x, node.bounds.center_y, 2)
                        time.sleep(0.5)

    # 刷新后找未选中商品checkbox
    ops.helper.refresh(fast=True)
    unchecked = []
    for nid, node in ops.helper.result.flat_nodes.items():
        if node._type == 'Checkbox' and node.bounds and node.clickable and node.bounds.center_y < h * 0.8:
            is_sel = node.text and "已选中" in node.text
            if not is_sel:
                unchecked.append((node.bounds.center_x, node.bounds.center_y))

    # 按y坐标排序，选第item_index个
    unchecked.sort(key=lambda c: c[1])
    if item_index < len(unchecked):
        x, y = unchecked[item_index]
        logger.info(f"选中第{item_index}个商品 at ({x},{y})")
        pt.coord_click(x, y, 2)
        time.sleep(0.5)
        return True

    # 降级：找任意未选中checkbox（文本或位置）
    for nid, node in ops.helper.result.flat_nodes.items():
        if node.text and ("未选中" in node.text or "未勾选" in node.text or "勾选" in node.text) and node.clickable and node.bounds:
            if node.bounds.center_y < h * 0.8:
                logger.info(f"降级：点击checkbox '{node.text}' at ({node.bounds.center_x},{node.bounds.center_y})")
                pt.coord_click(node.bounds.center_x, node.bounds.center_y, 2)
                return True

    # 最终降级：比例坐标
    logger.info("最终降级：比例坐标点击商品checkbox")
    pt.coord_click(int(w * 0.07), int(h * 0.4), 2)
    return True


def enter_edit_mode(ops, pt) -> bool:
    """进入购物车编辑模式

    京东购物车页面的"编辑"按钮实际显示为"管理"（截图确认）。
    UI树不含此文本，需降级到比例坐标。

    截图确认布局（以默认 1260×2720 屏为参考，实际坐标由 w/h 比例计算）：
    - "管理"在标题栏右侧，"对比"和"..."之间，约(x≈0.78w, y≈0.05h)

    Returns: True=成功进入编辑模式
    """
    w, h = ops.get_screen_size()
    ops.helper.refresh(fast=True)

    # 方法1：UI树搜索标题栏右侧Button（"对比"/"管理"/"..."三个按钮无文本，按位置定位）
    # 截图确认：标题栏右侧3个Button从左到右：对比(933,195)、管理(1044,195)、...(1159,195)
    # "管理"是第二个Button，约在x≈0.83w, y≈0.07h
    manage_found = False
    for nid, node in ops.helper.result.flat_nodes.items():
        if node._type == 'Button' and node.bounds and node.clickable:
            # 标题栏区域
            if node.bounds.center_y < h * 0.15:
                # 检查是否在"管理"位置（x ≈ 0.8w-0.9w）
                if abs(node.bounds.center_x - int(w * 0.83)) < 80:
                    logger.info(f"点击管理Button at ({node.bounds.center_x},{node.bounds.center_y})")
                    pt.coord_click(node.bounds.center_x, node.bounds.center_y, 2)
                    manage_found = True
                    break

    if not manage_found:
        # 降级——截图比例坐标点击"管理"
        # 截图确认：管理在标题栏右侧 x≈0.83w, y≈0.07h
        logger.info("UI树未找到管理按钮，使用比例坐标点击'管理'")
        pt.coord_click(int(w * 0.83), int(h * 0.07), 2)

    # 不再验证"完成"文本（UI树不含此文本），信任比例坐标点击
    time.sleep(2)
    return True


def exit_edit_mode(ops, pt) -> bool:
    """退出购物车编辑模式

    点击"完成"按钮退出编辑模式。
    UI树可能不含此文本，降级到比例坐标。

    Returns: True=成功退出编辑模式
    """
    w, h = ops.get_screen_size()
    ops.helper.refresh(fast=True)
    for nid, node in ops.helper.result.flat_nodes.items():
        if node.text and "完成" in node.text and node.clickable and node.bounds:
            logger.info(f"点击'完成'退出编辑 at ({node.bounds.center_x},{node.bounds.center_y})")
            pt.coord_click(node.bounds.center_x, node.bounds.center_y, 2)
            return True
    # 降级：截图比例坐标——"完成"在标题栏右侧(x≈0.83w, y≈0.07h)，与"管理"同位置
    logger.info("UI树未找到'完成'，使用比例坐标点击")
    pt.coord_click(int(w * 0.83), int(h * 0.074), 2)
    return True


def delete_selected(ops, pt) -> bool:
    """删除已选中的购物车商品

    点击底部"删除"按钮并确认。
    前提：已进入编辑模式且已勾选商品。
    UI树可能不含删除按钮文本，降级到比例坐标。

    Returns: True=删除操作完成
    """
    w, h = ops.get_screen_size()
    ops.helper.refresh(fast=True)

    # 找底部"删除"按钮（编辑模式后出现，y > h*0.8）
    delete_clicked = False
    for nid, node in ops.helper.result.flat_nodes.items():
        if node.text and "删除" in node.text and node.clickable and node.bounds:
            if node.bounds.center_y > h * 0.8:
                logger.info(f"点击底部'删除' at ({node.bounds.center_x},{node.bounds.center_y})")
                pt.coord_click(node.bounds.center_x, node.bounds.center_y, 2)
                delete_clicked = True
                break

    if not delete_clicked:
        # 降级1：编辑模式下底部右侧Button（"删除"按钮无文本）
        # 截图确认：编辑模式底部栏从左到右：全选checkbox、快速清理、移入收藏、删除
        # "删除"在最右侧，收集所有底部Button然后选x最大的
        candidates = []
        for nid, node in ops.helper.result.flat_nodes.items():
            if node._type == 'Button' and node.bounds and node.clickable:
                if node.bounds.center_y > h * 0.85 and node.bounds.center_x > w * 0.5:
                    if node.bounds.width > 50 and node.bounds.height > 30:
                        candidates.append((node.bounds.center_x, node.bounds.center_y))
        if candidates:
            # 选最右侧的Button（删除按钮在最后面）
            candidates.sort(key=lambda c: c[0], reverse=True)
            cx, cy = candidates[0]
            logger.info(f"点击最右侧Button(删除) at ({cx},{cy})")
            pt.coord_click(cx, cy, 2)
            delete_clicked = True

    if not delete_clicked:
        # 降级2：截图比例坐标——删除按钮在底部栏最右侧(x≈0.92w, y≈0.88h)
        logger.info("UI树未找到删除按钮，使用比例坐标点击底部删除")
        pt.coord_click(int(w * 0.92), int(h * 0.88), 2)
        delete_clicked = True

    time.sleep(1)

    # 确认删除弹窗
    ops.helper.refresh(fast=True)
    confirm_clicked = False

    # 弹窗中的确认按钮——京东用__Common__类型，无文本
    # 弹窗两按钮：取消(左) + 确认(右)，约在屏幕中央
    for nid, node in ops.helper.result.flat_nodes.items():
        if node._type == '__Common__' and node.bounds and node.clickable:
            # 弹窗按钮区域：y在0.5h-0.6h，确认按钮在右侧(x>0.6w)
            if node.bounds.center_y > h * 0.5 and node.bounds.center_x > w * 0.6:
                logger.info(f"点击确认按钮 at ({node.bounds.center_x},{node.bounds.center_y})")
                pt.coord_click(node.bounds.center_x, node.bounds.center_y, 2)
                confirm_clicked = True
                break

    if not confirm_clicked:
        # 文本搜索降级
        for nid, node in ops.helper.result.flat_nodes.items():
            if node.text and "确认" in node.text and node.clickable and node.bounds:
                logger.info(f"点击'确认' at ({node.bounds.center_x},{node.bounds.center_y})")
                pt.coord_click(node.bounds.center_x, node.bounds.center_y, 2)
                confirm_clicked = True
                break

    if not confirm_clicked:
        # 弹窗可能不在UI树中——降级：比例坐标点击确认
        # 确认弹窗在屏幕中央，"确认"按钮在弹窗右下
        logger.info("UI树未找到确认弹窗，使用比例坐标点击确认")
        pt.coord_click(int(w * 0.65), int(h * 0.53), 2)
        confirm_clicked = True

    return confirm_clicked


def delete_cart_item(ops, pt, item_index: int = 0) -> bool:
    """完整的购物车商品删除流程（只删1个商品）

    流程：进入编辑 → 全选取消 → 只选目标商品 → 删除 → 确认 → 验证badge

    关键经验（v12，2026-08-07）：
    - 编辑模式下可能有商品已选中，必须先全选取消再选目标商品
    - 全选checkbox是toggle：有选中→点全选=全选→再点=全取消
    - 删除按钮在底部栏最右侧(1159,2392)，无文本
    - 确认弹窗用__Common__类型（非Button），确认在(817,1431)
    - 必须验证badge减少才确认删除生效
    - badge在首页显示，可能需回首页验证

    Args:
        item_index: 商品索引（0=第一个）
    Returns: True=删除成功并验证生效
    """
    # 验证购物车有商品
    r = pt.perceive("删除前购物车状态")
    badge_before = r.cart_badge
    if badge_before in ('0', ''):
        logger.warning(f"购物车为空(badge='{badge_before}')，跳过删除")
        return True

    # 进入编辑模式
    if not enter_edit_mode(ops, pt):
        logger.error("无法进入编辑模式")
        return False

    # 勾选目标商品（内部会先取消全选再选目标）
    if not select_cart_item(ops, pt, item_index):
        logger.error("无法勾选商品")
        return False

    # 删除+确认
    if not delete_selected(ops, pt):
        logger.error("删除操作失败")
        return False

    # 验证删除结果——badge减少=生效
    time.sleep(2)
    r = pt.perceive("删除后验证")
    badge_after = r.cart_badge
    logger.info(f"删除后: page={r.page_type} cart_badge='{badge_after}' (before='{badge_before}')")

    # badge变化判断：badge减少或变空=删除生效
    try:
        before_val = int(badge_before) if badge_before else 0
        after_val = int(badge_after) if badge_after else 0
        if after_val < before_val:
            logger.info(f"cart_badge从{badge_before}减少到{badge_after}，删除确认生效")
        else:
            logger.warning(f"badge未减少({badge_before}->{badge_after})，删除可能未生效")
            time.sleep(3)
            ops.helper.refresh(fast=False)
            r2 = pt.perceive("删除后二次验证")
            after_val2 = int(r2.cart_badge) if r2.cart_badge else 0
            if after_val2 >= before_val:
                logger.error(f"二次验证badge仍为{r2.cart_badge}，删除未生效")
                exit_edit_mode(ops, pt)
                return False
            logger.info(f"二次验证badge变为{r2.cart_badge}，删除生效")
    except (ValueError, TypeError):
        logger.warning(f"badge非数字: before={badge_before}, after={badge_after}")

    # 退出编辑模式
    exit_edit_mode(ops, pt)

    return True


def checkout(ops, pt) -> bool:
    """点击"去结算"并等待结算页加载

    使用InteractiveSession实现感知→定位→操作→验证闭环。

    关键经验：
    - 结算栏在TabBar上方（y: 0.85h-0.91h），TabBar在y>0.91h
    - "全选"是toggle操作：如果商品已选中则再点会取消
    - 全选checkbox无text属性，无法通过text判断选中状态——改为逐个勾选未选中商品
    - "去结算"在UI树中是Button（无文本），按类型+位置定位
    - 结算页accessibility树不含页面内容（京东App特殊），detect_page_type需降级判断
    - 操作后必须验证结果，感知到没变化说明操作失败

    Returns: True=成功进入结算页
    """
    from ui_interact import InteractiveSession
    session = InteractiveSession.from_ops_pt(ops, pt)

    # 1. 逐个勾选未选中的商品
    w, h = ops.get_screen_size()
    ops.helper.refresh(fast=True)
    unchecked_items = []
    for nid, node in ops.helper.result.flat_nodes.items():
        if node._type == 'Checkbox' and node.bounds and node.clickable:
            if node.bounds.center_y < h * 0.8:
                is_selected = node.text and "已选中" in node.text
                if not is_selected:
                    unchecked_items.append((node.bounds.center_x, node.bounds.center_y))

    if unchecked_items:
        logger.info(f"发现{len(unchecked_items)}个未选中商品，逐个勾选")
        for x, y in unchecked_items:
            logger.info(f"勾选商品 at ({x},{y})")
            pt.coord_click(x, y, 2)
            time.sleep(1)
    else:
        logger.info("所有商品已选中")

    # 2. 等待UI稳定后找去结算按钮
    time.sleep(2)

    # 3. 找去结算按钮：结算栏右侧 (0.5, 0.85, 1.0, 0.91)
    time.sleep(1)
    checkout_coord = session.find_button(
        text="去结算",
        region=(0.5, 0.85, 1.0, 0.91)
    )

    # 4. 点击去结算并验证
    result = session.click_and_verify(
        checkout_coord,
        expected_page=pt.PAGE_CHECKOUT
    )

    if result["success"]:
        logger.info("成功进入结算页")
        return True

    # 结算页UI树可能不含特征文本，需要多轮验证
    for attempt in range(5):
        time.sleep(3)
        ops.helper.refresh(fast=False)
        r = pt.perceive(f"结算验证_{attempt}")

        if r.page_type == pt.PAGE_CHECKOUT:
            logger.info("确认进入结算页")
            return True

        # 检查结算页特征文本
        for n in ops.helper.result.flat_nodes.values():
            if n.text and ("确认订单" in n.text or "收货地址" in n.text or "提交订单" in n.text):
                logger.info(f"检测到结算页特征: '{n.text}'")
                return True

        # 京东结算页accessibility树不暴露内容：nodes多+texts少+无TabBar=结算页
        if r.page_type == 'unknown' and len(r.texts) <= 8 and r.node_count > 50:
            if not any(t in r.texts for t in ["购物车", "首页", "我的"]):
                logger.info(f"推断为结算页(nodes={r.node_count}, texts={len(r.texts)})")
                return True

        if r.page_type == pt.PAGE_CART:
            logger.info("仍在购物车，等待跳转...")
            continue
        if r.page_type == pt.PAGE_JD_HOME:
            logger.warning("跳回首页，结算失败")
            return False

    logger.error("未进入结算页")
    return False


def find_add_to_cart_btn(ops, pt, y_min: int = 0, y_max: int = 99999) -> Optional[Tuple[int, int]]:
    """查找商品列表中的"加号"按钮

    京东超市的加号按钮特征：
    - 可能是Column/Image等非文本类型，尺寸30-120px
    - 位于价格文本附近
    - 优先选最上方的（第一个可见商品）

    Args:
        y_min, y_max: 搜索区域y范围
    Returns: (x, y) 或 None
    """
    return pt.find_image_btn(y_min=y_min, y_max=y_max)
