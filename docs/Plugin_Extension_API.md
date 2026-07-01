# Plugin Extension API

Pretty LLDB exposes a provisional extension API for the `0.5.x` development
line. The goal is to let external packages add formatter bindings, schema
adapters, and custom extractors without mutating private module globals.

The API is intentionally small and provisional until at least one real plugin
has validated it against live LLDB fixtures.

## Import Surface

Plugins should import extension hooks from `LLDB_Formatters.plugin_api`. This
facade is the supported plugin-facing import path for the `0.5.x` line even
when internal modules are reorganized:

```python
from LLDB_Formatters.plugin_api import (
    AdapterDefinition,
    register_graph_container_adapter,
    register_graph_node_adapter,
    register_linear_container_adapter,
    register_linear_node_adapter,
    register_plugin,
    register_structure_extractor,
    structure_summary_provider,
    register_summary_binding,
    register_synthetic_binding,
    register_tree_container_adapter,
    register_tree_node_adapter,
)
```

## Plugin Metadata

Register plugin metadata during import:

```python
plugin = register_plugin(
    "Pretty_LLDB_AlgoDataStruct",
    "0.1.0",
    minimum_core_version="0.5.0",
)
```

The returned metadata object can be passed as `source_plugin` to the other
registration helpers. Pretty LLDB records that source in diagnostics when a
plugin adapter or extractor matches.

## Formatter Bindings

Plugins can bind new type regexes to existing core providers or to providers
defined in the plugin:

```python
register_summary_binding(
    r"^ads::SinglyLinkedList<.*>$",
    "LLDB_Formatters.linear.linear_container_summary_provider",
    source_plugin=plugin,
)

register_synthetic_binding(
    r"^ads::SinglyLinkedList<.*>$",
    "LLDB_Formatters.linear.LinearProvider",
    source_plugin=plugin,
)
```

Custom extractors that return normalized core extraction models can bind their
type regexes to the generic plugin summary provider:

```python
register_summary_binding(
    r"^ads::CircularLinkedList<.*>$",
    "LLDB_Formatters.plugin_api.structure_summary_provider",
    source_plugin=plugin,
)
```

`structure_summary_provider` dispatches `ExtractedLinearStructure`,
`ExtractedTreeStructure`, `ExtractedGraphStructure`, `ExtractedTableStructure`,
and `ExtractedMatrixStructure` through the same summary policies used by the
built-in formatters. Linear, tree, and graph models can also flow into the
built-in HTML visualizers and DOT export commands when they match the requested
structure family.

## Schema Adapters

Adapters map concrete C++ field names onto Pretty LLDB semantic roles. This is
the lowest-cost path for structures that already fit the normalized linear,
tree, or graph extraction models.

```python
register_linear_container_adapter(
    AdapterDefinition(
        name="algods_linear_container",
        roles={
            "head": ("head_",),
            "size": ("size_",),
        },
        required_roles=("head",),
        type_name_patterns=(r"SinglyLinkedList", r"DoublyLinkedList"),
    ),
    source_plugin=plugin,
)

register_linear_node_adapter(
    AdapterDefinition(
        name="algods_linear_node",
        roles={
            "value": ("data_", "value_"),
            "next": ("next_",),
            "prev": ("prev_",),
        },
        required_roles=("value", "next"),
        type_name_patterns=(r"Node",),
    ),
    source_plugin=plugin,
)
```

Available adapter registration helpers are:

- `register_linear_container_adapter`
- `register_linear_node_adapter`
- `register_tree_container_adapter`
- `register_tree_node_adapter`
- `register_graph_container_adapter`
- `register_graph_node_adapter`

## Custom Extractors

Use a custom extractor when a structure cannot be represented by field aliases
alone. A custom extractor has a detector and an extractor:

```python
def detects_circular_list(valobj):
    return "CircularLinkedList" in (valobj.GetTypeName() or "")


def extract_circular_list(valobj):
    # Return ExtractedLinearStructure, ExtractedTreeStructure, or
    # ExtractedGraphStructure from LLDB_Formatters.plugin_api.
    ...


register_structure_extractor(
    "algods_circular_list",
    priority=100,
    detector=detects_circular_list,
    extractor=extract_circular_list,
    source_plugin=plugin,
)
```

Higher-priority custom extractors run before lower-priority custom extractors
and before built-in structure detection. `formatter_explain` reports custom
matches with a `custom:<name>` detected kind and a `plugin_extractor` note.

## Diagnostics

When a plugin-provided adapter matches, extraction diagnostics include a
`plugin_adapter` note. When a custom extractor matches, diagnostics include a
`plugin_extractor` note.

These notes are visible through:

```lldb
formatter_explain <variable>
```

Summary output remains compact by default and does not include plugin notes
unless future configuration explicitly opts into that verbosity.

## API Stability

The extension API is provisional. Compatible changes may still occur during
the `0.5.x` line while the first external plugin validates the full surface.
Treat these as public contracts:

- formatter binding registration;
- schema adapter contribution;
- custom extractor precedence;
- normalized extraction model dataclasses exported by `LLDB_Formatters.plugin_api`;
- schema contract, snapshot, and renderer helper exports;
- plugin-origin diagnostics.

Internal implementation modules such as adapter resolution, asset loading, and
storage probing may move without deprecation as long as the `plugin_api` facade
and schema contract tests remain compatible.
