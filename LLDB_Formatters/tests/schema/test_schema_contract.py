# ============================================================================ #
"""
Unit tests for Pretty LLDB schema contract helpers.

These tests keep schema versioning, capabilities, and node identity behavior
stable for LLDB commands, renderers, plugins, and future editor integrations.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import importlib
import unittest

from LLDB_Formatters.schema_contract import (
    PRODUCER,
    SCHEMA_VERSION,
    SchemaValidationError,
    address_string,
    is_supported_schema_version,
    schema_capabilities,
    schema_identity_payload,
    schema_node_id,
    schema_node_identity_payload,
    validate_schema_payload,
)


def _minimal_schema_payload(structure_kind="linear"):
    """Return a minimal valid schema payload for contract tests."""

    return {
        "schema_version": SCHEMA_VERSION,
        "producer": PRODUCER,
        "plugin": None,
        "structure_kind": structure_kind,
        "type_name": "UnitTest<int>",
        "display_name": "value",
        "identity": schema_identity_payload(
            structure_kind,
            type_name="UnitTest<int>",
            display_name="value",
        ),
        "capabilities": schema_capabilities(structure_kind),
        "support_level": "json",
        "confidence": "exact",
        "limits": {"truncated": False},
        "diagnostics": {
            "structure_kind": structure_kind,
            "field_resolutions": [],
            "warnings": [],
            "notes": [],
        },
        "metadata": {},
        "views": [],
    }


class TestSchemaContract(unittest.TestCase):
    """Verify the shared schema contract helpers."""

    def test_legacy_schema_module_paths_alias_canonical_package(self):
        """Ensure the package split preserves existing schema import paths."""

        module_pairs = (
            ("LLDB_Formatters.schema_adapters", "LLDB_Formatters.schema.adapters"),
            ("LLDB_Formatters.schema_contract", "LLDB_Formatters.schema.contract"),
            ("LLDB_Formatters.schema_export", "LLDB_Formatters.schema.export"),
            ("LLDB_Formatters.schema_renderers", "LLDB_Formatters.schema.renderers"),
            ("LLDB_Formatters.schema_snapshot", "LLDB_Formatters.schema.snapshot"),
        )

        for legacy_name, canonical_name in module_pairs:
            with self.subTest(legacy_name=legacy_name):
                self.assertIs(
                    importlib.import_module(legacy_name),
                    importlib.import_module(canonical_name),
                )

    def test_supported_schema_version_is_explicit(self):
        """Ensure clients can reject incompatible schema versions."""

        self.assertTrue(is_supported_schema_version(SCHEMA_VERSION))
        self.assertFalse(is_supported_schema_version("99.0.0"))

    def test_validate_schema_payload_accepts_current_contract(self):
        """Ensure a complete current payload passes contract validation."""

        payload = _minimal_schema_payload("linear")

        self.assertIs(
            validate_schema_payload(
                payload,
                expected_kind="linear",
                required_capabilities=("sequence",),
            ),
            payload,
        )

    def test_validate_schema_payload_rejects_unsupported_version(self):
        """Ensure future schema versions fail before renderer adaptation."""

        payload = _minimal_schema_payload("tree")
        payload["schema_version"] = "99.0.0"

        with self.assertRaisesRegex(SchemaValidationError, "Unsupported schema version"):
            validate_schema_payload(payload)

    def test_validate_schema_payload_rejects_wrong_structure_kind(self):
        """Ensure callers can require one normalized model family."""

        payload = _minimal_schema_payload("graph")

        with self.assertRaisesRegex(SchemaValidationError, "Expected 'tree'"):
            validate_schema_payload(payload, expected_kind="tree")

    def test_validate_schema_payload_rejects_missing_capability(self):
        """Ensure view adapters can require the capabilities they consume."""

        payload = _minimal_schema_payload("linear")
        payload["capabilities"] = ["json-schema"]

        with self.assertRaisesRegex(SchemaValidationError, "sequence"):
            validate_schema_payload(
                payload,
                expected_kind="linear",
                required_capabilities=("sequence",),
            )

    def test_validate_schema_payload_rejects_identity_mismatch(self):
        """Ensure identity metadata cannot silently disagree with payload kind."""

        payload = _minimal_schema_payload("tree")
        payload["identity"] = schema_identity_payload("graph")

        with self.assertRaisesRegex(SchemaValidationError, "does not match"):
            validate_schema_payload(payload)

    def test_schema_capabilities_include_common_and_kind_specific_entries(self):
        """Ensure structure families advertise extension-safe capabilities."""

        linear = schema_capabilities("linear")
        tree = schema_capabilities("tree")
        graph = schema_capabilities("graph")
        table = schema_capabilities("table")
        matrix = schema_capabilities("matrix")

        self.assertIn("json-schema", linear)
        self.assertIn("node-identities", linear)
        self.assertIn("sequence", linear)
        self.assertIn("traversal", tree)
        self.assertIn("directed-edges", graph)
        self.assertIn("hash-table", table)
        self.assertIn("buckets", table)
        self.assertIn("matrix", matrix)
        self.assertIn("coordinate-cells", matrix)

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
