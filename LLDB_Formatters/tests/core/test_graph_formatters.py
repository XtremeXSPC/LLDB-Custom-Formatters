# ============================================================================ #
"""
Unit tests for graph synthetic providers and node summary helpers.

This module verifies synthetic graph children, one-line graph summaries, and
node neighbor summaries, including truncation behavior and color handling.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest
from unittest.mock import patch

from LLDB_Formatters.core.config import g_config
from LLDB_Formatters.formatters.graph import GraphProvider, graph_node_summary_provider
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue, MockSBValueContainer


class TestGraphFormatters(unittest.TestCase):
    """Verify graph synthetic providers and node summary formatting."""

    @classmethod
    def setUpClass(cls):
        """Build a reusable mock graph fixture shared by the suite."""

        cls.node_d = MockSBValue(
            40, {"value": MockSBValue(40), "neighbors": MockSBValueContainer([])}
        )

        cls.node_c = MockSBValue(
            30,
            {"value": MockSBValue(30), "neighbors": MockSBValueContainer([cls.node_d])},
        )

        cls.node_b = MockSBValue(
            20,
            {"value": MockSBValue(20), "neighbors": MockSBValueContainer([cls.node_c])},
        )

        cls.node_a = MockSBValue(
            10,
            {
                "value": MockSBValue(10),
                "neighbors": MockSBValueContainer([cls.node_b, cls.node_c]),
            },
        )

        nodes_list = [cls.node_a, cls.node_b, cls.node_c, cls.node_d]
        cls.graph_obj = MockSBValue(
            children={
                "nodes": MockSBValueContainer(nodes_list),
                "num_nodes": MockSBValue(4),
                "num_edges": MockSBValue(3),
            }
        )

    def test_graph_provider_summary(self):
        """Ensure the graph provider exposes the expected one-line summary."""

        provider = GraphProvider(self.graph_obj, {})
        summary = provider.get_summary()
        self.assertEqual(summary, "Graph | V = 4 | E = 3")

    def test_graph_provider_children(self):
        """Ensure the graph provider exposes stable synthetic child access."""

        provider = GraphProvider(self.graph_obj, {})
        self.assertEqual(provider.num_children(), 4)
        child_at_1 = provider.get_child_at_index(1)

        self.assertIsNotNone(child_at_1)
        self.assertEqual(child_at_1.GetSummary(), "20")  # type: ignore
        self.assertIs(child_at_1, self.node_b)  # Should be the exact same object

    def test_graph_node_summary_simple(self):
        """Ensure node summaries show one outgoing neighbor succinctly."""

        summary = graph_node_summary_provider(self.node_c, {})
        plain_summary = summary.replace("\x1b[33m", "").replace("\x1b[0m", "")
        self.assertEqual(plain_summary, "30 -> [40]")

    def test_graph_node_summary_multiple_neighbors(self):
        """Ensure node summaries list multiple outgoing neighbors in order."""

        summary = graph_node_summary_provider(self.node_a, {})
        plain_summary = summary.replace("\x1b[33m", "").replace("\x1b[0m", "")
        self.assertEqual(plain_summary, "10 -> [20, 30]")

    def test_graph_node_summary_truncation(self):
        """Ensure node summaries truncate neighbor previews using the global limit."""

        original_max = g_config.graph_max_neighbors
        g_config.graph_max_neighbors = 1

        summary = graph_node_summary_provider(self.node_a, {})
        plain_summary = summary.replace("\x1b[33m", "").replace("\x1b[0m", "")

        self.assertEqual(plain_summary, "10 -> [20] ...")

        g_config.graph_max_neighbors = original_max

    def test_graph_node_summary_no_neighbors(self):
        """Ensure node summaries collapse to the node value when no neighbors exist."""

        summary = graph_node_summary_provider(self.node_d, {})
        plain_summary = summary.replace("\x1b[33m", "").replace("\x1b[0m", "")
        self.assertEqual(plain_summary, "40")

    def test_graph_node_summary_respects_no_color(self):
        """Ensure node summaries omit ANSI color codes when NO_COLOR is set."""

        with patch.dict(
            "os.environ",
            {"TERM_PROGRAM": "vscode", "NO_COLOR": "1"},
            clear=False,
        ):
            summary = graph_node_summary_provider(self.node_a, {})

        self.assertEqual(summary, "10 -> [20, 30]")
        self.assertNotIn("\x1b[", summary)

    def test_graph_node_summary_requests_only_one_extra_neighbor_for_truncation(self):
        """Ensure truncation requests only one extra neighbor from the iterator."""

        original_max = g_config.graph_max_neighbors
        g_config.graph_max_neighbors = 1
        try:
            neighbors = self.node_a.GetChildMemberWithName("neighbors")
            with patch(
                "LLDB_Formatters.formatters.graph.iter_container_values",
                return_value=[self.node_b, self.node_c],
            ) as iter_mock:
                plain_summary = (
                    graph_node_summary_provider(self.node_a, {})
                    .replace("\x1b[33m", "")
                    .replace("\x1b[0m", "")
                )
        finally:
            g_config.graph_max_neighbors = original_max

        iter_mock.assert_called_once_with(neighbors, max_items=2)
        self.assertEqual(plain_summary, "10 -> [20] ...")

    def test_graph_node_summary_returns_formatter_error_on_unexpected_exception(self):
        """Ensure node summaries fail closed with a stable formatter error string."""

        with patch(
            "LLDB_Formatters.formatters.graph.resolve_graph_node_schema",
            side_effect=RuntimeError("boom"),
        ):
            summary = graph_node_summary_provider(self.node_a, {})

        self.assertEqual(summary, "<formatter error: boom>")


if __name__ == "__main__":
    unittest.main()
