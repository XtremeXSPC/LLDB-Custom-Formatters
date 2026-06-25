# ============================================================================ #
"""
Formatter registration support for Pretty LLDB.

This module implements the lightweight registry used by the package to collect
summary and synthetic providers before LLDB initialization runs. Formatters add
themselves through decorators, which keeps the package entry point free from
hard-coded formatter lists.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

# This global list stores registration information for all formatters.
# The '__lldb_init_module' function will iterate over this list to
# register everything with LLDB.
FORMATTER_REGISTRY = []


def _python_object_path(value):
    """Return an LLDB-importable Python path for a callable or class object."""

    if isinstance(value, str):
        return value
    if not hasattr(value, "__module__") or not hasattr(value, "__name__"):
        raise TypeError("Formatter bindings must be Python paths, callables, or classes.")
    return f"{value.__module__}.{value.__name__}"


def _source_plugin_name(source_plugin):
    """Normalize plugin metadata or strings into a stable source name."""

    if source_plugin is None:
        return None
    return getattr(source_plugin, "name", str(source_plugin))


def _register_formatter(entry):
    """Append one formatter registration unless an identical entry already exists."""

    for existing in FORMATTER_REGISTRY:
        if existing == entry:
            return existing
    FORMATTER_REGISTRY.append(entry)
    return entry


def register_summary_binding(type_regex, function_path_or_callable, source_plugin=None):
    """
    Register a summary provider binding without using decorator syntax.

    This is the public extension hook for plugins that need to associate their
    own type regexes with an existing or plugin-provided summary function.
    """

    function_path = _python_object_path(function_path_or_callable)
    return _register_formatter(
        {
            "type": "summary",
            "regex": type_regex,
            "function_path": function_path,
            "description": f"Summary for types matching '{type_regex}'",
            "source_plugin": _source_plugin_name(source_plugin),
        }
    )


def register_synthetic_binding(type_regex, class_path_or_type, source_plugin=None):
    """
    Register a synthetic provider binding without using decorator syntax.

    Plugins can use this helper to bind new type regexes to core synthetic
    providers or to provider classes shipped by the plugin.
    """

    class_path = _python_object_path(class_path_or_type)
    return _register_formatter(
        {
            "type": "synthetic",
            "regex": type_regex,
            "class_path": class_path,
            "description": f"Synthetic children for types matching '{type_regex}'",
            "source_plugin": _source_plugin_name(source_plugin),
        }
    )


def register_summary(type_regex):
    """
    Register a function as the summary provider for matching type names.

    The decorator records the fully-qualified Python path expected by LLDB so
    the package entry point can register the provider later without importing
    implementation details a second time.
    """

    def decorator(summary_function):
        register_summary_binding(type_regex, summary_function)
        return summary_function

    return decorator


def register_synthetic(type_regex):
    """
    Register a class as the synthetic children provider for matching types.

    The stored class path is later consumed by `__lldb_init_module`, which uses
    it to register the provider with the active LLDB formatter category.
    """

    def decorator(synthetic_class):
        register_synthetic_binding(type_regex, synthetic_class)
        return synthetic_class

    return decorator
