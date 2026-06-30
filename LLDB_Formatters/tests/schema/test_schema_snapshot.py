# ============================================================================ #
"""
Unit tests for the shared schema snapshot facade.

These tests pin the core boundary that combines extraction, schema
serialization, and contract validation for LLDB commands, web renderers, and
future editor integrations.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest
from unittest.mock import patch

from LLDB_Formatters.core.extraction import ExtractedLinearStructure, LinearNode
from LLDB_Formatters.schema.snapshot import (
    SchemaSnapshot,
    SchemaSnapshotResult,
    SchemaSnapshotValidationError,
    UnsupportedSchemaModelError,
    build_schema_payload,
    build_schema_payload_from_extraction,
    build_schema_snapshot,
    build_schema_snapshot_result,
    safe_display_name,
    safe_type_name,
)
from LLDB_Formatters.core.structure_models import StructureModel
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue


class BrokenMetadataValue:
    """Mock a debugger value whose metadata accessors fail."""

    def GetTypeName(self):
        """Raise like a failing LLDB type lookup."""

        raise RuntimeError("type lookup failed")

    def GetName(self):
        """Raise like a failing LLDB name lookup."""

        raise RuntimeError("name lookup failed")


def _linear_extraction():
    """Return a small normalized linear extraction for snapshot tests."""

    return ExtractedLinearStructure(
        size=2,
        nodes=[
            LinearNode(address=0x10, value="10", next_address=0x20),
            LinearNode(address=0x20, value="20", next_address=0),
        ],
    )


class TestSchemaSnapshot(unittest.TestCase):
    """Verify schema snapshots are built through one validated core path."""

    def test_build_schema_snapshot_extracts_serializes_and_validates_payload(self):
        """Ensure debugger values cross the full snapshot boundary."""

        value = MockSBValue(name="numbers", type_name="NumberList<int>")
        extraction = _linear_extraction()

        with patch(
            "LLDB_Formatters.schema.snapshot.extract_structure_model",
            return_value=StructureModel("custom:number_list", "linear", extraction),
        ) as extractor:
            snapshot = build_schema_snapshot(value, max_items=4)

        extractor.assert_called_once_with(
            value,
            max_items=4,
            structure_kind=None,
            expected_type=None,
        )
        self.assertEqual(snapshot.detected_kind, "custom:number_list")
        self.assertEqual(snapshot.model_kind, "linear")
        self.assertEqual(snapshot.payload["structure_kind"], "linear")
        self.assertEqual(snapshot.payload["type_name"], "NumberList<int>")
        self.assertEqual(snapshot.payload["display_name"], "numbers")
        self.assertEqual(snapshot.payload["identity"]["display_name"], "numbers")
        self.assertEqual([item["value"] for item in snapshot.payload["items"]], ["10", "20"])

    def test_build_schema_payload_accepts_explicit_command_variable_name(self):
        """Ensure command aliases can preserve the requested variable token."""

        value = MockSBValue(name="internal_name", type_name="NumberList<int>")

        with patch(
            "LLDB_Formatters.schema.snapshot.extract_structure_model",
            return_value=StructureModel("linear", "linear", _linear_extraction()),
        ):
            payload = build_schema_payload(value, variable_name="numbers_alias")

        self.assertEqual(payload["display_name"], "numbers_alias")
        self.assertEqual(payload["identity"]["display_name"], "numbers_alias")

    def test_build_schema_snapshot_result_wraps_successful_snapshot(self):
        """Ensure bridge callers can consume a non-throwing success envelope."""

        value = MockSBValue(name="numbers", type_name="NumberList<int>")

        with patch(
            "LLDB_Formatters.schema.snapshot.extract_structure_model",
            return_value=StructureModel("linear", "linear", _linear_extraction()),
        ):
            result = build_schema_snapshot_result(value)

        self.assertTrue(result.ok)
        self.assertIsNotNone(result.snapshot)
        self.assertIsNone(result.error)
        self.assertEqual(result.schema_payload["structure_kind"], "linear")
        self.assertIs(result.require_snapshot(), result.snapshot)
        self.assertEqual(
            result.as_payload()["snapshot"]["display_name"],
            "numbers",
        )

    def test_build_schema_snapshot_result_wraps_unsupported_models(self):
        """Ensure bridge callers receive structured diagnostics on failure."""

        value = MockSBValue(name="broken", type_name="BrokenTree<int>")

        with patch(
            "LLDB_Formatters.schema.snapshot.extract_structure_model",
            return_value=StructureModel("tree", None, None),
        ):
            result = build_schema_snapshot_result(value)

        self.assertFalse(result.ok)
        self.assertIsNone(result.snapshot)
        self.assertIsNone(result.schema_payload)
        self.assertEqual(result.error_payload["code"], "unsupported_schema_model")
        self.assertEqual(result.error_payload["structure_kind"], "tree")
        self.assertIsNone(result.as_payload()["snapshot"])
        with self.assertRaises(UnsupportedSchemaModelError):
            result.require_snapshot()

    def test_schema_snapshot_result_requires_one_outcome(self):
        """Ensure invalid result envelopes fail immediately in tests and callers."""

        with self.assertRaises(ValueError):
            SchemaSnapshotResult()

        with self.assertRaises(ValueError):
            SchemaSnapshotResult(
                snapshot=SchemaSnapshot("linear", "linear", {"structure_kind": "linear"}),
                error=UnsupportedSchemaModelError("bad"),
            )

    def test_build_schema_payload_from_extraction_handles_lldb_metadata_failures(self):
        """Ensure debugger metadata failures do not block valid snapshots."""

        payload = build_schema_payload_from_extraction(
            _linear_extraction(),
            valobj=BrokenMetadataValue(),
            expected_kind="linear",
            required_capabilities=("sequence",),
        )

        self.assertEqual(payload["structure_kind"], "linear")
        self.assertIsNone(payload["type_name"])
        self.assertIsNone(payload["display_name"])

    def test_build_schema_snapshot_reports_unsupported_model_kind(self):
        """Ensure unsupported extraction results retain a useful structure kind."""

        value = MockSBValue(name="broken", type_name="BrokenTree<int>")

        with patch(
            "LLDB_Formatters.schema.snapshot.extract_structure_model",
            return_value=StructureModel("tree", None, None),
        ):
            with self.assertRaises(UnsupportedSchemaModelError) as context:
                build_schema_snapshot(value)

        self.assertEqual(context.exception.structure_kind, "tree")

    def test_build_schema_payload_from_extraction_wraps_contract_errors(self):
        """Ensure schema contract failures surface through the snapshot boundary."""

        with self.assertRaises(SchemaSnapshotValidationError) as context:
            build_schema_payload_from_extraction(
                _linear_extraction(),
                expected_kind="tree",
            )

        self.assertEqual(context.exception.structure_kind, "linear")
        self.assertIn("Expected 'tree'", str(context.exception))

    def test_safe_metadata_helpers_return_none_on_debugger_failures(self):
        """Ensure LLDB accessor errors are contained at the schema boundary."""

        value = BrokenMetadataValue()

        self.assertIsNone(safe_type_name(value))
        self.assertIsNone(safe_display_name(value))


if __name__ == "__main__":
    unittest.main()
