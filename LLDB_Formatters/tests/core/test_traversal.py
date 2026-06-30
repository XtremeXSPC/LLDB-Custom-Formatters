# ============================================================================ #
"""
Unit tests for shared bounded traversal helpers.

These tests pin the small safety primitive used by extraction and summary
strategies to enforce traversal limits and repeated-address detection.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.core.traversal import BoundedTraversal


class TestBoundedTraversal(unittest.TestCase):
    """Verify traversal budget and address visit behavior."""

    def test_unlimited_traversal_keeps_capacity(self):
        """Ensure an unlimited traversal never marks truncation while consuming."""

        traversal = BoundedTraversal()

        self.assertTrue(traversal.require_capacity())
        traversal.consume()
        traversal.consume()

        self.assertEqual(traversal.visited_count, 2)
        self.assertFalse(traversal.truncated)
        self.assertTrue(traversal.has_capacity())

    def test_limited_traversal_marks_truncation_when_exhausted(self):
        """Ensure bounded traversal records limit exhaustion deterministically."""

        traversal = BoundedTraversal(limit=1)

        self.assertTrue(traversal.require_capacity())
        traversal.consume()
        self.assertFalse(traversal.has_capacity())
        self.assertFalse(traversal.require_capacity())

        self.assertTrue(traversal.truncated)

    def test_visit_address_detects_null_and_repeated_addresses(self):
        """Ensure address visits identify nulls and repeats without consuming capacity."""

        traversal = BoundedTraversal(limit=3)

        zero_visit = traversal.visit_address(0)
        first_visit = traversal.visit_address(0x10)
        repeated_visit = traversal.visit_address(0x10)

        self.assertTrue(zero_visit.zero)
        self.assertFalse(zero_visit.accepted)
        self.assertTrue(first_visit.accepted)
        self.assertTrue(repeated_visit.repeated)
        self.assertFalse(repeated_visit.accepted)
        self.assertEqual(traversal.visited_count, 0)


if __name__ == "__main__":
    unittest.main()
