"""测试 UITreeHelper 核心类 (mock 模式, 不需要真机)"""

import json
import os
import unittest
from unittest.mock import MagicMock, patch

from ui_tree_helper.core import UITreeHelper
from ui_tree_helper.models import Node, Bounds


SAMPLE_PATH = os.path.join(os.path.dirname(__file__), "sample_hierarchy.json")


def load_sample() -> dict:
    with open(SAMPLE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


class TestUITreeHelperMock(unittest.TestCase):
    """使用 mock 数据测试, 不需要真机"""

    def setUp(self):
        self.helper = UITreeHelper()  # 无 serial, 纯 mock
        self.raw = load_sample()
        self.helper.inject_hierarchy(
            self.raw,
            window_size=(1080, 2400),
            package_name="com.settings",
            activity_name="MainAbility"
        )

    def test_refresh_after_inject(self):
        self.assertIsNotNone(self.helper.result)
        self.assertEqual(len(self.helper.result.flat_nodes), 15)

    def test_find_by_text(self):
        node = self.helper.find.by_text("确定")
        self.assertIsNotNone(node)
        self.assertEqual(node.id, "btn_confirm")

    def test_find_by_id(self):
        node = self.helper.find.by_id("btn_cancel")
        self.assertIsNotNone(node)
        self.assertEqual(node.text, "取消")

    def test_find_not_loaded_raises(self):
        helper2 = UITreeHelper()
        with self.assertRaises(RuntimeError):
            _ = helper2.find

    def test_click_node_calls_tap(self):
        node = self.helper.find.by_text("确定")
        self.assertIsNotNone(node)
        # mock tap 方法
        self.helper._device.tap = MagicMock()
        self.helper.click_node(node)
        # 验证 tap 参数: center of [340,2200][740,2350] = (540, 2275)
        self.helper._device.tap.assert_called_once_with(540, 2275)

    def test_click_node_with_offset(self):
        node = self.helper.find.by_text("确定")
        self.helper._device.tap = MagicMock()
        self.helper.click_node(node, offset_x=10, offset_y=-5)
        self.helper._device.tap.assert_called_once_with(550, 2270)

    def test_click_node_no_bounds_raises(self):
        node = Node(_id="test", _parentId="", _type="Test", bounds=None)
        with self.assertRaises(ValueError):
            self.helper.click_node(node)

    def test_swipe_on_node(self):
        node = self.helper.find.by_text("确定")
        self.helper._device.swipe = MagicMock()
        self.helper.swipe_on_node(node, "up", distance=200)
        # center = (540, 2275), up 200 -> (540, 2275, 540, 2075)
        self.helper._device.swipe.assert_called_once_with(540, 2275, 540, 2075, 1000)

    def test_swipe_invalid_direction(self):
        node = self.helper.find.by_text("确定")
        with self.assertRaises(ValueError):
            self.helper.swipe_on_node(node, "diagonal")

    def test_xpath_lite_roundtrip(self):
        """XPathLite 生成后能通过 by_xpath_lite 找回同一个节点"""
        node = self.helper.find.by_id("btn_back")
        xpath = self.helper.xpath_lite.generate(node._id)
        self.assertTrue(len(xpath) > 0)
        found = self.helper.find.by_xpath_lite(xpath)
        self.assertIsNotNone(found)
        self.assertEqual(found._id, node._id)

    def test_xpath_lite_unique_text_roundtrip(self):
        node = self.helper.find.by_text("取消")
        xpath = self.helper.xpath_lite.generate(node._id)
        found = self.helper.find.by_xpath_lite(xpath)
        self.assertEqual(found._id, node._id)

    def test_node_info(self):
        node = self.helper.find.by_id("btn_confirm")
        info = self.helper.node_info(node)
        self.assertEqual(info["type"], "Button")
        self.assertEqual(info["text"], "确定")
        self.assertEqual(info["id"], "btn_confirm")
        self.assertIn("xpath_lite", info)
        self.assertTrue(info["clickable"])

    def test_print_tree_no_crash(self):
        # 确保不会抛异常
        try:
            self.helper.print_tree(max_depth=3)
        except Exception as e:
            self.fail(f"print_tree crashed: {e}")

    def test_window_size(self):
        self.assertEqual(self.helper.result.window_size, (1080, 2400))

    def test_package_name(self):
        self.assertEqual(self.helper.result.package_name, "com.settings")

    def test_multiple_refresh(self):
        """多次 inject 不会累积旧数据"""
        self.helper.inject_hierarchy(self.raw)
        self.assertEqual(len(self.helper.result.flat_nodes), 15)
        # 注入更小的树
        small = {
            "attributes": {"type": "Root", "bounds": "[0,0][100][200]"},
            "children": []
        }
        self.helper.inject_hierarchy(small)
        self.assertEqual(len(self.helper.result.flat_nodes), 1)

    def test_duplicate_text_find_all(self):
        nodes = self.helper.find.all_by_text("WLAN")
        self.assertEqual(len(nodes), 2)

    def test_duplicate_text_indexed_find(self):
        first = self.helper.find.by_text("WLAN", index=0)
        second = self.helper.find.by_text("WLAN", index=1)
        self.assertNotEqual(first._id, second._id)
        # 第一个 WLAN 在第一行 (bounds.y=300)
        # 第二个 WLAN 在第三行 (bounds.y=560)
        self.assertTrue(first.bounds.y < second.bounds.y)

    def test_by_point_hit_test(self):
        # 点击 "蓝牙" 文本区域 [40,430][300,510] 中心 = (170, 470)
        node = self.helper.find.by_point(170, 470)
        self.assertIsNotNone(node)
        self.assertEqual(node.text, "蓝牙")


class TestUITreeHelperEdgeCases(unittest.TestCase):
    """边界条件测试"""

    def test_empty_hierarchy(self):
        helper = UITreeHelper()
        helper.inject_hierarchy({})
        self.assertIsNone(helper.result.root)
        self.assertEqual(len(helper.result.flat_nodes), 0)

    def test_single_node(self):
        helper = UITreeHelper()
        raw = {
            "attributes": {"type": "App", "bounds": "[0,0][1080,2400]"},
            "children": []
        }
        helper.inject_hierarchy(raw)
        self.assertIsNotNone(helper.result.root)
        self.assertEqual(helper.result.root._type, "App")

    def test_deep_nesting(self):
        """深层嵌套不会栈溢出"""
        helper = UITreeHelper()
        # 构建深度 50 的链
        current = {"attributes": {"type": f"Level50", "bounds": "[0,0][100,100]"}, "children": []}
        for i in range(49, 0, -1):
            current = {"attributes": {"type": f"Level{i}", "bounds": "[0,0][100,100]"}, "children": [current]}
        helper.inject_hierarchy(current)
        self.assertEqual(len(helper.result.flat_nodes), 50)

    def test_missing_bounds(self):
        """节点没有 bounds 不会崩溃"""
        helper = UITreeHelper()
        raw = {
            "attributes": {"type": "Root"},
            "children": [
                {"attributes": {"type": "Text", "text": "hello"}, "children": []}
            ]
        }
        helper.inject_hierarchy(raw)
        node = helper.find.by_text("hello")
        self.assertIsNotNone(node)
        self.assertIsNone(node.bounds)
        self.assertIsNone(node.center)

    def test_unicode_text(self):
        """中文和特殊字符"""
        helper = UITreeHelper()
        raw = {
            "attributes": {"type": "Root", "bounds": "[0,0][100,100]"},
            "children": [
                {"attributes": {"type": "Text", "text": "你好世界🌍"}, "children": []}
            ]
        }
        helper.inject_hierarchy(raw)
        node = helper.find.by_text("你好世界🌍")
        self.assertIsNotNone(node)
        xpath = helper.xpath_lite.generate(node._id)
        found = helper.find.by_xpath_lite(xpath)
        self.assertEqual(found._id, node._id)


if __name__ == "__main__":
    unittest.main()
