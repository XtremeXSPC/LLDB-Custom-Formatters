# ============================================================================ #
"""
Runtime compatibility policy for Pretty LLDB.

Pretty LLDB is imported both by normal Python test runners and by LLDB's
embedded interpreter. Keeping the supported Python floor in one module prevents
package metadata, CI, plugin loading, and debugger diagnostics from drifting.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from __future__ import annotations

import sys
from typing import Sequence

MINIMUM_PYTHON_VERSION = (3, 10)
SUPPORTED_PYTHON_MINORS = (
    (3, 10),
    (3, 11),
    (3, 12),
    (3, 13),
    (3, 14),
)


def _version_parts(version_info: Sequence[int]) -> tuple[int, int, int]:
    """Return normalized major/minor/micro components from version-like input."""

    major = int(version_info[0]) if len(version_info) > 0 else 0
    minor = int(version_info[1]) if len(version_info) > 1 else 0
    micro = int(version_info[2]) if len(version_info) > 2 else 0
    return major, minor, micro


def python_version_text(version_info: Sequence[int] = sys.version_info) -> str:
    """Return a compact Python version string."""

    major, minor, micro = _version_parts(version_info)
    return f"{major}.{minor}.{micro}"


def minimum_python_version_text() -> str:
    """Return the minimum supported Python version as display text."""

    major, minor = MINIMUM_PYTHON_VERSION
    return f"{major}.{minor}"


def is_supported_python(version_info: Sequence[int] = sys.version_info) -> bool:
    """Return whether a Python runtime satisfies the Pretty LLDB floor."""

    major, minor, _ = _version_parts(version_info)
    return (major, minor) >= MINIMUM_PYTHON_VERSION


def unsupported_python_message(
    context: str = "Pretty LLDB",
    version_info: Sequence[int] = sys.version_info,
) -> str:
    """Return a user-facing message for an unsupported Python runtime."""

    return (
        f"{context} requires Python >= {minimum_python_version_text()}; "
        f"current runtime is Python {python_version_text(version_info)}."
    )


__all__ = [
    "MINIMUM_PYTHON_VERSION",
    "SUPPORTED_PYTHON_MINORS",
    "is_supported_python",
    "minimum_python_version_text",
    "python_version_text",
    "unsupported_python_message",
]
