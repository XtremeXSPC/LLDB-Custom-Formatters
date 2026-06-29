# ============================================================================ #
"""
Plugin discovery and loading support for Pretty LLDB.

This module keeps plugin lifecycle state separate from plugin metadata. A plugin
metadata entry means the plugin registered with the public API; a load result
records how the core discovered, imported, and invoked that plugin.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from __future__ import annotations

import importlib
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from types import ModuleType
from typing import Optional, Sequence, Union

from .plugin_api import get_registered_plugins
from .runtime import is_supported_python, unsupported_python_message


class PluginDiscoverySource(str, Enum):
    """Describe where a plugin specification came from."""

    BUNDLED = "bundled"
    PATH = "path"
    MANUAL = "manual"


class PluginLoadStatus(str, Enum):
    """Describe the outcome of one plugin load attempt."""

    DISCOVERED = "discovered"
    LOADED = "loaded"
    DISABLED = "disabled"
    SKIPPED = "skipped"
    FAILED = "failed"
    INCOMPATIBLE = "incompatible"


@dataclass(frozen=True)
class PluginSpec:
    """Describe one plugin import target known to the loader."""

    name: str
    import_name: str
    package_root: Optional[Path] = None
    register_function: str = "register"
    discovery_source: PluginDiscoverySource = PluginDiscoverySource.BUNDLED
    enabled: bool = True


@dataclass(frozen=True)
class PluginLoadContext:
    """Carry filesystem context used while loading plugin specifications."""

    repository_root: Path = Path(__file__).resolve().parent.parent
    extra_search_paths: tuple[Path, ...] = ()


@dataclass(frozen=True)
class PluginLoadResult:
    """Record one plugin lifecycle outcome."""

    name: str
    status: PluginLoadStatus
    import_name: str
    discovery_source: PluginDiscoverySource
    version: Optional[str] = None
    message: Optional[str] = None
    exception_type: Optional[str] = None

    @property
    def is_available(self) -> bool:
        """Return whether the plugin finished registration successfully."""

        return self.status == PluginLoadStatus.LOADED

    def console_line(self) -> str:
        """Return a compact user-facing summary line."""

        version = f" {self.version}" if self.version else ""
        message = f" - {self.message}" if self.message else ""
        return f"{self.status.value}: {self.name}{version} ({self.import_name}){message}"


_BUNDLED_PLUGIN_SPECS: tuple[PluginSpec, ...] = ()
_LAST_LOAD_RESULTS: tuple[PluginLoadResult, ...] = ()


def _repo_relative(
    path: Optional[Union[Path, str]],
    context: PluginLoadContext,
) -> Optional[Path]:
    """Return an absolute path resolved against the repository root when needed."""

    if path is None:
        return None
    if isinstance(path, Path):
        return path if path.is_absolute() else context.repository_root / path
    if isinstance(path, str):
        candidate = Path(path)
        return candidate if candidate.is_absolute() else context.repository_root / candidate
    raise TypeError(f"Unsupported plugin path value: {path!r}")


def _ensure_sys_path(path: Path) -> None:
    """Prepend one import path when it is not already present."""

    path_text = str(path)
    if path_text not in sys.path:
        sys.path.insert(0, path_text)


def _is_missing_requested_module(exc: ModuleNotFoundError, import_name: str) -> bool:
    """Return whether an import error means the requested plugin is absent."""

    missing = exc.name or ""
    return import_name == missing or import_name.startswith(f"{missing}.")


def _is_incompatible_plugin_exception(exc: Exception) -> bool:
    """Return whether an exception looks like a core-version incompatibility."""

    message = str(exc)
    return "requires Pretty LLDB" in message and "current version" in message


def _call_register(module: ModuleType, register_function: str) -> object:
    """Invoke the configured plugin registration function."""

    register = getattr(module, register_function, None)
    if not callable(register):
        raise AttributeError(
            f"Plugin module '{module.__name__}' does not expose callable "
            f"'{register_function}()'."
        )
    return register()


def _loaded_result(spec: PluginSpec, metadata: object) -> PluginLoadResult:
    """Build a successful load result from plugin metadata when available."""

    return PluginLoadResult(
        name=getattr(metadata, "name", spec.name),
        status=PluginLoadStatus.LOADED,
        import_name=spec.import_name,
        discovery_source=spec.discovery_source,
        version=getattr(metadata, "version", None),
        message="registered",
    )


def _exception_result(
    spec: PluginSpec,
    status: PluginLoadStatus,
    exc: Exception,
) -> PluginLoadResult:
    """Build a load result for a non-fatal plugin exception."""

    return PluginLoadResult(
        name=spec.name,
        status=status,
        import_name=spec.import_name,
        discovery_source=spec.discovery_source,
        message=str(exc),
        exception_type=type(exc).__name__,
    )


def _unsupported_runtime_result(spec: PluginSpec) -> PluginLoadResult:
    """Build a load result for plugins skipped by the Python runtime floor."""

    return PluginLoadResult(
        name=spec.name,
        status=PluginLoadStatus.INCOMPATIBLE,
        import_name=spec.import_name,
        discovery_source=spec.discovery_source,
        message=unsupported_python_message("Plugin loading"),
        exception_type="PythonVersionError",
    )


def register_bundled_plugin(
    import_name: str,
    *,
    name: Optional[str] = None,
    package_root: Optional[Union[Path, str]] = None,
    register_function: str = "register",
    enabled: bool = True,
    discovery_source: PluginDiscoverySource = PluginDiscoverySource.BUNDLED,
) -> PluginSpec:
    """
    Register one plugin specification for later loading.

    The call is idempotent for identical specifications so package import order
    cannot accidentally duplicate bundled plugin specs.
    """

    global _BUNDLED_PLUGIN_SPECS

    spec = PluginSpec(
        name=name or import_name,
        import_name=import_name,
        package_root=Path(package_root) if package_root is not None else None,
        register_function=register_function,
        discovery_source=discovery_source,
        enabled=enabled,
    )
    if spec not in _BUNDLED_PLUGIN_SPECS:
        _BUNDLED_PLUGIN_SPECS = (*_BUNDLED_PLUGIN_SPECS, spec)
    return spec


def get_registered_plugin_specs() -> tuple[PluginSpec, ...]:
    """Return plugin specifications in deterministic registration order."""

    return _BUNDLED_PLUGIN_SPECS


def load_registered_plugins(
    context: Optional[PluginLoadContext] = None,
    *,
    specs: Optional[Sequence[PluginSpec]] = None,
) -> tuple[PluginLoadResult, ...]:
    """Import and register every selected plugin specification."""

    global _LAST_LOAD_RESULTS

    context = context or PluginLoadContext()
    selected_specs = tuple(specs) if specs is not None else _BUNDLED_PLUGIN_SPECS
    results: list[PluginLoadResult] = []

    for spec in selected_specs:
        if not spec.enabled:
            results.append(
                PluginLoadResult(
                    name=spec.name,
                    status=PluginLoadStatus.DISABLED,
                    import_name=spec.import_name,
                    discovery_source=spec.discovery_source,
                    message="disabled by configuration",
                )
            )
            continue

        package_root = _repo_relative(spec.package_root, context)
        if package_root is not None:
            if not package_root.exists():
                results.append(
                    PluginLoadResult(
                        name=spec.name,
                        status=PluginLoadStatus.SKIPPED,
                        import_name=spec.import_name,
                        discovery_source=spec.discovery_source,
                        message=f"plugin path does not exist: {package_root}",
                    )
                )
                continue
            _ensure_sys_path(package_root)

        for extra_path in context.extra_search_paths:
            _ensure_sys_path(_repo_relative(extra_path, context))

        if not is_supported_python():
            results.append(_unsupported_runtime_result(spec))
            continue

        try:
            module = importlib.import_module(spec.import_name)
            metadata = _call_register(module, spec.register_function)
        except ModuleNotFoundError as exc:
            if _is_missing_requested_module(exc, spec.import_name):
                results.append(
                    PluginLoadResult(
                        name=spec.name,
                        status=PluginLoadStatus.SKIPPED,
                        import_name=spec.import_name,
                        discovery_source=spec.discovery_source,
                        message=str(exc),
                        exception_type=type(exc).__name__,
                    )
                )
            else:
                results.append(_exception_result(spec, PluginLoadStatus.FAILED, exc))
        except RuntimeError as exc:
            status = (
                PluginLoadStatus.INCOMPATIBLE
                if _is_incompatible_plugin_exception(exc)
                else PluginLoadStatus.FAILED
            )
            results.append(_exception_result(spec, status, exc))
        except Exception as exc:
            results.append(_exception_result(spec, PluginLoadStatus.FAILED, exc))
        else:
            results.append(_loaded_result(spec, metadata))

    _LAST_LOAD_RESULTS = tuple(results)
    return _LAST_LOAD_RESULTS


def get_plugin_load_results() -> tuple[PluginLoadResult, ...]:
    """Return the most recent plugin load results."""

    return _LAST_LOAD_RESULTS


def format_plugin_report(
    load_results: Optional[Sequence[PluginLoadResult]] = None,
    *,
    registered_plugins: Optional[Sequence[object]] = None,
) -> str:
    """Render plugin lifecycle and metadata state for LLDB users."""

    load_results = tuple(load_results) if load_results is not None else _LAST_LOAD_RESULTS
    registered_plugins = (
        tuple(registered_plugins)
        if registered_plugins is not None
        else tuple(get_registered_plugins())
    )

    lines = ["Pretty LLDB plugins:"]
    if load_results:
        lines.append("  Load results:")
        for result in load_results:
            lines.append(f"    - {result.console_line()}")
    else:
        lines.append("  Load results: none recorded")

    if registered_plugins:
        lines.append("  Registered metadata:")
        for plugin in sorted(registered_plugins, key=lambda item: getattr(item, "name", "")):
            version = getattr(plugin, "version", None) or "unknown"
            minimum = getattr(plugin, "minimum_core_version", None)
            minimum_text = f", requires >= {minimum}" if minimum else ""
            lines.append(f"    - {getattr(plugin, 'name', '<unknown>')} {version}{minimum_text}")
    else:
        lines.append("  Registered metadata: none")

    return "\n".join(lines)


def formatter_plugins_command(debugger, command, result, internal_dict):
    """Implement the `formatter_plugins` LLDB command."""

    result.AppendMessage(format_plugin_report())


def _register_default_bundled_plugins() -> None:
    """Register bundled plugin specs shipped alongside the repository."""

    register_bundled_plugin(
        "pretty_lldb_algodatastruct",
        name="Pretty_LLDB_AlgoDataStruct",
        package_root=Path("Pretty_LLDB_AlgoDataStruct"),
    )


_register_default_bundled_plugins()


__all__ = [
    "PluginDiscoverySource",
    "PluginLoadContext",
    "PluginLoadResult",
    "PluginLoadStatus",
    "PluginSpec",
    "format_plugin_report",
    "formatter_plugins_command",
    "get_plugin_load_results",
    "get_registered_plugin_specs",
    "load_registered_plugins",
    "register_bundled_plugin",
]
