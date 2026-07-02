# ============================================================================ #
"""
Unit tests for shared LLDB child lookup helpers.

These tests keep the neutral lookup layer honest now that value rendering and
ABI layout probing both depend on it.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.core.child_lookup import (
    find_descendant_child_by_names,
    get_child_member_by_names,
    get_display_child_by_names,
    iter_visible_children,
)
from LLDB_Formatters.core.helpers import (
    get_child_member_by_names as helpers_get_child_member_by_names,
)
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue


class TestChildLookup(unittest.TestCase):
    """Verify shared child lookup behaviour for rendering and ABI probing."""

    def test_get_child_member_by_names_returns_first_valid_candidate(self):
        """Ensure candidate lookup stops at the first valid matching child."""

        value_child = MockSBValue(42, name="value")
        node = MockSBValue(children={"value": value_child}, name="node")

        self.assertIs(get_child_member_by_names(node, ["missing", "value"]), value_child)

    def test_get_display_child_by_names_falls_back_to_raw_lookup(self):
        """Ensure display lookup still returns raw children when needed."""

        value_child = MockSBValue(42, name="value")
        node = MockSBValue(children={"value": value_child}, name="node")

        self.assertIs(get_display_child_by_names(node, ["value"]), value_child)

    def test_find_descendant_child_by_names_searches_nested_children(self):
        """Ensure recursive lookup can find ABI fields hidden below wrappers."""

        target = MockSBValue(0x1000, name="__begin_", is_pointer=True)
        wrapper = MockSBValue(children={"__begin_": target}, name="wrapper")
        vector = MockSBValue(children={"storage": wrapper}, name="vector")

        self.assertIs(find_descendant_child_by_names(vector, ["__begin_"]), target)

    def test_find_descendant_child_by_names_handles_cycles(self):
        """Ensure recursive lookup terminates when values expose cyclic children."""

        parent = MockSBValue(name="parent")
        parent._children["self"] = parent

        self.assertIsNone(find_descendant_child_by_names(parent, ["missing"]))

    def test_iter_visible_children_can_preserve_invalid_placeholders(self):
        """Ensure extraction can keep invalid children for diagnostics."""

        valid_child = MockSBValue(1, name="valid")
        invalid_child = MockSBValue(name="invalid", valid=False)
        value = MockSBValue(
            children={"valid": valid_child, "invalid": invalid_child},
            name="container",
        )

        self.assertEqual(iter_visible_children(value), [valid_child])
        self.assertEqual(
            iter_visible_children(value, include_invalid=True),
            [valid_child, invalid_child],
        )

    def test_helper_child_lookup_reexport_remains_compatible(self):
        """Ensure older helper imports still resolve to the lookup implementation."""

        self.assertIs(helpers_get_child_member_by_names, get_child_member_by_names)


if __name__ == "__main__":
    unittest.main()
