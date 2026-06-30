# ============================================================================ #
"""
Unit tests for Pretty LLDB runtime compatibility policy.

These tests keep the declared Python floor observable from core code instead of
leaving it implicit in package metadata or CI configuration.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import importlib
import unittest

from LLDB_Formatters import runtime


class TestRuntimePolicy(unittest.TestCase):
    """Verify supported Python runtime helpers."""

    def test_legacy_core_module_paths_alias_canonical_package(self):
        """Ensure the core package split preserves public import paths."""

        module_pairs = (
            ("LLDB_Formatters.abi_layouts", "LLDB_Formatters.core.abi_layouts"),
            ("LLDB_Formatters.extraction", "LLDB_Formatters.core.extraction"),
            ("LLDB_Formatters.helpers", "LLDB_Formatters.core.helpers"),
            ("LLDB_Formatters.model_traversal", "LLDB_Formatters.core.model_traversal"),
            ("LLDB_Formatters.pointers", "LLDB_Formatters.core.pointers"),
            ("LLDB_Formatters.probes", "LLDB_Formatters.core.probes"),
            ("LLDB_Formatters.runtime", "LLDB_Formatters.core.runtime"),
            ("LLDB_Formatters.structure_models", "LLDB_Formatters.core.structure_models"),
            ("LLDB_Formatters.summary_contract", "LLDB_Formatters.core.summary_contract"),
            ("LLDB_Formatters.synthetic_support", "LLDB_Formatters.core.synthetic_support"),
            ("LLDB_Formatters.traversal", "LLDB_Formatters.core.traversal"),
        )

        for legacy_name, canonical_name in module_pairs:
            with self.subTest(legacy_name=legacy_name):
                self.assertIs(
                    importlib.import_module(legacy_name),
                    importlib.import_module(canonical_name),
                )

    def test_declares_python_310_floor(self):
        """Ensure the project baseline is centralized and displayable."""

        self.assertEqual(runtime.MINIMUM_PYTHON_VERSION, (3, 10))
        self.assertEqual(runtime.minimum_python_version_text(), "3.10")

    def test_checks_supported_python_versions(self):
        """Ensure the runtime predicate accepts the declared floor and newer."""

        self.assertFalse(runtime.is_supported_python((3, 9, 18)))
        self.assertTrue(runtime.is_supported_python((3, 10, 0)))
        self.assertTrue(runtime.is_supported_python((3, 14, 6)))

    def test_formats_unsupported_runtime_message(self):
        """Ensure debugger diagnostics explain version mismatches clearly."""

        message = runtime.unsupported_python_message(
            "Plugin loading",
            version_info=(3, 9, 6),
        )

        self.assertIn("Plugin loading requires Python >= 3.10", message)
        self.assertIn("current runtime is Python 3.9.6", message)


if __name__ == "__main__":
    unittest.main()
