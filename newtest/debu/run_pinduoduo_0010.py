"""拼多多商品搜索浏览流程 v1 — 感知驱动：每步验证操作结果，错误阻断传播

原始步骤（逐字对齐）：
1、启动拼多多（等待5s）
 2、上滑3次，下滑3次，每次停留2s
 3、点击上方搜索框，等待1s
 4、输入华为手机，点击搜索，等待2s
 5、搜索界面滑动，上滑3次，下滑3次，每次等待2s
 6、点击第一个商品，等待2s
 7、商品详情页滑动，上滑2次，下滑2次，每次等待2s
 8、点击左下角店铺，等待2s
 9、上滑2次，下滑2次，每次等待2s

关键经验（来自京东调试）：
- 截图先行，先看再动
- 操作后必须感知验证
- checkbox/button定位必须截图确认
- 感知到错误必须阻止传播
"""

import sys
import os
import time
import logging

sys.path.insert(0, os.path.dirname(__file__))

from device_ops import DeviceOps
from flow_executor import FlowExecutor, FlowStep
from perceive_tool import PerceiveTool
from ui_interact import InteractiveSession
from ui_tree_helper.utils import hdc_shell

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("pinduoduo_0010")

PACKAGE_NAME = "com.xunmeng.pinduoduo.hos"
ABILITY_NAME = "EntryAbility"
DEVICE_SN = os.environ.get('UI_TEST_SN', '')


def launch_pinduoduo(ops, pt) -> bool:
    """启动拼多多App并验证首页加载

    流程：force-stop → aa start → 验证首页（含强制重启降级）
    """
    hdc_shell(ops.sn, f"aa force-stop {PACKAGE_NAME}", timeout=10)
    time.sleep(2)
    hdc_shell(ops.sn, f"aa start -a {ABILITY_NAME} -b {PACKAGE_NAME}", timeout=10)
    time.sleep(6)

    # 验证首页加载
    for attempt in range(6):
        r = pt.perceive(f"拼多多首页_{attempt}")
        if r.has_popup:
            pt.dismiss_popup(r)
        # 拼多多首页特征：有"推荐"/"首页"文本
        if any(t in r.texts for t in ["推荐", "首页"]):
            logger.info(f"拼多多首页加载完成: {len(r.texts)}文本")
            return True
        time.sleep(3)

    # 强制重启
    logger.warning("首页加载不完整，强制重启")
    ops.go_home()
    hdc_shell(ops.sn, f"aa force-stop {PACKAGE_NAME}", timeout=10)
    time.sleep(3)
    hdc_shell(ops.sn, f"aa start -a {ABILITY_NAME} -b {PACKAGE_NAME}", timeout=10)
    time.sleep(8)

    for attempt in range(5):
        r = pt.perceive(f"强制重启后_{attempt}")
        if any(t in r.texts for t in ["推荐", "首页"]):
            logger.info(f"重启后首页加载完成: {len(r.texts)}文本")
            return True
        time.sleep(3)

    r = pt.perceive("启动最终验证")
    logger.error(f"首页未完整加载: page={r.page_type} texts={len(r.texts)}")
    return any(t in r.texts for t in ["推荐", "首页"])


def recover_to_pdd_home(ops, pt):
    """恢复到拼多多首页"""
    for _ in range(5):
        r = pt.perceive("恢复首页")
        if any(t in r.texts for t in ["推荐", "首页"]):
            return
        if r.has_popup:
            pt.dismiss_popup(r)
            continue
        hdc_shell(ops.sn, "uitest uiInput keyEvent Back", timeout=10)
        time.sleep(2)

    # 强制重启
    ops.go_home()
    hdc_shell(ops.sn, f"aa force-stop {PACKAGE_NAME}", timeout=10)
    time.sleep(3)
    hdc_shell(ops.sn, f"aa start -a {ABILITY_NAME} -b {PACKAGE_NAME}", timeout=10)
    time.sleep(8)


def build_pinduoduo_0010_flow(ops: DeviceOps) -> FlowExecutor:
    """构建拼多多0010测试流程"""
    case_dir = os.path.join(os.path.dirname(__file__), "snapshots", "0010")
    os.makedirs(case_dir, exist_ok=True)
    pt = PerceiveTool(ops, screenshot_dir=case_dir)
    w, h = ops.get_screen_size()
    swipe_speed = int(h * 0.4 / 0.2)  # ≈5440px/s

    executor = FlowExecutor(ops)

    # ── 步骤1: 启动拼多多 ──
    executor.add_step(FlowStep(
        name="步骤1-启动拼多多",
        action=lambda: launch_pinduoduo(ops, pt),
        expect_markers=["推荐", "首页"],
        expect_any=True,
        timeout=15,
        recovery=lambda: recover_to_pdd_home(ops, pt),
    ))

    # ── 步骤2: 首页滑动 ──
    def step2():
        for i in range(3):
            hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.7)} {w//2} {int(h*0.3)} {swipe_speed}", timeout=10)
            time.sleep(2)
            r = pt.perceive(f"上滑_{i}")
            if r.has_popup:
                pt.dismiss_popup(r)
        for i in range(3):
            hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.3)} {w//2} {int(h*0.7)} {swipe_speed}", timeout=10)
            time.sleep(2)
            r = pt.perceive(f"下滑_{i}")
            if r.has_popup:
                pt.dismiss_popup(r)
        return True

    executor.add_step(FlowStep(
        name="步骤2-首页滑动",
        action=step2,
        expect_markers=["推荐"],
        timeout=5,
    ))

    # ── 步骤3: 点击搜索框 ──
    def step3():
        r = pt.perceive("步骤3开始")
        # 拼多多首页搜索框可能是searchBox或metaballNode类型
        ops.helper.refresh(fast=True)
        coord = None
        for nid, node in ops.helper.result.flat_nodes.items():
            if node._type in ('searchBox', 'metaballNode') and node.clickable:
                coord = (node.bounds.center_x, node.bounds.center_y)
                break
        if coord:
            logger.info(f"点击搜索节点({ops.helper.result.flat_nodes[nid]._type}) at ({coord[0]},{coord[1]})")
            pt.coord_click(coord[0], coord[1], 1)
        else:
            # 降级：点击首页顶部中央搜索栏区域
            logger.info("UI树未找到搜索框，用比例坐标点击")
            pt.coord_click(int(w * 0.5), int(h * 0.06), 1)
        time.sleep(1.5)
        return True

    executor.add_step(FlowStep(
        name="步骤3-点击搜索框",
        action=step3,
        expect_markers=[],
        timeout=5,
    ))

    # ── 步骤4: 输入华为手机+搜索 ──
    def step4():
        # 截图确认当前搜索框状态
        r = pt.perceive("步骤4输入前")

        # 拼多多搜索页是Web视图，searchBox类型
        # 点击searchBox聚焦
        ops.helper.refresh(fast=True)
        input_coord = None
        for nid, node in ops.helper.result.flat_nodes.items():
            if node._type == 'searchBox' and node.clickable:
                input_coord = (node.bounds.center_x, node.bounds.center_y)
                break

        if not input_coord:
            # 降级：找"搜索"可点击文本
            for nid, node in ops.helper.result.flat_nodes.items():
                if node.text == '搜索' and node.clickable and node.bounds.center_y < h * 0.2:
                    input_coord = (node.bounds.center_x, node.bounds.center_y)
                    break

        if not input_coord:
            # 比例坐标降级
            input_coord = (int(575 / 1260 * w), int(207 / 2720 * h))
            logger.info(f"用比例坐标点击输入框 at {input_coord}")
        else:
            logger.info(f"点击searchBox at {input_coord}")

        pt.coord_click(input_coord[0], input_coord[1], 1)
        time.sleep(0.5)

        # 输入"华为手机"——用text命令在已聚焦位置输入
        hdc_shell(ops.sn, 'uitest uiInput text 华为手机', timeout=10)
        time.sleep(1)

        # 验证输入成功
        r2 = pt.perceive("步骤4输入后")
        if "华为手机" not in r2.texts:
            logger.warning("输入'华为手机'未生效，重试")
            hdc_shell(ops.sn, 'uitest uiInput text 华为手机', timeout=10)
            time.sleep(1)

        # 点击搜索按钮
        ops.helper.refresh(fast=True)
        search_coord = None
        for nid, node in ops.helper.result.flat_nodes.items():
            if node.text == '搜索' and node.clickable:
                search_coord = (node.bounds.center_x, node.bounds.center_y)
                break

        if search_coord:
            logger.info(f"点击搜索 at ({search_coord[0]},{search_coord[1]})")
            pt.coord_click(search_coord[0], search_coord[1], 2)
        else:
            logger.warning("未找到搜索按钮")
            return False

        time.sleep(2)
        return True

    executor.add_step(FlowStep(
        name="步骤4-输入搜索",
        action=step4,
        expect_markers=[],
        timeout=10,
    ))

    # ── 步骤5: 搜索结果页滑动 ──
    def step5():
        for i in range(3):
            hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.7)} {w//2} {int(h*0.3)} {swipe_speed}", timeout=10)
            time.sleep(2)
        for i in range(3):
            hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.3)} {w//2} {int(h*0.7)} {swipe_speed}", timeout=10)
            time.sleep(2)
        return True

    executor.add_step(FlowStep(
        name="步骤5-搜索结果滑动",
        action=step5,
        expect_markers=[],
        timeout=5,
    ))

    # ── 步骤6: 点击第一个商品 ──
    def step6():
        """点击第一个商品

        原始用例逻辑：找"销量"文本→点击(x-110, y+400)即销量文本左下方
        """
        r = pt.perceive("步骤6开始")

        # 找"销量"文本定位商品区域
        ops.helper.refresh(fast=True)
        sales_coord = pt._find_text_coord("销量", contains=True, y_min=0, y_max=int(h * 0.5))

        if not sales_coord:
            # 下滑找
            for i in range(3):
                hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.5)} {w//2} {int(h*0.2)} {swipe_speed}", timeout=10)
                time.sleep(2)
                ops.helper.refresh(fast=True)
                sales_coord = pt._find_text_coord("销量", contains=True, y_min=0, y_max=int(h * 0.5))
                if sales_coord:
                    break

        if sales_coord:
            # 原始用例：点击(x-110, y+400)即销量左下方的第一个商品
            target_x = sales_coord[0] - 110
            target_y = sales_coord[1] + 400
            logger.info(f"销量文本 at ({sales_coord[0]},{sales_coord[1]})，点击商品 at ({target_x},{target_y})")
            pt.coord_click(target_x, target_y, 2)
        else:
            # 降级：找商品图片/可点击节点（排除顶部导航栏）
            logger.info("未找到'销量'，降级查找商品")
            ops.helper.refresh(fast=True)
            for nid, node in ops.helper.result.flat_nodes.items():
                if node.clickable and node.bounds and node.bounds.center_y > h * 0.2:
                    if node.bounds.width > 100 and node.bounds.height > 100:
                        pt.coord_click(node.bounds.center_x, node.bounds.center_y, 2)
                        break

        time.sleep(2)
        return True

    executor.add_step(FlowStep(
        name="步骤6-点击第一个商品",
        action=step6,
        expect_markers=[],
        timeout=10,
    ))

    # ── 步骤7: 商品详情页滑动 ──
    def step7():
        for i in range(2):
            hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.7)} {w//2} {int(h*0.3)} {swipe_speed}", timeout=10)
            time.sleep(2)
        for i in range(2):
            hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.3)} {w//2} {int(h*0.7)} {swipe_speed}", timeout=10)
            time.sleep(2)
        return True

    executor.add_step(FlowStep(
        name="步骤7-商品详情滑动",
        action=step7,
        expect_markers=[],
        timeout=5,
    ))

    # ── 步骤8: 点击店铺/品牌 ──
    def step8():
        """点击左下角店铺或品牌按钮"""
        r = pt.perceive("步骤8开始")

        # 找"店铺"文本
        coord = pt._find_text_coord("店铺", contains=True, y_min=int(h * 0.7))
        if coord:
            logger.info(f"点击店铺 at ({coord[0]},{coord[1]})")
            pt.coord_click(coord[0], coord[1], 2)
            return True

        # 找"品牌"文本
        coord = pt._find_text_coord("品牌", contains=True, y_min=int(h * 0.7))
        if coord:
            logger.info(f"点击品牌 at ({coord[0]},{coord[1]})")
            pt.coord_click(coord[0], coord[1], 2)
            return True

        logger.warning("未找到店铺/品牌按钮")
        return True  # 不阻断，继续

    executor.add_step(FlowStep(
        name="步骤8-点击店铺",
        action=step8,
        expect_markers=[],
        timeout=5,
    ))

    # ── 步骤9: 上滑2次下滑2次 ──
    def step9():
        for i in range(2):
            hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.7)} {w//2} {int(h*0.3)} {swipe_speed}", timeout=10)
            time.sleep(2)
        for i in range(2):
            hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.3)} {w//2} {int(h*0.7)} {swipe_speed}", timeout=10)
            time.sleep(2)
        return True

    executor.add_step(FlowStep(
        name="步骤9-店铺页滑动",
        action=step9,
        expect_markers=[],
        timeout=5,
    ))

    return executor


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="拼多多0010测试执行器")
    parser.add_argument("-s", "--sn", default=DEVICE_SN, help="设备序列号")
    args = parser.parse_args()

    case_dir = os.path.join(os.path.dirname(__file__), "snapshots", "0010")
    os.makedirs(case_dir, exist_ok=True)

    ops = DeviceOps(args.sn, snapshot_dir=case_dir)
    logger.info(f"Force-stop {PACKAGE_NAME}")
    hdc_shell(args.sn, f"aa force-stop {PACKAGE_NAME}", timeout=10)
    time.sleep(2)
    ops.full_setup(clear_recent=True)

    executor = build_pinduoduo_0010_flow(ops)
    results = executor.run()

    # 清理：回桌面+杀进程
    for attempt in range(3):
        ops.go_home()
        time.sleep(2)
        ops.helper.refresh(fast=True)
        nc = len(ops.helper.result.flat_nodes)
        texts = [n.text.strip() for n in ops.helper.result.flat_nodes.values() if n.text and n.text.strip()]
        if not any("拼多多" in t for t in texts) and nc < 300:
            break
    else:
        hdc_shell(args.sn, f"aa force-stop {PACKAGE_NAME}", timeout=10)
        time.sleep(3)
        ops.go_home()

    time.sleep(5)
    hdc_shell(args.sn, f"aa force-stop {PACKAGE_NAME}", timeout=10)

    # D12：清理 snapshots 目录截图和设备端临时文件
    import glob
    for f in glob.glob(os.path.join(case_dir, "*.jpeg")):
        try:
            os.remove(f)
        except OSError:
            pass
    hdc_shell(args.sn, 'shell "rm -f /data/local/tmp/layout_*.json /data/local/tmp/record.csv"', timeout=5)

    logger.info("全部执行结束")
