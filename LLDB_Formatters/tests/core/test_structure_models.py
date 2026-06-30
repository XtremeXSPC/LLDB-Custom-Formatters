# ============================================================================ #
"""
Unit tests for normalized structure model dispatch helpers.

These tests pin the shared core boundary that maps raw extraction results to
linear, tree, and graph model families before command and plugin presentation
layers consume them.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest
from unittest.mock import patch

from LLDB_Formatters.core.extraction import (
    ExtractedGraphStructure,
    ExtractedLinearStructure,
    ExtractedMatrixStructure,
    ExtractedTableStructure,
    ExtractedTreeStructure,
    GraphNode,
    LinearNode,
    MatrixCell,
    TableBucket,
    TableEntry,
    TreeNode,
)
from LLDB_Formatters.core.structure_models import (
    StructureModel,
    extract_structure_model,
    format_summary_from_model,
    matches_expected_model,
    model_kind_for_extraction,
)
from LLDB_Formatters.tests.support.mock_lldb import MockSBValue


class TestStructureModels(unittest.TestCase):
    """Verify shared normalized model dispatch and summary routing."""

    def test_model_kind_for_extraction_recognizes_core_models(self):
        """Ensure model families are derived from normalized extraction objects."""

        self.assertEqual(model_kind_for_extraction(ExtractedLinearStructure()), "linear")
        self.assertEqual(model_kind_for_extraction(ExtractedTreeStructure()), "tree")
        self.assertEqual(model_kind_for_extraction(ExtractedGraphStructure()), "graph")
        self.assertEqual(model_kind_for_extraction(ExtractedTableStructure()), "table")
        self.assertEqual(model_kind_for_extraction(ExtractedMatrixStructure()), "matrix")
        self.assertIsNone(model_kind_for_extraction(object()))

    def test_matches_expected_model_enforces_requested_family(self):
        """Ensure command callers can reject a valid model of the wrong family."""

        linear = ExtractedLinearStructure()

        self.assertTrue(matches_expected_model(linear, ExtractedLinearStructure))
        self.assertTrue(matches_expected_model(linear, None))
        self.assertFalse(matches_expected_model(linear, ExtractedTreeStructure))
        self.assertFalse(matches_expected_model(None, ExtractedLinearStructure))

    def test_extract_structure_model_wraps_detection_and_family(self):
        """Ensure raw extraction results become a stable model wrapper."""

        value = MockSBValue(name="value", type_name="WrappedList<int>")
        extraction = ExtractedLinearStructure(size=1)

        with patch(
            "LLDB_Formatters.core.structure_models.extract_supported_structure",
            return_value=("custom:wrapped_list", extraction),
        ) as extractor:
            model = extract_structure_model(
                value,
                max_items=7,
                expected_type=ExtractedLinearStructure,
            )

        extractor.assert_called_once_with(
            value,
            max_items=7,
            structure_kind=None,
        )
        self.assertEqual(model.detected_kind, "custom:wrapped_list")
        self.assertEqual(model.model_kind, "linear")
        self.assertIs(model.extraction, extraction)
        self.assertTrue(model.is_supported)

    def test_extract_structure_model_filters_unexpected_family(self):
        """Ensure expected-family mismatches produce an unsupported model wrapper."""

        value = MockSBValue(name="value", type_name="WrappedTree<int>")
        extraction = ExtractedTreeStructure(size=1)

        with patch(
            "LLDB_Formatters.core.structure_models.extract_supported_structure",
            return_value=("tree", extraction),
        ):
            model = extract_structure_model(
                value,
                expected_type=ExtractedGraphStructure,
            )

        self.assertEqual(model.detected_kind, "tree")
        self.assertIsNone(model.model_kind)
        self.assertIsNone(model.extraction)
        self.assertFalse(model.is_supported)
        self.assertEqual(model.unsupported_kind, "tree")

    def test_format_summary_from_model_dispatches_supported_models(self):
        """Ensure summaries route through the appropriate core formatter policy."""

        linear = StructureModel(
            "linear",
            "linear",
            ExtractedLinearStructure(
                size=2,
                nodes=[
                    LinearNode(address=0x10, value="10", next_address=0x20),
                    LinearNode(address=0x20, value="20"),
                ],
            ),
        )
        tree = StructureModel(
            "tree",
            "tree",
            ExtractedTreeStructure(
                size=1,
                root_address=0x10,
                nodes=[TreeNode(address=0x10, value="10")],
            ),
        )
        graph = StructureModel(
            "graph",
            "graph",
            ExtractedGraphStructure(
                num_nodes=1,
                num_edges=0,
                nodes=[GraphNode(address=0x10, value="10")],
            ),
        )
        table = StructureModel(
            "table",
            "table",
            ExtractedTableStructure(
                size=2,
                capacity=8,
                bucket_mode="chaining",
                buckets=[
                    TableBucket(index=0, entry_count=1),
                    TableBucket(index=1, entry_count=1),
                ],
                entries=[
                    TableEntry(address=0x10, key="one", value="1", bucket_index=0),
                    TableEntry(address=0x20, key="two", value="2", bucket_index=1),
                ],
            ),
        )
        matrix = StructureModel(
            "matrix",
            "matrix",
            ExtractedMatrixStructure(
                row_count=3,
                column_count=4,
                non_zero_count=2,
                storage_mode="csr",
                cells=[
                    MatrixCell(row=0, column=1, value="5"),
                    MatrixCell(row=2, column=3, value="9"),
                ],
            ),
        )

        self.assertIn("[10 -> 20]", format_summary_from_model(linear))
        self.assertIn("[10] (preorder)", format_summary_from_model(tree))
        self.assertEqual(format_summary_from_model(graph), "Graph | V = 1 | E = 0")
        self.assertEqual(
            format_summary_from_model(table),
            "Table | size = 2 | capacity = 8 | mode = chaining",
        )
        self.assertEqual(
            format_summary_from_model(matrix),
            "Matrix | shape = 3x4 | stored = 2 | mode = csr",
        )

    def test_format_summary_from_model_reports_unsupported_models(self):
        """Ensure unsupported wrappers keep a stable summary fallback."""

        model = StructureModel("custom:unknown", None, None)

        self.assertEqual(
            format_summary_from_model(model),
            "Structure [unsupported layout]",
        )


if __name__ == "__main__":
    unittest.main()
