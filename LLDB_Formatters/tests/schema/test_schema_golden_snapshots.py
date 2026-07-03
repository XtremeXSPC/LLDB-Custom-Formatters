# ============================================================================ #
"""
Golden snapshot tests for core schema and renderer payload contracts.

These tests pin the normalized extraction -> schema -> renderer boundary for a
small set of representative structures. Intentional contract changes should
update the JSON snapshot alongside the code change.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import json
import unittest
from pathlib import Path

from LLDB_Formatters.core.extraction import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedTreeStructure,
    ExtractionDiagnostics,
    GraphEdge,
    GraphNode,
    LinearNode,
    TreeEdge,
    TreeNode,
)
from LLDB_Formatters.schema.export import serialize_extracted_structure
from LLDB_Formatters.schema.renderers import (
    build_graph_renderer_payload_from_schema,
    build_list_renderer_payload_from_schema,
    build_sequence_renderer_payload_from_schema,
    build_tree_renderer_payload_from_schema,
)


SNAPSHOT_PATH = (
    Path(__file__).resolve().parents[1]
    / "snapshots"
    / "core_schema_renderer_payloads.json"
)


def _snapshot_case(schema_payload, renderer_payload):
    """Return one schema/renderer snapshot case."""

    return {
        "schema": schema_payload,
        "renderer": renderer_payload,
    }


def _linear_struct_payload():
    """Build a linked-list payload whose node values are struct summaries."""

    extraction = ExtractedLinearStructure(
        diagnostics=ExtractionDiagnostics("linear"),
        size=3,
        head_field="head_",
        size_field="size_",
        next_field="next_",
        prev_field="prev_",
        value_field="data_",
        is_doubly_linked=True,
        nodes=[
            LinearNode(
                address=0x10,
                value="{name: Bob, age: 25}",
                next_address=0x20,
            ),
            LinearNode(
                address=0x20,
                value="{name: Alice, age: 30}",
                next_address=0x30,
                prev_address=0x10,
            ),
            LinearNode(
                address=0x30,
                value="{name: Charlie, age: 35}",
                prev_address=0x20,
            ),
        ],
    )
    schema_payload = serialize_extracted_structure(
        extraction,
        type_name="DoublyLinkedList<Person>",
        variable_name="people",
    )
    return _snapshot_case(
        schema_payload,
        build_list_renderer_payload_from_schema(schema_payload),
    )


def _sequence_ring_payload():
    """Build a contiguous ring-buffer payload with capacity markers."""

    extraction = ExtractedLinearStructure(
        diagnostics=ExtractionDiagnostics("linear"),
        size=3,
        capacity=6,
        capacity_field="capacity_",
        sequence_kind="ring",
        front_index=1,
        rear_index=3,
        is_contiguous=True,
        nodes=[
            LinearNode(address=0x100, value="10"),
            LinearNode(address=0x110, value="20"),
            LinearNode(address=0x120, value="30"),
        ],
    )
    schema_payload = serialize_extracted_structure(
        extraction,
        type_name="CircularArray<int>",
        variable_name="ring",
    )
    return _snapshot_case(
        schema_payload,
        build_sequence_renderer_payload_from_schema(schema_payload),
    )


def _tree_binary_payload():
    """Build a binary tree payload with stable layout and traversal badges."""

    extraction = ExtractedTreeStructure(
        diagnostics=ExtractionDiagnostics("tree"),
        size=3,
        root_field="root_",
        size_field="size_",
        value_field="data_",
        child_mode="binary",
        root_address=0x20,
        nodes=[
            TreeNode(
                address=0x20,
                value="2",
                children=[0x10, 0x30],
                left_child=0x10,
                right_child=0x30,
            ),
            TreeNode(address=0x10, value="1"),
            TreeNode(address=0x30, value="3"),
        ],
        edges=[
            TreeEdge(source=0x20, target=0x10),
            TreeEdge(source=0x20, target=0x30),
        ],
    )
    schema_payload = serialize_extracted_structure(
        extraction,
        type_name="BinaryTree<int>",
        variable_name="tree",
    )
    return _snapshot_case(
        schema_payload,
        build_tree_renderer_payload_from_schema(
            schema_payload,
            traversal_order=[0x20, 0x10, 0x30],
        ),
    )


def _graph_undirected_payload():
    """Build an undirected graph view over directed schema edges."""

    extraction = ExtractedGraphStructure(
        diagnostics=ExtractionDiagnostics("graph"),
        num_nodes=2,
        num_edges=2,
        nodes_field="vertices_",
        value_field="data_",
        neighbors_field="adjacency_",
        nodes=[
            GraphNode(address=0x10, value="A", neighbors=[0x20]),
            GraphNode(address=0x20, value="B", neighbors=[0x10]),
        ],
        edges=[
            GraphEdge(source=0x10, target=0x20),
            GraphEdge(source=0x20, target=0x10),
        ],
    )
    schema_payload = serialize_extracted_structure(
        extraction,
        type_name="Graph<char>",
        variable_name="graph",
    )
    return _snapshot_case(
        schema_payload,
        build_graph_renderer_payload_from_schema(schema_payload, directed=False),
    )


def _core_payload_snapshots():
    """Return all core schema/renderer golden snapshot cases."""

    return {
        "graph_undirected": _graph_undirected_payload(),
        "linear_struct_payload": _linear_struct_payload(),
        "sequence_ring": _sequence_ring_payload(),
        "tree_binary": _tree_binary_payload(),
    }


class TestSchemaGoldenSnapshots(unittest.TestCase):
    """Verify representative core payloads stay aligned with golden snapshots."""

    def test_core_schema_renderer_payloads_match_golden_snapshots(self):
        """Ensure schema and renderer contract drift is intentional."""

        expected = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
        actual = _core_payload_snapshots()

        self.assertEqual(set(actual), set(expected))
        for case_name, expected_case in expected.items():
            with self.subTest(case=case_name):
                self.assertEqual(actual[case_name], expected_case)


if __name__ == "__main__":
    unittest.main()
