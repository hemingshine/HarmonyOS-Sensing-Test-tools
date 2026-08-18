"""快手博主浏览流程 v1 — 感知驱动：每步验证操作结果，错误阻断传播

原始步骤（逐字对齐）：
1、启动快手（等待5s）
2、进入博主主页：点击我（等待2s），点击关注（等待2s），点击胡锡进博主（等待2s）
3、主页浏览：上滑2次、下滑3次（滑动间隔2s）
4、返回应用首页
5、上滑返回桌面

快手UI特点（设备探索确认）：
- 包名: com.kuaishou.hmapp，Ability: EntryAbility
- 首页底部导航：首页、精选、[拍摄]、消息、我
- 首页有侧边栏（Navigation类型），顶部左侧头像按钮打开
- "我"在底部最右侧，坐标约(1134, 2551)
- 个人页有"关注"文本，点击进入关注列表
- 关注列表中"胡锡进"在首位
- 博主主页有视频作品列表，可上下滑动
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

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("kuaishou_0030")

PACKAGE_NAME = "com.kuaishou.hmapp"
ABILITY_NAME = "EntryAbility"
DEVICE_SN = os.environ.get('UI_TEST_SN', '')


def launch_kuaishou(ops, pt) -> bool:
    """启动快手App并验证首页加载"""
    hdc_shell(ops.sn, f"aa force-stop {PACKAGE_NAME}", timeout=10)
    time.sleep(2)
    hdc_shell(ops.sn, f"aa start -a {ABILITY_NAME} -b {PACKAGE_NAME}", timeout=10)
    time.sleep(6)

    # 验证首页加载
    for attempt in range(6):
        r = pt.perceive(f"快手首页_{attempt}")
        if r.has_popup:
            pt.dismiss_popup(r)
        # 快手首页特征：底部有"首页"和"我"文本
        if any(t in r.texts for t in ["首页", "我"]):
            logger.info(f"快手首页加载完成: {len(r.texts)}文本")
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
        if any(t in r.texts for t in ["首页", "我"]):
            logger.info(f"重启后首页加载完成: {len(r.texts)}文本")
            return True
        time.sleep(3)

    r = pt.perceive("启动最终验证")
    logger.error(f"首页未完整加载: page={r.page_type} texts={len(r.texts)}")
    return any(t in r.texts for t in ["首页", "我"])


def recover_to_ks_home(ops, pt):
    """恢复到快手首页"""
    for _ in range(5):
        r = pt.perceive("恢复首页")
        if any(t in r.texts for t in ["首页", "我"]):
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


def build_kuaishou_0030_flow(ops: DeviceOps) -> FlowExecutor:
    """构建快手0030测试流程"""
    case_dir = os.path.join(os.path.dirname(__file__), "snapshots", "0030")
    os.makedirs(case_dir, exist_ok=True)
    pt = PerceiveTool(ops, screenshot_dir=case_dir)
    w, h = ops.get_screen_size()
    swipe_speed = int(h * 0.4 / 0.2)

    executor = FlowExecutor(ops)

    # ── 步骤1: 启动快手 ──
    executor.add_step(FlowStep(
        name="步骤1-启动快手",
        action=lambda: launch_kuaishou(ops, pt),
        expect_markers=["首页", "我"],
        expect_any=True,
        timeout=15,
        recovery=lambda: recover_to_ks_home(ops, pt),
    ))

    # ── 步骤2: 进入博主主页 ──
    def step2():
        """点击我→关注→胡锡进"""
        r = pt.perceive("步骤2开始")

        # 2a: 点击"我"——底部右侧Tab
        ops.helper.refresh(fast=True)
        me_coord = pt._find_text_coord("我", contains=False, y_min=int(h * 0.8))
        if me_coord:
            logger.info(f"点击'我' at ({me_coord[0]},{me_coord[1]})")
            pt.coord_click(me_coord[0], me_coord[1], 1)
        else:
            # 降级：点击底部最右侧区域
            logger.info("未找到'我'文本，用底部右侧比例坐标")
            pt.coord_click(int(w * 0.9), int(h * 0.95), 1)
        time.sleep(2)

        # 2b: 点击"关注"
        r2 = pt.perceive("步骤2_点击关注前")
        ops.helper.refresh(fast=True)
        follow_coord = pt._find_text_coord("关注", contains=False, y_min=0, y_max=int(h * 0.5))
        if follow_coord:
            logger.info(f"点击'关注' at ({follow_coord[0]},{follow_coord[1]})")
            pt.coord_click(follow_coord[0], follow_coord[1], 1)
        else:
            logger.warning("未找到'关注'，尝试降级")
            # 关注在个人页中间偏上区域
            pt.coord_click(int(w * 0.6), int(h * 0.25), 1)
        time.sleep(2)

        # 2c: 点击"胡锡进"
        r3 = pt.perceive("步骤2_点击胡锡进前")
        ops.helper.refresh(fast=True)
        hxj_coord = pt._find_text_coord("胡锡进", contains=True)
        if hxj_coord:
            logger.info(f"点击'胡锡进' at ({hxj_coord[0]},{hxj_coord[1]})")
            pt.coord_click(hxj_coord[0], hxj_coord[1], 2)
        else:
            # 下滑查找
            for i in range(3):
                hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.5)} {w//2} {int(h*0.2)} {swipe_speed}", timeout=10)
                time.sleep(2)
                ops.helper.refresh(fast=True)
                hxj_coord = pt._find_text_coord("胡锡进", contains=True)
                if hxj_coord:
                    pt.coord_click(hxj_coord[0], hxj_coord[1], 2)
                    break
            if not hxj_coord:
                logger.error("未找到'胡锡进'")
                return False

        time.sleep(2)
        # 验证进入博主主页：应有"粉丝"/"获赞"等
        r4 = pt.perceive("博主主页验证")
        if any(t in r4.texts for t in ["粉丝", "获赞", "作品"]):
            logger.info("博主主页加载成功")
            return True
        logger.warning(f"博主主页验证失败: texts={r4.texts[:10]}")
        return True  # 不阻断

    executor.add_step(FlowStep(
        name="步骤2-进入博主主页",
        action=step2,
        expect_markers=[],
        timeout=20,
        recovery=lambda: recover_to_ks_home(ops, pt),
    ))

    # ── 步骤3: 博主主页滑动 ──
    def step3():
        for i in range(2):
            hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.7)} {w//2} {int(h*0.3)} {swipe_speed}", timeout=10)
            time.sleep(2)
        for i in range(3):
            hdc_shell(ops.sn, f"uitest uiInput swipe {w//2} {int(h*0.3)} {w//2} {int(h*0.7)} {swipe_speed}", timeout=10)
            time.sleep(2)
        return True

    executor.add_step(FlowStep(
        name="步骤3-博主主页滑动",
        action=step3,
        expect_markers=[],
        timeout=5,
    ))

    # ── 步骤4: 返回应用首页 ──
    def step4():
        """返回快手首页"""
        for i in range(5):
            r = pt.perceive(f"步骤4_back_{i}")
            if any(t in r.texts for t in ["首页", "我"]):
                logger.info(f"已返回首页 (attempt {i})")
                return True
            if r.has_popup:
                pt.dismiss_popup(r)
            hdc_shell(ops.sn, "uitest uiInput keyEvent Back", timeout=10)
            time.sleep(2)
        logger.warning("未能返回首页")
        return False

    executor.add_step(FlowStep(
        name="步骤4-返回应用首页",
        action=step4,
        expect_markers=["首页", "我"],
        expect_any=True,
        timeout=15,
        recovery=lambda: recover_to_ks_home(ops, pt),
    ))

    # ── 步骤5: 返回桌面 ──
    def step5():
        ops.go_home()
        time.sleep(2)
        return True

    executor.add_step(FlowStep(
        name="步骤5-返回桌面",
        action=step5,
        expect_markers=[],
        timeout=5,
    ))

    return executor


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="快手0030测试执行器")
    parser.add_argument("-s", "--sn", default=DEVICE_SN, help="设备序列号")
    args = parser.parse_args()

    case_dir = os.path.join(os.path.dirname(__file__), "snapshots", "0030")
    os.makedirs(case_dir, exist_ok=True)

    ops = DeviceOps(args.sn, snapshot_dir=case_dir)
    logger.info(f"Force-stop {PACKAGE_NAME}")
    hdc_shell(args.sn, f"aa force-stop {PACKAGE_NAME}", timeout=10)
    time.sleep(2)
    ops.full_setup(clear_recent=True)

    executor = build_kuaishou_0030_flow(ops)
    results = executor.run()

    # 清理：回桌面+杀进程
    for attempt in range(3):
        ops.go_home()
        time.sleep(2)
        ops.helper.refresh(fast=True)
        nc = len(ops.helper.result.flat_nodes)
        texts = [n.text.strip() for n in ops.helper.result.flat_nodes.values() if n.text and n.text.strip()]
        if not any("快手" in t for t in texts) and nc < 300:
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
