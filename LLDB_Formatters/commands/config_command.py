# ============================================================================ #
"""
LLDB command surface for the `formatter_config` runtime settings.

This module renders and mutates the shared configuration singleton declared in
``core.config`` through the LLDB command result API, keeping the core layer
free of command-presentation concerns.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import shlex

from ..core.config import (
    SETTING_SPECS,
    SETTING_SPECS_BY_KEY,
    g_config,
    parse_setting_value,
)
from .helpers import set_argument_parse_error, usage_message


def _format_setting_value(value):
    """Render a setting value in the same style used by command output."""

    if isinstance(value, str):
        return f"'{value}'"
    return str(value)


def _setting_usage(spec):
    """Build the per-setting usage suffix displayed by `formatter_config`."""

    if spec.value_kind == "choice":
        return f"{spec.key} <{'|'.join(spec.choices)}>"
    if spec.value_kind == "boolean":
        return f"{spec.key} <true|false>"
    return f"{spec.key} <integer>"


def _append_settings_overview(result):
    """Write the full setting table to an LLDB command result object."""

    result.AppendMessage("Current formatter settings:")
    for spec in SETTING_SPECS:
        current_value = getattr(g_config, spec.key)
        result.AppendMessage(
            f"  - {spec.key} = {_format_setting_value(current_value)} "
            f"(default: {_format_setting_value(spec.default)})"
        )
        result.AppendMessage(f"    {spec.description}")
        if spec.choices:
            result.AppendMessage(f"    Options: {', '.join(spec.choices)}")

    result.AppendMessage(
        "\nUse 'formatter_config <setting>' to inspect one setting, "
        "'formatter_config <setting> <value>' to update it, or "
        "'formatter_config reset' to restore defaults."
    )


def _append_setting_detail(result, spec):
    """Write a detailed description for a single formatter setting."""

    current_value = getattr(g_config, spec.key)
    result.AppendMessage(f"{spec.key} = {_format_setting_value(current_value)}")
    result.AppendMessage(f"Default: {_format_setting_value(spec.default)}")
    result.AppendMessage(f"Type: {spec.value_kind}")
    result.AppendMessage(f"Description: {spec.description}")
    if spec.choices:
        result.AppendMessage(f"Options: {', '.join(spec.choices)}")
    result.AppendMessage(f"Usage: formatter_config {_setting_usage(spec)}")


def formatter_config_command(debugger, command, result, internal_dict):
    """
    Implement the `formatter_config` LLDB command.

    The command supports three read paths: showing the full configuration,
    inspecting one setting, and resetting every setting to defaults. When a
    value is supplied, the command validates it using the metadata in
    `SETTING_SPECS` before updating the shared configuration object.
    """
    try:
        args = shlex.split(command)
    except ValueError as error:
        set_argument_parse_error(result, "formatter_config", error)
        return

    if len(args) == 0:
        _append_settings_overview(result)
        return

    if len(args) > 2:
        result.SetError(usage_message("formatter_config", "[<setting_name> [<value>]]"))
        return

    if len(args) == 1:
        key = args[0]
        if key == "reset":
            g_config.reset()
            result.AppendMessage("Reset formatter settings to defaults.")
            return

        spec = SETTING_SPECS_BY_KEY.get(key)
        if not spec:
            result.SetError(
                f"Unknown setting '{key}'. Available settings are: {', '.join(spec.key for spec in SETTING_SPECS)}."
            )
            return

        _append_setting_detail(result, spec)
        return

    key, value_str = args
    spec = SETTING_SPECS_BY_KEY.get(key)
    if not spec:
        result.SetError(
            f"Unknown setting '{key}'. Available settings are: {', '.join(spec.key for spec in SETTING_SPECS)}."
        )
        return

    try:
        value = parse_setting_value(spec, value_str)
    except ValueError as error:
        result.SetError(str(error))
        return

    setattr(g_config, key, value)
    result.AppendMessage(f"Set {key} -> {_format_setting_value(value)}")
