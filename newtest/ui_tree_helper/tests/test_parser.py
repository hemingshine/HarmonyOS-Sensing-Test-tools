"""测试 HierarchyParser"""

import json
import os
import unittest

from ui_tree_helper.parser import HierarchyParser
from ui_tree_helper.models import Bounds


SAMPLE_PATH = os.path.join(os.path.dirname(__file__), "sample_hierarchy.json")


def load_sample() -> dict:
    with open(SAMPLE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


class TestHierarchyParser(unittest.TestCase):

    def setUp(self):
        self.parser = HierarchyParser()
        self.raw = load_sample()
        self.result = self.parser.parse(
            self.raw, window_size=(1080, 2400),
            package_name="com.settings", activity_name="MainAbility"
        )

    def test_root_node(self):
        root = self.result.root
        self.assertIsNotNone(root)
        self.assertEqual(root._type, "Root")
        self.assertEqual(root._parentId, "")

    def test_flat_node_count(self):
        # Root + Column*2 + Row*4 + Button*3 + Text*5 = 15
        self.assertEqual(len(self.result.flat_nodes), 15)

    def test_bounds_parsing(self):
        root = self.result.root
        self.assertIsNotNone(root.bounds)
        self.assertEqual(root.bounds.x, 0)
        self.assertEqual(root.bounds.y, 0)
        self.assertEqual(root.bounds.width, 1080)
        self.assertEqual(root.bounds.height, 2400)

    def test_bounds_center(self):
        # btn_confirm bounds: [340,2200][740,2350] -> width=400, height=150
        btn = self._find_by_text("确定")
        self.assertIsNotNone(btn)
        self.assertEqual(btn.bounds.center_x, 340 + 200)  # 540
        self.assertEqual(btn.bounds.center_y, 2200 + 75)   # 2275

    def test_bool_parsing(self):
        btn_back = self._find_by_id("btn_back")
        self.assertIsNotNone(btn_back)
        self.assertTrue(btn_back.clickable)

        # "确定" 按钮 enabled="true"
        btn_confirm = self._find_by_id("btn_confirm")
        self.assertTrue(btn_confirm.enabled)

    def test_children_hierarchy(self):
        root = self.result.root
        self.assertEqual(len(root.children), 1)  # Column
        col = root.children[0]
        self.assertEqual(col._type, "Column")
        self.assertEqual(len(col.children), 2)  # Row(top bar) + Column(content)

    def test_parent_id_linkage(self):
        root = self.result.root
        col = root.children[0]
        self.assertEqual(col._parentId, root._id)

    def test_window_size(self):
        self.assertEqual(self.result.window_size, (1080, 2400))

    def test_package_name(self):
        self.assertEqual(self.result.package_name, "com.settings")

    def test_empty_input(self):
        result = self.parser.parse({})
        self.assertIsNone(result.root)
        self.assertEqual(len(result.flat_nodes), 0)

    def test_bounds_contains_point(self):
        btn = self._find_by_text("确定")
        # center point must be inside
        self.assertTrue(btn.bounds.contains_point(btn.bounds.center_x, btn.bounds.center_y))
        # outside point
        self.assertFalse(btn.bounds.contains_point(0, 0))

    def test_bounds_area(self):
        btn = self._find_by_text("确定")
        # 400 * 150 = 60000
        self.assertEqual(btn.bounds.area, 60000)

    def _find_by_text(self, text: str):
        for node in self.result.flat_nodes.values():
            if node.text == text:
                return node
        return None

    def _find_by_id(self, res_id: str):
        for node in self.result.flat_nodes.values():
            if node.id == res_id:
                return node
        return None


if __name__ == "__main__":
    unittest.main()
