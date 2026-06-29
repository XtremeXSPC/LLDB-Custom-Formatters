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

from .command_helpers import (
    find_variable,
    normalize_output_path,
    resolve_command_arguments,
    set_usage_error,
    unsupported_layout_message,
)
from .helpers import g_config
from .schema_export import schema_payload_to_json, serialize_extracted_structure
from .structure_models import extract_structure_model


def _safe_type_name(valobj):
    """Return a value type name without propagating LLDB lookup failures."""

    try:
        return valobj.GetTypeName()
    except Exception:
        return None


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

    model = extract_structure_model(
        valobj,
        max_items=g_config.visualization_max_nodes,
    )
    structure_kind = model.detected_kind
    extraction = model.extraction
    if extraction is None:
        result.SetError(unsupported_layout_message(structure_kind or "structure"))
        return

    try:
        payload = serialize_extracted_structure(
            extraction,
            structure_kind=structure_kind,
            type_name=_safe_type_name(valobj),
            variable_name=var_name,
        )
        json_text = schema_payload_to_json(payload)
    except TypeError:
        result.SetError(unsupported_layout_message(structure_kind or "structure"))
        return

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
