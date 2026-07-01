# ============================================================================ #
"""
Unit tests for adapting schema payloads into web renderer data.

These tests ensure the versioned JSON schema can act as the presentation
boundary while preserving the SVG/D3 renderer payload contract.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.core.extraction import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedMatrixStructure,
    ExtractedTableStructure,
    ExtractedTreeStructure,
    GraphEdge,
    GraphNode,
    LinearNode,
    MatrixCell,
    TableBucket,
    TableEntry,
    TreeEdge,
    TreeNode,
)
from LLDB_Formatters.rendering.renderers import (
    build_graph_renderer_payload,
    build_list_renderer_payload,
    build_tree_renderer_payload,
)
from LLDB_Formatters.schema.export import serialize_extracted_structure
from LLDB_Formatters.schema.renderers import (
    SchemaRendererError,
    build_graph_renderer_payload_from_schema,
    build_list_renderer_payload_from_schema,
    build_matrix_renderer_payload_from_schema,
    build_table_renderer_payload_from_schema,
    build_tree_renderer_payload_from_schema,
)


class TestSchemaRenderers(unittest.TestCase):
    """Verify schema payloads preserve renderer-visible behavior."""

    def test_linear_schema_matches_existing_renderer_payload(self):
        """Ensure list rendering can be driven from the schema payload."""

        extraction = ExtractedLinearStructure(
            size=3,
            is_doubly_linked=True,
            cycle_detected=True,
            truncated=True,
            nodes=[
                LinearNode(address=0x10, value="10", next_address=0x20),
                LinearNode(address=0x20, value="20", next_address=0x30),
                LinearNode(address=0x30, value="30", next_address=0x20),
            ],
        )
        schema_payload = serialize_extracted_structure(extraction)

        self.assertEqual(
            build_list_renderer_payload_from_schema(schema_payload),
            build_list_renderer_payload(extraction),
        )

    def test_tree_schema_matches_existing_renderer_payload(self):
        """Ensure tree layout and traversal labels survive schema adaptation."""

        extraction = ExtractedTreeStructure(
            size=3,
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
        traversal_order = [0x10, 0x20, 0x30]
        schema_payload = serialize_extracted_structure(extraction)

        self.assertEqual(
            build_tree_renderer_payload_from_schema(
                schema_payload,
                traversal_order=traversal_order,
            ),
            build_tree_renderer_payload(extraction, traversal_order=traversal_order),
        )

    def test_graph_schema_matches_existing_renderer_payload(self):
        """Ensure graph directedness remains a view option over schema data."""

        extraction = ExtractedGraphStructure(
            num_nodes=2,
            num_edges=2,
            nodes=[
                GraphNode(address=0x10, value="A", neighbors=[0x20]),
                GraphNode(address=0x20, value="B", neighbors=[0x10]),
            ],
            edges=[
                GraphEdge(source=0x10, target=0x20),
                GraphEdge(source=0x20, target=0x10),
            ],
        )
        schema_payload = serialize_extracted_structure(extraction)

        self.assertEqual(
            build_graph_renderer_payload_from_schema(schema_payload, directed=False),
            build_graph_renderer_payload(extraction, directed=False),
        )

    def test_table_schema_builds_bucketed_renderer_payload(self):
        """Ensure table schemas expose buckets, entries, and metadata for views."""

        extraction = ExtractedTableStructure(
            size=2,
            capacity=8,
            bucket_count=8,
            occupied_count=2,
            deleted_count=1,
            load_factor=0.25,
            max_load_factor=0.75,
            bucket_mode="open-addressing",
            truncated=True,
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
                    slot_index=0,
                    hash_value="0",
                ),
                TableEntry(
                    address=0,
                    key="beta",
                    value="2",
                    bucket_index=1,
                    slot_index=1,
                    hash_value="1",
                ),
            ],
        )
        schema_payload = serialize_extracted_structure(extraction)

        renderer_payload = build_table_renderer_payload_from_schema(schema_payload)

        self.assertEqual(renderer_payload["table_size"], 2)
        self.assertEqual(renderer_payload["capacity"], 8)
        self.assertEqual(renderer_payload["bucket_count"], 8)
        self.assertEqual(renderer_payload["occupied_count"], 2)
        self.assertEqual(renderer_payload["deleted_count"], 1)
        self.assertEqual(renderer_payload["load_factor"], 0.25)
        self.assertEqual(renderer_payload["bucket_mode"], "open-addressing")
        self.assertTrue(renderer_payload["truncated"])
        self.assertEqual(renderer_payload["buckets_data"][0]["id"], "table:0x100")
        self.assertEqual(renderer_payload["buckets_data"][0]["entries"][0]["key"], "alpha")
        self.assertEqual(renderer_payload["entries_data"][1]["id"], "table:index:1")
        self.assertEqual(renderer_payload["entries_data"][1]["bucket_id"], "table:bucket:1")

    def test_matrix_schema_builds_coordinate_renderer_payload(self):
        """Ensure matrix schemas expose cells, summaries, and density for views."""

        extraction = ExtractedMatrixStructure(
            row_count=3,
            column_count=4,
            non_zero_count=2,
            stored_count=2,
            storage_mode="csr",
            cells=[
                MatrixCell(row=0, column=1, value="5", address=0x50),
                MatrixCell(row=2, column=3, value="9"),
            ],
        )
        schema_payload = serialize_extracted_structure(extraction)

        renderer_payload = build_matrix_renderer_payload_from_schema(schema_payload)

        self.assertEqual(renderer_payload["row_count"], 3)
        self.assertEqual(renderer_payload["column_count"], 4)
        self.assertEqual(renderer_payload["non_zero_count"], 2)
        self.assertEqual(renderer_payload["stored_count"], 2)
        self.assertEqual(renderer_payload["storage_mode"], "csr")
        self.assertAlmostEqual(renderer_payload["density"], 2 / 12)
        self.assertEqual(renderer_payload["cells_data"][0]["id"], "matrix:0x50")
        self.assertEqual(renderer_payload["cells_data"][1]["id"], "matrix:cell:2:3")
        self.assertEqual(renderer_payload["row_summaries"], [
            {"row": 0, "stored_count": 1},
            {"row": 2, "stored_count": 1},
        ])
        self.assertEqual(renderer_payload["column_summaries"], [
            {"column": 1, "stored_count": 1},
            {"column": 3, "stored_count": 1},
        ])

    def test_rejects_unexpected_schema_kind(self):
        """Ensure renderer adapters fail loudly for incompatible payloads."""

        schema_payload = serialize_extracted_structure(ExtractedGraphStructure())

        with self.assertRaises(SchemaRendererError):
            build_tree_renderer_payload_from_schema(schema_payload)

    def test_rejects_unsupported_schema_version(self):
        """Ensure renderer adapters enforce schema compatibility first."""

        schema_payload = serialize_extracted_structure(ExtractedLinearStructure())
        schema_payload["schema_version"] = "99.0.0"

        with self.assertRaisesRegex(SchemaRendererError, "Unsupported schema version"):
            build_list_renderer_payload_from_schema(schema_payload)

    def test_rejects_missing_renderer_capability(self):
        """Ensure renderer adapters require their declared schema capability."""

        schema_payload = serialize_extracted_structure(ExtractedLinearStructure())
        schema_payload["capabilities"] = ["json-schema"]

        with self.assertRaisesRegex(SchemaRendererError, "sequence"):
            build_list_renderer_payload_from_schema(schema_payload)

    def test_rejects_missing_table_or_matrix_renderer_capability(self):
        """Ensure new renderer adapters require their declared capabilities."""

        table_payload = serialize_extracted_structure(ExtractedTableStructure())
        matrix_payload = serialize_extracted_structure(ExtractedMatrixStructure())
        table_payload["capabilities"] = ["json-schema", "table"]
        matrix_payload["capabilities"] = ["json-schema", "matrix"]

        with self.assertRaisesRegex(SchemaRendererError, "buckets"):
            build_table_renderer_payload_from_schema(table_payload)
        with self.assertRaisesRegex(SchemaRendererError, "coordinate-cells"):
            build_matrix_renderer_payload_from_schema(matrix_payload)


if __name__ == "__main__":
    unittest.main()
