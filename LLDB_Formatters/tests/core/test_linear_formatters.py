# ============================================================================ #
"""
Unit tests for linear container summaries and vector-specific formatting.

This module verifies that list and vector summaries report sizes, capacities,
sampled values, and extraction diagnostics consistently across supported ABI
storage layouts.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest
from unittest.mock import Mock, patch

from LLDB_Formatters.core.abi_layouts import (
    MAX_MATERIALIZED_VECTOR_ELEMENTS,
    _looks_like_vector_type,
    iter_container_values,
    iter_vector_storage_values,
    resolve_vector_storage_layout,
)
from LLDB_Formatters.core.config import g_config
from LLDB_Formatters.core.extraction import ExtractionDiagnostics
from LLDB_Formatters.formatters.linear import (
    linear_container_summary_provider,
    vector_summary_provider,
)
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue


class MockVectorSBValue(MockSBValue):
    """Provide address-based element lookup for mock vector storage tests."""

    def __init__(self, children, address_map):
        """Initialize the mock vector with children and synthetic storage."""

        super().__init__(children=children, type_name="std::vector<int>")
        self._address_map = address_map

    def CreateValueFromAddress(self, name, address, elem_type):
        """Return the mock element stored at one synthetic vector address."""

        return self._address_map.get(address)


class TestLinearFormatters(unittest.TestCase):
    """Verify summary providers for linear containers and vectors."""

    def test_linear_summary_appends_diagnostics_when_enabled(self):
        """Ensure list summaries include diagnostics when the feature is enabled."""

        original_diagnostics_enabled = g_config.diagnostics_enabled
        g_config.diagnostics_enabled = True
        try:
            node3 = MockSBValue(
                30, {"value": MockSBValue(30), "next": None}, name="node3"
            )
            node2 = MockSBValue(
                20, {"value": MockSBValue(20), "next": node3}, name="node2"
            )
            list_value = MockSBValue(
                children={"head": node2, "size": MockSBValue(2)},
                name="my_list",
                type_name="MyList<int>",
            )

            summary = linear_container_summary_provider(list_value, {})

            self.assertIn("size = 2", summary)
            self.assertIn("[20 -> 30]", summary)
            self.assertIn("diag:", summary)
            self.assertIn("container_head=head", summary)
            self.assertIn("node_next=next", summary)
        finally:
            g_config.diagnostics_enabled = original_diagnostics_enabled

    def test_vector_summary_uses_global_summary_limit(self):
        """Ensure vector summaries honor the configured preview limit."""

        original_summary_max_items = g_config.summary_max_items
        g_config.summary_max_items = 2
        try:
            elem_type = Mock()
            elem_type.GetByteSize.return_value = 8

            begin_ptr = MockSBValue(0x1000, is_pointer=True, name="__begin_")
            begin_ptr.GetType().GetPointeeType.return_value = elem_type
            end_ptr = MockSBValue(0x1018, is_pointer=True, name="__end_")
            end_cap_ptr = MockSBValue(0x1020, is_pointer=True, name="__end_cap_")

            address_map = {
                0x1000: MockSBValue(10, name="[0]"),
                0x1008: MockSBValue(20, name="[1]"),
                0x1010: MockSBValue(30, name="[2]"),
            }
            vector_value = MockVectorSBValue(
                children={
                    "__begin_": begin_ptr,
                    "__end_": end_ptr,
                    "__end_cap_": end_cap_ptr,
                },
                address_map=address_map,
            )

            summary = vector_summary_provider(vector_value, {})

            self.assertIn("size = 3", summary)
            self.assertIn("capacity = 4", summary)
            self.assertIn("data = 0x1000", summary)
            self.assertIn("[10, 20, ...]", summary)
        finally:
            g_config.summary_max_items = original_summary_max_items

    def test_vector_summary_supports_libstdcxx_storage_layout(self):
        """Ensure vector summaries support libstdc++ storage field names."""

        original_summary_max_items = g_config.summary_max_items
        g_config.summary_max_items = 4
        try:
            elem_type = Mock()
            elem_type.GetByteSize.return_value = 8

            begin_ptr = MockSBValue(0x2000, is_pointer=True, name="_M_start")
            begin_ptr.GetType().GetPointeeType.return_value = elem_type
            end_ptr = MockSBValue(0x2018, is_pointer=True, name="_M_finish")
            end_cap_ptr = MockSBValue(0x2020, is_pointer=True, name="_M_end_of_storage")

            address_map = {
                0x2000: MockSBValue(11, name="[0]"),
                0x2008: MockSBValue(22, name="[1]"),
                0x2010: MockSBValue(33, name="[2]"),
            }
            vector_value = MockVectorSBValue(
                children={
                    "_M_impl": MockSBValue(
                        children={
                            "_M_start": begin_ptr,
                            "_M_finish": end_ptr,
                            "_M_end_of_storage": end_cap_ptr,
                        },
                        name="_M_impl",
                    )
                },
                address_map=address_map,
            )

            storage = resolve_vector_storage_layout(vector_value)
            summary = vector_summary_provider(vector_value, {})

            self.assertEqual(storage.abi_family, "libstdcxx")
            self.assertIs(storage.begin_ptr, begin_ptr)
            self.assertIn("size = 3", summary)
            self.assertIn("capacity = 4", summary)
            self.assertIn("data = 0x2000", summary)
            self.assertIn("[11, 22, 33]", summary)
        finally:
            g_config.summary_max_items = original_summary_max_items

    def test_vector_storage_layout_records_known_abi_diagnostics(self):
        """Ensure known vector layouts surface ABI diagnostics."""

        elem_type = Mock()
        elem_type.GetByteSize.return_value = 8

        begin_ptr = MockSBValue(0x1000, is_pointer=True, name="__begin_")
        begin_ptr.GetType().GetPointeeType.return_value = elem_type
        end_ptr = MockSBValue(0x1010, is_pointer=True, name="__end_")
        end_cap_ptr = MockSBValue(0x1020, is_pointer=True, name="__end_cap_")
        vector_value = MockVectorSBValue(
            children={
                "__begin_": begin_ptr,
                "__end_": end_ptr,
                "__end_cap_": end_cap_ptr,
            },
            address_map={},
        )
        diagnostics = ExtractionDiagnostics("linear")

        storage = resolve_vector_storage_layout(
            vector_value,
            diagnostics=diagnostics,
        )

        self.assertEqual(storage.abi_family, "libcxx")
        self.assertTrue(storage.is_complete)
        self.assertEqual([], diagnostics.warnings)
        self.assertEqual(diagnostics.notes[0].code, "vector_abi_layout")
        self.assertEqual(diagnostics.notes[0].metadata["abi_family"], "libcxx")
        self.assertTrue(diagnostics.notes[0].metadata["complete"])

    def test_vector_storage_layout_warns_on_unknown_partial_layout(self):
        """Ensure unknown vector ABI fallback is visible in diagnostics."""

        begin_ptr = MockSBValue(0x3000, is_pointer=True, name="_M_start")
        storage_child = MockSBValue(
            children={"_M_start": begin_ptr},
            name="storage",
        )
        visible_child = MockSBValue(99, name="[0]")
        vector_value = MockSBValue(
            children={"storage": storage_child, "[0]": visible_child},
            type_name="std::vector<int>",
        )
        diagnostics = ExtractionDiagnostics("linear")

        storage = resolve_vector_storage_layout(
            vector_value,
            diagnostics=diagnostics,
        )

        self.assertEqual(storage.abi_family, "unknown")
        self.assertIs(storage.begin_ptr, begin_ptr)
        self.assertIsNone(storage.end_ptr)
        self.assertFalse(storage.is_complete)
        warning_codes = {warning.code for warning in diagnostics.warnings}
        self.assertIn("vector_abi_unknown", warning_codes)
        self.assertIn("vector_storage_incomplete", warning_codes)
        self.assertEqual(diagnostics.notes[0].metadata["abi_family"], "unknown")
        self.assertFalse(diagnostics.notes[0].metadata["complete"])

        fallback_diagnostics = ExtractionDiagnostics("linear")
        entries = iter_container_values(
            vector_value,
            diagnostics=fallback_diagnostics,
        )

        self.assertIn(visible_child, entries)
        fallback_warning_codes = {
            warning.code for warning in fallback_diagnostics.warnings
        }
        self.assertIn("vector_abi_unknown", fallback_warning_codes)
        self.assertIn("vector_storage_incomplete", fallback_warning_codes)

    def test_vector_type_token_requires_name_boundary(self):
        """Ensure user containers named *Vector are not treated as std::vector."""

        self.assertTrue(
            _looks_like_vector_type(MockSBValue(type_name="std::vector<int>"))
        )
        self.assertTrue(
            _looks_like_vector_type(MockSBValue(type_name="std::__1::vector<int>"))
        )
        self.assertFalse(
            _looks_like_vector_type(MockSBValue(type_name="MyVector<int>"))
        )
        self.assertFalse(
            _looks_like_vector_type(MockSBValue(type_name="FixedVector<int, 4>"))
        )

    def test_vector_storage_layout_supports_llvm19_cap_member(self):
        """Ensure the plain `__cap_` member of LLVM 19+ libc++ is probed."""

        begin_ptr = MockSBValue(0x1000, is_pointer=True, name="__begin_")
        end_ptr = MockSBValue(0x1010, is_pointer=True, name="__end_")
        cap_ptr = MockSBValue(0x1020, is_pointer=True, name="__cap_")
        vector_value = MockVectorSBValue(
            children={"__begin_": begin_ptr, "__end_": end_ptr, "__cap_": cap_ptr},
            address_map={},
        )

        storage = resolve_vector_storage_layout(vector_value)

        self.assertEqual(storage.abi_family, "libcxx")
        self.assertIs(storage.end_cap_ptr, cap_ptr)

    def test_vector_iteration_rejects_misaligned_storage_span(self):
        """Ensure a span that is not a whole element count falls back safely."""

        elem_type = Mock()
        elem_type.GetByteSize.return_value = 8

        begin_ptr = MockSBValue(0x1000, is_pointer=True, name="__begin_")
        begin_ptr.GetType().GetPointeeType.return_value = elem_type
        end_ptr = MockSBValue(0x100C, is_pointer=True, name="__end_")
        vector_value = MockVectorSBValue(
            children={"__begin_": begin_ptr, "__end_": end_ptr},
            address_map={},
        )
        diagnostics = ExtractionDiagnostics("linear")

        values = iter_vector_storage_values(vector_value, diagnostics=diagnostics)

        self.assertIsNone(values)
        warning_codes = {warning.code for warning in diagnostics.warnings}
        self.assertIn("vector_storage_misaligned", warning_codes)

    def test_vector_iteration_caps_implausible_element_counts(self):
        """Ensure garbage storage pointers cannot trigger unbounded materialization."""

        elem_type = Mock()
        elem_type.GetByteSize.return_value = 8

        implied_count = MAX_MATERIALIZED_VECTOR_ELEMENTS + 1000
        begin_ptr = MockSBValue(0x1000, is_pointer=True, name="__begin_")
        begin_ptr.GetType().GetPointeeType.return_value = elem_type
        end_ptr = MockSBValue(
            0x1000 + implied_count * 8, is_pointer=True, name="__end_"
        )
        vector_value = MockVectorSBValue(
            children={"__begin_": begin_ptr, "__end_": end_ptr},
            address_map={0x1000: MockSBValue(1, name="[0]")},
        )
        diagnostics = ExtractionDiagnostics("linear")

        values = iter_vector_storage_values(vector_value, diagnostics=diagnostics)

        self.assertIsNotNone(values)
        self.assertLessEqual(len(values), MAX_MATERIALIZED_VECTOR_ELEMENTS)
        warning_codes = {warning.code for warning in diagnostics.warnings}
        self.assertIn("vector_element_cap", warning_codes)

    def test_linear_summary_returns_formatter_error_on_unexpected_exception(self):
        """Ensure linear summaries degrade to a stable formatter error string."""

        with patch(
            "LLDB_Formatters.formatters.linear.extract_linear_structure",
            side_effect=RuntimeError("boom"),
        ):
            summary = linear_container_summary_provider(MockSBValue(), {})

        self.assertEqual(summary, "<formatter error: boom>")

    def test_vector_summary_returns_formatter_error_on_unexpected_exception(self):
        """Ensure vector summaries degrade to a stable formatter error string."""

        with patch(
            "LLDB_Formatters.formatters.linear.resolve_vector_storage_layout",
            side_effect=RuntimeError("boom"),
        ):
            summary = vector_summary_provider(MockSBValue(), {})

        self.assertEqual(summary, "<formatter error: boom>")


if __name__ == "__main__":
    unittest.main()
