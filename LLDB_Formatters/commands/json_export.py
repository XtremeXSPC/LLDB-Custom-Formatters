# ============================================================================ #
"""
LLDB command for exporting Pretty LLDB schema JSON payloads.

The command resolves a variable through the selected LLDB frame, extracts any
supported structure family, serializes it through the versioned schema layer,
and either prints the JSON or writes it to a user-selected file.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from .helpers import (
    find_variable,
    normalize_output_path,
    resolve_command_arguments,
    set_usage_error,
    unsupported_layout_message,
)
from ..core.helpers import g_config
from ..schema.export import schema_payload_to_json
from ..schema.snapshot import build_schema_snapshot_result


def formatter_export_json_command(debugger, command, result, internal_dict):
    """Implement `formatter_export_json <variable> [file.json]`."""

    args, frame = resolve_command_arguments(
        debugger,
        command,
        result,
        "formatter_export_json",
        "<variable> [file.json]",
        min_args=1,
    )
    if not args or not frame:
        return
    if len(args) > 2:
        set_usage_error(result, "formatter_export_json", "<variable> [file.json]")
        return

    var_name = args[0]
    valobj = find_variable(frame, var_name, result)
    if not valobj:
        return

    snapshot_result = build_schema_snapshot_result(
        valobj,
        variable_name=var_name,
        max_items=g_config.visualization_max_nodes,
    )
    if not snapshot_result.ok:
        result.SetError(unsupported_layout_message(snapshot_result.error.structure_kind))
        return
    json_text = schema_payload_to_json(snapshot_result.schema_payload)

    if len(args) == 1:
        result.AppendMessage(json_text)
        return

    try:
        output_path = normalize_output_path(args[1])
    except ValueError as error:
        result.SetError(str(error))
        return

    try:
        with open(output_path, "w") as output_file:
            output_file.write(json_text)
            output_file.write("\n")
        result.AppendMessage(f"Successfully exported JSON to '{output_path}'.")
    except IOError as error:
        result.SetError(f"Failed to write to file '{output_path}': {error}")


__all__ = ["formatter_export_json_command"]
