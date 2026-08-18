"""测试 NodeFinder 和 XPathLiteGenerator"""

import json
import os
import unittest

from ui_tree_helper.parser import HierarchyParser
from ui_tree_helper.finder import NodeFinder, XPathLiteGenerator


SAMPLE_PATH = os.path.join(os.path.dirname(__file__), "sample_hierarchy.json")


def load_sample() -> dict:
    with open(SAMPLE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


class TestNodeFinder(unittest.TestCase):

    def setUp(self):
        parser = HierarchyParser()
        raw = load_sample()
        result = parser.parse(raw, window_size=(1080, 2400))
        self.finder = NodeFinder(result.flat_nodes)
        self.flat = result.flat_nodes
        self.root = result.root

    def test_by_text_unique(self):
        node = self.finder.by_text("确定")
        self.assertIsNotNone(node)
        self.assertEqual(node.text, "确定")
        self.assertEqual(node.id, "btn_confirm")

    def test_by_text_not_found(self):
        node = self.finder.by_text("不存在")
        self.assertIsNone(node)

    def test_by_text_index(self):
        # "WLAN" 出现两次
        first = self.finder.by_text("WLAN", index=0)
        second = self.finder.by_text("WLAN", index=1)
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertNotEqual(first._id, second._id)

    def test_by_text_out_of_range(self):
        node = self.finder.by_text("WLAN", index=5)
        self.assertIsNone(node)

    def test_by_text_contains(self):
        node = self.finder.by_text_contains("确")
        self.assertIsNotNone(node)
        self.assertEqual(node.text, "确定")

    def test_by_id(self):
        node = self.finder.by_id("btn_back")
        self.assertIsNotNone(node)
        self.assertEqual(node._type, "Button")
        self.assertEqual(node.text, "返回")

    def test_by_id_not_found(self):
        node = self.finder.by_id("nonexistent_id")
        self.assertIsNone(node)

    def test_by_type(self):
        buttons = self.finder.all_by_type("Button")
        self.assertEqual(len(buttons), 3)  # btn_back, btn_confirm, btn_cancel

    def test_by_description(self):
        node = self.finder.by_description("wifi状态")
        self.assertIsNotNone(node)
        self.assertEqual(node.text, "已连接")

    def test_by_clickable(self):
        node = self.finder.by_clickable(index=0)
        self.assertIsNotNone(node)
        self.assertTrue(node.clickable)

    def test_by_scrollable(self):
        node = self.finder.by_scrollable(index=0)
        self.assertIsNotNone(node)
        self.assertTrue(node.scrollable)

    def test_all_by_text(self):
        nodes = self.finder.all_by_text("WLAN")
        self.assertEqual(len(nodes), 2)

    def test_by_point(self):
        # 点击 (60, 150) 应该命中 "返回" 按钮 [20,110][100,190]
        node = self.finder.by_point(60, 150)
        self.assertIsNotNone(node)
        self.assertEqual(node.text, "返回")

    def test_by_point_smallest(self):
        # (60, 150) 同时在 Root[0,0][1080,2400] 和 Button[20,110][100,190] 内
        # 应该选面积最小的
        node = self.finder.by_point(60, 150)
        self.assertEqual(node._type, "Button")  # not Root

    def test_by_point_outside(self):
        node = self.finder.by_point(9999, 9999)
        self.assertIsNone(node)

    def test_children_of(self):
        root = self.root
        children = self.finder.children_of(root._id)
        self.assertEqual(len(children), 1)  # Column
        self.assertEqual(children[0]._type, "Column")

    def test_parent_of(self):
        col = self.root.children[0]
        parent = self.finder.parent_of(col._id)
        self.assertEqual(parent._id, self.root._id)

    def test_parent_of_root(self):
        parent = self.finder.parent_of(self.root._id)
        self.assertIsNone(parent)

    def test_by_xpath_lite_attribute_id(self):
        node = self.finder.by_xpath_lite("//*[@id='btn_back']")
        self.assertIsNotNone(node)
        self.assertEqual(node.text, "返回")

    def test_by_xpath_lite_attribute_text(self):
        node = self.finder.by_xpath_lite("//*[@text='确定']")
        self.assertIsNotNone(node)
        self.assertEqual(node.id, "btn_confirm")

    def test_by_xpath_lite_attribute_description(self):
        node = self.finder.by_xpath_lite("//*[@description='wifi状态']")
        self.assertIsNotNone(node)
        self.assertEqual(node.text, "已连接")

    def test_by_xpath_lite_structural(self):
        # /Root/Column/Row[1]/Button[1] -> "返回" 按钮
        node = self.finder.by_xpath_lite("/Root/Column/Row[1]/Button[1]")
        self.assertIsNotNone(node)
        self.assertEqual(node.text, "返回")

    def test_by_xpath_lite_structural_second_row(self):
        # /Root/Column/Column/Row[2] -> 蓝牙行
        node = self.finder.by_xpath_lite("/Root/Column/Column/Row[2]")
        self.assertIsNotNone(node)
        # 这行包含 "蓝牙" Text
        child_texts = [c.text for c in node.children]
        self.assertIn("蓝牙", child_texts)

    def test_by_xpath_lite_invalid(self):
        node = self.finder.by_xpath_lite("invalid_xpath")
        self.assertIsNone(node)


class TestXPathLiteGenerator(unittest.TestCase):

    def setUp(self):
        parser = HierarchyParser()
        raw = load_sample()
        result = parser.parse(raw)
        self.gen = XPathLiteGenerator(result.flat_nodes)
        self.flat = result.flat_nodes

    def test_unique_id(self):
        node = self._find_by_id("btn_back")
        xpath = self.gen.generate(node._id)
        self.assertEqual(xpath,("//*[@id='btn_back']"))

    def test_unique_text(self):
        # "确定" 同时有唯一 id 和唯一 text, id 优先级更高
        node = self._find_by_text("确定")
        xpath = self.gen.generate(node._id)
        self.assertEqual(xpath, "//*[@id='btn_confirm']")

    def test_duplicate_text_falls_to_structural(self):
        # "WLAN" 出现两次, 不能用 text, 要回退到结构路径
        node = self._find_by_text("WLAN")
        xpath = self.gen.generate(node._id)
        # 不应该是 //*[@text='WLAN']
        self.assertFalse(xpath.startswith("//*[@text='WLAN']"))
        # 应该是结构路径
        self.assertTrue(xpath.startswith("/Root"))

    def test_unique_description(self):
        # "已连接" 同时有唯一 text 和唯一 description, text 优先级更高
        node = self._find_by_desc("wifi状态")
        xpath = self.gen.generate(node._id)
        self.assertEqual(xpath, "//*[@text='已连接']")

    def test_nonexistent_id(self):
        xpath = self.gen.generate("nonexistent_id")
        self.assertEqual(xpath, "")

    def _find_by_text(self, text: str):
        for n in self.flat.values():
            if n.text == text:
                return n
        return None

    def _find_by_id(self, res_id: str):
        for n in self.flat.values():
            if n.id == res_id:
                return n
        return None

    def _find_by_desc(self, desc: str):
        for n in self.flat.values():
            if n.description == desc:
                return n
        return None


if __name__ == "__main__":
    unittest.main()
