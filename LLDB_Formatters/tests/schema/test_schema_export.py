# ============================================================================ #
"""
Unit tests for Pretty LLDB versioned schema export helpers.

These tests pin the initial JSON-compatible contract for the existing linear,
tree, and graph extraction models before HTML and editor clients consume it.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import json
import unittest

from LLDB_Formatters.core.extraction import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedMatrixStructure,
    ExtractedTableStructure,
    ExtractedTreeStructure,
    ExtractionDiagnostics,
    GraphEdge,
    GraphNode,
    LinearNode,
    MatrixCell,
    TableBucket,
    TableEntry,
    TreeEdge,
    TreeNode,
)
from LLDB_Formatters.schema.export import (
    SCHEMA_VERSION,
    schema_payload_to_json,
    serialize_extracted_structure,
)


class TestSchemaExport(unittest.TestCase):
    """Verify the versioned schema payload for current extraction models."""

    def test_serializes_linear_structure(self):
        """Ensure linked linear models produce a stable sequence payload."""

        diagnostics = ExtractionDiagnostics("linear")
        diagnostics.record_resolution("head", ["head", "first"], "head")
        extraction = ExtractedLinearStructure(
            diagnostics=diagnostics,
            size=2,
            head_field="head",
            size_field="size",
            next_field="next",
            value_field="value",
            nodes=[
                LinearNode(address=0x10, value="10", next_address=0x20),
                LinearNode(address=0x20, value="20", next_address=0),
            ],
        )

        payload = serialize_extracted_structure(
            extraction,
            type_name="MyList<int>",
            variable_name="my_list",
        )

        self.assertEqual(payload["schema_version"], SCHEMA_VERSION)
        self.assertEqual(payload["structure_kind"], "linear")
        self.assertEqual(payload["type_name"], "MyList<int>")
        self.assertEqual(payload["display_name"], "my_list")
        self.assertEqual(
            payload["identity"],
            {
                "structure_kind": "linear",
                "type_name": "MyList<int>",
                "display_name": "my_list",
            },
        )
        self.assertIn("snapshot-diff", payload["capabilities"])
        self.assertIn("node-identities", payload["capabilities"])
        self.assertEqual(payload["views"], ["sequence", "linked-list"])
        self.assertEqual(payload["metadata"]["size"], 2)
        self.assertEqual(payload["items"][0]["id"], "linear:0x10")
        self.assertEqual(payload["items"][0]["id_stability"], "address")
        self.assertEqual(payload["items"][0]["address"], "0x10")
        self.assertEqual(payload["items"][0]["next_id"], "linear:0x20")
        self.assertEqual(payload["items"][0]["next_address"], "0x20")
        self.assertEqual(
            payload["relationships"],
            [
                {
                    "from": "0x10",
                    "from_id": "linear:0x10",
                    "to": "0x20",
                    "to_id": "linear:0x20",
                    "kind": "next",
                }
            ],
        )
        self.assertEqual(payload["diagnostics"]["field_resolutions"][0]["matched"], "head")

    def test_serializes_tree_structure(self):
        """Ensure tree models preserve root, children, and edge relationships."""

        extraction = ExtractedTreeStructure(
            size=3,
            root_field="root",
            size_field="size",
            value_field="value",
            child_mode="binary",
            root_address=0x20,
            nodes=[
                TreeNode(address=0x20, value="2", children=[0x10, 0x30], left_child=0x10, right_child=0x30),
                TreeNode(address=0x10, value="1"),
                TreeNode(address=0x30, value="3"),
            ],
            edges=[
                TreeEdge(source=0x20, target=0x10),
                TreeEdge(source=0x20, target=0x30),
            ],
        )

        payload = serialize_extracted_structure(extraction, type_name="MyTree<int>")

        self.assertEqual(payload["structure_kind"], "tree")
        self.assertIn("traversal", payload["capabilities"])
        self.assertEqual(payload["views"], ["tree"])
        self.assertEqual(payload["metadata"]["root_address"], "0x20")
        self.assertEqual(payload["metadata"]["root_id"], "tree:0x20")
        self.assertEqual(payload["nodes"][0]["id"], "tree:0x20")
        self.assertEqual(payload["nodes"][0]["id_stability"], "address")
        self.assertEqual(payload["nodes"][0]["left_child"], "0x10")
        self.assertEqual(payload["nodes"][0]["left_child_id"], "tree:0x10")
        self.assertEqual(payload["nodes"][0]["right_child"], "0x30")
        self.assertEqual(payload["nodes"][0]["right_child_id"], "tree:0x30")
        self.assertEqual(payload["edges"][1]["to"], "0x30")
        self.assertEqual(payload["edges"][1]["to_id"], "tree:0x30")

    def test_serializes_graph_structure(self):
        """Ensure graph models preserve vertices, edges, and adjacency metadata."""

        extraction = ExtractedGraphStructure(
            num_nodes=2,
            num_edges=1,
            nodes_field="nodes",
            value_field="value",
            neighbors_field="neighbors",
            nodes=[
                GraphNode(address=0x10, value="A", neighbors=[0x20]),
                GraphNode(address=0x20, value="B", neighbors=[]),
            ],
            edges=[GraphEdge(source=0x10, target=0x20)],
        )

        payload = serialize_extracted_structure(extraction, type_name="MyGraph<int>")

        self.assertEqual(payload["structure_kind"], "graph")
        self.assertIn("directed-edges", payload["capabilities"])
        self.assertEqual(payload["views"], ["graph"])
        self.assertEqual(payload["metadata"]["num_nodes"], 2)
        self.assertEqual(payload["nodes"][0]["id"], "graph:0x10")
        self.assertEqual(payload["nodes"][0]["id_stability"], "address")
        self.assertEqual(payload["nodes"][0]["neighbors"], ["0x20"])
        self.assertEqual(payload["nodes"][0]["neighbor_ids"], ["graph:0x20"])
        self.assertEqual(payload["edges"][0]["from"], "0x10")
        self.assertEqual(payload["edges"][0]["from_id"], "graph:0x10")
        self.assertEqual(payload["edges"][0]["to"], "0x20")
        self.assertEqual(payload["edges"][0]["to_id"], "graph:0x20")

    def test_serializes_table_structure(self):
        """Ensure table models preserve buckets, entries, and hash metadata."""

        extraction = ExtractedTableStructure(
            size=2,
            capacity=8,
            bucket_count=8,
            occupied_count=2,
            deleted_count=1,
            load_factor=0.25,
            max_load_factor=0.75,
            buckets_field="buckets_",
            size_field="size_",
            capacity_field="capacity_",
            key_field="first",
            value_field="second",
            bucket_mode="chaining",
            buckets=[
                TableBucket(index=0, address=0x100, state="present", entry_count=1),
                TableBucket(index=1, state="present", entry_count=1),
            ],
            entries=[
                TableEntry(
                    address=0x10,
                    key="alpha",
                    value="1",
                    bucket_index=0,
                    state="occupied",
                    hash_value="0",
                ),
                TableEntry(
                    address=0,
                    key="beta",
                    value="2",
                    bucket_index=1,
                    state="occupied",
                    hash_value="1",
                ),
            ],
        )

        payload = serialize_extracted_structure(
            extraction,
            type_name="HashTable<int, int>",
            variable_name="table",
        )

        self.assertEqual(payload["structure_kind"], "table")
        self.assertIn("hash-table", payload["capabilities"])
        self.assertEqual(payload["views"], ["table", "buckets"])
        self.assertEqual(payload["metadata"]["bucket_mode"], "chaining")
        self.assertEqual(payload["metadata"]["load_factor"], 0.25)
        self.assertEqual(payload["buckets"][0]["id"], "table:0x100")
        self.assertEqual(payload["buckets"][0]["id_stability"], "address")
        self.assertEqual(payload["buckets"][1]["id"], "table:bucket:1")
        self.assertEqual(payload["buckets"][1]["id_stability"], "bucket-index")
        self.assertEqual(payload["entries"][0]["id"], "table:0x10")
        self.assertEqual(payload["entries"][0]["bucket_id"], "table:bucket:0")
        self.assertEqual(payload["entries"][1]["id"], "table:index:1")
        self.assertEqual(payload["entries"][1]["id_stability"], "index")

    def test_serializes_matrix_structure(self):
        """Ensure matrix models preserve shape, storage, and cell metadata."""

        extraction = ExtractedMatrixStructure(
            row_count=3,
            column_count=4,
            non_zero_count=2,
            stored_count=2,
            storage_mode="csr",
            row_count_field="row_count_",
            column_count_field="column_count_",
            row_offsets_field="row_offsets_",
            column_indices_field="column_indices_",
            values_field="values_",
            cells=[
                MatrixCell(row=0, column=1, value="5", address=0x50),
                MatrixCell(row=2, column=3, value="9"),
            ],
        )

        payload = serialize_extracted_structure(
            extraction,
            type_name="SparseMatrix<int>",
            variable_name="matrix",
        )

        self.assertEqual(payload["structure_kind"], "matrix")
        self.assertIn("coordinate-cells", payload["capabilities"])
        self.assertEqual(payload["views"], ["matrix", "coordinate-cells"])
        self.assertEqual(payload["metadata"]["row_count"], 3)
        self.assertEqual(payload["metadata"]["column_count"], 4)
        self.assertEqual(payload["metadata"]["storage_mode"], "csr")
        self.assertEqual(payload["metadata"]["row_offsets_field"], "row_offsets_")
        self.assertEqual(payload["cells"][0]["id"], "matrix:0x50")
        self.assertEqual(payload["cells"][0]["id_stability"], "address")
        self.assertEqual(payload["cells"][1]["id"], "matrix:cell:2:3")
        self.assertEqual(payload["cells"][1]["id_stability"], "coordinate")

    def test_schema_ids_fall_back_to_indices_for_addressless_items(self):
        """Ensure extension clients can diff snapshots without raw addresses."""

        extraction = ExtractedLinearStructure(
            size=2,
            nodes=[
                LinearNode(address=0, value="first", next_address=0),
                LinearNode(address=0, value="second", next_address=0),
            ],
        )

        payload = serialize_extracted_structure(extraction)

        self.assertEqual(payload["items"][0]["id"], "linear:index:0")
        self.assertEqual(payload["items"][0]["id_stability"], "index")
        self.assertEqual(payload["items"][1]["id"], "linear:index:1")
        self.assertEqual(payload["items"][1]["id_stability"], "index")

    def test_schema_marks_plugin_adapter_source(self):
        """Ensure plugin adapter diagnostics are promoted to schema provenance."""

        diagnostics = ExtractionDiagnostics("linear")
        diagnostics.note(
            "plugin_adapter",
            "Matched adapter 'unit_test_adapter'.",
            source_plugin="UnitTestPlugin",
            adapter="unit_test_adapter",
        )
        extraction = ExtractedLinearStructure(
            diagnostics=diagnostics,
            size=1,
            nodes=[LinearNode(address=0x10, value="10")],
        )

        payload = serialize_extracted_structure(extraction)

        self.assertEqual(payload["plugin"], "UnitTestPlugin")

    def test_schema_marks_plugin_extractor_source(self):
        """Ensure plugin extractor diagnostics are promoted to schema provenance."""

        diagnostics = ExtractionDiagnostics("tree")
        diagnostics.note(
            "plugin_extractor",
            "Matched custom extractor 'unit_test_tree'.",
            source_plugin="UnitTestPlugin",
            extractor="unit_test_tree",
        )
        extraction = ExtractedTreeStructure(
            diagnostics=diagnostics,
            size=1,
            root_address=0x10,
            nodes=[TreeNode(address=0x10, value="10")],
        )

        payload = serialize_extracted_structure(extraction)

        self.assertEqual(payload["plugin"], "UnitTestPlugin")
        self.assertEqual(
            payload["diagnostics"]["notes"][0]["metadata"]["source_plugin"],
            "UnitTestPlugin",
        )

    def test_schema_leaves_plugin_empty_without_provenance_notes(self):
        """Ensure non-plugin structures do not claim a plugin source."""

        extraction = ExtractedGraphStructure(
            num_nodes=1,
            nodes=[GraphNode(address=0x10, value="A")],
        )

        payload = serialize_extracted_structure(extraction)

        self.assertIsNone(payload["plugin"])

    def test_json_output_is_deterministic(self):
        """Ensure schema JSON can be compared in snapshot-style tests."""

        extraction = ExtractedLinearStructure(
            size=1,
            nodes=[LinearNode(address=0x10, value="10")],
        )
        payload = serialize_extracted_structure(extraction)
        json_text = schema_payload_to_json(payload)

        decoded = json.loads(json_text)
        self.assertEqual(decoded["schema_version"], SCHEMA_VERSION)
        self.assertLess(json_text.index('"confidence":'), json_text.index('"diagnostics":'))


if __name__ == "__main__":
    unittest.main()
