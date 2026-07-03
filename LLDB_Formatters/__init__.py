# ============================================================================ #
"""
LLDB package entry point for Pretty LLDB.

This module is imported by LLDB to register formatter categories, summary and
synthetic providers, and the custom commands exposed by the package. It also
provides the built-in help command shown to end users inside the debugger.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""

# ============================================================================ #

try:
    import lldb  # type: ignore
except ImportError:
    lldb = None

# Import all modules that contain registered formatters or commands.
# This ensures that the decorators are run and the registry is populated.
from .core import config
from .commands import config_command, diagnostics, json_export
from .formatters import graph, linear, tree
from .rendering import live_refresh, web_visualizer
from .core.helpers import Colors, should_use_colors
from .core import runtime
from .plugins import api as plugin_api
from .plugins import loader as plugin_loader
from .plugins import registry

__all__ = [
    "config",
    "config_command",
    "diagnostics",
    "graph",
    "json_export",
    "linear",
    "live_refresh",
    "plugin_api",
    "plugin_loader",
    "registry",
    "runtime",
    "tree",
    "web_visualizer",
]


# =====+++++ HELP COMMAND +++++++++++++++++++++++++++++++++++++++++++++++===== #
def formatter_help_command(debugger, command, result, internal_dict):
    """
    Print the formatter command reference shown to LLDB users.

    The help text documents the supported commands, aliases, and the most
    important arguments so users can discover the package features directly
    from the debugger console.
    """
    use_colors = should_use_colors()
    C_CMD = Colors.BOLD_CYAN if use_colors else ""
    C_ARG = Colors.YELLOW if use_colors else ""
    C_RST = Colors.RESET if use_colors else ""
    C_TTL = Colors.GREEN if use_colors else ""

    help_message = f"""
{C_TTL}─────────────────────────────────────────{C_RST}
{C_TTL}  Custom LLDB Formatters - Command List  {C_RST}
{C_TTL}─────────────────────────────────────────{C_RST}

{C_CMD}Configuration:{C_RST}
  formatter_config [{C_ARG}<setting> [value]{C_RST}]
    - View, inspect, reset, or change global settings.
    - Example: `formatter_config tree_traversal_strategy inorder`

  formatter_explain [{C_ARG}<variable>{C_RST}] (alias: `fexplain`)
    - Shows how the formatter recognized the structure and which fields matched.

  formatter_plugins
    - Shows plugin load results and registered plugin metadata.

  formatter_types (alias: `ftypes`)
    - Lists every registered type formatter (synthetic and summary). The startup
      log stays terse; run this to see the full table on demand.

  formatter_export_json [{C_ARG}<variable> [file.json]{C_RST}] (alias: `fjson`)
    - Emits a versioned JSON schema payload for supported structures.

{C_CMD}Console Tree Printing:{C_RST}
  pptree [{C_ARG}<variable> [preorder|inorder|postorder]{C_RST}]
    - Default is pre-order. In-order and post-order print linearized sequences.
    pptree_preorder  [{C_ARG}<variable>{C_RST}]
    pptree_inorder   [{C_ARG}<variable>{C_RST}]
    pptree_postorder [{C_ARG}<variable>{C_RST}]

{C_CMD}File Exporters (Graphviz .dot):{C_RST}
  export_tree  [{C_ARG}<variable> [file.dot] [order]{C_RST}]
  export_graph [{C_ARG}<variable> [file.dot] [directed|undirected]{C_RST}]

{C_CMD}Interactive Web Visualizers:{C_RST}
  weblist [{C_ARG}<variable>{C_RST}]
    - Opens an interactive list visualization in your web browser.

  webseq [{C_ARG}<variable>{C_RST}] (alias: `webs`)
    - Opens an interactive grid visualization for contiguous containers
      (array, vector, stack, queue, deque, ring buffer).

  webtree [{C_ARG}<variable> [preorder|inorder|postorder]{C_RST}]
    - Opens an interactive tree visualization in your web browser.

  webgraph [{C_ARG}<variable> [directed|undirected]{C_RST}] (alias: `webg`)
    - Opens an interactive graph visualization in your web browser.

{C_CMD}Help:{C_RST}
  formatter_help (alias: `fhelp`)
    - Shows this help message.
"""
    result.AppendMessage(help_message)


def formatter_types_command(debugger, command, result, internal_dict):
    """
    List every registered type formatter (synthetic and summary) on demand.

    The debugger startup log is intentionally terse — it prints only a one-line
    registration summary — so this command exposes the full per-type table when
    the user actually wants it, without flooding the Run and Debug console.
    """
    use_colors = should_use_colors()
    C_TTL = Colors.GREEN if use_colors else ""
    C_CMD = Colors.BOLD_CYAN if use_colors else ""
    C_ARG = Colors.YELLOW if use_colors else ""
    C_RST = Colors.RESET if use_colors else ""

    registry_items = list(registry.FORMATTER_REGISTRY)
    # Group by the provider path (all graph, then all linear, then all tree, ...)
    # and order each group by its regex, so the table reads tidily instead of
    # following the interleaved registration order.
    synthetic = sorted(
        (item for item in registry_items if item["type"] == "synthetic"),
        key=lambda item: (item["class_path"], item["regex"]),
    )
    summary = sorted(
        (item for item in registry_items if item["type"] == "summary"),
        key=lambda item: (item["function_path"], item["regex"]),
    )

    lines = [
        f"{C_TTL}Registered type formatters "
        f"({len(synthetic)} synthetic, {len(summary)} summary){C_RST}",
        "",
        f"{C_CMD}Synthetic providers:{C_RST}",
    ]
    for item in synthetic:
        lines.append(f"  {item['class_path']}  ->  '{C_ARG}{item['regex']}{C_RST}'")
    lines.append("")
    lines.append(f"{C_CMD}Summary providers:{C_RST}")
    for item in summary:
        lines.append(f"  {item['function_path']}  ->  '{C_ARG}{item['regex']}{C_RST}'")

    result.AppendMessage("\n".join(lines))


def _formatter_load_order_key(item):
    """Return the registration priority used for debugger startup output."""

    if item["type"] == "synthetic":
        return 0
    if item["type"] == "summary":
        return 1
    return 2


def _iter_formatter_registry_in_load_order():
    """
    Return registry items in the order used during LLDB initialization.

    Synthetic providers are intentionally loaded and printed before summary
    providers so the debugger startup log remains easier to scan.
    """

    return sorted(registry.FORMATTER_REGISTRY, key=_formatter_load_order_key)


def _register_bundled_plugins():
    """
    Import and register bundled plugins before formatter attachment.

    Registration must run before the formatter registry loop so plugin type
    bindings and custom extractors are visible during attachment. The plugin
    loader records every outcome for `formatter_plugins`.
    """

    for load_result in plugin_loader.load_registered_plugins():
        print(f"  - Plugin {load_result.console_line()}")


def _register_lldb_command(debugger, command, function_path, aliases=()):
    """Attach one LLDB command function and its optional aliases."""

    debugger.HandleCommand(f"command script add -f {function_path} {command}")
    for alias in aliases:
        debugger.HandleCommand(f"command alias {alias} {command}")


def _register_plugin_commands(debugger):
    """Attach commands contributed by loaded plugins through the public API."""

    for entry in registry.COMMAND_REGISTRY:
        _register_lldb_command(
            debugger,
            entry["command"],
            entry["function_path"],
            aliases=entry.get("aliases", ()),
        )


# =====+++++ LLDB MODULE INITIALIZATION +++++++++++++++++++++++++++++++++===== #
def __lldb_init_module(debugger, internal_dict):
    """
    Initialize the Pretty LLDB package inside the active LLDB session.

    The function creates the formatter category when needed, registers every
    provider collected in the shared registry, installs the custom commands and
    aliases, and prints a short confirmation banner for the user.
    """
    if lldb is None:
        print("LLDB module not available - Skipping formatter registration")
        return

    use_colors = should_use_colors()
    C_GREEN = Colors.GREEN if use_colors else ""
    C_CYAN = Colors.BOLD_CYAN if use_colors else ""
    C_RESET = Colors.RESET if use_colors else ""

    print("Loading custom formatters from 'LLDB_Formatters' package...")
    if not runtime.is_supported_python():
        print(f"  - Runtime warning: {runtime.unsupported_python_message()}")

    # =====----- CATEGORY SETUP -----------------------------------------===== #
    category_name = "CustomFormatters"
    category = debugger.GetCategory(category_name)
    if not category.IsValid():
        category = debugger.CreateCategory(category_name)
    category.SetEnabled(True)

    # =====----- PLUGIN LOADING -----------------------------------------===== #
    # Register optional bundled plugins before attaching formatters so their
    # type bindings and custom extractors are available to the loop below.
    _register_bundled_plugins()

    # =====----- DYNAMIC FORMATTER REGISTRATION -------------------------===== #
    # Iterate over the registry populated by the @register decorators. The
    # per-type outcome is intentionally not printed here: emitting one line per
    # registration floods the Run and Debug console. A single summary line is
    # printed afterwards, and `formatter_types` lists the full table on demand.
    synthetic_count = 0
    summary_count = 0
    for item in _iter_formatter_registry_in_load_order():
        regex = item["regex"]

        if item["type"] == "summary":
            function_path = item["function_path"]
            # Register the summary provider function. LLDB needs the full path.
            category.AddTypeSummary(
                lldb.SBTypeNameSpecifier(regex, True),
                lldb.SBTypeSummary.CreateWithFunctionName(function_path),
            )
            summary_count += 1

        elif item["type"] == "synthetic":
            class_path = item["class_path"]
            # Register the synthetic children provider class. LLDB needs the full path.
            category.AddTypeSynthetic(
                lldb.SBTypeNameSpecifier(regex, True),
                lldb.SBTypeSynthetic.CreateWithClassName(class_path),
            )
            synthetic_count += 1

    total_registrations = synthetic_count + summary_count
    print(
        f"  - Registered {total_registrations} type formatters "
        f"({synthetic_count} synthetic, {summary_count} summary). "
        f"Run '{C_CYAN}formatter_types{C_RESET}' to list them."
    )

    # =====----- REGISTER CUSTOM LLDB COMMANDS --------------------------===== #
    command_map = {
        # Help and Config.
        "formatter_help": "LLDB_Formatters.formatter_help_command",
        "formatter_config": "LLDB_Formatters.commands.config_command.formatter_config_command",
        "formatter_explain": "LLDB_Formatters.commands.diagnostics.formatter_explain_command",
        "formatter_plugins": "LLDB_Formatters.plugins.loader.formatter_plugins_command",
        "formatter_types": "LLDB_Formatters.formatter_types_command",
        "formatter_export_json": "LLDB_Formatters.commands.json_export.formatter_export_json_command",
        # Console Tree.
        "pptree": "LLDB_Formatters.formatters.tree.pptree_command",
        "pptree_preorder": "LLDB_Formatters.formatters.tree.pptree_preorder_command",
        "pptree_inorder": "LLDB_Formatters.formatters.tree.pptree_inorder_command",
        "pptree_postorder": "LLDB_Formatters.formatters.tree.pptree_postorder_command",
        # File Exporters.
        "export_tree": "LLDB_Formatters.formatters.tree.export_tree_command",
        "export_graph": "LLDB_Formatters.formatters.graph.export_graph_command",
        # Web Visualizers.
        "weblist": "LLDB_Formatters.rendering.web_visualizer.export_list_web_command",
        "webseq": "LLDB_Formatters.rendering.web_visualizer.export_sequence_web_command",
        "webtree": "LLDB_Formatters.rendering.web_visualizer.export_tree_web_command",
        "webgraph": "LLDB_Formatters.rendering.web_visualizer.export_graph_web_command",
    }
    for command, function_path in command_map.items():
        # Safety note: both values come from the static `command_map` above.
        # Do not replace them with user-controlled strings.
        _register_lldb_command(debugger, command, function_path)

    # =====----- REGISTER PLUGIN COMMANDS -------------------------------===== #
    _register_plugin_commands(debugger)

    # =====----- COMMAND ALIASES ----------------------------------------===== #
    debugger.HandleCommand("command alias fhelp formatter_help")
    debugger.HandleCommand("command alias fexplain formatter_explain")
    debugger.HandleCommand("command alias fplugins formatter_plugins")
    debugger.HandleCommand("command alias ftypes formatter_types")
    debugger.HandleCommand("command alias fjson formatter_export_json")
    debugger.HandleCommand("command alias webs webseq")
    debugger.HandleCommand("command alias webt webtree")
    debugger.HandleCommand("command alias webg webgraph")

    # =====----- FINALIZATION AND USER FEEDBACK -------------------------===== #
    print(
        f"{C_GREEN}Formatters and commands registered in category '{category_name}'.{C_RESET}"
    )
    print(
        f"Type '{C_CYAN}formatter_help{C_RESET}' or '{C_CYAN}fhelp{C_RESET}' to see the list of new commands."
    )
