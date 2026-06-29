# ============================================================================ #
"""
Tree-formatting entry points for Pretty LLDB.

This module gathers the LLDB-facing features for supported tree containers:
summary generation, synthetic children, console traversal commands, and
Graphviz export. Traversal semantics are delegated to the shared strategy and
extraction layers so the user-facing commands stay consistent.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

from .command_helpers import (
    empty_structure_message,
    find_variable,
    normalize_output_path,
    resolve_command_arguments,
    resolve_command_variable,
    set_usage_error,
    unsupported_layout_message,
)
from .extraction import (
    ExtractedTreeStructure,
    extract_supported_structure,
    extract_tree_structure,
)
from .helpers import (
    SUMMARY_CYCLE_MARKER,
    SUMMARY_TRUNCATION_MARKER,
    Colors,
    _safe_get_node_from_pointer,
    debug_print,
    g_config,
    get_raw_pointer,
    get_value_summary,
    should_use_colors,
)
from .registry import register_summary, register_synthetic
from .renderers import render_tree_dot
from .schema_adapters import (
    get_resolved_child,
    get_tree_children,
    resolve_tree_container_schema,
    resolve_tree_node_schema,
)
from .strategies import InOrderTreeStrategy, PostOrderTreeStrategy, PreOrderTreeStrategy
from .summary_contract import append_incomplete_marker, unsupported_layout_summary
from .synthetic_support import create_synthetic_child, parse_synthetic_child_index
from .visualization_options import create_tree_traversal_strategy


def _collect_tree_nodes_by_address(root_ptr, wanted_addresses=None):
    """
    Traverse a tree and map node addresses to concrete LLDB node values.

    When `wanted_addresses` is provided, the traversal stops as soon as all
    requested addresses have been resolved. This keeps the synthetic provider
    from materializing more nodes than the selected traversal order requires.
    """

    nodes_by_address = {}
    visited_addrs = set()
    wanted = set(wanted_addresses) if wanted_addresses else None
    stack = [root_ptr]

    while stack:
        node_ptr = stack.pop()
        node_addr = get_raw_pointer(node_ptr)
        if node_addr == 0 or node_addr in visited_addrs:
            continue
        visited_addrs.add(node_addr)

        node = _safe_get_node_from_pointer(node_ptr)
        if not node or not node.IsValid():
            continue

        if wanted is None or node_addr in wanted:
            nodes_by_address[node_addr] = node
            if wanted is not None and len(nodes_by_address) >= len(wanted):
                break

        schema = resolve_tree_node_schema(node)
        children = get_tree_children(node, schema)
        for child_ptr in reversed(children):
            stack.append(child_ptr)

    return nodes_by_address


def _extracted_tree_child_addresses(node):
    """Return child addresses from an extracted tree node in semantic order."""

    addresses = []
    if getattr(node, "left_child", 0):
        addresses.append(node.left_child)
    if getattr(node, "right_child", 0):
        addresses.append(node.right_child)

    seen = set(addresses)
    for child_address in node.children:
        if child_address in seen:
            continue
        addresses.append(child_address)
        seen.add(child_address)
    return addresses


def _schedule_extracted_tree_frames(order, node, depth):
    """Return traversal stack frames for one extracted tree node."""

    visit_frame = ("visit", node.address, depth)
    children = _extracted_tree_child_addresses(node)

    if order == "preorder":
        frames = [("enter", child, depth + 1) for child in reversed(children)]
        frames.append(visit_frame)
        return frames

    if order == "postorder":
        frames = [visit_frame]
        frames.extend(("enter", child, depth + 1) for child in reversed(children))
        return frames

    if node.left_child or node.right_child:
        frames = []
        if node.right_child:
            frames.append(("enter", node.right_child, depth + 1))
        frames.append(visit_frame)
        if node.left_child:
            frames.append(("enter", node.left_child, depth + 1))
        return frames

    frames = [("enter", child, depth + 1) for child in reversed(children[1:])]
    frames.append(visit_frame)
    if children:
        frames.append(("enter", children[0], depth + 1))
    return frames


def _traverse_extracted_tree_values(extraction, order, max_items):
    """Traverse an extracted tree model without requiring live LLDB node pointers."""

    nodes_by_address = {node.address: node for node in extraction.nodes}
    root_address = extraction.root_address
    if root_address == 0 and extraction.nodes:
        root_address = extraction.nodes[0].address
    if root_address == 0 or root_address not in nodes_by_address:
        return [], {"truncated": False, "depth_limited": False}

    values = []
    visited = set()
    depth_limited = False
    limit_reached = False
    stack = [("enter", root_address, 0)]

    while stack:
        if max_items is not None and len(values) >= max_items:
            limit_reached = True
            break

        state, node_address, depth = stack.pop()
        if state == "visit":
            values.append(nodes_by_address[node_address].value)
            continue

        if node_address == 0 or node_address not in nodes_by_address:
            continue
        if depth > g_config.tree_max_depth:
            depth_limited = True
            continue
        if node_address in visited:
            if max_items is None or len(values) < max_items:
                values.append(SUMMARY_CYCLE_MARKER)
            continue
        visited.add(node_address)

        node = nodes_by_address[node_address]
        for frame in _schedule_extracted_tree_frames(order, node, depth):
            stack.append(frame)

    return values, {
        "truncated": limit_reached or depth_limited,
        "depth_limited": depth_limited,
    }


def _traverse_extracted_tree_addresses(extraction, order, max_items=None):
    """Return normalized tree node addresses in one configured traversal order."""

    nodes_by_address = {node.address: node for node in extraction.nodes}
    root_address = extraction.root_address
    if root_address == 0 and extraction.nodes:
        root_address = extraction.nodes[0].address
    if root_address == 0 or root_address not in nodes_by_address:
        return []

    addresses = []
    visited = set()
    stack = [("enter", root_address, 0)]

    while stack:
        if max_items is not None and len(addresses) >= max_items:
            break

        state, node_address, depth = stack.pop()
        if state == "visit":
            addresses.append(node_address)
            continue

        if node_address == 0 or node_address not in nodes_by_address:
            continue
        if depth > g_config.tree_max_depth:
            continue
        if node_address in visited:
            continue
        visited.add(node_address)

        node = nodes_by_address[node_address]
        for frame in _schedule_extracted_tree_frames(order, node, depth):
            stack.append(frame)

    return addresses


@register_synthetic(r"^(Custom|My)?(Binary)?Tree<.*>$")
class TreeProvider:
    """Expose tree nodes as ordered synthetic children in the variable view."""

    def __init__(self, valobj, internal_dict):
        self.valobj = valobj
        self.children = []
        self._loaded = False

    def update(self):
        """Rebuild the synthetic children using the configured traversal order."""
        try:
            self.children = []
            self._loaded = True

            root_ptr = resolve_tree_container_schema(self.valobj).root_ptr
            if not root_ptr or get_raw_pointer(root_ptr) == 0:
                return

            strategy, _ = create_tree_traversal_strategy(
                default_mode=g_config.tree_traversal_strategy
            )
            ordered_addresses = strategy.ordered_addresses(
                root_ptr, g_config.synthetic_max_children
            )
            nodes_by_address = _collect_tree_nodes_by_address(
                root_ptr,
                wanted_addresses=ordered_addresses,
            )

            for index, address in enumerate(ordered_addresses):
                node = nodes_by_address.get(address)
                child = create_synthetic_child(self.valobj, f"[{index}]", address, node)
                if child:
                    self.children.append(child)
        except Exception as exc:
            self.children = []
            self._loaded = True
            debug_print(f"TreeProvider.update() failed: {exc}")

    def _ensure_updated(self):
        """Populate synthetic children lazily on the first LLDB access."""

        if not self._loaded:
            self.update()

    def num_children(self):
        """Return the number of synthetic tree nodes available for expansion."""
        try:
            self._ensure_updated()
            return len(self.children)
        except Exception as exc:
            debug_print(f"TreeProvider.num_children() failed: {exc}")
            return 0

    def get_child_at_index(self, index):
        """Return the synthetic child at `index`, or `None` if unavailable."""
        try:
            self._ensure_updated()
            if 0 <= index < len(self.children):
                return self.children[index]
            return None
        except Exception as exc:
            debug_print(f"TreeProvider.get_child_at_index() failed: {exc}")
            return None

    def get_child_index(self, name):
        """Translate an LLDB synthetic child label into its numeric index."""

        return parse_synthetic_child_index(name)


@register_summary(r"^(Custom|My)?(Binary)?Tree<.*>$")
def tree_summary_provider(valobj, internal_dict):
    """
    Build the one-line summary for supported tree containers.

    The provider validates the layout, selects the active traversal strategy,
    formats the visited values, and appends any incomplete-state markers that
    should remain visible to the user.
    """
    try:
        extraction = extract_tree_structure(valobj)
        return format_tree_summary_from_extraction(extraction)
    except Exception as exc:
        debug_print(f"tree_summary_provider() failed: {exc}")
        return f"<formatter error: {exc}>"


def format_tree_summary_from_extraction(extraction):
    """Format a normalized tree extraction result as an LLDB summary string."""

    use_colors = should_use_colors()

    C_GREEN = Colors.GREEN if use_colors else ""
    C_YELLOW = Colors.YELLOW if use_colors else ""
    C_CYAN = Colors.BOLD_CYAN if use_colors else ""
    C_RESET = Colors.RESET if use_colors else ""
    C_RED = Colors.RED if use_colors else ""
    diagnostics_suffix = ""

    if g_config.diagnostics_enabled:
        diagnostics_suffix = extraction.diagnostics.compact_summary()
    if extraction.error_message:
        return unsupported_layout_summary("tree", diagnostics_suffix)
    if extraction.is_empty:
        return f"Tree is empty{diagnostics_suffix}"

    strategy, strategy_name = create_tree_traversal_strategy(
        default_mode=g_config.tree_traversal_strategy
    )
    root_node_ptr = extraction.root_ptr
    if root_node_ptr and get_raw_pointer(root_node_ptr) != 0:
        values, metadata = strategy.traverse(root_node_ptr, g_config.summary_max_items)
    else:
        values, metadata = _traverse_extracted_tree_values(
            extraction,
            strategy_name,
            g_config.summary_max_items,
        )

    colored_values = []
    for v in values:
        if v.startswith("["):
            colored_values.append(f"{C_RED}{v}{C_RESET}")
        else:
            colored_values.append(f"{C_YELLOW}{v}{C_RESET}")

    separator = f" {C_CYAN}->{C_RESET} "
    summary_str = separator.join(colored_values)

    if metadata.get("truncated", False):
        summary_str += f" {SUMMARY_TRUNCATION_MARKER}"

    size_str = ""
    if extraction.size is not None:
        size_str = f"{C_GREEN}size = {extraction.size}{C_RESET}, "

    summary = f"{size_str}[{summary_str}] ({strategy_name})"
    summary = append_incomplete_marker(
        summary,
        extraction,
        visible_warning_codes=("cycle_detected",),
    )
    return f"{summary}{diagnostics_suffix}"


def _render_preorder_tree_lines(root_ptr, result):
    """
    Render a tree branch as an ASCII diagram using iterative pre-order traversal.

    The implementation mirrors the older recursive renderer, but it avoids
    Python recursion limits on very deep trees while preserving cycle and depth
    safeguards.
    """

    if not root_ptr or get_raw_pointer(root_ptr) == 0:
        return

    use_colors = should_use_colors()
    C_RED = Colors.RED if use_colors else ""
    C_YELLOW = Colors.YELLOW if use_colors else ""
    C_RESET = Colors.RESET if use_colors else ""

    visited_addrs = set()
    stack = [(root_ptr, "", True, 0)]

    while stack:
        node_ptr, prefix, is_last, depth = stack.pop()
        if not node_ptr or get_raw_pointer(node_ptr) == 0:
            continue

        branch_prefix = f"{prefix}{'└── ' if is_last else '├── '}"
        if depth > g_config.tree_max_depth:
            result.AppendMessage(f"{branch_prefix}{C_RED}[depth limit]{C_RESET}")
            continue

        node_addr = get_raw_pointer(node_ptr)
        if node_addr in visited_addrs:
            result.AppendMessage(f"{branch_prefix}{C_RED}{SUMMARY_CYCLE_MARKER}{C_RESET}")
            continue
        visited_addrs.add(node_addr)

        node = _safe_get_node_from_pointer(node_ptr)
        if not node or not node.IsValid():
            continue

        schema = resolve_tree_node_schema(node)
        value = get_resolved_child(node, schema.value_field)
        value_summary = get_value_summary(value)
        result.AppendMessage(f"{branch_prefix}{C_YELLOW}{value_summary}{C_RESET}")

        children = get_tree_children(node, schema)
        child_prefix = f"{prefix}{'    ' if is_last else '│   '}"
        for index in range(len(children) - 1, -1, -1):
            stack.append((children[index], child_prefix, index == len(children) - 1, depth + 1))


def _render_preorder_extracted_tree_lines(extraction, result):
    """Render a normalized tree model as an ASCII diagram."""

    nodes_by_address = {node.address: node for node in extraction.nodes}
    root_address = extraction.root_address
    if root_address == 0 and extraction.nodes:
        root_address = extraction.nodes[0].address
    if root_address == 0 or root_address not in nodes_by_address:
        return False

    use_colors = should_use_colors()
    C_RED = Colors.RED if use_colors else ""
    C_YELLOW = Colors.YELLOW if use_colors else ""
    C_RESET = Colors.RESET if use_colors else ""

    rendered = False
    visited_addrs = set()
    stack = [(root_address, "", True, 0)]

    while stack:
        node_address, prefix, is_last, depth = stack.pop()
        if node_address == 0 or node_address not in nodes_by_address:
            continue

        branch_prefix = f"{prefix}{'└── ' if is_last else '├── '}"
        if depth > g_config.tree_max_depth:
            result.AppendMessage(f"{branch_prefix}{C_RED}[depth limit]{C_RESET}")
            rendered = True
            continue
        if node_address in visited_addrs:
            result.AppendMessage(f"{branch_prefix}{C_RED}{SUMMARY_CYCLE_MARKER}{C_RESET}")
            rendered = True
            continue
        visited_addrs.add(node_address)

        node = nodes_by_address[node_address]
        result.AppendMessage(f"{branch_prefix}{C_YELLOW}{node.value}{C_RESET}")
        rendered = True

        children = _extracted_tree_child_addresses(node)
        child_prefix = f"{prefix}{'    ' if is_last else '│   '}"
        for index in range(len(children) - 1, -1, -1):
            stack.append((children[index], child_prefix, index == len(children) - 1, depth + 1))

    return rendered


def _render_pptree(tree_val, result, order):
    """Render one tree using the requested traversal mode."""

    _, extraction = extract_supported_structure(tree_val)
    if not isinstance(extraction, ExtractedTreeStructure):
        result.SetError(unsupported_layout_message("tree"))
        return
    if extraction.error_message:
        result.SetError(unsupported_layout_message("tree"))
        return
    if extraction.is_empty:
        result.AppendMessage(empty_structure_message("tree"))
        return

    root_node_ptr = extraction.root_ptr
    use_colors = should_use_colors()
    C_YELLOW = Colors.YELLOW if use_colors else ""
    C_RESET = Colors.RESET if use_colors else ""

    result.AppendMessage(
        f"{tree_val.GetTypeName()} at {tree_val.GetAddress()} ({order.capitalize()}):"
    )

    # For 'preorder', we draw the tree visually.
    if order == "preorder":
        if root_node_ptr and get_raw_pointer(root_node_ptr) != 0:
            _render_preorder_tree_lines(root_node_ptr, result)
        elif not _render_preorder_extracted_tree_lines(extraction, result):
            result.AppendMessage("[]")
        return

    # For other orders, we use the corresponding strategy to get a sequential list.
    if order == "inorder":
        strategy = InOrderTreeStrategy()
    elif order == "postorder":
        strategy = PostOrderTreeStrategy()
    else:
        result.SetError(f"Internal error: Unknown order '{order}'")
        return

    # Use a large number for max_items to get the full list for printing.
    if root_node_ptr and get_raw_pointer(root_node_ptr) != 0:
        values, metadata = strategy.traverse(root_node_ptr, max_items=g_config.summary_max_items)
    else:
        values, metadata = _traverse_extracted_tree_values(
            extraction,
            order,
            g_config.summary_max_items,
        )

    if not values:
        result.AppendMessage("[]")
        return

    summary_parts = [f"{C_YELLOW}{v}{C_RESET}" for v in values]
    summary = f"[{' -> '.join(summary_parts)}]"
    if metadata.get("truncated"):
        summary += f" {SUMMARY_TRUNCATION_MARKER}"
    result.AppendMessage(summary)


def _pptree_command_dispatcher(debugger, command, result, internal_dict, order):
    """
    Dispatch the fixed-order `pptree_*` commands through the shared renderer.

    `order` selects the traversal mode. Pre-order produces a drawn tree,
    while the other modes render a linearized visitation sequence.
    """
    _, _, tree_val = resolve_command_variable(
        debugger,
        command,
        result,
        f"pptree_{order}",
    )
    if not tree_val:
        return

    _render_pptree(tree_val, result, order)


def pptree_command(debugger, command, result, internal_dict):
    """Render a tree using an optional traversal token, defaulting to pre-order."""

    args, frame = resolve_command_arguments(
        debugger,
        command,
        result,
        "pptree",
        "<variable> [preorder|inorder|postorder]",
        min_args=1,
    )
    if not args or not frame:
        return
    if len(args) > 2:
        set_usage_error(result, "pptree", "<variable> [preorder|inorder|postorder]")
        return

    var_name = args[0]
    tree_val = find_variable(frame, var_name, result)
    if not tree_val:
        return

    order_token = args[1] if len(args) > 1 else "preorder"
    try:
        _, resolved_order = create_tree_traversal_strategy(
            order_token,
            default_mode="preorder",
        )
    except ValueError as error:
        result.SetError(str(error))
        return

    _render_pptree(tree_val, result, resolved_order)


def pptree_preorder_command(debugger, command, result, internal_dict):
    """Render the selected tree as an ASCII diagram in pre-order."""

    _pptree_command_dispatcher(debugger, command, result, internal_dict, "preorder")


def pptree_inorder_command(debugger, command, result, internal_dict):
    """Print the selected tree values in in-order traversal order."""

    _pptree_command_dispatcher(debugger, command, result, internal_dict, "inorder")


def pptree_postorder_command(debugger, command, result, internal_dict):
    """Print the selected tree values in post-order traversal order."""

    _pptree_command_dispatcher(debugger, command, result, internal_dict, "postorder")


def export_tree_command(debugger, command, result, internal_dict):
    """
    Export a supported tree container to a Graphviz `.dot` file.

    When the caller requests a known traversal order, the exported graph is
    annotated with that visit sequence; otherwise the command falls back to the
    default pre-order rendering without traversal annotations.
    """
    args, frame = resolve_command_arguments(
        debugger,
        command,
        result,
        "export_tree",
        "<variable> [file.dot] [order]",
        min_args=1,
    )
    if not args or not frame:
        return

    var_name = args[0]
    output_filename = args[1] if len(args) > 1 else "tree.dot"
    traversal_order = args[2].lower() if len(args) > 2 else None

    try:
        output_path = normalize_output_path(output_filename)
    except ValueError as error:
        result.SetError(str(error))
        return

    tree_val = find_variable(frame, var_name, result)
    if not tree_val:
        return

    _, extraction = extract_supported_structure(tree_val)
    if not isinstance(extraction, ExtractedTreeStructure):
        result.SetError(unsupported_layout_message("tree"))
        return
    if extraction.error_message:
        result.SetError(unsupported_layout_message("tree"))
        return
    if extraction.is_empty:
        result.AppendMessage(empty_structure_message("tree"))
        return

    # Define available strategies.
    strategy_map = {
        "preorder": PreOrderTreeStrategy(),
        "inorder": InOrderTreeStrategy(),
        "postorder": PostOrderTreeStrategy(),
    }

    # Determine the strategy and whether to annotate the graph.
    # If an invalid order is given, we default to preorder without annotation.
    if traversal_order in strategy_map:
        strategy = strategy_map[traversal_order]
        should_annotate = True
    else:
        strategy = None
        should_annotate = False

    traversal_addresses = None
    root_node_ptr = extraction.root_ptr
    if should_annotate:
        if root_node_ptr and get_raw_pointer(root_node_ptr) != 0:
            traversal_addresses = strategy.ordered_addresses(root_node_ptr)
        else:
            traversal_addresses = _traverse_extracted_tree_addresses(
                extraction,
                traversal_order,
            )

    dot_content = render_tree_dot(extraction, traversal_order=traversal_addresses)

    try:
        with open(output_path, "w") as f:
            f.write(dot_content)
        result.AppendMessage(f"Successfully exported tree to '{output_path}'.")
        result.AppendMessage(
            f"To generate the image, run: dot -Tpng -Gdpi=300 {output_path} -o tree.png"
        )
    except IOError as e:
        result.SetError(f"Failed to write to file '{output_path}': {e}")
