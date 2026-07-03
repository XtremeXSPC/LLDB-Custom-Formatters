# ============================================================================ #
"""
Layering guard for the core extraction package.

The core layer is the boundary between raw ``SBValue`` inspection and
presentation. This test freezes that contract at the import level so a future
change cannot quietly re-introduce a core -> rendering dependency.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import ast
import unittest
from pathlib import Path

CORE_DIR = Path(__file__).resolve().parents[2] / "core"
FORBIDDEN_PACKAGES = ("rendering",)


def _imported_packages(module_path):
    """Yield (package, lineno) for every intra-package import in one module."""

    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level > 0 and node.module:
            yield node.module.split(".")[0], node.lineno
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("LLDB_Formatters."):
                    yield alias.name.split(".")[1], node.lineno


class TestCoreLayering(unittest.TestCase):
    """Ensure core modules never import from the presentation layer."""

    def test_core_modules_do_not_import_rendering(self):
        """Fail with the offending module and line when the layering breaks."""

        violations = []
        for module_path in sorted(CORE_DIR.glob("*.py")):
            for package, lineno in _imported_packages(module_path):
                if package in FORBIDDEN_PACKAGES:
                    violations.append(f"{module_path.name}:{lineno} imports {package}")

        self.assertEqual(
            violations,
            [],
            msg="core must not depend on the rendering layer: " + "; ".join(violations),
        )


if __name__ == "__main__":
    unittest.main()
