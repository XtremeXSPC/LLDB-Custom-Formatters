# ============================================================================ #
"""
Unit tests for summary semantics around unsupported and partial structures.

This module verifies how list, tree, and graph summaries report unsupported
layouts, incomplete rendering, and depth-limited traversal in user-facing
formatter output.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest
from unittest.mock import patch

from LLDB_Formatters.core.config import g_config
from LLDB_Formatters.formatters.graph import GraphProvider
from LLDB_Formatters.formatters.linear import linear_container_summary_provider
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue, MockSBValueContainer
from LLDB_Formatters.formatters.tree import tree_summary_provider


def _invalid_value(name):
    """Build an invalid mock value used to simulate broken child resolution."""

    return MockSBValue(name=name, valid=False)


def _make_right_skewed_tree(depth):
    """Build a right-skewed mock tree used by depth-limit summary tests."""

    current = None
    for value in range(depth, 0, -1):
        current = MockSBValue(
            value,
            {"left": None, "right": current, "value": MockSBValue(value)},
        )
    return current


class TestSummarySemantics(unittest.TestCase):
    """Verify summary semantics for unsupported and partial renderings."""

    def test_linear_summary_reports_unsupported_layout(self):
        """Ensure linear summaries report unsupported layouts explicitly."""

        list_value = MockSBValue(
            children={"size": MockSBValue(0)},
            name="broken_list",
            type_name="MyList<int>",
        )

        summary = linear_container_summary_provider(list_value, {})

        self.assertEqual(summary, "Linear structure [unsupported layout]")

    def test_linear_summary_marks_partial_rendering_as_incomplete(self):
        """Ensure linear summaries mark partial rendering as incomplete."""

        node = MockSBValue(
            children={"value": MockSBValue(10), "next": _invalid_value("next")},
            name="node1",
            address=0x1000,
            type_name="Node<int>",
        )
        list_value = MockSBValue(
            children={"head": node, "size": MockSBValue(1)},
            name="partial_list",
            type_name="MyList<int>",
        )

        summary = linear_container_summary_provider(list_value, {})

        self.assertIn("size = 1", summary)
        self.assertIn("[10]", summary)
        self.assertTrue(summary.endswith("[incomplete]"))

    def test_tree_summary_reports_unsupported_layout(self):
        """Ensure tree summaries report unsupported layouts explicitly."""

        tree_value = MockSBValue(
            children={"size": MockSBValue(0)},
            name="broken_tree",
            type_name="MyBinaryTree<int>",
        )

        summary = tree_summary_provider(tree_value, {})

        self.assertEqual(summary, "Tree [unsupported layout]")

    def test_graph_summary_reports_unsupported_layout(self):
        """Ensure graph summaries report unsupported layouts explicitly."""

        graph_value = MockSBValue(
            children={"num_nodes": MockSBValue(0)},
            name="broken_graph",
            type_name="MyGraph<int>",
        )

        summary = GraphProvider(graph_value, {}).get_summary()

        self.assertEqual(summary, "Graph [unsupported layout]")

    def test_graph_summary_marks_partial_rendering_as_incomplete(self):
        """Ensure graph summaries mark partial rendering as incomplete."""

        node = MockSBValue(
            children={
                "value": MockSBValue(10),
                "neighbors": MockSBValueContainer([_invalid_value("neighbor")]),
            },
            name="node_a",
            type_name="MyGraphNode<int>",
        )
        graph_value = MockSBValue(
            children={
                "nodes": MockSBValueContainer([node]),
                "num_nodes": MockSBValue(1),
                "num_edges": MockSBValue(0),
            },
            name="partial_graph",
            type_name="MyGraph<int>",
        )

        summary = GraphProvider(graph_value, {}).get_summary()

        self.assertEqual(summary, "Graph | V = 1 | E = 0 [incomplete]")

    def test_tree_summary_marks_depth_limited_rendering_as_incomplete(self):
        """Ensure tree summaries mark depth-limited rendering as incomplete."""

        original_depth_limit = g_config.tree_max_depth
        g_config.tree_max_depth = 2
        try:
            tree_value = MockSBValue(
                children={"root": _make_right_skewed_tree(6), "size": MockSBValue(6)},
                name="deep_tree",
                type_name="MyBinaryTree<int>",
            )
            summary = tree_summary_provider(tree_value, {})
        finally:
            g_config.tree_max_depth = original_depth_limit

        self.assertIn("size = 6", summary)
        self.assertIn("[1 -> 2 -> 3 ...]", summary)
        self.assertTrue(summary.endswith("[incomplete]"))

    def test_tree_summary_returns_formatter_error_on_unexpected_exception(self):
        """Ensure tree summary providers fail closed with a stable error string."""

        with patch(
            "LLDB_Formatters.formatters.tree.extract_tree_structure",
            side_effect=RuntimeError("boom"),
        ):
            summary = tree_summary_provider(MockSBValue(type_name="MyBinaryTree<int>"), {})

        self.assertEqual(summary, "<formatter error: boom>")

    def test_graph_summary_returns_formatter_error_on_unexpected_exception(self):
        """Ensure graph container summaries fail closed with a stable error string."""

        with patch(
            "LLDB_Formatters.formatters.graph.extract_graph_structure",
            side_effect=RuntimeError("boom"),
        ):
            summary = GraphProvider(MockSBValue(type_name="MyGraph<int>"), {}).get_summary()

        self.assertEqual(summary, "<formatter error: boom>")


if __name__ == "__main__":
    unittest.main()
