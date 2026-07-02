# ============================================================================ #
"""
Unit tests for value rendering helpers used by Pretty LLDB summaries.

This module verifies fallback rendering for strings, tuples, pairs, optionals,
floating-point values, and invalid markers, together with how rendered values
appear inside linear container summaries.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest
from unittest.mock import patch

from LLDB_Formatters.core.value_rendering import get_value_summary
from LLDB_Formatters.formatters.linear import linear_container_summary_provider
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue


def strip_ansi(text):
    """Remove ANSI color sequences so assertions can compare plain text."""

    return (
        text.replace("\x1b[33m", "")
        .replace("\x1b[32m", "")
        .replace("\x1b[31m", "")
        .replace("\x1b[1;36m", "")
        .replace("\x1b[0m", "")
    )


class TestValueRendering(unittest.TestCase):
    """Verify value-summary fallbacks and summary-level rendering behavior."""

    def test_string_summary_strips_outer_quotes(self):
        """Ensure string summaries drop only the outer quote characters."""

        value = MockSBValue('"hello"', type_name="std::__1::string")

        self.assertEqual(get_value_summary(value), "hello")

    def test_pair_fallback_renders_first_and_second(self):
        """Ensure pair fallbacks render the first and second elements."""

        pair_value = MockSBValue(
            children={"first": MockSBValue(1), "second": MockSBValue(2)},
            type_name="std::pair<int, int>",
        )

        self.assertEqual(get_value_summary(pair_value), "(1, 2)")

    def test_optional_fallback_renders_libcxx_engaged_value(self):
        """Ensure libc++ optionals render the engaged contained value."""

        optional_value = MockSBValue(
            children={"__engaged_": MockSBValue(1), "__val_": MockSBValue(42)},
            type_name="std::__1::optional<int>",
        )

        self.assertEqual(get_value_summary(optional_value), "42")

    def test_optional_fallback_renders_libstdcxx_disengaged_value(self):
        """Ensure libstdc++ optionals render nullopt when disengaged."""

        optional_value = MockSBValue(
            children={
                "_M_payload": MockSBValue(
                    children={"_M_engaged": MockSBValue(0), "_M_value": MockSBValue(7)}
                )
            },
            type_name="std::optional<int>",
        )

        self.assertEqual(get_value_summary(optional_value), "nullopt")

    def test_tuple_fallback_uses_indexed_children(self):
        """Ensure tuple fallbacks use indexed child values in order."""

        tuple_value = MockSBValue(
            children={"[0]": MockSBValue(1, name="[0]"), "[1]": MockSBValue(2, name="[1]")},
            type_name="std::tuple<int, int>",
        )

        self.assertEqual(get_value_summary(tuple_value), "(1, 2)")

    def test_user_aggregate_fallback_renders_visible_fields(self):
        """Ensure struct payloads without scalar summaries remain inspectable."""

        person = MockSBValue(
            children={
                "name": MockSBValue("Alice", name="name", type_name="std::string"),
                "age": MockSBValue(30, name="age", type_name="int"),
            },
            name="data",
            type_name="Person",
        )

        self.assertEqual(get_value_summary(person), "{name: Alice, age: 30}")

    def test_user_aggregate_fallback_renders_nested_fields(self):
        """Ensure aggregate rendering handles structs containing structs."""

        address = MockSBValue(
            children={
                "city": MockSBValue("Rome", name="city", type_name="std::string"),
                "zip": MockSBValue(10100, name="zip", type_name="int"),
            },
            name="address",
            type_name="Address",
        )
        person = MockSBValue(
            children={
                "name": MockSBValue("Bob", name="name", type_name="std::string"),
                "address": address,
            },
            name="person",
            type_name="Person",
        )

        self.assertEqual(
            get_value_summary(person),
            "{name: Bob, address: {city: Rome, zip: 10100}}",
        )

    def test_user_aggregate_fallback_skips_standard_library_internals(self):
        """Ensure STL internals still require a real summary or scalar value."""

        vector = MockSBValue(
            children={"_M_impl": MockSBValue(name="_M_impl")},
            name="items",
            type_name="std::vector<int>",
        )

        self.assertIn("unavailable", get_value_summary(vector))

    def test_linear_summary_renders_pair_payloads(self):
        """Ensure linear summaries render pair payloads using fallback formatting."""

        node2 = MockSBValue(
            0,
            {
                "value": MockSBValue(
                    children={"first": MockSBValue(2), "second": MockSBValue(20)},
                    type_name="std::pair<int, int>",
                ),
                "next": None,
            },
            type_name="MyListNode<std::pair<int, int>>",
        )
        list_value = MockSBValue(
            children={"head": node2, "size": MockSBValue(1)},
            type_name="MyList<std::pair<int, int>>",
        )

        summary = strip_ansi(linear_container_summary_provider(list_value, {}))

        self.assertIn("size = 1", summary)
        self.assertIn("[(2, 20)]", summary)

    def test_float_values_are_rendered_with_more_compact_precision(self):
        """Ensure floating-point summaries use compact normalized precision."""

        value = MockSBValue(None, type_name="double")
        value.GetSummary = lambda: None
        value.GetValue = lambda: "3.1400000000000001"

        self.assertEqual(get_value_summary(value), "3.14")

    def test_linear_summary_renders_double_payloads_compactly(self):
        """Ensure linear summaries render double payloads with compact precision."""

        tail_value = MockSBValue(None, type_name="double")
        tail_value.GetSummary = lambda: None
        tail_value.GetValue = lambda: "0.30000000000000004"

        head_value = MockSBValue(None, type_name="double")
        head_value.GetSummary = lambda: None
        head_value.GetValue = lambda: "3.1400000000000001"

        node2 = MockSBValue(
            0,
            {"value": tail_value, "next": None},
            type_name="MyListNode<double>",
        )
        node1 = MockSBValue(
            0,
            {"value": head_value, "next": node2},
            type_name="MyListNode<double>",
        )
        list_value = MockSBValue(
            children={"head": node1, "size": MockSBValue(2)},
            type_name="MyList<double>",
        )

        summary = strip_ansi(linear_container_summary_provider(list_value, {}))

        self.assertIn("[3.14 -> 0.3]", summary)

    def test_invalid_and_unavailable_markers_respect_no_color(self):
        """Ensure invalid and unavailable markers respect NO_COLOR output."""

        invalid_value = MockSBValue(valid=False)
        unavailable_value = MockSBValue(None, type_name="MyType")
        unavailable_value.GetSummary = lambda: None
        unavailable_value.GetValue = lambda: None

        with patch.dict(
            "os.environ",
            {"TERM_PROGRAM": "vscode", "NO_COLOR": "1"},
            clear=False,
        ):
            invalid_summary = get_value_summary(invalid_value)
            unavailable_summary = get_value_summary(unavailable_value)

        self.assertEqual(invalid_summary, "[invalid]")
        self.assertEqual(unavailable_summary, "[unavailable]")


if __name__ == "__main__":
    unittest.main()
