"""京东商品详情评价浏览 v2 — 模块化重构

忠实还原 PerformanceDynamic_jingdong_0040.py：
- 使用 app_ops_jd 和 perceive_tool 模块
- 每步操作后感知验证，状态不对自动恢复
- 方向滑动速度还原原始 swipe_time=0.2

流程: 初始化 → 京东首页 → 购物车 → 商品详情(滑动) → 图片浏览(滑动)
       → 返回详情 → 评价页 → 评价滑动 → 京东首页 → 桌面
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
from app_ops_jd import launch_jingdong, recover_to_jd_home, PACKAGE_NAME, ABILITY_NAME

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("jingdong_0040")

DEVICE_SN = os.environ.get('UI_TEST_SN', '')


def build_jingdong_0040_flow(ops: DeviceOps) -> FlowExecutor:
    """构建京东0040测试流程"""
    case_dir = os.path.join(os.path.dirname(__file__), "snapshots", "0040")
    os.makedirs(case_dir, exist_ok=True)
    pt = PerceiveTool(ops, screenshot_dir=case_dir)

    executor = FlowExecutor(ops)

    # 步骤1: 启动京东
    executor.add_step(FlowStep(
        name="步骤1-启动京东",
        action=lambda: launch_jingdong(ops, pt),
        expect_markers=["首页", "我的"],
        timeout=15,
        recovery=lambda: recover_to_jd_home(ops, pt),
    ))

    # 步骤2: 点击购物车
    executor.add_step(FlowStep(
        name="步骤2-购物车",
        action=lambda: ops.click_text("购物车", contains=True, wait_time=2),
        expect_markers=["购物车"],
        timeout=5,
        recovery=lambda: recover_to_jd_home(ops, pt),
    ))

    # 步骤3: 点击商品+滑动浏览
    def step3():
        ops.click_point(300, 700, wait_time=2)
        ops.swipe_up(3, 2, stay_markers=["评价", "参数", "规格", "加入", "购买"])
        ops.swipe_down(1, 2, stay_markers=["评价", "参数", "规格", "加入", "购买"])

    executor.add_step(FlowStep(
        name="步骤3-商品详情浏览",
        action=step3,
        expect_markers=["评价"],
        expect_any=True,
        timeout=5,
    ))

    # 步骤4: 商品图片浏览
    def step4():
        ops.helper.refresh(fast=True)
        images = [n for n in ops.helper.result.flat_nodes.values() if n._type == 'Swiper']
        if images:
            img = images[0]
            cx = img.bounds.x + img.bounds.width // 2
            cy = img.bounds.y + img.bounds.height // 2
            ops.click_point(cx, cy, wait_time=2)
        else:
            ops.click_point(630, 400, wait_time=2)
        time.sleep(3)
        ops.click_point(494, 641, wait_time=2)
        ops.swipe_left_right(3, 2, stay_markers=["评价", "图片", "左右滑动"])

    executor.add_step(FlowStep(
        name="步骤4-商品图片浏览",
        action=step4,
        expect_markers=["评价"],
        expect_any=True,
        timeout=5,
    ))

    # 步骤5: 返回商品详情页
    executor.add_step(FlowStep(
        name="步骤5-返回详情页",
        action=lambda: (ops.swipe_to_back(), time.sleep(2)),
        expect_markers=["评价"],
        expect_any=True,
        timeout=5,
        recovery=lambda: (ops.swipe_to_back(), time.sleep(1)),
    ))

    # 步骤6: 在商品详情页上滑找到评价入口
    def step6():
        ops.swipe_up(1, 2)
        time.sleep(1)
        ops.helper.refresh(fast=True)
        for t in ["买家评价", "大家评", "评价", "全部评价"]:
            nid = ops.tool.find_node(text=t)
            if not nid:
                nid = ops.tool.find_node(text=t, contains=True)
            if nid:
                ops.tool.click(nid)
                logger.info(f"点击评价入口: {t}")
                time.sleep(2)
                return
        ops.swipe_up(1, 2)
        time.sleep(1)
        ops.helper.refresh(fast=True)
        for t in ["买家评价", "大家评", "评价", "全部评价"]:
            nid = ops.tool.find_node(text=t)
            if not nid:
                nid = ops.tool.find_node(text=t, contains=True)
            if nid:
                ops.tool.click(nid)
                logger.info(f"第二次滑动后找到评价入口: {t}")
                time.sleep(2)
                return
        logger.warning("未找到评价入口文本")

    executor.add_step(FlowStep(
        name="步骤6-进入评价",
        action=step6,
        expect_markers=["评价"],
        expect_any=True,
        timeout=5,
        recovery=lambda: (ops.swipe_to_back(), time.sleep(1)),
    ))

    # 步骤7: 评价页面浏览
    executor.add_step(FlowStep(
        name="步骤7-评价浏览",
        action=lambda: ops.swipe_up_down(5, 2),
        expect_markers=[],
    ))

    # 步骤8: 返回京东首页
    executor.add_step(FlowStep(
        name="步骤8-返回京东首页",
        action=lambda: ops.back_to_app_home(home_markers=["首页", "我的"], max_attempts=5),
        expect_markers=["首页", "我的"],
        timeout=5,
        recovery=lambda: recover_to_jd_home(ops, pt),
    ))

    return executor


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="京东0040测试执行器")
    parser.add_argument("-s", "--sn", default=DEVICE_SN, help="设备序列号")
    args = parser.parse_args()

    case_dir = os.path.join(os.path.dirname(__file__), "snapshots", "0040")
    ops = DeviceOps(args.sn, snapshot_dir=case_dir)
    logger.info(f"Force-stop {PACKAGE_NAME}")
    hdc_shell(args.sn, f"aa force-stop {PACKAGE_NAME}", timeout=10)
    time.sleep(2)
    ops.full_setup(clear_recent=True)

    executor = build_jingdong_0040_flow(ops)
    results = executor.run()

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
