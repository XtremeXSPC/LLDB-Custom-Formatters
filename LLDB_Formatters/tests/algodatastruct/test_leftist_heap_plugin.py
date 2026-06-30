# ============================================================================ #
"""
Unit tests for AlgoDataStruct LeftistHeap plugin extraction.

These tests pin the plugin-owned interpretation of the real ADS leftist heap
layout: `root_`, `size_`, and `Node{value,left,right,npl}` from the sibling
AlgoDataStruct headers.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import re
import unittest

from LLDB_Formatters.commands.diagnostics import format_extraction_report
from LLDB_Formatters.core.extraction import extract_supported_structure
from LLDB_Formatters.plugins.api import structure_summary_provider
from LLDB_Formatters.plugins.registry import FORMATTER_REGISTRY
from LLDB_Formatters.schema.export import serialize_extracted_structure
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue
from Pretty_LLDB_AlgoDataStruct.pretty_lldb_algodatastruct import (
    register as register_algodatastruct_plugin,
)
from Pretty_LLDB_AlgoDataStruct.pretty_lldb_algodatastruct.metadata import PLUGIN_NAME


def _plugin_entries():
    """Return formatter registry entries contributed by the ADS plugin."""

    return [
        entry for entry in FORMATTER_REGISTRY if entry.get("source_plugin") == PLUGIN_NAME
    ]


def _entry_matches_type(entry, type_name):
    """Return whether a formatter entry regex matches a concrete C++ type name."""

    return re.match(entry["regex"], type_name) is not None


def _null_node_ptr():
    """Build a null pointer-like mock for empty unique_ptr child storage."""

    return MockSBValue(
        value=0,
        is_pointer=True,
        type_name="std::unique_ptr<ads::heaps::LeftistHeap<int>::Node>",
    )


def _node_ptr(node):
    """Build a pointer-like mock for ADS unique_ptr node storage."""

    if node is None:
        return _null_node_ptr()
    address = node.GetAddress().GetFileAddress()
    return MockSBValue(
        value=address,
        pointee=node,
        is_pointer=True,
        type_name="std::unique_ptr<ads::heaps::LeftistHeap<int>::Node>",
    )


def _heap_node(value, *, address, left=None, right=None, npl=0):
    """Build one ADS LeftistHeap::Node mock."""

    return MockSBValue(
        children={
            "value": MockSBValue(value),
            "left": _node_ptr(left),
            "right": _node_ptr(right),
            "npl": MockSBValue(npl),
        },
        address=address,
        type_name="ads::heaps::LeftistHeap<int>::Node",
    )


def _heap_value(root, size):
    """Build one ADS LeftistHeap container mock."""

    return MockSBValue(
        children={
            "root_": _node_ptr(root),
            "size_": MockSBValue(size),
        },
        name="ads_leftist_heap",
        type_name="ads::heaps::LeftistHeap<int>",
    )


class TestAlgoDataStructLeftistHeapPlugin(unittest.TestCase):
    """Verify ADS leftist heap extraction through a custom tree model."""

    @classmethod
    def setUpClass(cls):
        """Register the AlgoDataStruct plugin once for leftist heap tests."""

        cls.plugin = register_algodatastruct_plugin()

    def test_leftist_heap_binding_covers_real_namespace_and_aliases(self):
        """Ensure summary bindings match real ADS heap namespace spellings."""

        entries = _plugin_entries()
        supported_names = (
            "ads::heaps::LeftistHeap<int>",
            "ads::heaps::MaxLeftistHeap<int>",
            "AlgoDataStruct::heaps::MinLeftistHeap<int>",
        )

        for type_name in supported_names:
            self.assertTrue(
                any(
                    entry["type"] == "summary"
                    and _entry_matches_type(entry, type_name)
                    and entry["function_path"]
                    == "LLDB_Formatters.plugins.api.structure_summary_provider"
                    for entry in entries
                ),
                type_name,
            )

    def test_extracts_leftist_heap_as_binary_tree(self):
        """Ensure LeftistHeap root storage normalizes through a custom tree extractor."""

        left = _heap_node(30, address=0x2000)
        right = _heap_node(40, address=0x3000)
        root = _heap_node(50, address=0x1000, left=left, right=right, npl=1)
        heap_value = _heap_value(root, 3)

        kind, extraction = extract_supported_structure(heap_value)
        report = format_extraction_report("ads_leftist_heap", heap_value, kind, extraction)
        summary = structure_summary_provider(heap_value, {})

        self.assertEqual(kind, "custom:algodatastruct_leftist_heap_tree")
        self.assertEqual([node.value for node in extraction.nodes], ["50", "30", "40"])
        self.assertEqual(extraction.size, 3)
        self.assertEqual(extraction.root_field, "root_")
        self.assertEqual(extraction.size_field, "size_")
        self.assertEqual(extraction.value_field, "value")
        self.assertEqual(extraction.child_mode, "binary")
        self.assertEqual(extraction.root_address, 0x1000)
        self.assertEqual(
            [(edge.source, edge.target) for edge in extraction.edges],
            [(0x1000, 0x2000), (0x1000, 0x3000)],
        )
        self.assertIn("size = 3, [50 -> 30 -> 40] (preorder)", summary)
        self.assertIn("algodatastruct_leftist_heap", report)
        self.assertIn("node_npl -> npl", report)
        self.assertIn("plugin_extractor", report)
        self.assertIn(PLUGIN_NAME, report)

    def test_leftist_heap_schema_marks_plugin_source(self):
        """Ensure schema export preserves ADS plugin provenance for LeftistHeap."""

        child = _heap_node(7, address=0x2000)
        root = _heap_node(9, address=0x1000, left=child, npl=1)
        heap_value = _heap_value(root, 2)

        kind, extraction = extract_supported_structure(heap_value)
        payload = serialize_extracted_structure(
            extraction,
            structure_kind=kind,
            type_name=heap_value.GetTypeName(),
            variable_name=heap_value.GetName(),
        )

        self.assertEqual(payload["plugin"], PLUGIN_NAME)
        self.assertEqual(payload["views"], ["tree"])
        self.assertEqual(payload["metadata"]["size"], 2)
        self.assertEqual(payload["metadata"]["root_field"], "root_")
        self.assertEqual(payload["nodes"][0]["value"], "9")
        self.assertEqual(payload["nodes"][0]["left_child_value"], 0x2000)

    def test_empty_leftist_heap_reports_empty_tree(self):
        """Ensure null root storage displays as an empty tree."""

        heap_value = _heap_value(None, 0)

        kind, extraction = extract_supported_structure(heap_value)
        summary = structure_summary_provider(heap_value, {})

        self.assertEqual(kind, "custom:algodatastruct_leftist_heap_tree")
        self.assertTrue(extraction.is_empty)
        self.assertEqual(extraction.size, 0)
        self.assertEqual(summary, "Tree is empty")

    def test_leftist_heap_extraction_respects_max_items(self):
        """Ensure bounded extraction surfaces truncation diagnostics."""

        left = _heap_node(30, address=0x2000)
        right = _heap_node(40, address=0x3000)
        root = _heap_node(50, address=0x1000, left=left, right=right, npl=1)
        heap_value = _heap_value(root, 3)

        _, extraction = extract_supported_structure(heap_value, max_items=2)
        warning_codes = {warning.code for warning in extraction.diagnostics.warnings}

        self.assertEqual([node.value for node in extraction.nodes], ["50", "30"])
        self.assertTrue(extraction.truncated)
        self.assertIn("truncated", warning_codes)

    def test_missing_leftist_heap_root_reports_unsupported_layout(self):
        """Ensure missing root_ produces actionable diagnostics."""

        heap_value = MockSBValue(
            children={"size_": MockSBValue(2)},
            name="broken_heap",
            type_name="ads::heaps::LeftistHeap<int>",
        )

        _, extraction = extract_supported_structure(heap_value)
        warning_codes = {warning.code for warning in extraction.diagnostics.warnings}

        self.assertEqual(
            extraction.error_message,
            "Unsupported AlgoDataStruct LeftistHeap layout: missing root_.",
        )
        self.assertIn("missing_root", warning_codes)


if __name__ == "__main__":
    unittest.main()
