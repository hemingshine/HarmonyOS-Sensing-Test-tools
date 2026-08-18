"""诊断修复模块: 读取失败快照, 分析原因, 生成修复建议

核心作用: Phase 3 Agent 介入时, 提供结构化的诊断结果

用法:
    from ui_tree_helper.diagnosis import DiagnosisEngine

    engine = DiagnosisEngine()
    result = engine.diagnose(snapshot_dir="./fail_snapshots/fail_1700000000")
    print(result.summary)           # 诊断摘要
    print(result.suggested_fix)     # 修复建议
    print(result.alternative_nodes) # 替代节点
"""

from __future__ import annotations
import json
import os
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .core import UITreeHelper
from .fail_snapshot import FailureSnapshot
from .finder import NodeFinder
from .parser import HierarchyParser
from .screen_summary import TreeSummarizer

logger = logging.getLogger(__name__)


@dataclass
class DiagnosisResult:
    """诊断结果"""
    # 诊断摘要
    summary: str = ""
    # 失败原因分类
    cause: str = ""  # "element_not_found" | "page_changed" | "timeout" | "unknown"
    # 原始选择器
    original_selector: str = ""
    # 建议的修复
    suggested_fix: str = ""
    # 替代节点列表 (可能是目标变了名字/ID)
    alternative_nodes: List[dict] = field(default_factory=list)
    # 屏幕摘要 (给 Agent 的上下文)
    screen_context: str = ""
    # 完整诊断报告 (给 Agent 的)
    full_report: str = ""


class DiagnosisEngine:
    """诊断引擎: 分析失败快照, 推断原因, 给出修复建议"""

    def diagnose(self, snapshot_dir: str) -> DiagnosisResult:
        """从快照目录诊断失败原因"""
        snapshot = FailureSnapshot.load(snapshot_dir)
        return self.diagnose_snapshot(snapshot)

    def diagnose_snapshot(self, snapshot: FailureSnapshot) -> DiagnosisResult:
        """从快照对象诊断"""
        result = DiagnosisResult()
        result.original_selector = snapshot.selector_used
        result.screen_context = snapshot.screen_summary

        # 解析 DOM 树
        helper = UITreeHelper()
        helper.inject_hierarchy(
            snapshot.dom_tree,
            window_size=snapshot.window_size,
            package_name=snapshot.package_name,
        )

        # 判断失败类型
        selector = snapshot.selector_used
        error = snapshot.error_message

        if "未找到文本" in error or "by_text" in selector:
            result.cause = "element_not_found"
            result = self._diagnose_text_not_found(helper, snapshot, result)

        elif "未找到 ID" in error or "by_id" in selector:
            result.cause = "element_not_found"
            result = self._diagnose_id_not_found(helper, snapshot, result)

        elif "超时" in error or "timeout" in error.lower():
            result.cause = "timeout"
            result = self._diagnose_timeout(helper, snapshot, result)

        else:
            result.cause = "unknown"
            result = self._diagnose_unknown(helper, snapshot, result)

        # 生成完整报告
        result.full_report = self._build_report(snapshot, result)

        return result

    def _diagnose_text_not_found(self, helper: UITreeHelper,
                                  snapshot: FailureSnapshot,
                                  result: DiagnosisResult) -> DiagnosisResult:
        """诊断: 文本未找到"""
        import re
        # 提取原始查找的文本
        m = re.search(r'by_text\("([^"]+)"', snapshot.selector_used)
        original_text = m.group(1) if m else ""

        if not original_text:
            result.summary = f"文本查找失败, 但无法解析选择器: {snapshot.selector_used}"
            return result

        # 1. 模糊匹配: 找包含原始文本的节点
        partial_matches = helper.find.all_by_text("")  # 先清空
        partial_matches = [
            n for n in helper.result.flat_nodes.values()
            if n.text.strip() and original_text in n.text
        ]

        # 2. 相似文本: 找长度/关键词接近的
        similar_matches = []
        all_texts = list(set(
            n.text.strip() for n in helper.result.flat_nodes.values()
            if n.text.strip()
        ))
        for text in all_texts:
            # 简单相似度: 共享字符比例
            if self._text_similarity(original_text, text) > 0.4:
                similar_matches.append(text)

        # 3. 同区域可点击节点
        summarizer = TreeSummarizer()
        summary = summarizer.summarize(helper.result)
        clickable_in_same_region = []
        for region_name, items in summary.regions.items():
            for item in items:
                node = item["node"]
                if node.clickable and node.text.strip():
                    clickable_in_same_region.append({
                        "text": node.text.strip()[:50],
                        "type": node._type,
                        "id": node.id,
                        "region": region_name,
                    })

        # 组装结果
        alternatives = []
        if partial_matches:
            result.summary = f"未找到精确文本 '{original_text}', 但找到包含该文本的节点"
            for n in partial_matches[:5]:
                alternatives.append({
                    "text": n.text.strip()[:50],
                    "type": n._type,
                    "id": n.id,
                    "match_type": "包含匹配",
                    "suggested_selector": f'by_text("{n.text.strip()[:50]}")',
                })
        elif similar_matches:
            result.summary = f"未找到文本 '{original_text}', 但找到相似文本"
            for text in similar_matches[:5]:
                alternatives.append({
                    "text": text,
                    "match_type": "相似匹配",
                    "suggested_selector": f'by_text("{text}")',
                })
        else:
            result.summary = f"未找到文本 '{original_text}', 且无相似文本, 页面可能已变化"

        result.alternative_nodes = alternatives

        # 修复建议
        if alternatives:
            best = alternatives[0]
            result.suggested_fix = (
                f"将选择器从 by_text(\"{original_text}\") "
                f"改为 by_text(\"{best['text']}\")"
            )
        else:
            result.suggested_fix = (
                f"文本 '{original_text}' 在当前页面不存在, "
                f"需要检查: 1)是否需要先滑动页面 2)是否页面已跳转 3)是否文本已变更"
            )

        return result

    def _diagnose_id_not_found(self, helper: UITreeHelper,
                                snapshot: FailureSnapshot,
                                result: DiagnosisResult) -> DiagnosisResult:
        """诊断: ID 未找到"""
        import re
        m = re.search(r'by_id\("([^"]+)"', snapshot.selector_used)
        original_id = m.group(1) if m else ""

        # 找相似 ID
        all_ids = list(set(
            n.id for n in helper.result.flat_nodes.values() if n.id.strip()
        ))
        similar_ids = [
            rid for rid in all_ids
            if self._text_similarity(original_id, rid) > 0.5
        ]

        if similar_ids:
            result.summary = f"未找到 ID '{original_id}', 但找到相似 ID"
            result.alternative_nodes = [
                {"id": rid, "match_type": "相似ID",
                 "suggested_selector": f'by_id("{rid}")'}
                for rid in similar_ids[:5]
            ]
            best = similar_ids[0]
            result.suggested_fix = f"将 by_id(\"{original_id}\") 改为 by_id(\"{best}\")"
        else:
            result.summary = f"未找到 ID '{original_id}', 且无相似 ID, 控件可能已删除"
            result.suggested_fix = (
                f"ID '{original_id}' 在当前页面不存在, "
                f"可能需要: 1)检查应用版本 2)使用文本选择器替代 3)查看屏幕摘要找替代"
            )

        return result

    def _diagnose_timeout(self, helper: UITreeHelper,
                          snapshot: FailureSnapshot,
                          result: DiagnosisResult) -> DiagnosisResult:
        """诊断: 超时"""
        result.summary = "操作超时, 页面可能未加载完成或网络延迟"
        result.suggested_fix = "增加等待时间, 或添加 wait_for_text 确认页面加载完成后再操作"
        return result

    def _diagnose_unknown(self, helper: UITreeHelper,
                          snapshot: FailureSnapshot,
                          result: DiagnosisResult) -> DiagnosisResult:
        """诊断: 未知原因"""
        result.summary = f"未知错误: {snapshot.error_message}"
        return result

    @staticmethod
    def _text_similarity(a: str, b: str) -> float:
        """简单的文本相似度 (Jaccard 字符集)"""
        if not a or not b:
            return 0.0
        set_a = set(a)
        set_b = set(b)
        intersection = len(set_a & set_b)
        union = len(set_a | set_b)
        return intersection / union if union > 0 else 0.0

    def _build_report(self, snapshot: FailureSnapshot,
                      result: DiagnosisResult) -> str:
        """生成完整诊断报告 (给 Agent 看的)"""
        lines = []
        lines.append("=" * 50)
        lines.append("诊断报告")
        lines.append("=" * 50)
        lines.append(f"失败原因: {result.cause}")
        lines.append(f"诊断摘要: {result.summary}")
        lines.append(f"原始选择器: {result.original_selector}")
        lines.append(f"建议修复: {result.suggested_fix}")
        if result.alternative_nodes:
            lines.append("")
            lines.append("替代节点:")
            for alt in result.alternative_nodes:
                lines.append(f"  - {alt}")
        lines.append("")
        lines.append("当前屏幕摘要:")
        lines.append(result.screen_context)
        return "\n".join(lines)
