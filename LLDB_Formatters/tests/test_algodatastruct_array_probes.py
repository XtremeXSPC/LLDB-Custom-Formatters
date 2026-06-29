# ============================================================================ #
"""
Unit tests for AlgoDataStruct array-storage probes.

These tests pin the plugin-side inference layer for ADS array-like layouts
before those facts are used by broader sequence, queue, and heap extractors.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.tests.mock_lldb import MockSBValue, MockSBValueContainer
from Pretty_LLDB_AlgoDataStruct.pretty_lldb_algodatastruct.array_probes import (
    ArrayStorageKind,
    probe_array_storage,
    snapshot_array_storage,
)


def _values(snapshot):
    """Return scalar values from a snapshot's materialized mock values."""

    return [value.GetValue() for value in snapshot.values]


class TestAlgoDataStructArrayProbes(unittest.TestCase):
    """Verify ADS array storage inference and materialization fallbacks."""

    def test_snapshots_dynamic_array_visible_storage(self):
        """Ensure DynamicArray-like fields produce contiguous storage facts."""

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

        probe = probe_array_storage(array_value)
        snapshot = snapshot_array_storage(array_value, max_items=2)

        self.assertEqual(probe.kind, ArrayStorageKind.CONTIGUOUS)
        self.assertEqual(probe.data_field, "data_")
        self.assertEqual(probe.size_field, "size_")
        self.assertEqual(probe.capacity_field, "capacity_")
        self.assertEqual(snapshot.storage_kind, "contiguous")
        self.assertEqual(snapshot.declared_size, 3)
        self.assertEqual(snapshot.capacity, 8)
        self.assertEqual(_values(snapshot), ["10", "20"])
        self.assertTrue(snapshot.truncated)

    def test_snapshots_circular_array_in_logical_order(self):
        """Ensure ring-buffer storage is returned from logical front to back."""

        array_value = MockSBValue(
            children={
                "data_": MockSBValueContainer(
                    [MockSBValue(100), MockSBValue(200), MockSBValue(10), MockSBValue(20)]
                ),
                "head_": MockSBValue(2),
                "size_": MockSBValue(3),
                "capacity_": MockSBValue(4),
            },
            type_name="ads::arrays::CircularArray<int>",
        )

        probe = probe_array_storage(array_value)
        snapshot = snapshot_array_storage(array_value)

        self.assertEqual(probe.kind, ArrayStorageKind.RING)
        self.assertEqual(probe.logical_start_field, "head_")
        self.assertEqual(snapshot.logical_start, 2)
        self.assertEqual(_values(snapshot), ["10", "20", "100"])

    def test_gap_buffer_probe_reports_inferred_logical_size(self):
        """Ensure gap-buffer fields expose gap metadata without inventing history."""

        buffer_value = MockSBValue(
            children={
                "data_": MockSBValueContainer(
                    [MockSBValue("a"), MockSBValue("b"), MockSBValue(None), MockSBValue("c")]
                ),
                "capacity_": MockSBValue(4),
                "gap_begin_": MockSBValue(2),
                "gap_end_": MockSBValue(3),
            },
            type_name="ads::arrays::GapBuffer<char>",
        )

        probe = probe_array_storage(buffer_value)
        snapshot = snapshot_array_storage(buffer_value)

        self.assertEqual(probe.kind, ArrayStorageKind.GAP)
        self.assertEqual(probe.gap_begin_field, "gap_begin_")
        self.assertEqual(probe.gap_end_field, "gap_end_")
        self.assertEqual(snapshot.declared_size, 3)
        self.assertEqual(snapshot.capacity, 4)
        self.assertEqual(snapshot.storage_kind, "gap")

    def test_static_array_probe_materializes_inline_storage(self):
        """Ensure fixed inline storage can be inspected as an array family."""

        array_value = MockSBValue(
            children={
                "data_": MockSBValueContainer([MockSBValue(1), MockSBValue(2)]),
            },
            type_name="ads::arrays::StaticArray<int, 2>",
        )

        probe = probe_array_storage(array_value)
        snapshot = snapshot_array_storage(array_value)

        self.assertEqual(probe.kind, ArrayStorageKind.INLINE)
        self.assertEqual(probe.inline_storage_field, "data_")
        self.assertEqual(snapshot.declared_size, 2)
        self.assertEqual(_values(snapshot), ["1", "2"])

    def test_static_queue_probe_materializes_ring_inline_storage(self):
        """Ensure inline circular buffers use logical front ordering."""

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

        probe = probe_array_storage(queue_value)
        snapshot = snapshot_array_storage(queue_value)

        self.assertEqual(probe.kind, ArrayStorageKind.RING)
        self.assertEqual(probe.inline_storage_field, "storage_")
        self.assertEqual(snapshot.capacity, 4)
        self.assertEqual(snapshot.logical_start, 1)
        self.assertEqual(_values(snapshot), ["10", "20", "30"])


if __name__ == "__main__":
    unittest.main()
