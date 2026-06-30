# ============================================================================ #
"""
Unit tests for probe and inference primitives.

These tests pin the adapter candidate scoring used by schema resolution before
the broader probe layer grows more structure-family-specific behavior.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import unittest

from LLDB_Formatters.core.probes import (
    AdapterProbeResult,
    ProbeConfidence,
    ProbeContext,
    choose_best_adapter_result,
)
from LLDB_Formatters.schema.adapters import AdapterDefinition


class TestProbes(unittest.TestCase):
    """Verify reusable probe result and context behavior."""

    def test_adapter_probe_result_scores_exact_match(self):
        """Ensure full role coverage with type affinity is scored as exact."""

        adapter = AdapterDefinition(
            name="unit_test_adapter",
            roles={
                "head": ("head",),
                "size": ("size",),
            },
            required_roles=("head",),
            type_name_patterns=(r"List",),
        )
        result = AdapterProbeResult.from_adapter(
            adapter,
            matched_fields={"head": "head", "size": "size"},
            type_name_matched=True,
        )

        self.assertTrue(result.is_accepted)
        self.assertEqual(result.required_matches, 1)
        self.assertEqual(result.matched_roles, 2)
        self.assertEqual(result.confidence, ProbeConfidence.EXACT)
        self.assertEqual(result.score, (1, 1, 1, 2))

    def test_adapter_probe_result_rejects_missing_required_role(self):
        """Ensure candidates missing required roles remain visible but rejected."""

        adapter = AdapterDefinition(
            name="unit_test_incomplete_adapter",
            roles={
                "head": ("head",),
                "size": ("size",),
            },
            required_roles=("head",),
        )
        result = AdapterProbeResult.from_adapter(
            adapter,
            matched_fields={"head": None, "size": "size"},
        )

        self.assertFalse(result.is_accepted)
        self.assertEqual(result.confidence, ProbeConfidence.NONE)
        self.assertEqual(result.score, (0, 0, 0, 1))

    def test_probe_context_selects_highest_scoring_adapter(self):
        """Ensure contexts preserve candidates and choose the strongest result."""

        generic = AdapterDefinition(
            name="generic_adapter",
            roles={"head": ("head",), "size": ("size",)},
            required_roles=("head",),
        )
        specific = AdapterDefinition(
            name="specific_adapter",
            roles={"head": ("head_",), "size": ("size_",)},
            required_roles=("head",),
            type_name_patterns=(r"List",),
        )
        weak_result = AdapterProbeResult.from_adapter(
            generic,
            matched_fields={"head": "head", "size": None},
        )
        strong_result = AdapterProbeResult.from_adapter(
            specific,
            matched_fields={"head": "head_", "size": "size_"},
            type_name_matched=True,
        )
        context = ProbeContext()

        context.record_adapter_result(weak_result)
        context.record_adapter_result(strong_result)

        self.assertIs(context.best_adapter_result(), strong_result)
        self.assertEqual(list(context.iter_facts())[0].role, "head")
        self.assertIs(choose_best_adapter_result([weak_result, strong_result]), strong_result)


if __name__ == "__main__":
    unittest.main()
