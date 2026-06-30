# ============================================================================ #
"""
Unit tests for Pretty LLDB plugin loading lifecycle support.

These tests validate the Phase A loader abstraction independently from LLDB so
plugin import order, failure reporting, and command diagnostics stay observable.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from LLDB_Formatters.plugins.api import register_plugin
from LLDB_Formatters.plugins.loader import (
    PluginLoadContext,
    PluginLoadStatus,
    PluginSpec,
    format_plugin_report,
    formatter_plugins_command,
    get_plugin_load_results,
    get_registered_plugin_specs,
    load_registered_plugins,
)


class MockResult:
    """Collect LLDB command output appended by command handlers."""

    def __init__(self):
        self.messages: list[str] = []

    def AppendMessage(self, message):
        self.messages.append(message)


def _install_module(name, register):
    """Install a temporary in-memory plugin module."""

    module = types.ModuleType(name)
    module.register = register
    sys.modules[name] = module
    return module


class TestPluginLoader(unittest.TestCase):
    """Verify plugin loading state without depending on a real LLDB process."""

    def tearDown(self):
        """Clear transient loader result state between tests."""

        load_registered_plugins(specs=())

    def test_default_bundled_algodatastruct_spec_is_registered(self):
        """Ensure the core knows about the bundled AlgoDataStruct plugin."""

        specs = get_registered_plugin_specs()

        self.assertTrue(
            any(
                spec.name == "Pretty_LLDB_AlgoDataStruct"
                and spec.import_name == "pretty_lldb_algodatastruct"
                for spec in specs
            )
        )

    def test_loads_plugin_and_records_metadata(self):
        """Ensure a successful plugin import returns a loaded lifecycle result."""

        module_name = "pretty_lldb_unit_loader_success"

        def register():
            return register_plugin(
                "Pretty_LLDB_Unit_Loader_Success",
                "1.2.3",
                minimum_core_version="0.5.0",
            )

        _install_module(module_name, register)
        try:
            results = load_registered_plugins(
                specs=(PluginSpec("UnitSuccess", module_name),)
            )
        finally:
            sys.modules.pop(module_name, None)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, PluginLoadStatus.LOADED)
        self.assertEqual(results[0].name, "Pretty_LLDB_Unit_Loader_Success")
        self.assertEqual(results[0].version, "1.2.3")
        self.assertIn("registered", results[0].message)
        self.assertEqual(get_plugin_load_results(), results)

    def test_skips_missing_package_root_before_importing(self):
        """Ensure absent bundled plugin paths become non-fatal skipped results."""

        missing = Path("does/not/exist")
        results = load_registered_plugins(
            PluginLoadContext(repository_root=Path.cwd()),
            specs=(PluginSpec("MissingRoot", "missing_root_plugin", package_root=missing),),
        )

        self.assertEqual(results[0].status, PluginLoadStatus.SKIPPED)
        self.assertIn("plugin path does not exist", results[0].message)

    def test_skips_missing_import_module(self):
        """Ensure an unavailable import target becomes a skipped load result."""

        results = load_registered_plugins(
            specs=(PluginSpec("MissingImport", "pretty_lldb_missing_unit_plugin"),)
        )

        self.assertEqual(results[0].status, PluginLoadStatus.SKIPPED)
        self.assertEqual(results[0].exception_type, "ModuleNotFoundError")

    def test_records_failed_plugin_registration(self):
        """Ensure plugin register exceptions stay visible and non-fatal."""

        module_name = "pretty_lldb_unit_loader_failure"

        def register():
            raise ValueError("registration exploded")

        _install_module(module_name, register)
        try:
            results = load_registered_plugins(
                specs=(PluginSpec("UnitFailure", module_name),)
            )
        finally:
            sys.modules.pop(module_name, None)

        self.assertEqual(results[0].status, PluginLoadStatus.FAILED)
        self.assertEqual(results[0].exception_type, "ValueError")
        self.assertIn("registration exploded", results[0].message)

    def test_records_incompatible_plugin_registration(self):
        """Ensure core-version failures are reported distinctly."""

        module_name = "pretty_lldb_unit_loader_incompatible"

        def register():
            return register_plugin(
                "Pretty_LLDB_Unit_Loader_Incompatible",
                "9.9.9",
                minimum_core_version="999.0.0",
            )

        _install_module(module_name, register)
        try:
            results = load_registered_plugins(
                specs=(PluginSpec("UnitIncompatible", module_name),)
            )
        finally:
            sys.modules.pop(module_name, None)

        self.assertEqual(results[0].status, PluginLoadStatus.INCOMPATIBLE)
        self.assertEqual(results[0].exception_type, "RuntimeError")
        self.assertIn("requires Pretty LLDB", results[0].message)

    def test_disabled_plugin_spec_is_reported_without_import(self):
        """Ensure disabled plugin specs produce a stable lifecycle result."""

        results = load_registered_plugins(
            specs=(PluginSpec("DisabledPlugin", "disabled_plugin", enabled=False),)
        )

        self.assertEqual(results[0].status, PluginLoadStatus.DISABLED)
        self.assertIn("disabled", results[0].message)

    def test_incompatible_python_runtime_prevents_plugin_import(self):
        """Ensure old embedded interpreters get a clear plugin load result."""

        module_name = "pretty_lldb_unit_loader_runtime_block"

        def register():
            raise AssertionError("register should not run on unsupported Python")

        _install_module(module_name, register)
        try:
            with patch(
                "LLDB_Formatters.plugins.loader.is_supported_python",
                return_value=False,
            ), patch(
                "LLDB_Formatters.plugins.loader.unsupported_python_message",
                return_value="Plugin loading requires Python >= 3.10; current runtime is Python 3.9.6.",
            ):
                results = load_registered_plugins(
                    specs=(PluginSpec("RuntimeBlocked", module_name),)
                )
        finally:
            sys.modules.pop(module_name, None)

        self.assertEqual(results[0].status, PluginLoadStatus.INCOMPATIBLE)
        self.assertEqual(results[0].exception_type, "PythonVersionError")
        self.assertIn("Python >= 3.10", results[0].message)

    def test_formatter_plugins_command_reports_load_and_metadata_state(self):
        """Ensure LLDB users can inspect plugin loader state."""

        module_name = "pretty_lldb_unit_loader_command"

        def register():
            return register_plugin(
                "Pretty_LLDB_Unit_Loader_Command",
                "0.4.0",
                minimum_core_version="0.5.0",
            )

        _install_module(module_name, register)
        try:
            load_registered_plugins(specs=(PluginSpec("UnitCommand", module_name),))
        finally:
            sys.modules.pop(module_name, None)

        result = MockResult()
        formatter_plugins_command(None, "", result, {})
        output = "\n".join(result.messages)

        self.assertIn("Pretty LLDB plugins:", output)
        self.assertIn("loaded: Pretty_LLDB_Unit_Loader_Command", output)
        self.assertIn("Registered metadata:", output)
        self.assertIn("Pretty_LLDB_Unit_Loader_Command 0.4.0", output)

    def test_format_plugin_report_handles_empty_state(self):
        """Ensure the report remains useful before loader execution."""

        report = format_plugin_report(load_results=(), registered_plugins=())

        self.assertIn("Load results: none recorded", report)
        self.assertIn("Registered metadata: none", report)


if __name__ == "__main__":
    unittest.main()
