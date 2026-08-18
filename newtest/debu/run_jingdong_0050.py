"""京东超市购物流程 v10 — 感知驱动：每步验证操作结果，错误阻断传播

核心原则：感知先于操作，操作后必须验证结果，感知到错误必须阻止传播。

原始步骤（逐字对齐）：
1、启动京东（等待5s）
2、进入京东超市：左滑频道(列表（等待2s），点击"全部频道"（等待5s），上滑找到京东超市（等待2s），点击"京东超市"（等待5s）
3、进入粮油调味页面：点击上方粮油调味（等待5s）
4、页面浏览：上滑5次，下滑6次（间隔2s）
5、将第一个商品加入购物车，返回京东购物首页：点击加号（等待2s），返回（等待2s）
6、进入结算界面：点击购物车（等待2s），点击去结算（等待2s）
7、删除购物车: 返回（等待1s），对商品左滑（等待1s），点击删除（等待1s）
8、返回应用首页
9、上滑返回桌面

v10 关键改进：
- ★ 步骤7重写：京东购物车不是iOS左滑删除！正确流程=编辑→勾选→底部删除→确认
- 编辑模式下"编辑"变为"完成"，checkbox的checked属性不变但选中生效
- 删除需要二次确认弹窗
- 删除后点击"完成"退出编辑模式
- 模块化重构：提取 cart_ops.py 和 app_ops_jd.py

泛化经验（适用于其他京东/电商App用例）：
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. 商品列表页上方是运营位，商品在下方 → 加购前必须下滑
2. "加号"按钮可能是Column/Image等非文本类型 → 搜索小型可点击节点+价格邻居
3. TabBar结构因页面不同 → 定位策略：文本→列排序→固定比例
4. "去结算"不在UI树 → 排除TabBar区域搜索底部合理尺寸按钮
5. 购物车需先勾选商品 → 检查"未选中"状态
6. cart_badge不是所有页面都有 → 多信号验证(toast>角标>跳转)
7. 金刚区直接点击比overlay可靠 → overlay作降级
8. detect_page_type：最特定页面优先检测
9. UI树中文可能乱码 → 搜索时检查¥/￥/\xa5多种编码
10. expect_any=True可能误判 → 用expect_any=False或独有marker
11. 感知到错误≠阻止错误传播 → action返回False触发recovery
12. 感知不只是读状态，还要判断"怎么到这里的" → recovery导航=流程断裂
13. 每次重跑前必须初始化设备到干净状态(clear_recent=True)
14. 京东购物车删除不是左滑→需"编辑"→勾选→底部"删除"→确认弹窗
15. UI树checked属性不可靠→但操作实际生效，需通过二次效果验证
16. 图片感知回退：UI树优先，无法一步解决时等待截图感知结果再决策
"""

import sys
import os
import time
import logging

sys.path.insert(0, os.path.dirname(__file__))

from device_ops import DeviceOps
from flow_executor import FlowExecutor, FlowStep
from perceive_tool import PerceiveTool
from ui_tree_helper.utils import hdc_shell
from app_ops_jd import launch_jingdong, recover_to_jd_home, enter_jd_supermarket, enter_category
from cart_ops import (
    enter_cart, select_cart_item, enter_edit_mode, exit_edit_mode,
    delete_selected, delete_cart_item, checkout, find_add_to_cart_btn,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("jingdong_0050")

PACKAGE_NAME = "com.jd.hm.mall"
ABILITY_NAME = "EntryAbility"
DEVICE_SN = os.environ.get('UI_TEST_SN', '')


def build_jingdong_0050_flow(ops: DeviceOps) -> FlowExecutor:
    """构建京东0050测试流程"""
    case_dir = os.path.join(os.path.dirname(__file__), "snapshots", "0050")
    os.makedirs(case_dir, exist_ok=True)
    pt = PerceiveTool(ops, screenshot_dir=case_dir)
    w, h = ops.get_screen_size()
    swipe_speed = int(h * 0.4 / 0.2)  # ≈5440px/s，还原原始swipe_time=0.2

    executor = FlowExecutor(ops)

    # ── 步骤1: 启动京东 ──
    executor.add_step(FlowStep(
        name="步骤1-启动京东",
        action=lambda: launch_jingdong(ops, pt),
        expect_markers=["首页", "我的"],
        timeout=15,
        recovery=lambda: recover_to_jd_home(ops, pt),
    ))

    # ── 步骤2: 进入京东超市 ──
    executor.add_step(FlowStep(
        name="步骤2-进入京东超市",
        action=lambda: enter_jd_supermarket(ops, pt),
        expect_markers=["粮油调味馆", "京东超市"],
        expect_any=True,
        timeout=20,
        recovery=lambda: recover_to_jd_home(ops, pt),
    ))

    # ── 步骤3: 进入粮油调味 ──
    executor.add_step(FlowStep(
        name="步骤3-粮油调味",
        action=lambda: enter_category(ops, pt, "粮油调味"),
        expect_markers=["粮油调味", "南北干货", "¥"],
        expect_any=True,
        timeout=10,
        recovery=lambda: (ops.swipe_to_back(), time.sleep(2)),
    ))

    # ── 步骤4: 页面浏览 ──
    def step4():
        """步骤4: 上滑5次+下滑6次（间隔2s）"""
        for i in range(5):
            hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.7)} {w//2} {int(h*0.3)} {swipe_speed}", timeout=10)
            time.sleep(2)
            r = pt.perceive(f"上滑_{i}")
            if r.has_popup:
                pt.dismiss_popup(r)
            if r.page_type == pt.PAGE_DESKTOP:
                logger.warning("上滑后回到桌面，停止")
                return False

        for i in range(6):
            hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.3)} {w//2} {int(h*0.7)} {swipe_speed}", timeout=10)
            time.sleep(2)
            r = pt.perceive(f"下滑_{i}")
            if r.has_popup:
                pt.dismiss_popup(r)
            if r.page_type == pt.PAGE_DESKTOP:
                logger.warning("下滑后回到桌面，停止")
                return False

        return True

    executor.add_step(FlowStep(
        name="步骤4-页面浏览",
        action=step4,
        expect_markers=["¥", "粮油调味"],
        expect_any=True,
        timeout=5,
    ))

    # ── 步骤5: 加入购物车 ──
    def step5():
        """步骤5: 点击加号 → 回首页验证cart_badge

        关键：
        - 超市页cart_badge不显示，不能在超市页验证加购
        - 加购后必须回首页（cart_badge在首页显示）来验证
        - CAPTCHA检测→返回False
        """
        r_before = pt.perceive("步骤5操作前")
        logger.info(f"操作前: page={r_before.page_type} cart_badge='{r_before.cart_badge}'")

        # 先下滑到实际商品区域
        for i in range(2):
            hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.5)} {w//2} {int(h*0.2)} {swipe_speed}", timeout=10)
            time.sleep(2)
            r = pt.perceive(f"下滑找商品_{i}")
            if r.has_popup:
                pt.dismiss_popup(r)

        # 找加号按钮（find_add_to_cart_btn已含价格附近降级逻辑）
        btn = find_add_to_cart_btn(ops, pt, y_min=int(h * 0.3), y_max=int(h * 0.85))
        if btn:
            logger.info(f"点击加号 at ({btn[0]},{btn[1]})")
            pt.coord_click(btn[0], btn[1], 2)
        else:
            logger.error("未找到加号按钮")
            return False

        # 超市页cart_badge不显示，回首页验证
        time.sleep(2)
        ops.helper.refresh(fast=True)
        r_after = pt.perceive("步骤5加购后")

        # CAPTCHA检测
        if r_after.has_popup:
            popup_texts = [n.text.strip() for n in ops.helper.result.flat_nodes.values()
                           if n.text and "验证" in n.text]
            if popup_texts:
                logger.error(f"检测到人机验证弹窗: {popup_texts}，无法自动处理，停止测试")
                return False

        # 先检查toast（超市页可能出现）
        toast_found = any(n.text and ("加入" in n.text or "已加入" in n.text)
                          for n in ops.helper.result.flat_nodes.values())

        if toast_found:
            logger.info("检测到加购toast，加购成功")
        else:
            # toast没有，回首页查看cart_badge
            logger.info("超市页无toast，回首页验证cart_badge")
            ops.swipe_to_back()
            time.sleep(2)
            r_home = pt.perceive("步骤5回首页验证")
            home_badge = r_home.cart_badge
            if home_badge and home_badge != r_before.cart_badge:
                logger.info(f"首页cart_badge变化: {r_before.cart_badge}->{home_badge}，加购成功")
            else:
                logger.warning(f"首页cart_badge未变化: before={r_before.cart_badge} after={home_badge}")
                # 可能加购按钮没点对，再回超市重试一次
                if r_home.page_type == pt.PAGE_JD_HOME:
                    # 从首页进入超市
                    coord = pt._find_text_coord("京东超市", contains=False, y_min=0, y_max=int(h*0.5))
                    if coord:
                        pt.coord_click(coord[0], coord[1], 3)
                        time.sleep(3)
                else:
                    ops.swipe_to_back()
                    time.sleep(2)

                # 重试一次加购
                for i in range(2):
                    hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.5)} {w//2} {int(h*0.2)} {swipe_speed}", timeout=10)
                    time.sleep(2)
                btn2 = find_add_to_cart_btn(ops, pt, y_min=int(h*0.3), y_max=int(h*0.85))
                if btn2:
                    logger.info(f"重试：点击加号 at ({btn2[0]},{btn2[1]})")
                    pt.coord_click(btn2[0], btn2[1], 3)
                    time.sleep(2)
                    # 再次回首页验证
                    ops.swipe_to_back()
                    time.sleep(2)
                    r_retry = pt.perceive("步骤5重试验证")
                    if r_retry.has_popup:
                        popup_texts = [n.text.strip() for n in ops.helper.result.flat_nodes.values() if n.text and "验证" in n.text]
                        if popup_texts:
                            logger.error(f"重试后遇到验证码: {popup_texts}，停止测试")
                            return False
                    if r_retry.cart_badge and r_retry.cart_badge != r_before.cart_badge:
                        logger.info(f"重试后cart_badge变化: {r_before.cart_badge}->{r_retry.cart_badge}")
                    else:
                        logger.error("重试后加购仍失败")
                        return False
                else:
                    logger.error("重试时未找到加号按钮")
                    return False

        # 确保回到超市页或首页
        r = pt.perceive("步骤5返回后")
        if r.page_type not in (pt.PAGE_JD_SUPERMARKET, pt.PAGE_JD_HOME):
            ops.swipe_to_back()
            time.sleep(2)
        logger.info(f"步骤5结束: page={r.page_type} cart_badge='{r.cart_badge}'")
        return True

    executor.add_step(FlowStep(
        name="步骤5-加入购物车",
        action=step5,
        expect_markers=["粮油调味馆", "粮油调味", "京东超市"],
        expect_any=True,
        timeout=15,
        recovery=lambda: recover_to_jd_home(ops, pt),
    ))

    # ── 步骤6: 进入结算 ──
    def step6():
        """步骤6: 进入购物车 → 全选 → 点击"去结算" → 等待结算页

        关键修复（v15）：结算栏精确定位
        - 结算栏在TabBar上方（y≈0.85h-0.91h），TabBar在y>0.91h
        - 全选=结算栏Checkbox，去结算=结算栏右侧Button
        - 全选默认可能已勾选→toggle，必须确保商品选中再点去结算
        - 结算页UI树文本极少（page=unknown），需等待+截图确认
        """
        r = pt.perceive("步骤6开始")
        if r.page_type == pt.PAGE_DESKTOP:
            logger.error("步骤6在桌面，需恢复到京东首页")
            recover_to_jd_home(ops, pt)

        if not enter_cart(ops, pt):
            pt.find_cart_tab_and_click(wait=10)
            r = pt.perceive("步骤6重试购物车")
            if r.page_type not in (pt.PAGE_CART, pt.PAGE_CHECKOUT):
                logger.error(f"重试后仍不在购物车(page={r.page_type})")
                return False

        return checkout(ops, pt)

    executor.add_step(FlowStep(
        name="步骤6-进入结算",
        action=step6,
        expect_markers=[],  # 结算页UI树不含特征文本，由checkout函数内部验证
        timeout=20,
        depends_on="步骤5-加入购物车",
        recovery=lambda: (ops.swipe_to_back(), time.sleep(2)),
    ))

    # ── 步骤7: 删除购物车 ──
    def step7():
        """步骤7: 编辑模式 → 勾选 → 底部删除 → 确认 → 退出编辑"""
        r = pt.perceive("步骤7开始")
        if r.page_type == pt.PAGE_CHECKOUT:
            ops.swipe_to_back()
            time.sleep(2)
        elif r.page_type not in (pt.PAGE_CART,):
            enter_cart(ops, pt)

        return delete_cart_item(ops, pt, item_index=0)

    executor.add_step(FlowStep(
        name="步骤7-删除购物车",
        action=step7,
        expect_markers=[],
        depends_on="步骤6-进入结算",
    ))

    # ── 步骤8: 返回首页 ──
    def step8():
        """步骤8: 返回京东首页（run_jd_test负责回桌面+杀进程）"""
        for _ in range(8):
            r = pt.perceive("返回首页")
            if r.page_type == pt.PAGE_JD_HOME:
                break
            if any("验证" in t for t in r.texts):
                logger.warning(f"发现验证码页面，尝试Back跳过: texts={r.texts[:5]}")
                ops.swipe_to_back()
                time.sleep(2)
                continue
            if r.has_popup:
                pt.dismiss_popup(r)
                continue
            ops.swipe_to_back()
            time.sleep(1)
        else:
            logger.warning("多次Back未回到首页，强制重启应用")
            recover_to_jd_home(ops, pt)

        return True

    executor.add_step(FlowStep(
        name="步骤8-返回首页",
        action=step8,
        expect_markers=["首页", "我的"],
        timeout=15,
        recovery=lambda: recover_to_jd_home(ops, pt),
    ))

    return executor


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="京东0050测试执行器")
    parser.add_argument("-s", "--sn", default=DEVICE_SN, help="设备序列号")
    args = parser.parse_args()

    from app_ops_jd import run_jd_test
    run_jd_test(build_jingdong_0050_flow, "0050", args.sn)
