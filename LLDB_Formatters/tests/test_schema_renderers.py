# ============================================================================ #
"""
Unit tests for adapting schema payloads into web renderer data.

These tests ensure the versioned JSON schema can act as the presentation
boundary while preserving the existing vis.js payload contract.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.extraction import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedTreeStructure,
    GraphEdge,
    GraphNode,
    LinearNode,
    TreeEdge,
    TreeNode,
)
from LLDB_Formatters.renderers import (
    build_graph_renderer_payload,
    build_list_renderer_payload,
    build_tree_renderer_payload,
)
from LLDB_Formatters.schema_export import serialize_extracted_structure
from LLDB_Formatters.schema_renderers import (
    SchemaRendererError,
    build_graph_renderer_payload_from_schema,
    build_list_renderer_payload_from_schema,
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


if __name__ == "__main__":
    unittest.main()
