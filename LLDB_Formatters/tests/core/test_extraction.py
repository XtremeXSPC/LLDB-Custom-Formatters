# ============================================================================ #
"""
Unit tests for the shared extraction layer used by Pretty LLDB formatters.

This module verifies that list, tree, and graph extraction produces stable
normalized structures, resolves semantic fields correctly, and records
diagnostics for cycles, hidden layouts, and traversal limits.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest
from unittest.mock import Mock

from LLDB_Formatters.core.config import g_config
from LLDB_Formatters.core.extraction import (
    extract_graph_structure,
    extract_linear_structure,
    extract_tree_structure,
)
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue, MockSBValueContainer


def _make_raw_pointer(pointee, name="ptr", type_name="MockNode*"):
    """Build a mock raw pointer that optionally targets one mock node."""

    if pointee is None:
        return MockSBValue(value=0, is_pointer=True, name=name, type_name=type_name)
    return MockSBValue(
        value=id(pointee),
        is_pointer=True,
        name=name,
        type_name=type_name,
        pointee=pointee,
    )


def _make_debug_vector(items, type_name="std::__debug::vector<MockNode*>"):
    """Build a mock libstdc++ debug vector containing pointer elements."""

    elem_type = Mock()
    elem_type.GetByteSize.return_value = 8

    begin_addr = 0x1000
    address_map = {}
    for index, item in enumerate(items):
        address_map[begin_addr + (index * 8)] = _make_raw_pointer(
            item, name=f"[{index}]"
        )

    begin_ptr = MockSBValue(
        begin_addr, is_pointer=True, name="_M_start", type_name="MockNode**"
    )
    begin_ptr.GetType().GetPointeeType.return_value = elem_type
    end_ptr = MockSBValue(
        begin_addr + (len(items) * 8),
        is_pointer=True,
        name="_M_finish",
        type_name="MockNode**",
    )
    end_cap_ptr = MockSBValue(
        begin_addr + (len(items) * 8),
        is_pointer=True,
        name="_M_end_of_storage",
        type_name="MockNode**",
    )

    return MockSBValue(
        children={
            "safe": MockSBValue(name="safe", type_name="__gnu_debug::_Safe_container"),
            "base": MockSBValue(
                children={
                    "_M_impl": MockSBValue(
                        children={
                            "_M_start": begin_ptr,
                            "_M_finish": end_ptr,
                            "_M_end_of_storage": end_cap_ptr,
                        },
                        name="_M_impl",
                        type_name="_Vector_impl",
                    )
                },
                name="std::__cxx1998::vector<MockNode*>",
                type_name="std::__cxx1998::vector<MockNode*>",
            ),
            "cap": MockSBValue(name="cap", type_name="__gnu_debug::_Safe_vector"),
        },
        type_name=type_name,
        address_map=address_map,
    )


def _make_right_skewed_tree(depth):
    """Build a right-skewed mock tree with increasing values."""

    current = None
    for value in range(depth, 0, -1):
        current = MockSBValue(
            value,
            {"left": None, "right": current, "value": MockSBValue(value)},
            type_name="TreeNode<int>",
        )
    return current


def _hide_type_fields(value):
    """Hide reflected fields so extraction falls back to concrete children."""

    type_mock = value.GetType()
    type_mock.GetNumberOfFields.return_value = 0
    type_mock.GetFieldAtIndex.side_effect = IndexError("no fields exposed")


class TestExtractionLayer(unittest.TestCase):
    """Verify normalized extraction results across supported structures."""

    def test_extract_linear_structure_collects_nodes_and_diagnostics(self):
        """Ensure linear extraction records nodes, links, and matched fields."""

        node3 = MockSBValue(30, {"value": MockSBValue(30), "next": None, "prev": None})
        node2 = MockSBValue(20, {"value": MockSBValue(20), "next": node3, "prev": None})
        head = MockSBValue(children={"head": node2, "size": MockSBValue(2)})

        extraction = extract_linear_structure(head, max_items=10)

        self.assertEqual([node.value for node in extraction.nodes], ["20", "30"])
        self.assertEqual(extraction.size, 2)
        self.assertTrue(extraction.is_doubly_linked)
        self.assertEqual(extraction.head_field, "head")
        self.assertEqual(extraction.next_field, "next")
        self.assertEqual(extraction.value_field, "value")
        self.assertIn("container_head=head", extraction.diagnostics.compact_summary())

    def test_extract_linear_structure_reports_cycle(self):
        """Ensure linear extraction reports cycles through diagnostics."""

        node3 = MockSBValue(30, {"value": MockSBValue(30)}, type_name="Node<int>")
        node2 = MockSBValue(
            20, {"value": MockSBValue(20), "next": node3}, type_name="Node<int>"
        )
        head = MockSBValue(children={"head": node2}, type_name="MyList<int>")
        node3._children["next"] = node2

        extraction = extract_linear_structure(head, max_items=10)

        self.assertTrue(extraction.cycle_detected)
        self.assertEqual(
            [warning.code for warning in extraction.diagnostics.warnings],
            ["cycle_detected"],
        )

    def test_extract_linear_structure_falls_back_to_concrete_children_when_type_fields_are_hidden(
        self,
    ):
        """Ensure linear extraction still resolves fields when metadata is hidden."""

        node3 = MockSBValue(
            30, {"val": MockSBValue(30), "next": None}, type_name="Node<int>"
        )
        node2 = MockSBValue(
            20, {"val": MockSBValue(20), "next": node3}, type_name="Node<int>"
        )
        _hide_type_fields(node2)
        head = MockSBValue(
            children={"head": node2, "count": MockSBValue(2)},
            type_name="LinkedList<int>",
        )

        extraction = extract_linear_structure(head, max_items=10)

        self.assertIsNone(extraction.error_message)
        self.assertEqual([node.value for node in extraction.nodes], ["20", "30"])
        self.assertEqual(extraction.value_field, "val")
        self.assertEqual(extraction.next_field, "next")

    def test_extract_linear_structure_warns_when_node_resolution_uses_object_address_fallback(
        self,
    ):
        """Ensure diagnostics surface object-address fallback resolution once."""

        node2 = MockSBValue(
            20,
            {"value": MockSBValue(20), "next": None},
            type_name="std::shared_ptr<Node<int>>",
        )
        node1 = MockSBValue(
            10,
            {"value": MockSBValue(10), "next": node2},
            type_name="std::shared_ptr<Node<int>>",
        )
        list_value = MockSBValue(
            children={"head": node1, "size": MockSBValue(2)},
            type_name="LinkedList<int>",
        )

        extraction = extract_linear_structure(list_value, max_items=10)

        self.assertEqual([node.value for node in extraction.nodes], ["10", "20"])
        self.assertIn(
            "object_address_fallback",
            [warning.code for warning in extraction.diagnostics.warnings],
        )

    def test_extract_tree_structure_builds_nodes_and_edges(self):
        """Ensure tree extraction builds nodes, edges, and binary metadata."""

        left = MockSBValue(1, {"value": MockSBValue(1)})
        right = MockSBValue(3, {"value": MockSBValue(3)})
        root = MockSBValue(2, {"left": left, "right": right, "value": MockSBValue(2)})
        tree = MockSBValue(children={"root": root, "size": MockSBValue(3)})

        extraction = extract_tree_structure(tree)

        self.assertEqual(extraction.root_field, "root")
        self.assertEqual(extraction.size, 3)
        self.assertEqual(
            sorted(node.value for node in extraction.nodes), ["1", "2", "3"]
        )
        self.assertEqual(len(extraction.edges), 2)
        self.assertEqual(extraction.child_mode, "binary")

    def test_extract_tree_structure_falls_back_to_concrete_children_when_type_fields_are_hidden(
        self,
    ):
        """Ensure tree extraction falls back to concrete children when needed."""

        left = MockSBValue(1, {"value": MockSBValue(1)}, type_name="TreeNode<int>")
        right = MockSBValue(3, {"value": MockSBValue(3)}, type_name="TreeNode<int>")
        root = MockSBValue(
            2,
            {"left": left, "right": right, "value": MockSBValue(2)},
            type_name="TreeNode<int>",
        )
        for node in (left, right, root):
            _hide_type_fields(node)
        tree = MockSBValue(
            children={"root": root, "size": MockSBValue(3)}, type_name="Tree<int>"
        )

        extraction = extract_tree_structure(tree)

        self.assertIsNone(extraction.error_message)
        self.assertEqual(
            sorted(node.value for node in extraction.nodes), ["1", "2", "3"]
        )
        self.assertEqual(extraction.value_field, "value")
        self.assertEqual(extraction.child_mode, "binary")

    def test_extract_tree_structure_respects_depth_limit(self):
        """Ensure tree extraction stops when the configured depth limit is reached."""

        original_depth_limit = g_config.tree_max_depth
        g_config.tree_max_depth = 2
        try:
            tree = MockSBValue(
                children={"root": _make_right_skewed_tree(6), "size": MockSBValue(6)},
                type_name="Tree<int>",
            )
            extraction = extract_tree_structure(tree)
        finally:
            g_config.tree_max_depth = original_depth_limit

        self.assertEqual([node.value for node in extraction.nodes], ["1", "2", "3"])
        self.assertEqual(
            [warning.code for warning in extraction.diagnostics.warnings],
            ["depth_limit_reached"],
        )

    def test_extract_tree_structure_respects_node_limit(self):
        """Ensure tree extraction can stop early when a node cap is requested."""

        tree = MockSBValue(
            children={"root": _make_right_skewed_tree(6), "size": MockSBValue(6)}
        )

        extraction = extract_tree_structure(tree, max_nodes=2)

        self.assertEqual([node.value for node in extraction.nodes], ["1", "2"])
        self.assertTrue(extraction.truncated)
        self.assertIn(
            "truncated", [warning.code for warning in extraction.diagnostics.warnings]
        )

    def test_extract_graph_structure_builds_directional_edges(self):
        """Ensure graph extraction preserves directed adjacency edges."""

        node_c = MockSBValue(
            30, {"value": MockSBValue(30), "neighbors": MockSBValueContainer([])}
        )
        node_b = MockSBValue(
            20, {"value": MockSBValue(20), "neighbors": MockSBValueContainer([node_c])}
        )
        node_a = MockSBValue(
            10,
            {
                "value": MockSBValue(10),
                "neighbors": MockSBValueContainer([node_b, node_c]),
            },
        )
        graph = MockSBValue(
            children={
                "nodes": MockSBValueContainer([node_a, node_b, node_c]),
                "num_nodes": MockSBValue(3),
            }
        )

        extraction = extract_graph_structure(graph)

        self.assertEqual(extraction.nodes_field, "nodes")
        self.assertEqual(extraction.num_nodes, 3)
        addresses_by_value = {node.value: node.address for node in extraction.nodes}
        self.assertEqual(
            sorted((edge.source, edge.target) for edge in extraction.edges),
            sorted(
                [
                    (addresses_by_value["10"], addresses_by_value["20"]),
                    (addresses_by_value["10"], addresses_by_value["30"]),
                    (addresses_by_value["20"], addresses_by_value["30"]),
                ]
            ),
        )
        self.assertEqual(extraction.neighbors_field, "neighbors")

    def test_extract_graph_structure_falls_back_to_concrete_children_when_type_fields_are_hidden(
        self,
    ):
        """Ensure graph extraction resolves fields from concrete children when metadata is hidden."""

        node_b = MockSBValue(
            20,
            {"data": MockSBValue(20), "adjacency": MockSBValueContainer([])},
            type_name="GraphNode<int>",
        )
        node_a = MockSBValue(
            10,
            {"data": MockSBValue(10), "adjacency": MockSBValueContainer([node_b])},
            type_name="GraphNode<int>",
        )
        for node in (node_a, node_b):
            _hide_type_fields(node)
        graph = MockSBValue(
            children={
                "nodes": MockSBValueContainer([node_a, node_b]),
                "num_nodes": MockSBValue(2),
            },
            type_name="Graph<int>",
        )

        extraction = extract_graph_structure(graph)

        self.assertIsNone(extraction.error_message)
        self.assertEqual(sorted(node.value for node in extraction.nodes), ["10", "20"])
        self.assertEqual(extraction.value_field, "data")
        self.assertEqual(extraction.neighbors_field, "adjacency")

    def test_extract_graph_structure_supports_debug_vector_storage(self):
        """Ensure graph extraction supports libstdc++ debug vector storage."""

        node_c = MockSBValue(
            30,
            {
                "value": MockSBValue(30),
                "neighbors": _make_debug_vector(
                    [], type_name="std::__debug::vector<TestGraphNode<int>*>"
                ),
            },
            type_name="TestGraphNode<int>",
        )
        node_b = MockSBValue(
            20,
            {
                "value": MockSBValue(20),
                "neighbors": _make_debug_vector(
                    [node_c], type_name="std::__debug::vector<TestGraphNode<int>*>"
                ),
            },
            type_name="TestGraphNode<int>",
        )
        node_a = MockSBValue(
            10,
            {
                "value": MockSBValue(10),
                "neighbors": _make_debug_vector(
                    [node_b, node_c],
                    type_name="std::__debug::vector<TestGraphNode<int>*>",
                ),
            },
            type_name="TestGraphNode<int>",
        )
        graph = MockSBValue(
            children={
                "nodes": _make_debug_vector(
                    [node_a, node_b, node_c],
                    type_name="std::__debug::vector<TestGraphNode<int>*>",
                ),
                "num_nodes": MockSBValue(3),
            },
            type_name="MyGraph<int>",
        )

        extraction = extract_graph_structure(graph)

        self.assertEqual(
            sorted(node.value for node in extraction.nodes), ["10", "20", "30"]
        )
        addresses_by_value = {node.value: node.address for node in extraction.nodes}
        self.assertEqual(
            sorted((edge.source, edge.target) for edge in extraction.edges),
            sorted(
                [
                    (addresses_by_value["10"], addresses_by_value["20"]),
                    (addresses_by_value["10"], addresses_by_value["30"]),
                    (addresses_by_value["20"], addresses_by_value["30"]),
                ]
            ),
        )
        self.assertEqual(extraction.neighbors_field, "neighbors")

    def test_extract_graph_structure_respects_node_limit(self):
        """Ensure graph extraction can stop early when a node cap is requested."""

        node_c = MockSBValue(
            30, {"value": MockSBValue(30), "neighbors": MockSBValueContainer([])}
        )
        node_b = MockSBValue(
            20, {"value": MockSBValue(20), "neighbors": MockSBValueContainer([node_c])}
        )
        node_a = MockSBValue(
            10,
            {"value": MockSBValue(10), "neighbors": MockSBValueContainer([node_b])},
        )
        graph = MockSBValue(
            children={
                "nodes": MockSBValueContainer([node_a, node_b, node_c]),
                "num_nodes": MockSBValue(3),
            }
        )

        extraction = extract_graph_structure(graph, max_nodes=2)

        self.assertEqual(len(extraction.nodes), 2)
        self.assertTrue(extraction.truncated)
        self.assertIn(
            "truncated", [warning.code for warning in extraction.diagnostics.warnings]
        )


if __name__ == "__main__":
    unittest.main()
