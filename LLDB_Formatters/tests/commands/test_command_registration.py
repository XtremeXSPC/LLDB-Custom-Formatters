# ============================================================================ #
"""
Registration guard for the LLDB command map.

LLDB resolves `command script add -f <dotted.path>` lazily through the already
imported package, so a command whose module is never imported registers
without error and then fails at first use. This test resolves every command
path eagerly, in the same way LLDB does.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import ast
import unittest
from pathlib import Path

PACKAGE_INIT = Path(__file__).resolve().parents[2] / "__init__.py"


def _command_map():
    """Extract the static command map literal from the package entry point."""

    tree = ast.parse(PACKAGE_INIT.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            getattr(target, "id", None) == "command_map" for target in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError("command_map literal not found in LLDB_Formatters/__init__.py")


class TestCommandRegistration(unittest.TestCase):
    """Ensure every registered command path resolves to a callable."""

    def test_command_map_paths_resolve_after_package_import(self):
        """Fail when a command function moves without updating its dotted path."""

        import LLDB_Formatters  # noqa: F401 - mirrors `command script import`

        command_map = _command_map()
        self.assertGreaterEqual(len(command_map), 16)
        for command, function_path in command_map.items():
            # Attribute traversal from the package object mirrors how LLDB
            # resolves `-f` paths: submodules that the package never imports
            # are not reachable even though importlib could load them.
            target = LLDB_Formatters
            for attribute in function_path.split(".")[1:]:
                target = getattr(target, attribute, None)
                if target is None:
                    break
            self.assertTrue(
                callable(target),
                msg=f"Command '{command}' points at {function_path}, which does not resolve.",
            )


if __name__ == "__main__":
    unittest.main()
