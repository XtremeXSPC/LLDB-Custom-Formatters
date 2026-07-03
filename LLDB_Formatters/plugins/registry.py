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

import re

# This global list stores registration information for all formatters.
# The '__lldb_init_module' function will iterate over this list to
# register everything with LLDB.
FORMATTER_REGISTRY = []

# Plugin-provided LLDB commands use a separate registry so command extension
# stays explicit without mixing command entries into formatter bindings.
COMMAND_REGISTRY = []

_COMMAND_TOKEN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
_PYTHON_OBJECT_PATH_RE = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+$"
)


def _validate_python_object_path(value):
    """Return a dotted Python object path safe to interpolate into LLDB commands."""

    if not isinstance(value, str) or not value:
        raise ValueError("Python object paths must be non-empty strings.")
    if not _PYTHON_OBJECT_PATH_RE.match(value):
        raise ValueError(
            f"Python object path {value!r} must be a dotted identifier path."
        )
    return value


def _python_object_path(value):
    """Return an LLDB-importable Python path for a callable or class object."""

    if isinstance(value, str):
        return _validate_python_object_path(value)
    if not hasattr(value, "__module__") or not hasattr(value, "__name__"):
        raise TypeError(
            "Formatter bindings must be Python paths, callables, or classes."
        )
    return _validate_python_object_path(f"{value.__module__}.{value.__name__}")


# LLDB matches type regexes with llvm::Regex (POSIX extended syntax), which
# silently never matches Perl-only constructs that Python's `re` accepts.
_LLDB_UNSUPPORTED_REGEX_TOKENS = (
    "(?",
    r"\d",
    r"\D",
    r"\w",
    r"\W",
    r"\s",
    r"\S",
    r"\b",
    r"\B",
)


def _validate_lldb_type_regex(type_regex):
    """Return a type regex both Python and LLDB's POSIX engine can match."""

    if not isinstance(type_regex, str) or not type_regex:
        raise ValueError("Formatter type regexes must be non-empty strings.")
    for token in _LLDB_UNSUPPORTED_REGEX_TOKENS:
        if token in type_regex:
            raise ValueError(
                f"Formatter type regex {type_regex!r} uses {token!r}, which "
                "LLDB's POSIX regex engine does not support; it would be "
                "registered but never match any type name."
            )
    try:
        re.compile(type_regex)
    except re.error as error:
        raise ValueError(f"Formatter type regex {type_regex!r} is invalid: {error}")
    return type_regex


def _source_plugin_name(source_plugin):
    """Normalize plugin metadata or strings into a stable source name."""

    if source_plugin is None:
        return None
    return getattr(source_plugin, "name", str(source_plugin))


def _validate_command_token(value, description):
    """Return a safe LLDB command/alias token or raise a precise error."""

    if not isinstance(value, str) or not value:
        raise ValueError(f"{description} must be a non-empty string.")
    if not _COMMAND_TOKEN_RE.match(value):
        raise ValueError(
            f"{description} {value!r} must start with a letter or underscore "
            "and contain only letters, digits, underscores, or hyphens."
        )
    return value


def _normalize_aliases(aliases):
    """Normalize optional command aliases into a validated tuple."""

    if aliases is None:
        return ()
    if isinstance(aliases, str):
        aliases = (aliases,)

    normalized = tuple(
        _validate_command_token(alias, "LLDB command alias") for alias in aliases
    )
    if len(set(normalized)) != len(normalized):
        raise ValueError("LLDB command aliases must be unique.")
    return normalized


def _register_formatter(entry):
    """Append one formatter registration unless an identical entry already exists."""

    for existing in FORMATTER_REGISTRY:
        if existing == entry:
            return existing
    FORMATTER_REGISTRY.append(entry)
    return entry


def _register_command(entry):
    """Append one command registration unless an identical entry already exists."""

    requested_names = {entry["command"], *entry["aliases"]}
    for existing in COMMAND_REGISTRY:
        if existing == entry:
            return existing
        existing_names = {existing["command"], *existing["aliases"]}
        conflicts = requested_names & existing_names
        if conflicts:
            conflict_text = ", ".join(sorted(conflicts))
            raise ValueError(f"LLDB command registration conflict: {conflict_text}.")

    COMMAND_REGISTRY.append(entry)
    return entry


def register_command_binding(
    command_name,
    function_path_or_callable,
    *,
    aliases=(),
    source_plugin=None,
    description=None,
):
    """
    Register a plugin-provided LLDB command for initialization-time attachment.

    The command function may be provided as an LLDB-importable Python path or as
    a callable. Aliases are optional and are installed after the command itself.
    """

    command = _validate_command_token(command_name, "LLDB command name")
    alias_tuple = _normalize_aliases(aliases)
    if command in alias_tuple:
        raise ValueError("LLDB command aliases must not repeat the command name.")

    function_path = _python_object_path(function_path_or_callable)
    return _register_command(
        {
            "type": "command",
            "command": command,
            "function_path": function_path,
            "aliases": alias_tuple,
            "description": description or f"Command '{command}'",
            "source_plugin": _source_plugin_name(source_plugin),
        }
    )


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
            "regex": _validate_lldb_type_regex(type_regex),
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
            "regex": _validate_lldb_type_regex(type_regex),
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
