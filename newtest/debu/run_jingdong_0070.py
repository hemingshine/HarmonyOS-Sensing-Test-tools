"""京东以图搜物 v3 — 感知驱动

原始用例 PerformanceDynamic_jingdong_0070：
1、启动京东（等待5s）
2、进入相册页面：点击搜索框相机按钮（等待2s）
3、选择图片：点击所有相册→点击"购物"→选第一张图→点击完成
4、搜索结果浏览：向上滑动3次（间隔2s）
5、返回应用首页
6、上滑返回桌面

v3 调试发现与调整：
- ★ 步骤2：搜索栏右侧相机Button → 用 app_ops_jd.enter_image_search（含权限处理）
- ★ 步骤3：原始用例代码 self.d.touch(BY.type("CachedImage")) → 用 app_ops_jd.select_album_image
- ★ 文本描述的"相册"路径在HarmonyOS上不可用，未注释代码才是实际意图
- ★ 测试意图：以图搜物性能测试——从相册选图触发搜索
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
from app_ops_jd import (
    launch_jingdong, recover_to_jd_home,
    enter_image_search, select_album_image,
    PACKAGE_NAME, run_jd_test,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("jingdong_0070")


def build_jingdong_0070_flow(ops: DeviceOps) -> FlowExecutor:
    """构建京东0070以图搜物测试流程"""
    pt = PerceiveTool(ops, screenshot_dir=os.path.join(os.path.dirname(__file__), "snapshots", "0070"))
    w, h = ops.get_screen_size()
    swipe_speed = int(h * 0.4 / 0.2)

    executor = FlowExecutor(ops)

    # ── 步骤1: 启动京东 ──
    executor.add_step(FlowStep(
        name="步骤1-启动京东",
        action=lambda: launch_jingdong(ops, pt),
        expect_markers=["首页", "我的"],
        timeout=15,
        recovery=lambda: recover_to_jd_home(ops, pt),
    ))

    # ── 步骤2: 进入以图搜物页面 ──
    executor.add_step(FlowStep(
        name="步骤2-进入以图搜物",
        action=lambda: enter_image_search(ops, pt),
        expect_markers=["拍照", "扫啊扫", "对准商品"],
        expect_any=True,
        timeout=15,
        recovery=lambda: recover_to_jd_home(ops, pt),
    ))

    # ── 步骤3: 从相册选图触发搜索 ──
    executor.add_step(FlowStep(
        name="步骤3-相册选图",
        action=lambda: select_album_image(ops, pt),
        expect_markers=["综合", "热销", "价格", "京东自营"],
        expect_any=True,
        timeout=15,
        recovery=lambda: (ops.swipe_to_back(), time.sleep(2)),
    ))

    # ── 步骤4: 搜索结果浏览 ──
    def step4():
        """上滑3次，间隔2s"""
        for i in range(3):
            hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.7)} {w//2} {int(h*0.3)} {swipe_speed}", timeout=10)
            time.sleep(2)
            r = pt.perceive(f"步骤4上滑_{i}")
            if r.has_popup:
                pt.dismiss_popup(r)
            if r.page_type == pt.PAGE_DESKTOP and not any(t in r.texts for t in ['综合', '热销', '价格']):
                logger.warning("上滑后回到桌面，停止浏览")
                return False
        return True

    executor.add_step(FlowStep(
        name="步骤4-搜索结果浏览",
        action=step4,
        expect_markers=["综合", "热销", "价格", "京东自营"],
        expect_any=True,
        timeout=5,
    ))

    # ── 步骤5: 返回应用首页 ──
    def step5():
        """返回京东首页"""
        for attempt in range(8):
            r = pt.perceive(f"步骤5返回_{attempt}")
            if r.page_type in (pt.PAGE_JD_HOME,):
                logger.info(f"已回到首页(attempt={attempt})")
                return True
            if r.has_popup:
                pt.dismiss_popup(r)
                time.sleep(1)
            hdc_shell(ops.sn, "uitest uiInput keyEvent Back", timeout=10)
            time.sleep(2)
        logger.warning("多次Back未回首页，强制恢复")
        recover_to_jd_home(ops, pt)
        return True

    executor.add_step(FlowStep(
        name="步骤5-返回首页",
        action=step5,
        expect_markers=["首页", "我的"],
        timeout=15,
        recovery=lambda: recover_to_jd_home(ops, pt),
    ))

    # ── 步骤6: 返回桌面 ──
    def step6():
        """返回桌面（run_jd_test负责等待5s+杀进程）"""
        ops.go_home()
        return True

    executor.add_step(FlowStep(
        name="步骤6-返回桌面",
        action=step6,
        expect_markers=[],
    ))

    return executor


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="京东0070以图搜物测试执行器")
    parser.add_argument("-s", "--sn", default=os.environ.get('UI_TEST_SN', ''), help="设备序列号")
    args = parser.parse_args()

    run_jd_test(build_jingdong_0070_flow, "0070", args.sn)
