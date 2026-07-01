# ============================================================================ #
"""
Cached C++ type-token matching helpers for AlgoDataStruct extractors.

Author: XtremeXSPC
Version: 0.1.0
"""
# ============================================================================ #

import re
from functools import lru_cache


@lru_cache(maxsize=128)
def _compiled_token_pattern(token):
    """Return the compiled regex used to match one C++ identifier token."""

    return re.compile(rf"(?<![A-Za-z0-9_]){re.escape(token)}(?=\s*<|[^A-Za-z0-9_]|$)")


def type_has_token(type_name, token):
    """Return whether a C++ type name contains `token` as a type identifier."""

    return _compiled_token_pattern(token).search(type_name) is not None


__all__ = ["type_has_token"]
