# ============================================================================ #
"""
Unit tests for synthetic child providers and supporting configuration helpers.

This module verifies synthetic child enumeration for list, tree, and graph
providers, shared caching behavior, traversal limits, and parsing of synthetic
child indices used by debugger integrations.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest
from unittest.mock import patch

from LLDB_Formatters.commands.config_command import formatter_config_command
from LLDB_Formatters.core.config import g_config
from LLDB_Formatters.formatters.graph import GraphProvider
from LLDB_Formatters.formatters.linear import LinearProvider
from LLDB_Formatters.core.synthetic_support import parse_synthetic_child_index
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue, MockSBValueContainer
from LLDB_Formatters.formatters.tree import TreeProvider


class MockResult:
    """Collect command output messages and errors for configuration tests."""

    def __init__(self):
        """Initialize an empty command result collector."""

        self.messages = []
        self.error = None

    def AppendMessage(self, message):
        """Record one emitted command message."""

        self.messages.append(message)

    def SetError(self, error):
        """Record the terminal error reported by the command."""

        self.error = error


def _null_pointer(name):
    """Build a null pointer mock with a stable synthetic name."""

    return MockSBValue(0, is_pointer=True, name=name, address=0)


def _linear_fixture():
    """Build a linked-list fixture used by synthetic linear provider tests."""

    node3 = MockSBValue(
        children={"value": MockSBValue(30), "next": _null_pointer("next")},
        name="node3",
        address=0x3000,
        type_name="Node<int>",
    )
    node2 = MockSBValue(
        children={"value": MockSBValue(20), "next": node3},
        name="node2",
        address=0x2000,
        type_name="Node<int>",
    )
    node1 = MockSBValue(
        children={"value": MockSBValue(10), "next": node2},
        name="node1",
        address=0x1000,
        type_name="Node<int>",
    )
    address_map = {
        0x1000: node1,
        0x2000: node2,
        0x3000: node3,
    }
    container = MockSBValue(
        children={"head": node1, "size": MockSBValue(3)},
        name="my_list",
        type_name="MyList<int>",
        address_map=address_map,
    )
    return container


def _tree_fixture():
    """Build a balanced binary-tree fixture used by traversal tests."""

    left = MockSBValue(
        children={
            "left": _null_pointer("left"),
            "right": _null_pointer("right"),
            "value": MockSBValue(1),
        },
        name="left",
        address=0x1100,
        type_name="TreeNode<int>",
    )
    right = MockSBValue(
        children={
            "left": _null_pointer("left"),
            "right": _null_pointer("right"),
            "value": MockSBValue(3),
        },
        name="right",
        address=0x1300,
        type_name="TreeNode<int>",
    )
    root = MockSBValue(
        children={"left": left, "right": right, "value": MockSBValue(2)},
        name="root",
        address=0x1200,
        type_name="TreeNode<int>",
    )
    address_map = {
        0x1100: left,
        0x1200: root,
        0x1300: right,
    }
    container = MockSBValue(
        children={"root": root, "size": MockSBValue(3)},
        name="my_tree",
        type_name="MyBinaryTree<int>",
        address_map=address_map,
    )
    return container


def _graph_fixture():
    """Build a small directed graph fixture used by graph provider tests."""

    node3 = MockSBValue(
        children={"value": MockSBValue(30), "neighbors": MockSBValueContainer([])},
        name="node3",
        address=0x3300,
        type_name="MyGraphNode<int>",
    )
    node2 = MockSBValue(
        children={"value": MockSBValue(20), "neighbors": MockSBValueContainer([node3])},
        name="node2",
        address=0x3200,
        type_name="MyGraphNode<int>",
    )
    node1 = MockSBValue(
        children={"value": MockSBValue(10), "neighbors": MockSBValueContainer([node2])},
        name="node1",
        address=0x3100,
        type_name="MyGraphNode<int>",
    )
    return MockSBValue(
        children={
            "nodes": MockSBValueContainer([node1, node2, node3]),
            "num_nodes": MockSBValue(3),
            "num_edges": MockSBValue(2),
        },
        name="my_graph",
        type_name="MyGraph<int>",
    )


def _deep_tree_fixture(depth):
    """Build a deep right-skewed tree fixture with stable node addresses."""

    current = None
    address_map = {}
    for value in range(depth, 0, -1):
        node = MockSBValue(
            children={"left": None, "right": current, "value": MockSBValue(value)},
            name=f"node_{value}",
            address=0x4100 + value,
            type_name="TreeNode<int>",
        )
        address_map[node.GetAddress().GetFileAddress()] = node
        current = node

    return MockSBValue(
        children={"root": current, "size": MockSBValue(depth)},
        name="deep_tree",
        type_name="MyBinaryTree<int>",
        address_map=address_map,
    )


class TestSyntheticProviders(unittest.TestCase):
    """Verify synthetic child providers, limits, and helper parsing."""

    def test_formatter_config_lists_synthetic_max_children(self):
        """Ensure formatter_config lists the synthetic child limit setting."""

        result = MockResult()

        formatter_config_command(None, "", result, {})

        rendered = "\n".join(result.messages)
        self.assertIn("synthetic_max_children", rendered)

    def test_formatter_config_lists_visualization_max_nodes(self):
        """Ensure formatter_config exposes the visualization node limit setting."""

        result = MockResult()

        formatter_config_command(None, "", result, {})

        rendered = "\n".join(result.messages)
        self.assertIn("visualization_max_nodes", rendered)

    def test_linear_provider_exposes_indexed_children_in_list_order(self):
        """Ensure the linear provider exposes indexed children in traversal order."""

        original_limit = g_config.synthetic_max_children
        g_config.synthetic_max_children = 8
        try:
            provider = LinearProvider(_linear_fixture(), {})

            self.assertEqual(provider.num_children(), 3)

            first = provider.get_child_at_index(0)
            second = provider.get_child_at_index(1)
            third = provider.get_child_at_index(2)

            self.assertEqual(first.GetName(), "[0]")
            self.assertEqual(second.GetName(), "[1]")
            self.assertEqual(third.GetName(), "[2]")
            self.assertEqual(first.GetChildMemberWithName("value").GetSummary(), "10")
            self.assertEqual(second.GetChildMemberWithName("value").GetSummary(), "20")
            self.assertEqual(third.GetChildMemberWithName("value").GetSummary(), "30")
        finally:
            g_config.synthetic_max_children = original_limit

    def test_linear_provider_respects_synthetic_child_limit(self):
        """Ensure the linear provider respects the configured child limit."""

        original_limit = g_config.synthetic_max_children
        g_config.synthetic_max_children = 2
        try:
            provider = LinearProvider(_linear_fixture(), {})

            self.assertEqual(provider.num_children(), 2)
            self.assertEqual(provider.get_child_at_index(1).GetName(), "[1]")
            self.assertIsNone(provider.get_child_at_index(2))
        finally:
            g_config.synthetic_max_children = original_limit

    def test_linear_provider_caches_children_between_queries(self):
        """Ensure the linear provider caches extracted children between queries."""

        provider = LinearProvider(_linear_fixture(), {})

        with patch.object(provider, "update", wraps=provider.update) as update_spy:
            self.assertEqual(provider.num_children(), 3)
            self.assertEqual(provider.get_child_at_index(0).GetName(), "[0]")
            self.assertEqual(provider.get_child_at_index(1).GetName(), "[1]")

        self.assertEqual(update_spy.call_count, 1)

    def test_linear_provider_returns_safe_defaults_when_update_fails(self):
        """Ensure linear synthetic providers fail closed on unexpected exceptions."""

        provider = LinearProvider(_linear_fixture(), {})

        with patch(
            "LLDB_Formatters.formatters.linear.resolve_linear_container_schema",
            side_effect=RuntimeError("boom"),
        ):
            self.assertEqual(provider.num_children(), 0)
            self.assertIsNone(provider.get_child_at_index(0))

    def test_tree_provider_follows_selected_traversal_strategy(self):
        """Ensure the tree provider follows the configured traversal strategy."""

        original_strategy = g_config.tree_traversal_strategy
        original_limit = g_config.synthetic_max_children
        g_config.synthetic_max_children = 8
        try:
            tree_value = _tree_fixture()

            g_config.tree_traversal_strategy = "preorder"
            preorder_provider = TreeProvider(tree_value, {})
            preorder_values = [
                preorder_provider.get_child_at_index(index)
                .GetChildMemberWithName("value")
                .GetSummary()
                for index in range(preorder_provider.num_children())
            ]
            self.assertEqual(preorder_values, ["2", "1", "3"])

            g_config.tree_traversal_strategy = "inorder"
            inorder_provider = TreeProvider(tree_value, {})
            inorder_values = [
                inorder_provider.get_child_at_index(index)
                .GetChildMemberWithName("value")
                .GetSummary()
                for index in range(inorder_provider.num_children())
            ]
            self.assertEqual(inorder_values, ["1", "2", "3"])
        finally:
            g_config.tree_traversal_strategy = original_strategy
            g_config.synthetic_max_children = original_limit

    def test_graph_provider_respects_synthetic_child_limit(self):
        """Ensure the graph provider respects the configured child limit."""

        original_limit = g_config.synthetic_max_children
        g_config.synthetic_max_children = 2
        try:
            provider = GraphProvider(_graph_fixture(), {})

            self.assertEqual(provider.num_children(), 2)
            self.assertEqual(provider.get_child_at_index(0).GetName(), "node1")
            self.assertEqual(provider.get_child_at_index(1).GetName(), "node2")
            self.assertIsNone(provider.get_child_at_index(2))
        finally:
            g_config.synthetic_max_children = original_limit

    def test_graph_provider_caches_container_resolution_between_queries(self):
        """Ensure the graph provider caches extracted children between queries."""

        provider = GraphProvider(_graph_fixture(), {})

        with patch.object(provider, "update", wraps=provider.update) as update_spy:
            self.assertEqual(provider.num_children(), 3)
            self.assertEqual(provider.get_child_at_index(0).GetName(), "node1")
            self.assertEqual(provider.get_child_at_index(1).GetName(), "node2")

        self.assertEqual(update_spy.call_count, 1)

    def test_tree_provider_returns_safe_defaults_when_update_fails(self):
        """Ensure tree synthetic providers fail closed on unexpected exceptions."""

        provider = TreeProvider(_tree_fixture(), {})

        with patch(
            "LLDB_Formatters.formatters.tree.resolve_tree_container_schema",
            side_effect=RuntimeError("boom"),
        ):
            self.assertEqual(provider.num_children(), 0)
            self.assertIsNone(provider.get_child_at_index(0))

    def test_graph_provider_returns_safe_defaults_when_update_fails(self):
        """Ensure graph synthetic providers fail closed on unexpected exceptions."""

        provider = GraphProvider(_graph_fixture(), {})

        with patch(
            "LLDB_Formatters.formatters.graph.resolve_graph_container_schema",
            side_effect=RuntimeError("boom"),
        ):
            self.assertEqual(provider.num_children(), 0)
            self.assertIsNone(provider.get_child_at_index(0))

    def test_tree_provider_respects_tree_depth_limit(self):
        """Ensure the tree provider respects the configured depth limit."""

        original_depth_limit = g_config.tree_max_depth
        original_child_limit = g_config.synthetic_max_children
        g_config.tree_max_depth = 2
        g_config.synthetic_max_children = 8
        try:
            provider = TreeProvider(_deep_tree_fixture(6), {})
            values = [
                provider.get_child_at_index(index).GetChildMemberWithName("value").GetSummary()
                for index in range(provider.num_children())
            ]
        finally:
            g_config.tree_max_depth = original_depth_limit
            g_config.synthetic_max_children = original_child_limit

        self.assertEqual(values, ["1", "2", "3"])

    def test_parse_synthetic_child_index_accepts_only_ascii_non_negative_indices(self):
        """Ensure synthetic child indices accept only supported ASCII forms."""

        self.assertEqual(parse_synthetic_child_index("[12]"), 12)
        self.assertEqual(parse_synthetic_child_index("7"), 7)
        self.assertEqual(parse_synthetic_child_index("[-1]"), -1)
        self.assertEqual(parse_synthetic_child_index("[١٢]"), -1)


if __name__ == "__main__":
    unittest.main()
