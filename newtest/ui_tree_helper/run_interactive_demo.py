"""交互式演示: 一步步展示 UITreeHelper 的用法"""

import sys
import io
import os
import logging

# Windows 终端 UTF-8 输出
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
logging.basicConfig(level=logging.WARNING)

from ui_tree_helper import UITreeHelper

SERIAL = os.environ.get('UI_TEST_SN', '')

print("=" * 60)
print("  UITreeHelper 交互式演示")
print("=" * 60)

# ============================================================
print("\n【第1步】连接设备并获取控件树")
print("-" * 40)
helper = UITreeHelper(serial=SERIAL)
result = helper.refresh()
print(f"  设备分辨率: {result.window_size}")
print(f"  当前应用:   {result.package_name}")
print(f"  控件节点数: {len(result.flat_nodes)}")

# ============================================================
print("\n【第2步】打印控件树 (前4层)")
print("-" * 40)
print("  (这就是当前屏幕上的所有 UI 控件)")
helper.print_tree(max_depth=4)

# ============================================================
print("\n【第3步】查找有文本的节点")
print("-" * 40)
text_nodes = [n for n in result.flat_nodes.values() if n.text.strip()]
print(f"  找到 {len(text_nodes)} 个带文本的节点:")
for n in text_nodes[:15]:
    print(f"    type={n._type:20s}  text=\"{n.text[:30]}\"  center={n.center}")
if len(text_nodes) > 15:
    print(f"    ... 还有 {len(text_nodes) - 15} 个")

# ============================================================
print("\n【第4步】查找有 ID 的节点")
print("-" * 40)
id_nodes = [n for n in result.flat_nodes.values() if n.id.strip()]
print(f"  找到 {len(id_nodes)} 个带 ID 的节点:")
for n in id_nodes[:10]:
    print(f"    id=\"{n.id[:40]}\"  type={n._type}  center={n.center}")
if len(id_nodes) > 10:
    print(f"    ... 还有 {len(id_nodes) - 10} 个")

# ============================================================
print("\n【第5步】查找可点击的节点")
print("-" * 40)
clickable = [n for n in result.flat_nodes.values() if n.clickable]
print(f"  找到 {len(clickable)} 个可点击节点:")
for n in clickable[:10]:
    label = n.text or n.id or "(无文本)"
    print(f"    [{label[:30]:30s}]  center={n.center}  bounds={n.bounds}")
if len(clickable) > 10:
    print(f"    ... 还有 {len(clickable) - 10} 个")

# ============================================================
print("\n【第6步】XPathLite 定位演示")
print("-" * 40)
print("  为前5个有文本的节点生成定位表达式:")
for n in text_nodes[:5]:
    xpath = helper.xpath_lite.generate(n._id)
    print(f"    text=\"{n.text[:20]:20s}\" -> {xpath}")

# ============================================================
print("\n【第7步】实际操作演示 (点击)")
print("-" * 40)
# 可点击节点通常没有直接文本(文本在子节点), 优先找有文本的, 其次找有ID的
demo_node = None
demo_label = ""

# 方式1: 找可点击且有文本的
for n in clickable:
    if n.text.strip() and n.bounds:
        demo_node = n
        demo_label = f"text=\"{n.text[:30]}\""
        break

# 方式2: 找可点击且有ID的, 展示子节点文本
if not demo_node:
    for n in clickable:
        if n.id.strip() and n.bounds:
            child_texts = [c.text for c in n.children if c.text.strip()]
            if child_texts:
                demo_node = n
                demo_label = f"id=\"{n.id[:30]}\" (含子文本: \"{child_texts[0][:20]}\")"
                break

# 方式3: 任意可点击节点
if not demo_node:
    for n in clickable:
        if n.bounds:
            demo_node = n
            demo_label = f"id=\"{n.id[:30] or '(无ID)'}\""
            break

if demo_node:
    print(f"  准备点击: type={demo_node._type} {demo_label} center={demo_node.center}")
    print(f"  等效命令: hdc shell uitest uiInput click {demo_node.bounds.center_x} {demo_node.bounds.center_y}")
    # 实际点击 (取消下面注释来执行)
    helper.click_node(demo_node)
    print("  (已注释掉实际点击, 取消注释即可执行)")
else:
    print("  未找到适合演示的节点")

# ============================================================
print("\n【第8步】等待元素出现")
print("-" * 40)
print("  helper.wait_for_text('首页', timeout=10)")
print("  会自动每秒刷新控件树, 直到找到文本为'首页'的节点")
print("  返回找到的节点, 超时返回 None")
print("  (适合页面跳转后等待新元素加载)")

# ============================================================
print("\n" + "=" * 60)
print("  日常使用速查")
print("=" * 60)
print("""
  helper = UITreeHelper(serial="FMR0223926019319")
  helper.refresh()                          # 获取控件树

  # --- 查找 ---
  helper.find.by_text("设置")               # 按文本
  helper.find.by_text("WLAN", index=1)      # 第2个同名
  helper.find.by_id("btn_confirm")          # 按ID
  helper.find.by_text_contains("搜索")      # 模糊匹配
  helper.find.by_point(540, 1000)           # 按坐标(返回最小节点)

  # --- 操作 ---
  helper.click_node(node)                   # 点击节点
  helper.click_text("确定")                  # 查找+点击一步完成
  helper.click_id("btn_back")               # 按ID查找+点击
  helper.swipe_on_node(node, "up", 300)     # 在节点上向上滑

  # --- 等待 ---
  helper.wait_for_text("首页", timeout=10)  # 等待文本出现
""")
