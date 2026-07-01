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
from unittest.mock import Mock

from LLDB_Formatters.tests.support.mock_lldb import MockSBValue, MockSBValueContainer
from Pretty_LLDB_AlgoDataStruct.pretty_lldb_algodatastruct.array_probes import (
    ArrayStorageKind,
    probe_array_storage,
    snapshot_array_storage,
)


def _values(snapshot):
    """Return scalar values from a snapshot's materialized mock values."""

    return [value.GetValue() for value in snapshot.values]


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


class CountingSBValue(MockSBValue):
    """Mock value that records selected debugger probe calls."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.child_lookup_counts = {}
        self.type_lookup_count = 0

    def GetChildMemberWithName(self, name):
        """Count child lookups while preserving normal mock behavior."""

        self.child_lookup_counts[name] = self.child_lookup_counts.get(name, 0) + 1
        return super().GetChildMemberWithName(name)

    def GetType(self):
        """Count type lookups while preserving normal mock behavior."""

        self.type_lookup_count += 1
        return super().GetType()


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

    def test_static_vector_probe_materializes_byte_backed_inline_storage(self):
        """Ensure raw std::byte storage is read as typed StaticVector elements."""

        storage = _byte_storage(0x5000, 16)
        vector_value = MockSBValue(
            children={
                "storage_": storage,
                "size_": MockSBValue(2),
            },
            type_name="ads::arrays::StaticVector<int, 4>",
            address_map={
                0x5000: MockSBValue(1),
                0x5004: MockSBValue(2),
                0x5008: MockSBValue(99),
                0x500C: MockSBValue(100),
            },
        )
        vector_value.GetType().GetTemplateArgumentType.return_value = _element_type(4)

        snapshot = snapshot_array_storage(vector_value)

        self.assertEqual(snapshot.storage_kind, "inline")
        self.assertEqual(snapshot.capacity, 4)
        self.assertEqual(snapshot.declared_size, 2)
        self.assertEqual(_values(snapshot), ["1", "2"])

    def test_static_queue_probe_materializes_byte_backed_ring_storage(self):
        """Ensure raw std::byte ring storage honors the queue front index."""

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

        snapshot = snapshot_array_storage(queue_value)

        self.assertEqual(snapshot.storage_kind, "ring")
        self.assertEqual(snapshot.capacity, 4)
        self.assertEqual(snapshot.logical_start, 1)
        self.assertEqual(_values(snapshot), ["10", "20", "30"])

    def test_snapshot_reuses_inline_probe_lookups(self):
        """Ensure byte-backed snapshots cache repeated field and type probes."""

        storage = CountingSBValue(
            name="storage_",
            address=0x7000,
            type_name="std::byte[16]",
        )
        storage.GetType().GetByteSize.return_value = 16
        storage.type_lookup_count = 0
        vector_value = CountingSBValue(
            children={
                "storage_": storage,
                "size_": MockSBValue(2),
            },
            type_name="ads::arrays::StaticVector<int, 4>",
            address_map={
                0x7000: MockSBValue(1),
                0x7004: MockSBValue(2),
                0x7008: MockSBValue(99),
                0x700C: MockSBValue(100),
            },
        )
        vector_type = vector_value.GetType()
        vector_type.GetTemplateArgumentType.return_value = _element_type(4)
        vector_type.GetTemplateArgumentType.reset_mock()
        vector_value.type_lookup_count = 0

        snapshot = snapshot_array_storage(vector_value)

        self.assertEqual(_values(snapshot), ["1", "2"])
        self.assertEqual(snapshot.capacity, 4)
        self.assertEqual(vector_value.child_lookup_counts["storage_"], 1)
        self.assertEqual(vector_value.type_lookup_count, 1)
        self.assertEqual(storage.type_lookup_count, 1)
        vector_type.GetTemplateArgumentType.assert_called_once_with(0)


if __name__ == "__main__":
    unittest.main()
