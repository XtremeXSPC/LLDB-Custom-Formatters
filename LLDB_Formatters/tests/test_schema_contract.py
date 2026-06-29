# ============================================================================ #
"""
Unit tests for Pretty LLDB schema contract helpers.

These tests keep schema versioning, capabilities, and node identity behavior
stable for LLDB commands, renderers, plugins, and future editor integrations.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.schema_contract import (
    SCHEMA_VERSION,
    address_string,
    is_supported_schema_version,
    schema_capabilities,
    schema_identity_payload,
    schema_node_id,
    schema_node_identity_payload,
)


class TestSchemaContract(unittest.TestCase):
    """Verify the shared schema contract helpers."""

    def test_supported_schema_version_is_explicit(self):
        """Ensure clients can reject incompatible schema versions."""

        self.assertTrue(is_supported_schema_version(SCHEMA_VERSION))
        self.assertFalse(is_supported_schema_version("99.0.0"))

    def test_schema_capabilities_include_common_and_kind_specific_entries(self):
        """Ensure structure families advertise extension-safe capabilities."""

        linear = schema_capabilities("linear")
        tree = schema_capabilities("tree")
        graph = schema_capabilities("graph")

        self.assertIn("json-schema", linear)
        self.assertIn("node-identities", linear)
        self.assertIn("sequence", linear)
        self.assertIn("traversal", tree)
        self.assertIn("directed-edges", graph)

    def test_schema_identity_payload_preserves_variable_context(self):
        """Ensure snapshots carry the debugger value identity."""

        self.assertEqual(
            schema_identity_payload(
                "tree",
                type_name="MyTree<int>",
                display_name="tree",
            ),
            {
                "structure_kind": "tree",
                "type_name": "MyTree<int>",
                "display_name": "tree",
            },
        )

    def test_address_string_formats_nonzero_addresses(self):
        """Ensure numeric addresses use a deterministic display form."""

        self.assertEqual(address_string(0x2A), "0x2a")
        self.assertIsNone(address_string(0))
        self.assertIsNone(address_string(None))

    def test_node_identity_marks_address_stability(self):
        """Ensure address-backed identities are distinguishable from fallbacks."""

        self.assertEqual(schema_node_id("graph", 0x10), "graph:0x10")
        self.assertEqual(
            schema_node_identity_payload("graph", 0x10, fallback_index=3),
            {
                "id": "graph:0x10",
                "id_stability": "address",
            },
        )

    def test_node_identity_marks_index_stability(self):
        """Ensure addressless values expose their weaker identity stability."""

        self.assertEqual(schema_node_id("linear", 0, fallback_index=4), "linear:index:4")
        self.assertEqual(
            schema_node_identity_payload("linear", 0, fallback_index=4),
            {
                "id": "linear:index:4",
                "id_stability": "index",
            },
        )


if __name__ == "__main__":
    unittest.main()
