# ============================================================================ #
"""
Unit tests for AlgoDataStruct sequence extractors.

These tests verify that ADS array-like containers register as plugin-backed
linear models and reuse Pretty LLDB summaries, diagnostics, and JSON schema
export without adding ADS-specific behavior to the core formatter modules.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest
from unittest.mock import Mock

from LLDB_Formatters.commands.diagnostics import format_extraction_report
from LLDB_Formatters.core.extraction import extract_supported_structure
from LLDB_Formatters.plugins.api import structure_summary_provider
from LLDB_Formatters.schema.export import serialize_extracted_structure
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue, MockSBValueContainer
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


def _value_texts(extraction):
    """Return extracted sequence values in traversal order."""

    return [node.value for node in extraction.nodes]


def _element_type(byte_size=4):
    """Return a mock LLDB element type with a stable byte size."""

    element_type = Mock()
    element_type.GetByteSize.return_value = byte_size
    return element_type


def _byte_storage(address, byte_size):
    """Return a byte-backed inline-storage mock at a stable address."""

    storage = MockSBValue(
        name="storage_",
        address=address,
        type_name=f"std::byte[{byte_size}]",
    )
    storage.GetType().GetByteSize.return_value = byte_size
    return storage


class TestAlgoDataStructSequencePlugin(unittest.TestCase):
    """Verify plugin-backed ADS array-like sequence extraction."""

    @classmethod
    def setUpClass(cls):
        """Register ADS plugin contributions for sequence tests."""

        register_algodatastruct_plugin()

    def test_extracts_dynamic_array_as_sequence(self):
        """Ensure DynamicArray storage becomes a core linear extraction."""

        array_value = MockSBValue(
            children={
                "data_": MockSBValueContainer(
                    [MockSBValue(10), MockSBValue(20), MockSBValue(30)]
                ),
                "size_": MockSBValue(3),
                "capacity_": MockSBValue(8),
            },
            name="numbers",
            type_name="ads::arrays::DynamicArray<int>",
        )

        kind, extraction = extract_supported_structure(array_value)
        report = format_extraction_report("numbers", array_value, "linear", extraction)
        summary = _strip_ansi(structure_summary_provider(array_value, {}))

        self.assertEqual(kind, "custom:algodatastruct_array_sequence")
        self.assertEqual(_value_texts(extraction), ["10", "20", "30"])
        self.assertEqual(extraction.size, 3)
        self.assertEqual(extraction.capacity, 8)
        self.assertEqual(extraction.capacity_field, "capacity_")
        self.assertEqual(extraction.sequence_kind, "vector")
        self.assertEqual(extraction.head_field, "data_")
        self.assertEqual(extraction.size_field, "size_")
        self.assertIsNone(extraction.front_index)
        self.assertIsNone(extraction.rear_index)
        self.assertTrue(extraction.is_contiguous)
        self.assertFalse(extraction.truncated)
        self.assertIn("size = 3, [10 -> 20 -> 30]", summary)
        self.assertIn("algodatastruct_sequence", report)
        self.assertIn("plugin_extractor", report)
        self.assertIn(PLUGIN_NAME, report)

    def test_extracts_circular_array_in_logical_order(self):
        """Ensure CircularArray summaries start from the logical front."""

        array_value = MockSBValue(
            children={
                "data_": MockSBValueContainer(
                    [MockSBValue(100), MockSBValue(200), MockSBValue(10), MockSBValue(20)]
                ),
                "head_": MockSBValue(2),
                "size_": MockSBValue(3),
                "capacity_": MockSBValue(4),
            },
            name="queue_storage",
            type_name="ads::arrays::CircularArray<int>",
        )

        kind, extraction = extract_supported_structure(array_value)
        summary = _strip_ansi(structure_summary_provider(array_value, {}))

        self.assertEqual(kind, "custom:algodatastruct_array_sequence")
        self.assertEqual(_value_texts(extraction), ["10", "20", "100"])
        self.assertEqual(extraction.size, 3)
        self.assertEqual(extraction.capacity, 4)
        self.assertEqual(extraction.capacity_field, "capacity_")
        self.assertEqual(extraction.sequence_kind, "ring")
        self.assertEqual(extraction.front_index, 0)
        self.assertEqual(extraction.rear_index, 2)
        self.assertTrue(extraction.is_contiguous)
        self.assertIn("size = 3, [10 -> 20 -> 100]", summary)

    def test_extracts_static_vector_capacity_metadata(self):
        """Ensure StaticVector exposes fixed inline capacity for grid views."""

        vector_value = MockSBValue(
            children={
                "storage_": MockSBValueContainer(
                    [MockSBValue(1), MockSBValue(2), MockSBValue(None), MockSBValue(None)]
                ),
                "size_": MockSBValue(2),
            },
            name="small_vector",
            type_name="ads::arrays::StaticVector<int, 4>",
        )

        kind, extraction = extract_supported_structure(vector_value)

        self.assertEqual(kind, "custom:algodatastruct_array_sequence")
        self.assertEqual(_value_texts(extraction), ["1", "2"])
        self.assertEqual(extraction.size, 2)
        self.assertEqual(extraction.capacity, 4)
        self.assertIsNone(extraction.capacity_field)
        self.assertEqual(extraction.sequence_kind, "vector")
        self.assertTrue(extraction.is_contiguous)

    def test_extracts_static_vector_from_byte_backed_storage(self):
        """Ensure StaticVector byte storage is materialized as typed elements."""

        storage = _byte_storage(0x5000, 16)
        vector_value = MockSBValue(
            children={
                "storage_": storage,
                "size_": MockSBValue(2),
            },
            name="small_vector",
            type_name="ads::arrays::StaticVector<int, 4>",
            address_map={
                0x5000: MockSBValue(1),
                0x5004: MockSBValue(2),
                0x5008: MockSBValue(99),
                0x500C: MockSBValue(100),
            },
        )
        vector_value.GetType().GetTemplateArgumentType.return_value = _element_type(4)

        kind, extraction = extract_supported_structure(vector_value)

        self.assertEqual(kind, "custom:algodatastruct_array_sequence")
        self.assertEqual(_value_texts(extraction), ["1", "2"])
        self.assertEqual(extraction.size, 2)
        self.assertEqual(extraction.capacity, 4)
        self.assertEqual(extraction.head_field, "storage_")

    def test_extracts_static_array_inline_storage(self):
        """Ensure fixed inline storage works without an explicit size field."""

        array_value = MockSBValue(
            children={
                "data_": MockSBValueContainer([MockSBValue(1), MockSBValue(2)]),
            },
            name="pair",
            type_name="ads::arrays::StaticArray<int, 2>",
        )

        kind, extraction = extract_supported_structure(array_value)

        self.assertEqual(kind, "custom:algodatastruct_array_sequence")
        self.assertEqual(_value_texts(extraction), ["1", "2"])
        self.assertEqual(extraction.size, 2)
        self.assertEqual(extraction.head_field, "data_")
        self.assertIsNone(extraction.size_field)

    def test_extracts_unqualified_plugin_bound_array_name(self):
        """Ensure plugin binding aliases and custom detection stay aligned."""

        array_value = MockSBValue(
            children={
                "data_": MockSBValueContainer([MockSBValue(4), MockSBValue(5)]),
                "size_": MockSBValue(2),
            },
            type_name="DynamicArray<int>",
        )

        kind, extraction = extract_supported_structure(array_value)

        self.assertEqual(kind, "custom:algodatastruct_array_sequence")
        self.assertEqual(_value_texts(extraction), ["4", "5"])

    def test_sequence_extractor_respects_max_items(self):
        """Ensure sequence extraction surfaces bounded traversal state."""

        array_value = MockSBValue(
            children={
                "data_": MockSBValueContainer(
                    [MockSBValue(10), MockSBValue(20), MockSBValue(30)]
                ),
                "size_": MockSBValue(3),
                "capacity_": MockSBValue(8),
            },
            type_name="ads::arrays::DynamicArray<int>",
        )

        _, extraction = extract_supported_structure(array_value, max_items=2)
        warning_codes = {warning.code for warning in extraction.diagnostics.warnings}

        self.assertEqual(_value_texts(extraction), ["10", "20"])
        self.assertTrue(extraction.truncated)
        self.assertIn("truncated", warning_codes)

    def test_sequence_schema_marks_plugin_source(self):
        """Ensure JSON export retains ADS plugin provenance for sequences."""

        array_value = MockSBValue(
            children={
                "data_": MockSBValueContainer([MockSBValue(7), MockSBValue(8)]),
                "size_": MockSBValue(2),
            },
            name="digits",
            type_name="ads::arrays::DynamicArray<int>",
        )

        kind, extraction = extract_supported_structure(array_value)
        payload = serialize_extracted_structure(
            extraction,
            structure_kind=kind,
            type_name=array_value.GetTypeName(),
            variable_name=array_value.GetName(),
        )

        self.assertEqual(payload["plugin"], PLUGIN_NAME)
        self.assertEqual(payload["views"], ["sequence", "linked-list"])
        self.assertEqual(payload["items"][0]["value"], "7")
        self.assertEqual(payload["metadata"]["size"], 2)

    def test_extracts_array_stack_from_top_when_complete(self):
        """Ensure stack storage uses LIFO display order when fully materialized."""

        stack_value = MockSBValue(
            children={
                "data_": MockSBValueContainer(
                    [MockSBValue(10), MockSBValue(20), MockSBValue(30)]
                ),
                "size_": MockSBValue(3),
                "capacity_": MockSBValue(8),
            },
            type_name="ads::stacks::ArrayStack<int>",
        )

        kind, extraction = extract_supported_structure(stack_value)
        summary = _strip_ansi(structure_summary_provider(stack_value, {}))

        self.assertEqual(kind, "custom:algodatastruct_storage_sequence")
        self.assertEqual(_value_texts(extraction), ["30", "20", "10"])
        self.assertEqual(extraction.head_field, "data_")
        self.assertIn("size = 3, [30 -> 20 -> 10]", summary)

    def test_extracts_static_queue_inline_ring_storage(self):
        """Ensure static queues preserve logical FIFO order."""

        queue_value = MockSBValue(
            children={
                "storage_": MockSBValueContainer(
                    [MockSBValue(99), MockSBValue(10), MockSBValue(20), MockSBValue(30)]
                ),
                "front_": MockSBValue(1),
                "size_": MockSBValue(3),
            },
            type_name="ads::queues::StaticQueue<int, 4>",
        )

        kind, extraction = extract_supported_structure(queue_value)

        self.assertEqual(kind, "custom:algodatastruct_storage_sequence")
        self.assertEqual(_value_texts(extraction), ["10", "20", "30"])
        self.assertEqual(extraction.head_field, "storage_")

    def test_extracts_static_queue_from_byte_backed_ring_storage(self):
        """Ensure StaticQueue byte storage preserves logical FIFO order."""

        storage = _byte_storage(0x6000, 16)
        queue_value = MockSBValue(
            children={
                "storage_": storage,
                "front_": MockSBValue(1),
                "size_": MockSBValue(3),
            },
            type_name="ads::queues::StaticQueue<int, 4>",
            address_map={
                0x6000: MockSBValue(99),
                0x6004: MockSBValue(10),
                0x6008: MockSBValue(20),
                0x600C: MockSBValue(30),
            },
        )
        queue_value.GetType().GetTemplateArgumentType.return_value = _element_type(4)

        kind, extraction = extract_supported_structure(queue_value)

        self.assertEqual(kind, "custom:algodatastruct_storage_sequence")
        self.assertEqual(_value_texts(extraction), ["10", "20", "30"])
        self.assertEqual(extraction.capacity, 4)
        self.assertEqual(extraction.front_index, 0)
        self.assertEqual(extraction.rear_index, 2)

    def test_extracts_circular_array_queue_storage(self):
        """Ensure dynamic circular queues preserve logical FIFO order."""

        queue_value = MockSBValue(
            children={
                "data_": MockSBValueContainer(
                    [MockSBValue(100), MockSBValue(200), MockSBValue(10), MockSBValue(20)]
                ),
                "front_": MockSBValue(2),
                "rear_": MockSBValue(1),
                "size_": MockSBValue(3),
                "capacity_": MockSBValue(4),
            },
            type_name="ads::queues::CircularArrayQueue<int>",
        )

        kind, extraction = extract_supported_structure(queue_value)

        self.assertEqual(kind, "custom:algodatastruct_storage_sequence")
        self.assertEqual(_value_texts(extraction), ["10", "20", "100"])
        self.assertEqual(extraction.capacity, 4)
        self.assertEqual(extraction.capacity_field, "capacity_")
        self.assertEqual(extraction.sequence_kind, "queue")
        self.assertEqual(extraction.front_index, 0)
        self.assertEqual(extraction.rear_index, 2)
        self.assertTrue(extraction.is_contiguous)

    def test_extracts_priority_queue_heap_storage(self):
        """Ensure priority queues expose their heap array storage."""

        heap_value = MockSBValue(
            children={
                "data_": MockSBValueContainer(
                    [MockSBValue(50), MockSBValue(30), MockSBValue(40)]
                ),
                "size_": MockSBValue(3),
            },
            type_name="ads::arrays::DynamicArray<int>",
        )
        queue_value = MockSBValue(
            children={"heap_": heap_value},
            type_name="ads::queues::PriorityQueue<int>",
        )

        kind, extraction = extract_supported_structure(queue_value)

        self.assertEqual(kind, "custom:algodatastruct_storage_sequence")
        self.assertEqual(_value_texts(extraction), ["50", "30", "40"])
        self.assertEqual(extraction.head_field, "heap_")


if __name__ == "__main__":
    unittest.main()
