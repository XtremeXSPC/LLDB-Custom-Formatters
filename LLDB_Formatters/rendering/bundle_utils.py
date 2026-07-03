# ============================================================================ #
"""
Shared utilities for web visualizer render bundles.

This module owns the generic HTML materialization and live-update message
helpers used by the structure-specific bundle builders.

Author: XtremeXSPC
Version: 0.5.0.dev0
"""
# ============================================================================ #

import html
from dataclasses import dataclass

from .assets import materialize_visualizer_html

# Message type understood by the bundled webview templates for in-place refresh.
UPDATE_MESSAGE_TYPE = "pretty-lldb/update"


@dataclass(frozen=True)
class RenderBundle:
    """
    One visualizer payload in both forms a webview session may need.

    ``html`` is the full self-contained document used when a panel is created;
    ``message`` is the structured ``pretty-lldb/update`` payload pushed through
    ``post_message`` to refresh an already-open panel without a reload. The
    live-refresh path builds message-only bundles (``html`` is ``None``) so
    every debugger stop does not pay for template materialization.
    """

    html: "str | None"
    message: dict


class HtmlGenerationError(RuntimeError):
    """Raised when a visualizer template cannot be materialized."""


def update_message(view, *, info_html, nodes=None, edges=None, **extra):
    """Assemble one structured live-update payload for the webview templates.

    ``nodes``/``edges`` are optional so cell-based views (the sequence grid) can
    carry their own payload (``cells``/``markers``) through ``extra`` instead.
    """

    message = {
        "type": UPDATE_MESSAGE_TYPE,
        "view": view,
        "nodes": nodes,
        "edges": edges,
        "infoHtml": info_html,
    }
    message.update(extra)
    return message


def build_type_info_html(section_title, info):
    """Render one escaped info table block for the visualizer side panel."""

    rows = []
    for key, value in info.items():
        safe_key = html.escape(str(key))
        safe_value = html.escape(str(value))
        rows.append(f"<tr><th>{safe_key}</th><td>{safe_value}</td></tr>")
    return f"<h3>{html.escape(section_title)}</h3><table>{''.join(rows)}</table>"


def generate_html(template_name, template_data):
    """
    Materialize one HTML visualizer template with the provided payload data.

    Shared CSS and JavaScript are always injected; heavy bundled libraries are
    injected only when the template actually references their placeholder, so
    the generated output stays self-contained without carrying unused assets.
    """

    try:
        return materialize_visualizer_html(template_name, template_data)
    except Exception as error:
        raise HtmlGenerationError(
            f"Failed to generate visualizer from template '{template_name}': {error}"
        ) from error


__all__ = [
    "HtmlGenerationError",
    "RenderBundle",
    "UPDATE_MESSAGE_TYPE",
    "build_type_info_html",
    "generate_html",
    "update_message",
]
