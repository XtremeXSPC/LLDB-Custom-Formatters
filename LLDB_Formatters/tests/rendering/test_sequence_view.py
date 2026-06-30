# ============================================================================ #
"""
Unit tests for the sequence (grid) renderer payload and the webseq HTML.

These tests cover how the normalized linear model is rendered as a contiguous,
indexed grid: stored elements become filled cells, a larger reported capacity
adds free slots, front/rear markers surface only when provided, and the webseq
template embeds the structured payload. Payloads are built from hand-made models
and a mock SBValue so no live LLDB session is required.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.core.extraction import (
    ExtractedLinearStructure,
    ExtractionDiagnostics,
    LinearNode,
)
from LLDB_Formatters.rendering.renderers import build_sequence_renderer_payload
from LLDB_Formatters.schema.export import serialize_linear_structure
from LLDB_Formatters.schema.renderers import (
    build_sequence_renderer_payload_from_schema,
)
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue
from LLDB_Formatters.rendering.web_visualizer import generate_sequence_visualization_html


def _make_sequence(size, capacity=None, sequence_kind=None, front=None, rear=None):
    return ExtractedLinearStructure(
        diagnostics=ExtractionDiagnostics("linear"),
        size=size,
        capacity=capacity,
        sequence_kind=sequence_kind,
        front_index=front,
        rear_index=rear,
        is_contiguous=True,
        nodes=[
            LinearNode(address=0x10 * (i + 1), value=str(i + 1)) for i in range(size)
        ],
    )


def _make_mock_vector():
    """A mock contiguous container exposed through the linked extraction shim."""

    node3 = MockSBValue(
        children={"value": MockSBValue(30), "next": None, "prev": None},
        name="n3",
        address=0x30,
    )
    node2 = MockSBValue(
        children={"value": MockSBValue(20), "next": node3, "prev": None},
        name="n2",
        address=0x20,
    )
    node1 = MockSBValue(
        children={"value": MockSBValue(10), "next": node2, "prev": None},
        name="n1",
        address=0x10,
    )
    return MockSBValue(
        children={"head": node1, "size": MockSBValue(3)},
        name="my_seq",
        type_name="MySequence<int>",
    )


class TestSequencePayload(unittest.TestCase):
    def test_filled_cells_match_stored_elements(self):
        payload = build_sequence_renderer_payload(_make_sequence(3))

        self.assertEqual(len(payload["cells"]), 3)
        self.assertTrue(all(c["state"] == "filled" for c in payload["cells"]))
        self.assertEqual([c["value"] for c in payload["cells"]], ["1", "2", "3"])
        self.assertEqual(payload["size"], 3)
        self.assertEqual(payload["capacity"], 3)

    def test_capacity_adds_free_slots(self):
        payload = build_sequence_renderer_payload(_make_sequence(3, capacity=6))

        self.assertEqual(len(payload["cells"]), 6)
        states = [c["state"] for c in payload["cells"]]
        self.assertEqual(states, ["filled", "filled", "filled", "free", "free", "free"])
        self.assertEqual(payload["capacity"], 6)

    def test_smaller_capacity_is_ignored(self):
        # Never invent a capacity smaller than the data we actually extracted.
        payload = build_sequence_renderer_payload(_make_sequence(4, capacity=2))

        self.assertEqual(len(payload["cells"]), 4)
        self.assertEqual(payload["capacity"], 4)

    def test_front_rear_markers_surface_only_when_in_range(self):
        payload = build_sequence_renderer_payload(
            _make_sequence(3, capacity=5, sequence_kind="ring", front=0, rear=2)
        )

        labels = {(m["label"], m["index"]) for m in payload["markers"]}
        self.assertEqual(labels, {("front", 0), ("rear", 2)})
        self.assertEqual(payload["sequence_kind"], "ring")

    def test_out_of_range_markers_are_dropped(self):
        payload = build_sequence_renderer_payload(_make_sequence(2, front=9, rear=-1))

        self.assertEqual(payload["markers"], [])

    def test_schema_round_trip_preserves_grid(self):
        schema = serialize_linear_structure(
            _make_sequence(3, capacity=6, sequence_kind="deque", front=1, rear=2),
            type_name="ads::Deque<int>",
            variable_name="d",
        )
        payload = build_sequence_renderer_payload_from_schema(schema)

        self.assertEqual(len(payload["cells"]), 6)
        self.assertEqual(payload["capacity"], 6)
        self.assertEqual(payload["sequence_kind"], "deque")
        self.assertEqual(
            {(m["label"], m["index"]) for m in payload["markers"]},
            {("front", 1), ("rear", 2)},
        )


class TestSequenceHtml(unittest.TestCase):
    def test_webseq_html_embeds_grid_payload(self):
        html = generate_sequence_visualization_html(_make_mock_vector())

        self.assertIsNotNone(html)
        self.assertIn("createSequenceView", html)
        self.assertIn("initSequenceVisualizer", html)
        self.assertIn('"state": "filled"', html)
        self.assertIn("Sequence Information", html)


if __name__ == "__main__":
    unittest.main()
