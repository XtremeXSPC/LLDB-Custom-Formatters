# ============================================================================ #
"""
Unit tests for shared helper utilities used across Pretty LLDB.

This module focuses on helper behaviour that is easy to regress silently during
long LLDB sessions, including type-field cache keying and cache size control.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest
from unittest.mock import patch

from LLDB_Formatters.core.helpers import (
    _TYPE_FIELD_NAME_CACHE,
    get_value_summary,
    type_has_field,
)
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue


class TestHelpers(unittest.TestCase):
    """Verify cache and helper behaviour shared by multiple formatter families."""

    def setUp(self):
        """Reset helper caches so each test starts from a clean state."""

        _TYPE_FIELD_NAME_CACHE.clear()

    def tearDown(self):
        """Leave the shared helper caches clean for other suites."""

        _TYPE_FIELD_NAME_CACHE.clear()

    def test_type_has_field_cache_reuses_stable_type_names(self):
        """Ensure the field-name cache keys repeated types by stable type name."""

        first = MockSBValue(
            children={"value": MockSBValue(1), "next": MockSBValue(0, is_pointer=True)},
            type_name="Node<int>",
        )
        second = MockSBValue(
            children={"value": MockSBValue(2), "next": MockSBValue(0, is_pointer=True)},
            type_name="Node<int>",
        )

        self.assertTrue(type_has_field(first.GetType(), "value"))
        self.assertTrue(type_has_field(second.GetType(), "next"))
        self.assertEqual(len(_TYPE_FIELD_NAME_CACHE), 1)
        self.assertTrue(any(key.startswith("Node<int>|") for key in _TYPE_FIELD_NAME_CACHE))

    def test_type_has_field_cache_clears_when_it_reaches_the_size_cap(self):
        """Ensure the helper cache does not grow without bound."""

        with patch("LLDB_Formatters.core.helpers._MAX_TYPE_FIELD_NAME_CACHE_ENTRIES", 2):
            for index in range(3):
                value = MockSBValue(
                    children={"field": MockSBValue(index)},
                    type_name=f"Type{index}",
                )
                self.assertTrue(type_has_field(value.GetType(), "field"))

        self.assertLessEqual(len(_TYPE_FIELD_NAME_CACHE), 2)

    def test_get_value_summary_renders_user_aggregate_fields(self):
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

    def test_get_value_summary_renders_nested_user_aggregates(self):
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

    def test_get_value_summary_does_not_dump_standard_library_internals(self):
        """Ensure STL internals still require a real summary or scalar value."""

        vector = MockSBValue(
            children={"_M_impl": MockSBValue(name="_M_impl")},
            name="items",
            type_name="std::vector<int>",
        )

        self.assertIn("unavailable", get_value_summary(vector))


if __name__ == "__main__":
    unittest.main()
