# ============================================================================ #
"""
Custom structure extractor registry for Pretty LLDB plugins.

Plugins register detector/extractor pairs here; the core extraction dispatcher
can then give plugin-specific models priority over built-in layout detection.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import inspect
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from .helpers import debug_print


@dataclass(frozen=True)
class StructureExtractorRegistration:
    """Describe one plugin-provided custom structure extractor."""

    name: str
    priority: int
    detector: Callable[[object], bool]
    extractor: Callable[[object], object]
    source_plugin: Optional[str] = None
    supports_max_items: bool = False


CUSTOM_STRUCTURE_EXTRACTORS: List[StructureExtractorRegistration] = []
_SORTED_CUSTOM_STRUCTURE_EXTRACTORS: Optional[
    Tuple[StructureExtractorRegistration, ...]
] = None
CUSTOM_STRUCTURE_KIND_PREFIX = "custom:"


def _extractor_supports_max_items(extractor):
    """Return whether a custom extractor accepts the bounded-extraction keyword."""

    try:
        signature = inspect.signature(extractor)
    except (TypeError, ValueError):
        return False

    return any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD or parameter.name == "max_items"
        for parameter in signature.parameters.values()
    )


def register_structure_extractor(
    name,
    priority,
    detector,
    extractor,
    source_plugin=None,
):
    """
    Register a plugin-provided detector/extractor pair.

    Higher-priority custom extractors are evaluated before lower-priority
    registrations and before the built-in structure-kind detection path.
    """

    if not name:
        raise ValueError("Custom structure extractors require a non-empty name.")
    if not callable(detector):
        raise TypeError("Custom structure extractor detectors must be callable.")
    if not callable(extractor):
        raise TypeError("Custom structure extractors must be callable.")
    if source_plugin is not None:
        source_plugin = getattr(source_plugin, "name", str(source_plugin))

    registration = StructureExtractorRegistration(
        name=name,
        priority=int(priority),
        detector=detector,
        extractor=extractor,
        source_plugin=source_plugin,
        supports_max_items=_extractor_supports_max_items(extractor),
    )
    for existing in CUSTOM_STRUCTURE_EXTRACTORS:
        if existing == registration:
            return existing
    global _SORTED_CUSTOM_STRUCTURE_EXTRACTORS
    CUSTOM_STRUCTURE_EXTRACTORS.append(registration)
    _SORTED_CUSTOM_STRUCTURE_EXTRACTORS = None
    return registration


def iter_custom_structure_extractors():
    """Yield custom extractors in deterministic priority order."""

    global _SORTED_CUSTOM_STRUCTURE_EXTRACTORS
    if _SORTED_CUSTOM_STRUCTURE_EXTRACTORS is None:
        _SORTED_CUSTOM_STRUCTURE_EXTRACTORS = tuple(
            sorted(
                CUSTOM_STRUCTURE_EXTRACTORS,
                key=lambda registration: (-registration.priority, registration.name),
            )
        )
    return _SORTED_CUSTOM_STRUCTURE_EXTRACTORS


def custom_structure_kind(name):
    """Return the public structure-kind token for a custom extractor."""

    return f"{CUSTOM_STRUCTURE_KIND_PREFIX}{name}"


def custom_name_from_kind(structure_kind):
    """Return the extractor name embedded in a custom structure-kind token."""

    if not structure_kind or not structure_kind.startswith(
        CUSTOM_STRUCTURE_KIND_PREFIX
    ):
        return None
    return structure_kind[len(CUSTOM_STRUCTURE_KIND_PREFIX) :]


def find_custom_structure_extractor(name):
    """Find a registered custom extractor by name."""

    for registration in iter_custom_structure_extractors():
        if registration.name == name:
            return registration
    return None


def invoke_custom_structure_extractor(registration, valobj, max_items=None):
    """
    Invoke a plugin extractor while preserving the original one-argument API.

    Newer extractors can opt into bounded extraction by accepting a `max_items`
    keyword argument or arbitrary keyword arguments. Older extractors continue
    receiving only the value object.
    """

    extractor = registration.extractor
    if registration.supports_max_items:
        return extractor(valobj, max_items=max_items)
    return extractor(valobj)


def match_custom_structure_extractor(valobj):
    """Return the highest-priority custom extractor whose detector accepts a value."""

    for registration in iter_custom_structure_extractors():
        try:
            if registration.detector(valobj):
                return registration
        except Exception as exc:
            debug_print(f"Custom detector '{registration.name}' failed: {exc}")
    return None


def annotate_custom_extraction(extraction, registration):
    """Record the custom extractor source in the returned extraction diagnostics."""

    diagnostics = getattr(extraction, "diagnostics", None)
    if not diagnostics or not hasattr(diagnostics, "note"):
        return extraction

    source = (
        f" from plugin '{registration.source_plugin}'"
        if registration.source_plugin
        else ""
    )
    diagnostics.note(
        "plugin_extractor",
        f"Matched custom extractor '{registration.name}'{source}.",
        source_plugin=registration.source_plugin,
        extractor=registration.name,
    )
    return extraction


__all__ = [
    "CUSTOM_STRUCTURE_EXTRACTORS",
    "CUSTOM_STRUCTURE_KIND_PREFIX",
    "StructureExtractorRegistration",
    "annotate_custom_extraction",
    "custom_name_from_kind",
    "custom_structure_kind",
    "find_custom_structure_extractor",
    "invoke_custom_structure_extractor",
    "iter_custom_structure_extractors",
    "match_custom_structure_extractor",
    "register_structure_extractor",
]
