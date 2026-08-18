"""真机 Demo: 连接设备 -> dump 控件树 -> 查找 -> 操作

使用方法:
    python run_demo.py [设备序列号]

    如果不传序列号, 会自动获取 hdc list targets 的第一个设备。
"""

import sys
import logging

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

from ui_tree_helper import UITreeHelper, DeviceWrapper, list_devices


def main():
    # 1. 获取设备序列号
    if len(sys.argv) > 1:
        serial = sys.argv[1]
    else:
        devices = list_devices()
        if not devices:
            print("未找到已连接的 HarmonyOS 设备")
            print("请确认: 1) 设备已连接 2) hdc 可用")
            sys.exit(1)
        serial = devices[0]
        print(f"自动选择设备: {serial}")

    # 2. 创建 UITreeHelper
    helper = UITreeHelper(serial=serial)

    # 3. 获取控件树
    print("\n--- 正在获取控件树 ---")
    result = helper.refresh()
    print(f"当前应用: {result.package_name} / {result.activity_name}")
    print(f"设备分辨率: {result.window_size}")
    print(f"节点数量: {len(result.flat_nodes)}")

    # 4. 打印控件树 (前3层)
    print("\n--- 控件树 (前3层) ---")
    helper.print_tree(max_depth=3)

    # 5. 查找节点示例
    print("\n--- 查找节点示例 ---")

    # 按文本查找
    # 尝试找一些常见的文本 (具体取决于当前界面)
    for text in ["设置", "确定", "返回", "取消"]:
        node = helper.find.by_text(text)
        if node:
            info = helper.node_info(node)
            print(f"  找到 text='{text}': {info['type']} xpath={info['xpath_lite']}")

    # 按类型查找所有可点击节点
    clickable_nodes = [n for n in result.flat_nodes.values() if n.clickable]
    print(f"\n  可点击节点: {len(clickable_nodes)} 个")
    for n in clickable_nodes[:5]:
        print(f"    - {n._type} text='{n.text}' id='{n.id}' center={n.center}")

    # 按 ID 查找
    all_ids = [n.id for n in result.flat_nodes.values() if n.id]
    if all_ids:
        print(f"\n  带 ID 的节点: {len(all_ids)} 个")
        for rid in all_ids[:5]:
            node = helper.find.by_id(rid)
            print(f"    - id='{rid}' type={node._type} text='{node.text}'")

    # 6. XPathLite 生成示例
    print("\n--- XPathLite 示例 ---")
    for n in list(result.flat_nodes.values())[:5]:
        xpath = helper.xpath_lite.generate(n._id)
        if xpath:
            print(f"  {n._type} text='{n.text[:20]}' -> {xpath}")

    # 7. 操作示例 (取消注释以执行)
    # print("\n--- 操作示例 ---")
    # node = helper.find.by_text("设置")
    # if node:
    #     print(f"点击 '设置' @ {node.center}")
    #     helper.click_node(node)

    print("\n--- 完成 ---")


if __name__ == "__main__":
    main()
