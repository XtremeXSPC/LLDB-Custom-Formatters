# ============================================================================ #
"""
Unit tests for the linear traversal strategy used by Pretty LLDB.

This module verifies traversal of singly and doubly linked lists, together
with empty inputs, truncation behavior, and cycle detection semantics.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.strategies import LinearTraversalStrategy
from LLDB_Formatters.tests.mock_lldb import MockSBValue


class TestLinearStrategy(unittest.TestCase):
    """Verify linear traversal across common list shapes and edge cases."""

    def test_empty_list(self):
        """Ensure the strategy handles an empty list head cleanly."""

        strategy = LinearTraversalStrategy()
        values, metadata = strategy.traverse(root_ptr=None, max_items=100)
        self.assertEqual(values, [])
        self.assertEqual(metadata, {})

    def test_single_node_list(self):
        """Ensure traversal of a single-node list returns one value."""

        head = MockSBValue(10, {"value": MockSBValue(10), "next": None})
        strategy = LinearTraversalStrategy()
        values, _ = strategy.traverse(head, 100)
        self.assertEqual(values, ["10"])

    def test_singly_linked_list_traversal(self):
        """Ensure traversal preserves the order of a singly linked list."""

        node3 = MockSBValue(30, {"value": MockSBValue(30), "next": None})
        node2 = MockSBValue(20, {"value": MockSBValue(20), "next": node3})
        head = MockSBValue(10, {"value": MockSBValue(10), "next": node2})

        strategy = LinearTraversalStrategy()
        values, metadata = strategy.traverse(head, 100)

        self.assertEqual(values, ["10", "20", "30"])
        self.assertFalse(metadata.get("doubly_linked", True))

    def test_doubly_linked_list_detection(self):
        """Ensure traversal metadata detects doubly linked lists."""

        node3 = MockSBValue(
            30, {"value": MockSBValue(30), "next": None, "prev": None}
        )
        node2 = MockSBValue(20, {"value": MockSBValue(20), "next": node3, "prev": None})
        head = MockSBValue(10, {"value": MockSBValue(10), "next": node2, "prev": None})

        strategy = LinearTraversalStrategy()
        values, metadata = strategy.traverse(head, 100)

        self.assertEqual(values, ["10", "20", "30"])
        self.assertTrue(metadata.get("doubly_linked", False))

    def test_truncation(self):
        """Ensure traversal truncates once max_items is reached."""

        node3 = MockSBValue(30, {"value": MockSBValue(30), "next": None})
        node2 = MockSBValue(20, {"value": MockSBValue(20), "next": node3})
        head = MockSBValue(10, {"value": MockSBValue(10), "next": node2})

        strategy = LinearTraversalStrategy()
        values, metadata = strategy.traverse(head, max_items=2)

        self.assertEqual(len(values), 2)
        self.assertEqual(values, ["10", "20"])
        self.assertTrue(metadata.get("truncated", False))

    def test_cycle_detection(self):
        """Ensure traversal detects list cycles and appends a cycle marker."""

        node3 = MockSBValue(30, {"value": MockSBValue(30)})
        node2 = MockSBValue(20, {"value": MockSBValue(20), "next": node3})
        head = MockSBValue(10, {"value": MockSBValue(10), "next": node2})
        node3._children["next"] = node2

        strategy = LinearTraversalStrategy()
        values, _ = strategy.traverse(head, max_items=100)

        self.assertEqual(values, ["10", "20", "30", "[CYCLE]"])


if __name__ == "__main__":
    unittest.main()
