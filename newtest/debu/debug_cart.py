"""通用UI交互调试工具 — 基于InteractiveSession的感知→操作→验证闭环

与debug_cart.py旧版不同，本脚本不绑定任何特定App。
所有操作通过InteractiveSession的通用API完成。

用法:
    # 交互式调试（进入REPL循环）
    python debug_cart.py --sn <SN>

    # 调试购物车结算
    python debug_cart.py --sn <SN> --step checkout

    # 调试购物车删除
    python debug_cart.py --sn <SN> --step delete

    # 只感知当前页面（不操作）
    python debug_cart.py --sn <SN> --step dump

核心方法论（来自debug经验总结）：
1. 隔离：只调试出问题的那一步，不跑全流程
2. 截图确认：先截图看实际页面状态和按钮位置
3. 测试操作：用模块化函数测试该步骤的操作+感知
4. 验证结果：每步操作后截图验证是否生效
5. 稳定后才改代码：确认操作稳定后，再更新完整测试脚本
"""

import sys
import os
import time
import argparse
import logging

sys.path.insert(0, os.path.dirname(__file__))

from device_ops import DeviceOps
from perceive_tool import PerceiveTool
from ui_interact import InteractiveSession
from ui_tree_helper.utils import hdc_shell

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger("debug_ui")


def create_session(sn: str, snapshot_dir: str = ".") -> InteractiveSession:
    """创建InteractiveSession"""
    return InteractiveSession(sn, snapshot_dir=snapshot_dir)


def step_dump(session: InteractiveSession):
    """只感知当前页面，不操作——先看再动"""
    print("\n[感知] 当前页面状态:")
    r = session.dump("dump_only")
    return r


def step_checkout(session: InteractiveSession):
    """调试结算流程：全选 → 去结算 → 验证结算页

    每步操作前后都截图验证：
    1. 截图确认购物车状态（商品是否已选中）
    2. 全选checkbox（检查状态再toggle）
    3. 截图确认选中效果
    4. 点击去结算
    5. 截图验证是否进入结算页
    """
    print("\n" + "=" * 60)
    print("[调试] 购物车结算流程 — 每步截图验证")
    print("=" * 60)

    w, h = session.w, session.h

    # 1. 截图确认当前购物车状态
    print("\n--- 第1步: 截图确认购物车状态 ---")
    r = session.dump("checkout_1_cart_state")
    print(f"  page={r.page_type} cart_badge='{r.cart_badge}'")

    if r.page_type not in (session.pt.PAGE_CART,):
        print(f"  不在购物车页面(page={r.page_type})，需要先进入购物车")
        from cart_ops import enter_cart
        if not enter_cart(session.ops, session.pt):
            print("  进入购物车失败")
            return False
        r = session.dump("checkout_1b_cart_entered")
        print(f"  page={r.page_type} cart_badge='{r.cart_badge}'")

    # 2. 全选checkbox——先检查状态再决定是否点击
    print("\n--- 第2步: 全选checkbox ---")
    select_coord = session.find_checkbox(
        region=(0.0, 0.85, 0.15, 0.91),
        expect_selected=True  # 期望选中
    )
    if select_coord:
        print(f"  全选checkbox坐标: ({select_coord[0]},{select_coord[1]})")
        # toggle_checkbox内部会检查当前状态再决定是否点击
        result = session.toggle_checkbox(select_coord, expect_selected=True)
        print(f"  toggle结果: {result}")
    else:
        print("  未找到全选checkbox")

    # 3. 截图确认选中效果
    print("\n--- 第3步: 截图确认选中效果 ---")
    r = session.dump("checkout_2_after_select")
    # 检查商品checkbox状态
    checkbox_count = 0
    selected_count = 0
    session.ops.helper.refresh(fast=True)
    for nid, node in session.ops.helper.result.flat_nodes.items():
        if node._type == 'Checkbox' and node.bounds:
            if session.h * 0.3 < node.bounds.center_y < session.h * 0.85:
                checkbox_count += 1
                if node.text and "已选中" in node.text:
                    selected_count += 1
    print(f"  商品checkbox: {selected_count}/{checkbox_count} 已选中")

    # 4. 点击去结算
    print("\n--- 第4步: 点击去结算 ---")
    checkout_coord = session.find_button(
        text="去结算",
        region=(0.5, 0.85, 1.0, 0.91)
    )
    if checkout_coord:
        print(f"  去结算按钮坐标: ({checkout_coord[0]},{checkout_coord[1]})")
    else:
        print("  未找到去结算按钮")
        return False

    result = session.click_and_verify(
        checkout_coord,
        expected_page=session.pt.PAGE_CHECKOUT
    )
    print(f"  点击结果: {result}")

    # 5. 截图验证结算页
    print("\n--- 第5步: 验证是否进入结算页 ---")
    # 结算页UI树可能不含特征文本，需要多轮验证
    for attempt in range(5):
        r = session.perceive(f"checkout_verify_{attempt}")
        if r.page_type == session.pt.PAGE_CHECKOUT:
            print(f"  [OK] 确认进入结算页 (attempt={attempt})")
            return True

        # 结算页降级检测：nodes多+texts少+无TabBar
        session.ops.helper.refresh(fast=False)
        has_tabbar = any(t in r.texts for t in ["首页", "我的", "购物车"])
        if r.page_type == 'unknown' and len(r.texts) <= 8 and r.node_count > 50 and not has_tabbar:
            print(f"  [OK] 推断为结算页 (nodes={r.node_count}, texts={len(r.texts)})")
            return True

        # 检查结算页特征文本
        for n in session.ops.helper.result.flat_nodes.values():
            if n.text and ("确认订单" in n.text or "收货地址" in n.text or "提交订单" in n.text):
                print(f"  [OK] 检测到结算页特征: '{n.text}'")
                return True

        if r.page_type == session.pt.PAGE_CART:
            print(f"  仍在购物车，等待跳转... (attempt={attempt})")
        elif r.page_type == session.pt.PAGE_JD_HOME:
            print("  [FAIL] 跳回首页")
            return False

        time.sleep(3)

    print("  [FAIL] 未进入结算页")
    return False


def step_delete(session: InteractiveSession):
    """调试删除流程：管理 → 勾选 → 删除 → 确认 → 验证

    关键：删除后必须验证cart_badge是否减少
    """
    print("\n" + "=" * 60)
    print("[调试] 购物车删除流程 — 每步截图验证")
    print("=" * 60)

    from cart_ops import enter_edit_mode, select_cart_item, delete_selected, exit_edit_mode

    w, h = session.w, session.h

    # 1. 截图确认购物车状态
    print("\n--- 第1步: 截图确认购物车状态 ---")
    r = session.dump("delete_1_cart_state")
    badge_before = r.cart_badge
    print(f"  page={r.page_type} cart_badge='{badge_before}'")

    if badge_before in ('0', ''):
        print("  购物车为空，跳过删除")
        return True

    # 如果不在购物车页面，先进入
    if r.page_type not in (session.pt.PAGE_CART,):
        print(f"  不在购物车页面(page={r.page_type})，需要先进入购物车")
        from cart_ops import enter_cart
        if not enter_cart(session.ops, session.pt):
            print("  进入购物车失败")
            return False
        r = session.dump("delete_1b_cart_entered")
        badge_before = r.cart_badge
        print(f"  page={r.page_type} cart_badge='{badge_before}'")

    # 2. 进入编辑模式
    print("\n--- 第2步: 进入编辑模式 ---")
    if not enter_edit_mode(session.ops, session.pt):
        print("  [FAIL] 无法进入编辑模式")
        return False

    r = session.dump("delete_2_edit_mode")
    print(f"  编辑模式: page={r.page_type}")

    # 3. 勾选商品
    print("\n--- 第3步: 勾选商品 ---")
    if not select_cart_item(session.ops, session.pt):
        print("  [FAIL] 无法勾选商品")
        return False

    r = session.dump("delete_3_selected")
    print(f"  勾选后: page={r.page_type}")

    # 4. 删除+确认
    print("\n--- 第4步: 删除+确认 ---")
    if not delete_selected(session.ops, session.pt):
        print("  [FAIL] 删除操作失败")
        return False

    # 5. 验证删除结果——检查cart_badge
    print("\n--- 第5步: 验证删除结果 ---")
    time.sleep(2)
    r = session.dump("delete_4_after_delete")
    badge_after = r.cart_badge
    print(f"  badge: {badge_before} -> {badge_after}")

    try:
        if badge_after and int(badge_after) < int(badge_before):
            print(f"  [OK] cart_badge减少，删除生效")
        elif badge_after == badge_before:
            print(f"  [WARN] badge未变化，删除可能未生效")
            # 二次验证
            time.sleep(3)
            session.ops.helper.refresh(fast=False)
            r2 = session.perceive("delete_4b_retry")
            if r2.cart_badge == badge_before:
                print(f"  [FAIL] 二次验证badge仍为{badge_before}，删除未生效")
                exit_edit_mode(session.ops, session.pt)
                return False
            print(f"  [OK] 二次验证badge变为{r2.cart_badge}")
    except (ValueError, TypeError):
        print(f"  badge非数字: before={badge_before}, after={badge_after}")

    # 6. 退出编辑模式
    print("\n--- 第6步: 退出编辑模式 ---")
    exit_edit_mode(session.ops, session.pt)
    r = session.dump("delete_5_done")
    print(f"  最终: page={r.page_type} cart_badge='{r.cart_badge}'")

    return True


def step_interactive(session: InteractiveSession):
    """交互式REPL——输入命令实时调试

    命令:
        dump          - 感知当前页面
        click x y     - 点击坐标
        swipe x1 y1 x2 y2 - 滑动
        back          - 按Back键
        home          - 按Home键
        refresh       - 刷新UI树
        checkbox      - 查找checkbox
        button [text] - 查找按钮
        quit          - 退出
    """
    print("\n交互式调试 (输入help查看命令)")
    while True:
        try:
            cmd = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not cmd:
            continue
        parts = cmd.split()
        action = parts[0].lower()

        if action == "quit" or action == "exit":
            break
        elif action == "dump":
            session.dump("interactive")
        elif action == "click" and len(parts) >= 3:
            x, y = int(parts[1]), int(parts[2])
            wait = int(parts[3]) if len(parts) > 3 else 2
            print(f"点击 ({x},{y}) 等待{wait}s")
            session.pt.coord_click(x, y, wait)
            time.sleep(1)
            session.dump("after_click")
        elif action == "swipe" and len(parts) >= 5:
            x1, y1, x2, y2 = int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4])
            speed = int(parts[5]) if len(parts) > 5 else 5440
            hdc_shell(session.ops.sn, f"uitest uiInput swipe {x1} {y1} {x2} {y2} {speed}", timeout=10)
            time.sleep(1)
        elif action == "back":
            session.go_back()
        elif action == "home":
            session.ops.go_home()
        elif action == "refresh":
            session.ops.helper.refresh(fast=True)
            print("UI树已刷新")
        elif action == "checkbox":
            region = None
            if len(parts) >= 5:
                region = tuple(float(p) for p in parts[1:5])
            coord = session.find_checkbox(region=region)
            print(f"checkbox坐标: {coord}")
        elif action == "button":
            text = parts[1] if len(parts) > 1 else None
            region = None
            if len(parts) >= 6:
                region = tuple(float(p) for p in parts[2:6])
            coord = session.find_button(text=text, region=region)
            print(f"按钮坐标: {coord}")
        elif action == "help":
            print("""
dump          - 感知当前页面
click x y [w] - 点击坐标(x,y)，等待w秒
swipe x1 y1 x2 y2 [speed] - 滑动
back          - 按Back键
home          - 按Home键
refresh       - 刷新UI树
checkbox [r1 r2 r3 r4] - 查找checkbox(可选区域)
button [text] [r1 r2 r3 r4] - 查找按钮
quit          - 退出""")
        else:
            print(f"未知命令: {cmd}，输入help查看帮助")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="通用UI交互调试工具")
    parser.add_argument("-s", "--sn", default=os.environ.get('UI_TEST_SN', ''), help="设备序列号")
    parser.add_argument("--step", choices=["dump", "checkout", "delete", "interactive"],
                        default="interactive", help="调试步骤")
    parser.add_argument("--dir", default=".", help="截图保存目录")
    args = parser.parse_args()

    session = create_session(args.sn, snapshot_dir=args.dir)

    if args.step == "dump":
        step_dump(session)
    elif args.step == "checkout":
        step_checkout(session)
    elif args.step == "delete":
        step_delete(session)
    elif args.step == "interactive":
        step_interactive(session)
