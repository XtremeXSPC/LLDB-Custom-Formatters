# ============================================================================ #
"""
Layering guard for the core and schema packages.

The import graph is a DAG with schema split across two layers:

    core primitives -> schema resolution -> core extraction -> schema
    presentation -> rendering

This test freezes that contract at the import level so a future change cannot
quietly re-introduce a dependency cycle or a core -> rendering edge.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import ast
import unittest
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parents[2]
CORE_DIR = PACKAGE_DIR / "core"
SCHEMA_DIR = PACKAGE_DIR / "schema"

# Presentation packages nothing in core or schema may depend on.
FORBIDDEN_PACKAGES = ("rendering", "commands")

# schema/renderers.py is the sanctioned bridge that adapts schema snapshots
# for the existing renderer payload builders; rendering.renderers only
# imports core, so this single edge stays acyclic.
SANCTIONED_EDGES = {("renderers.py", "rendering.renderers")}

# The only core modules allowed to import schema, and the only schema module
# they may import. Everything below this seam must stay schema-free.
CORE_SCHEMA_CONSUMERS = ("extraction.py", "strategies.py")
ALLOWED_SCHEMA_TARGET = "schema.adapters"

# Schema modules that resolve adapters run below core extraction, so they may
# only import primitive core modules; pulling in core.extraction or
# core.structure_models here would close an import cycle.
RESOLUTION_SCHEMA_MODULES = (
    "adapter_types.py",
    "builtin_adapters.py",
    "adapter_resolution.py",
    "adapters.py",
)
PRIMITIVE_CORE_MODULES = (
    "core.abi_layouts",
    "core.child_lookup",
    "core.config",
    "core.extraction_models",
    "core.helpers",
    "core.pointers",
    "core.probes",
    "core.summary_contract",
    "core.traversal",
    "core.value_rendering",
)


def _imported_modules(module_path):
    """Yield (dotted_module, lineno) for every intra-package import."""

    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level > 1 and node.module:
            yield node.module, node.lineno
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("LLDB_Formatters."):
                    yield alias.name.split(".", 1)[1], node.lineno


class TestPackageLayering(unittest.TestCase):
    """Ensure the core/schema import graph stays acyclic and rendering-free."""

    def _violations(self, directory, predicate):
        """Collect formatted violations for imports failing the predicate."""

        violations = []
        for module_path in sorted(directory.glob("*.py")):
            for module, lineno in _imported_modules(module_path):
                problem = predicate(module_path.name, module)
                if problem:
                    violations.append(
                        f"{directory.name}/{module_path.name}:{lineno} "
                        f"imports {module} ({problem})"
                    )
        return violations

    def test_core_and_schema_do_not_import_presentation_packages(self):
        """Fail when core or schema depends on rendering or commands."""

        def predicate(module_name, module):
            if (module_name, module) in SANCTIONED_EDGES:
                return None
            if module.split(".")[0] in FORBIDDEN_PACKAGES:
                return "presentation layer"
            return None

        violations = self._violations(CORE_DIR, predicate)
        violations += self._violations(SCHEMA_DIR, predicate)
        self.assertEqual(violations, [], msg="; ".join(violations))

    def test_only_extraction_layer_core_modules_import_schema(self):
        """Fail when a primitive core module grows a schema dependency."""

        def predicate(module_name, module):
            if module.split(".")[0] != "schema":
                return None
            if module_name not in CORE_SCHEMA_CONSUMERS:
                return "only extraction.py and strategies.py may import schema"
            if module != ALLOWED_SCHEMA_TARGET:
                return f"core may only import {ALLOWED_SCHEMA_TARGET}"
            return None

        violations = self._violations(CORE_DIR, predicate)
        self.assertEqual(violations, [], msg="; ".join(violations))

    def test_schema_resolution_modules_import_only_core_primitives(self):
        """Fail when adapter resolution reaches above the primitive core layer."""

        def predicate(module_name, module):
            if module_name not in RESOLUTION_SCHEMA_MODULES:
                return None
            if module.split(".")[0] != "core":
                return None
            if module not in PRIMITIVE_CORE_MODULES:
                return "would close the schema -> core.extraction import cycle"
            return None

        violations = self._violations(SCHEMA_DIR, predicate)
        self.assertEqual(violations, [], msg="; ".join(violations))


if __name__ == "__main__":
    unittest.main()
