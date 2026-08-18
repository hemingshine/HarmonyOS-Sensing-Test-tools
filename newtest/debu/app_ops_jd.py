"""京东App专属操作模块

提取自 run_jingdong_0050/0040/0070 的京东特定操作，供所有京东测试用例共享。

包含：
- launch_jingdong: 启动京东App（含首页加载验证）
- recover_to_jd_home: 恢复到京东首页
- enter_jd_supermarket: 进入京东超市
- enter_category: 进入指定分类（如粮油调味）
- find_camera_button: 在首页搜索栏找到相机按钮
- enter_image_search: 点击相机按钮进入以图搜物页面（含权限处理）
- select_album_image: 从相机页面选择相册图片触发搜索
- run_jd_test: 公共测试入口（初始化→执行→清理）

核心经验：
- 京东必须用 aa start -a EntryAbility 启动
- 启动后必须验证首页加载完成（texts≥40）
- 金刚区直接点击比overlay路径更可靠
- aa force-stop而非am force-stop
- 相机页面"相册"文字按钮clickable=True但无响应，用底部CachedImage缩略图替代
"""

import time
import logging
from typing import Optional, Tuple

from ui_tree_helper.utils import hdc_shell

logger = logging.getLogger(__name__)

PACKAGE_NAME = "com.jd.hm.mall"
ABILITY_NAME = "EntryAbility"


def launch_jingdong(ops, pt, package: str = PACKAGE_NAME, ability: str = ABILITY_NAME) -> bool:
    """启动京东App并等待首页加载完成

    流程：go_home → aa force-stop → aa start → dismiss_popups → 验证首页加载

    关键：必须等首页完全加载（texts≥40），416节点/27文本=首页未加载完。

    Returns: True=首页加载完成
    """
    ops.go_home()
    hdc_shell(ops.sn, f"aa force-stop {package}", timeout=10)
    time.sleep(3)
    ops.tool.start_app(package, ability)
    time.sleep(5)
    ops.dismiss_popups()

    # 确保在首页且内容完整加载
    for attempt in range(8):
        r = pt.perceive(f"首页检查_{attempt}")
        if r.has_popup:
            pt.dismiss_popup(r)
        if r.page_type == pt.PAGE_JD_HOME and len(r.texts) >= 40:
            logger.info(f"首页加载完成: {len(r.texts)}文本")
            return True
        if r.page_type == pt.PAGE_JD_HOME and len(r.texts) < 40:
            logger.info(f"首页加载中: {len(r.texts)}文本，等待...")
            time.sleep(3)
            continue
        # 不在首页，尝试Back
        hdc_shell(ops.sn, "uitest uiInput keyEvent Back", timeout=10)
        time.sleep(2)

    # 强制重启
    logger.warning("首页加载不完整，强制重启")
    ops.go_home()
    hdc_shell(ops.sn, f"aa force-stop {package}", timeout=10)
    time.sleep(3)
    ops.tool.start_app(package, ability)
    time.sleep(8)
    ops.dismiss_popups()

    for attempt in range(5):
        r = pt.perceive(f"强制重启后_{attempt}")
        if r.page_type == pt.PAGE_JD_HOME and len(r.texts) >= 40:
            logger.info(f"重启后首页加载完成: {len(r.texts)}文本")
            return True
        time.sleep(3)

    r = pt.perceive("启动最终验证")
    logger.error(f"首页未完整加载: page={r.page_type} texts={len(r.texts)}")
    return r.page_type == pt.PAGE_JD_HOME and len(r.texts) >= 40


def recover_to_jd_home(ops, pt, package: str = PACKAGE_NAME, ability: str = ABILITY_NAME):
    """恢复到京东首页

    策略：Back最多5次 → 仍不行则force-stop重启

    感知到错误必须阻止传播——recovery导航到非预期位置=流程断裂。
    """
    for _ in range(5):
        r = pt.perceive("恢复首页")
        if r.page_type == pt.PAGE_JD_HOME:
            return
        if r.has_popup:
            pt.dismiss_popup(r)
            continue
        hdc_shell(ops.sn, "uitest uiInput keyEvent Back", timeout=10)
        time.sleep(2)

    # 强制重启
    ops.go_home()
    hdc_shell(ops.sn, f"aa force-stop {package}", timeout=10)
    time.sleep(3)
    ops.tool.start_app(package, ability)
    time.sleep(8)


def enter_jd_supermarket(ops, pt) -> bool:
    """进入京东超市

    策略：金刚区直接点击(首选) → 全部频道路径(降级)

    金刚区直接点击比overlay路径更可靠——overlay加载时序/坐标偏移不稳定。

    Returns: True=成功进入超市
    """
    w, h = ops.get_screen_size()

    # 首选：金刚区直接点击
    ops.helper.refresh(fast=True)
    coord = pt._find_text_coord("京东超市", contains=False, y_min=0, y_max=int(h * 0.5))
    if coord:
        logger.info(f"金刚区找到'京东超市' at ({coord[0]},{coord[1]})")
        pt.coord_click(coord[0], coord[1], 5)
        time.sleep(3)
        r = pt.perceive("步骤-金刚区点击后")
        if r.page_type == pt.PAGE_JD_SUPERMARKET:
            logger.info("金刚区直接进入超市成功")
            return True
        if r.has_popup:
            pt.dismiss_popup(r)

    # 降级：全部频道路径
    logger.info("金刚区未找到'京东超市'，走全部频道路径")
    ops.helper.refresh(fast=True)
    list_items = [n for n in ops.helper.result.flat_nodes.values() if n._type == 'ListItem']

    if list_items:
        logger.info("ListItem存在，走'全部频道'路径")
        # 左滑
        hdc_shell(ops.sn, "uitest uiInput swipe 993 600 363 600 3150", timeout=10)
        time.sleep(3)

        # 点击"全部频道"
        if pt.find_and_click("全部频道", contains=True, wait=2):
            time.sleep(3)
            r = pt.perceive("点击全部频道后")
            if r.has_popup:
                pt.dismiss_popup(r)
        else:
            logger.warning("未找到'全部频道'")

        # 在overlay中上滑找"京东超市"
        found_coord = None
        for i in range(8):
            ops.helper.refresh(fast=True)
            for nid, node in ops.helper.result.flat_nodes.items():
                if node.text and node.text.strip() == "京东超市" and node.bounds:
                    if node.bounds.center_y > 200:
                        found_coord = (node.bounds.center_x, node.bounds.center_y)
                        logger.info(f"overlay中找到'京东超市' at ({found_coord[0]},{found_coord[1]})")
                        break
            if found_coord:
                break
            hdc_shell(ops.sn, f"uitest uiInput swipe {w // 2} {int(h * 0.7)} {w // 2} {int(h * 0.6)} 1100", timeout=10)
            time.sleep(2)

        if found_coord:
            pt.coord_click(found_coord[0], found_coord[1], 3)
        else:
            pt.find_and_click("京东超市", contains=False, wait=3)

    # 验证是否进入超市
    time.sleep(3)
    r = pt.perceive("超市验证")
    if r.has_popup:
        pt.dismiss_popup(r)
    if r.page_type != pt.PAGE_JD_SUPERMARKET:
        logger.error(f"未进入超市(page={r.page_type})，尝试金刚区回退")
        coord = pt._find_text_coord("京东超市", contains=False, y_min=0, y_max=int(h * 0.5))
        if coord:
            pt.coord_click(coord[0], coord[1], 5)
            time.sleep(5)
        r = pt.perceive("超市回退后")
        return r.page_type == pt.PAGE_JD_SUPERMARKET
    return True


def enter_category(ops, pt, category_name: str, wait_time: float = 3.0) -> bool:
    """进入指定分类页面（如"粮油调味"）

    Args:
        category_name: 分类名称（如"粮油调味"、"粮油调味馆"）
        wait_time: 等待时间
    Returns: True=成功进入
    """
    r = pt.perceive(f"进入{category_name}前")
    if r.has_popup:
        pt.dismiss_popup(r)

    # 处理超市欢迎弹窗
    coord = pt._find_text_coord("京东超市，查收返礼", contains=True)
    if coord:
        logger.info("发现'京东超市，查收返礼'弹窗，Back关闭")
        ops.swipe_to_back()
        time.sleep(2)

    coord = pt._find_text_coord("再看看", contains=True)
    if coord:
        pt.coord_click(coord[0], coord[1], 2)

    # 点击分类
    if not pt.find_and_click(category_name, contains=True, wait=5):
        pt.find_and_click(category_name + "馆", contains=True, wait=5)

    # 等待页面加载完成
    time.sleep(wait_time)
    r = pt.perceive(f"进入{category_name}后")
    if r.has_popup:
        pt.dismiss_popup(r)

    node_count = len(ops.helper.result.flat_nodes)
    if node_count < 120:
        logger.warning(f"节点偏少(nodes={node_count})，等待重试")
        time.sleep(3)
        ops.helper.refresh(fast=True)

    return True


def find_camera_button(ops) -> Optional[Tuple[int, int]]:
    """在首页搜索栏区域找到相机按钮

    京东首页搜索栏区域有两个Button：
    - 左侧扫码按钮: 约Bounds(x=41, y=271, width=121, height=121)
    - 右侧相机按钮: 约Bounds(x=941, y=271, width=121, height=121)
    - 最右侧搜索按钮: 约Bounds(x=1062, y=272, width=162, height=126)

    Returns: (cx, cy) 或 None
    """
    ops.helper.refresh(fast=True)
    candidates = []
    for nid, node in ops.helper.result.flat_nodes.items():
        if (node._type == 'Button' and node.bounds
                and node.bounds.y < 400 and node.bounds.y > 100
                and node.bounds.width > 50 and node.bounds.height > 50):
            cx = node.bounds.x + node.bounds.width // 2
            cy = node.bounds.y + node.bounds.height // 2
            candidates.append((cx, cy, node.bounds.x))

    if not candidates:
        return None

    # 按x坐标排序，取倒数第二个（搜索按钮是最右侧，相机按钮在它左边）
    candidates.sort(key=lambda c: c[2])
    if len(candidates) >= 2:
        return (candidates[-2][0], candidates[-2][1])
    return (candidates[0][0], candidates[0][1])


def _handle_camera_permission(ops, pt) -> bool:
    """处理相机权限弹窗

    首次点击相机按钮可能弹出"允许'京东'访问你的相机？"
    点击"始终允许"按钮

    Returns: True=处理了弹窗
    """
    ops.helper.refresh(fast=True)
    for nid, node in ops.helper.result.flat_nodes.items():
        if node.text and ('允许' in node.text or '相机' in node.text):
            if '始终允许' in node.text:
                pt.coord_click(node.bounds.center_x, node.bounds.center_y, 3)
                logger.info("点击'始终允许'授权相机")
                return True
            if '允许' in node.text and '京东' in node.text:
                for n2 in ops.helper.result.flat_nodes.values():
                    if n2.text and '始终允许' in n2.text:
                        pt.coord_click(n2.bounds.center_x, n2.bounds.center_y, 3)
                        logger.info("点击'始终允许'")
                        return True
                for n2 in ops.helper.result.flat_nodes.values():
                    if n2.text and '允许' in n2.text and '拒绝' not in n2.text and '京东' not in n2.text:
                        pt.coord_click(n2.bounds.center_x, n2.bounds.center_y, 3)
                        return True
    return False


def enter_image_search(ops, pt) -> bool:
    """从京东首页进入以图搜物页面

    流程：点击搜索栏相机按钮 → 处理权限弹窗 → 验证相机页面

    Returns: True=成功进入相机页面
    """
    coord = find_camera_button(ops)
    if not coord:
        logger.error("未找到搜索框相机按钮")
        return False

    logger.info(f"点击相机按钮 at ({coord[0]},{coord[1]})")
    pt.coord_click(coord[0], coord[1], 3)

    # 处理可能的相机权限弹窗
    time.sleep(2)
    if _handle_camera_permission(ops, pt):
        time.sleep(3)

    # 验证进入了相机页面
    r = pt.perceive("相机页面")
    if any(t in r.texts for t in ['拍照', '扫啊扫', '对准商品']):
        logger.info("已进入相机/图片搜索页面")
        return True

    time.sleep(3)
    r = pt.perceive("相机页面重试")
    if any(t in r.texts for t in ['拍照', '扫啊扫', '对准商品']):
        return True

    logger.error(f"未进入相机页面，texts={r.texts[:10]}")
    return False


def select_album_image(ops, pt) -> bool:
    """从相机页面选择相册图片触发以图搜物

    原始用例代码：self.d.touch(BY.type("CachedImage"))——直接点击图片缩略图。
    "相册"文字按钮clickable=True但无响应，实际用底部CachedImage缩略图。

    Returns: True=成功进入搜索结果页
    """
    time.sleep(2)

    # 查找底部CachedImage缩略图
    ops.helper.refresh(fast=True)
    img_coord = None
    for nid, node in ops.helper.result.flat_nodes.items():
        if node._type == 'CachedImage' and node.bounds and node.bounds.y > 2000:
            img_coord = (node.bounds.x + node.bounds.width // 2, node.bounds.y + node.bounds.height // 2)
            logger.info(f"找到CachedImage缩略图 at ({img_coord[0]},{img_coord[1]})")
            break

    if not img_coord:
        logger.error("未找到CachedImage缩略图")
        return False

    pt.coord_click(img_coord[0], img_coord[1], 4)

    # 等待搜索结果加载
    time.sleep(4)
    r = pt.perceive("选图后")
    if r.has_popup:
        pt.dismiss_popup(r)

    # 验证搜索结果页面
    has_product_markers = any(t in r.texts for t in ['综合', '热销', '价格', '京东自营', '¥'])
    if not has_product_markers:
        logger.warning(f"选图后可能未进入搜索结果: texts={r.texts[:10]}")
        time.sleep(3)
        r = pt.perceive("选图重试")
        has_product_markers = any(t in r.texts for t in ['综合', '热销', '价格', '京东自营', '¥'])
        if not has_product_markers:
            logger.error("选图后未进入搜索结果页面")
            return False

    logger.info("成功进入以图搜物结果页面")
    return True


def run_jd_test(build_flow_fn, case_id: str, sn: str = ""):
    """公共测试入口：初始化→执行→清理

    统一所有京东用例的启动/清理流程：
    - 开头：force-stop + clear_recent + full_setup
    - 结尾：go_home + sleep(5) + force-stop

    Args:
        build_flow_fn: 构建FlowExecutor的函数，签名为 (ops) -> FlowExecutor
        case_id: 用例编号（如"0070"），用于归档目录
        sn: 设备序列号
    """
    import os
    if not sn: sn = os.environ.get('UI_TEST_SN', '')
    from device_ops import DeviceOps

    case_dir = os.path.join(os.path.dirname(__file__), "snapshots", case_id)
    os.makedirs(case_dir, exist_ok=True)

    ops = DeviceOps(sn, snapshot_dir=case_dir)
    logger.info(f"Force-stop {PACKAGE_NAME}")
    hdc_shell(sn, f"aa force-stop {PACKAGE_NAME}", timeout=10)
    time.sleep(2)
    ops.full_setup(clear_recent=True)

    executor = build_flow_fn(ops)
    results = executor.run()

    # 确保回到桌面：go_home后验证桌面状态，未到则重试
    for attempt in range(3):
        ops.go_home()
        time.sleep(2)
        ops.helper.refresh(fast=True)
        texts = [n.text.strip() for n in ops.helper.result.flat_nodes.values()
                 if n.text and n.text.strip()]
        nc = len(ops.helper.result.flat_nodes)
        # 桌面特征：节点少(<300)且无京东特征文本
        if not any("京东" in t for t in texts) and nc < 300:
            logger.info(f"已回到桌面(attempt={attempt})")
            break
        logger.warning(f"未到桌面(attempt={attempt}, nodes={nc}, texts={len(texts)})")
    else:
        logger.warning("多次go_home未到桌面，强制force-stop+重启回桌面")
        hdc_shell(sn, f"aa force-stop {PACKAGE_NAME}", timeout=10)
        time.sleep(3)
        ops.go_home()

    time.sleep(5)
    hdc_shell(sn, f"aa force-stop {PACKAGE_NAME}", timeout=10)

    # D12：清理 snapshots 目录中的截图文件（保留目录结构）
    import glob
    for f in glob.glob(os.path.join(case_dir, "*.jpeg")):
        try:
            os.remove(f)
        except OSError:
            pass
    # 清理设备端临时文件
    hdc_shell(sn, 'shell "rm -f /data/local/tmp/layout_*.json /data/local/tmp/record.csv"', timeout=5)

    logger.info("全部执行结束")
    return results
