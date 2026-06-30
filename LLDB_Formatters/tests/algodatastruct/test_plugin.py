# ============================================================================ #
"""
Unit tests for the external-style AlgoDataStruct Pretty LLDB plugin.

These tests validate the Phase 2A adapter-only integration path: AlgoDataStruct
containers register through the public plugin API and reuse the core extraction,
summary, and synthetic-provider machinery.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import re
import unittest

from LLDB_Formatters.commands.diagnostics import format_extraction_report
from LLDB_Formatters.core.extraction import extract_linear_structure, extract_tree_structure
from LLDB_Formatters.formatters.linear import linear_container_summary_provider
from LLDB_Formatters.plugins.api import get_registered_plugins
from LLDB_Formatters.plugins.registry import FORMATTER_REGISTRY
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue, MockSBValueContainer
from LLDB_Formatters.formatters.tree import tree_summary_provider
from Pretty_LLDB_AlgoDataStruct.pretty_lldb_algodatastruct import (
    register as register_algodatastruct_plugin,
)
from Pretty_LLDB_AlgoDataStruct.pretty_lldb_algodatastruct.metadata import PLUGIN_NAME


def _strip_ansi(text):
    """Remove ANSI color sequences from formatter summaries."""

    return (
        text.replace("\x1b[33m", "")
        .replace("\x1b[32m", "")
        .replace("\x1b[31m", "")
        .replace("\x1b[1;36m", "")
        .replace("\x1b[0m", "")
    )


def _plugin_entries():
    """Return formatter registry entries contributed by the AlgoDataStruct plugin."""

    return [
        entry for entry in FORMATTER_REGISTRY if entry.get("source_plugin") == PLUGIN_NAME
    ]


def _entry_matches_type(entry, type_name):
    """Return whether a formatter entry regex matches a concrete C++ type name."""

    return re.match(entry["regex"], type_name) is not None


def _tree_node_ptr(node):
    """Build a pointer-like mock for ADS tree node storage."""

    if node is None:
        return MockSBValue(value=0, is_pointer=True)
    return MockSBValue(
        value=node.GetAddress().GetFileAddress(),
        pointee=node,
        is_pointer=True,
    )


class TestAlgoDataStructPlugin(unittest.TestCase):
    """Verify the Phase 2A AlgoDataStruct plugin skeleton and adapters."""

    @classmethod
    def setUpClass(cls):
        """Register the plugin once for the focused test suite."""

        cls.plugin = register_algodatastruct_plugin()

    def test_registers_plugin_metadata_and_formatter_bindings(self):
        """Ensure plugin metadata and LLDB bindings are visible through public state."""

        plugin_names = {plugin.name for plugin in get_registered_plugins()}
        entries = _plugin_entries()

        self.assertIn(PLUGIN_NAME, plugin_names)
        self.assertEqual(len(entries), 12)
        self.assertTrue(
            any(
                entry["type"] == "summary"
                and _entry_matches_type(entry, "ads::lists::SinglyLinkedList<int>")
                and entry["function_path"]
                == "LLDB_Formatters.formatters.linear.linear_container_summary_provider"
                for entry in entries
            )
        )
        self.assertTrue(
            any(
                entry["type"] == "synthetic"
                and _entry_matches_type(
                    entry,
                    "AlgoDataStruct::trees::BinarySearchTree<int>",
                )
                and entry["class_path"] == "LLDB_Formatters.formatters.tree.TreeProvider"
                for entry in entries
            )
        )
        self.assertTrue(
            any(
                entry["type"] == "summary"
                and _entry_matches_type(
                    entry,
                    "ads::lists::CircularLinkedList<int>",
                )
                and entry["function_path"]
                == "LLDB_Formatters.plugins.api.structure_summary_provider"
                for entry in entries
            )
        )
        self.assertTrue(
            any(
                entry["type"] == "summary"
                and _entry_matches_type(
                    entry,
                    "ads::graphs::GraphAdjacencyList<int, double>",
                )
                and entry["function_path"]
                == "LLDB_Formatters.plugins.api.structure_summary_provider"
                for entry in entries
            )
        )
        self.assertTrue(
            any(
                entry["type"] == "summary"
                and _entry_matches_type(
                    entry,
                    "ads::heaps::LeftistHeap<int>",
                )
                and entry["function_path"]
                == "LLDB_Formatters.plugins.api.structure_summary_provider"
                for entry in entries
            )
        )
        self.assertTrue(
            any(
                entry["type"] == "summary"
                and _entry_matches_type(
                    entry,
                    "ads::arrays::DynamicArray<int>",
                )
                and entry["function_path"]
                == "LLDB_Formatters.plugins.api.structure_summary_provider"
                for entry in entries
            )
        )
        self.assertTrue(
            any(
                entry["type"] == "synthetic"
                and _entry_matches_type(
                    entry,
                    "ads::stacks::LinkedStack<int>",
                )
                and entry["class_path"] == "LLDB_Formatters.formatters.linear.LinearProvider"
                for entry in entries
            )
        )
        self.assertTrue(
            any(
                entry["type"] == "summary"
                and _entry_matches_type(
                    entry,
                    "ads::queues::CircularArrayQueue<int>",
                )
                and entry["function_path"]
                == "LLDB_Formatters.plugins.api.structure_summary_provider"
                for entry in entries
            )
        )

    def test_extracts_singly_linked_list_layout(self):
        """Ensure ADS singly linked lists normalize through plugin adapters."""

        node2 = MockSBValue(
            children={
                "data_": MockSBValue(20),
                "next_": None,
            },
            type_name="ads::SinglyLinkedListNode<int>",
        )
        node1 = MockSBValue(
            children={
                "data_": MockSBValue(10),
                "next_": node2,
            },
            type_name="ads::SinglyLinkedListNode<int>",
        )
        list_value = MockSBValue(
            children={
                "head_": node1,
                "size_": MockSBValue(2),
            },
            name="ads_list",
            type_name="ads::SinglyLinkedList<int>",
        )

        extraction = extract_linear_structure(list_value, max_items=10)
        report = format_extraction_report("ads_list", list_value, "linear", extraction)
        summary = _strip_ansi(linear_container_summary_provider(list_value, {}))

        self.assertEqual([node.value for node in extraction.nodes], ["10", "20"])
        self.assertEqual(extraction.head_field, "head_")
        self.assertEqual(extraction.value_field, "data_")
        self.assertEqual(extraction.next_field, "next_")
        self.assertFalse(extraction.is_doubly_linked)
        self.assertIn("size = 2, [10 -> 20]", summary)
        self.assertIn("plugin_adapter", report)
        self.assertIn(PLUGIN_NAME, report)

    def test_extracts_doubly_linked_list_layout(self):
        """Ensure ADS doubly linked node fields mark the chain as bidirectional."""

        node1 = MockSBValue(
            children={
                "value_": MockSBValue(10),
                "next_": None,
                "prev_": None,
            },
            type_name="ads::DoublyLinkedListNode<int>",
        )
        node2 = MockSBValue(
            children={
                "value_": MockSBValue(20),
                "next_": None,
                "prev_": node1,
            },
            type_name="ads::DoublyLinkedListNode<int>",
        )
        node1._children["next_"] = node2
        list_value = MockSBValue(
            children={
                "head_": node1,
                "length_": MockSBValue(2),
            },
            name="ads_dlist",
            type_name="ads::DoublyLinkedList<int>",
        )

        extraction = extract_linear_structure(list_value, max_items=10)

        self.assertEqual([node.value for node in extraction.nodes], ["10", "20"])
        self.assertEqual(extraction.size_field, "length_")
        self.assertEqual(extraction.value_field, "value_")
        self.assertTrue(extraction.is_doubly_linked)

    def test_extracts_binary_search_tree_layout(self):
        """Ensure ADS tree containers normalize root/value/child fields."""

        left = MockSBValue(
            children={
                "key_": MockSBValue(1),
                "left_": None,
                "right_": None,
            },
            type_name="ads::TreeNode<int>",
        )
        right = MockSBValue(
            children={
                "key_": MockSBValue(3),
                "left_": None,
                "right_": None,
            },
            type_name="ads::TreeNode<int>",
        )
        root = MockSBValue(
            children={
                "key_": MockSBValue(2),
                "left_": left,
                "right_": right,
            },
            type_name="ads::TreeNode<int>",
        )
        tree_value = MockSBValue(
            children={
                "root_": root,
                "node_count_": MockSBValue(3),
            },
            name="ads_tree",
            type_name="ads::BinarySearchTree<int>",
        )

        extraction = extract_tree_structure(tree_value, max_nodes=10)
        report = format_extraction_report("ads_tree", tree_value, "tree", extraction)
        summary = _strip_ansi(tree_summary_provider(tree_value, {}))

        self.assertEqual([node.value for node in extraction.nodes], ["2", "1", "3"])
        self.assertEqual(extraction.root_field, "root_")
        self.assertEqual(extraction.size_field, "node_count_")
        self.assertEqual(extraction.value_field, "key_")
        self.assertEqual(extraction.child_mode, "binary")
        self.assertEqual(len(extraction.edges), 2)
        self.assertIn("size = 3", summary)
        self.assertIn("[2 -> 1 -> 3]", summary)
        self.assertIn("plugin_adapter", report)
        self.assertIn(PLUGIN_NAME, report)

    def test_tree_bindings_cover_high_fit_algo_datastruct_names(self):
        """Ensure Phase 2A tree families match the plugin binding regex."""

        entries = _plugin_entries()
        supported_names = (
            "ads::trees::BinarySearchTree<int>",
            "ads::trees::AVLTree<int>",
            "ads::trees::RedBlackTree<int>",
            "AlgoDataStruct::trees::CompleteBinaryTree<int>",
            "ads::trees::NaryTree<int>",
        )

        for type_name in supported_names:
            self.assertTrue(
                any(
                    entry["type"] == "summary" and _entry_matches_type(entry, type_name)
                    for entry in entries
                ),
                type_name,
            )

    def test_extracts_nary_tree_layout(self):
        """Ensure ADS NaryTree child arrays normalize through plugin adapters."""

        leaf1 = MockSBValue(
            children={
                "data": MockSBValue(20),
                "parent_": None,
                "children_": MockSBValueContainer([]),
            },
            address=0x2000,
            type_name="ads::trees::NaryTree<int>::Node",
        )
        leaf2 = MockSBValue(
            children={
                "data": MockSBValue(30),
                "parent_": None,
                "children_": MockSBValueContainer([]),
            },
            address=0x3000,
            type_name="ads::trees::NaryTree<int>::Node",
        )
        root = MockSBValue(
            children={
                "data": MockSBValue(10),
                "parent_": None,
                "children_": MockSBValueContainer(
                    [_tree_node_ptr(leaf1), _tree_node_ptr(leaf2)]
                ),
            },
            address=0x1000,
            type_name="ads::trees::NaryTree<int>::Node",
        )
        tree_value = MockSBValue(
            children={
                "root_": _tree_node_ptr(root),
                "size_": MockSBValue(3),
            },
            name="ads_nary_tree",
            type_name="ads::trees::NaryTree<int>",
        )

        extraction = extract_tree_structure(tree_value, max_nodes=10)
        report = format_extraction_report("ads_nary_tree", tree_value, "tree", extraction)
        summary = _strip_ansi(tree_summary_provider(tree_value, {}))

        self.assertEqual([node.value for node in extraction.nodes], ["10", "20", "30"])
        self.assertEqual(extraction.root_field, "root_")
        self.assertEqual(extraction.size_field, "size_")
        self.assertEqual(extraction.value_field, "data")
        self.assertEqual(extraction.child_mode, "nary")
        self.assertEqual(extraction.root_address, 0x1000)
        self.assertEqual(
            [(edge.source, edge.target) for edge in extraction.edges],
            [(0x1000, 0x2000), (0x1000, 0x3000)],
        )
        self.assertIn("size = 3", summary)
        self.assertIn("[10 -> 20 -> 30]", summary)
        self.assertIn("plugin_adapter", report)
        self.assertIn("node_children -> children_", report)
        self.assertIn(PLUGIN_NAME, report)


if __name__ == "__main__":
    unittest.main()
