# VS Code Extension Project Specification

## Purpose

The VS Code extension should turn Pretty LLDB from a static formatter and HTML
export tool into an interactive teaching environment for algorithms and data
structures. Its primary job is to observe debugger state, request normalized
Pretty LLDB schema snapshots, and render those snapshots in rich webviews that
can refresh as the student steps through code.

This extension exists because CodeLLDB's current `display_html` style workflow
is useful for one-shot visualizations but is not enough for live, bidirectional,
teaching-oriented views. Pretty LLDB should keep owning extraction correctness;
the extension should own editor integration, lifecycle, refresh, history, and
visual interaction.

## Product Goals

- Show linear, tree, graph, table, matrix, and probabilistic structures from a
  running LLDB debug session with a consistent visual language.
- Refresh visualizations when execution stops after step, continue, breakpoint,
  or explicit user refresh.
- Preserve enough snapshot identity to animate inserts, deletes, moves, value
  changes, and traversal highlights.
- Expose formatter diagnostics in a way that helps students and instructors
  understand degraded or partial visualizations.
- Keep the formatter usable outside VS Code through LLDB commands, JSON export,
  Graphviz export, summaries, and synthetic children.

## Boundaries

### Pretty LLDB Core

The core owns:

- LLDB command registration and debugger-safe extraction.
- Stable normalized structure models.
- Versioned JSON schema export.
- Diagnostics, provenance, truncation, and safety limits.
- Generic renderable concepts such as linear, tree, graph, and future table or
  matrix models.

The core must not learn VS Code webview state, UI preferences, animation
details, or AlgoDataStruct-only field conventions.

### Pretty_LLDB_AlgoDataStruct Plugin

The plugin owns:

- AlgoDataStruct type bindings and namespace patterns.
- AlgoDataStruct field inference and storage probing.
- Custom extractors for layouts that do not fit generic adapters.
- Plugin provenance and focused compatibility tests against the real headers.

The plugin should normalize into core models whenever the representation is
honest, and should request new core model concepts only when the data cannot be
represented as linear, tree, graph, table, or matrix data without distortion.

### VS Code Extension

The extension owns:

- Activation, settings, commands, and debugger-session integration.
- Variable selection, pinning, refresh policy, and snapshot history.
- Webview lifecycle, state restoration, diffing, animation, and user controls.
- Educational overlays such as traversal order, heap invariants, bucket load,
  matrix sparsity, and algorithm-step annotations.

The extension should treat Pretty LLDB schema output as the source of truth.

## MVP Workflows

1. Start a C++ LLDB debug session in VS Code.
2. Import Pretty LLDB and any configured plugins.
3. Select or type a variable expression.
4. Open a visualizer panel for the selected structure.
5. Request `formatter_export_json` or a future extension-oriented schema command.
6. Validate `schema_version`, structure kind, capabilities, and diagnostics.
7. Render the current snapshot.
8. Refresh automatically when the debug session stops.
9. Diff against the previous snapshot and animate changed nodes, edges, values,
   buckets, or matrix entries.
10. Let the user pin variables, inspect diagnostics, copy JSON, and keep a small
    timeline of recent snapshots.

## Architecture

```text
VS Code Extension Host
  commands, settings, debug-session hooks
        |
        v
LLDB Command Bridge
  formatter_export_json / future schema command
        |
        v
Schema Snapshot Store
  version check, identity normalization, bounded history
        |
        v
Diff and Presentation Model
  inserts, deletes, moves, value changes, warnings
        |
        v
Webview Renderer
  layout, animation, inspection, educational overlays
```

## Implementation Findings And Revised Direction (2026-06-30)

A transport spike changed the recommended shape of this project. The findings
below take precedence over the standalone-extension framing in the rest of this
document where they conflict.

### Finding 1: CodeLLDB has no extension-to-extension API

CodeLLDB exposes no public `vscode.extensions.getExtension(...).exports`, no
custom DAP requests, and no documented way for a separate VS Code extension to
drive an active session. A standalone extension would therefore start
handicapped on the single most important axis: transport.

### Finding 2: CodeLLDB exposes a stateful, bidirectional webview from Python

The CodeLLDB `debugger` module (importable inside the debugger's embedded
Python, where Pretty LLDB extraction already runs) provides:

```python
create_webview(html=None, title=None, view_column=None, preserve_focus=False,
               enable_find_widget=False, retain_context_when_hidden=False,
               enable_scripts=False)
```

The returned `Webview` offers `set_html(html)`, `reveal(...)`,
`post_message(message)`, `dispose()`, and the events `on_did_receive_message`
and `on_did_dispose`. This is a bidirectional, stateful channel in the same
process as extraction, with no DAP bridge and no version skew.

### Finding 3: The old fragility was an API choice, not an architecture limit

The closed-tab regression (re-running `webtree`/`webgraph` did nothing after the
panel was closed) was caused by the deprecated fire-and-forget `display_html`:
it retained no handle, and re-invocation failures were swallowed. Migrating to a
retained `create_webview` handle with an `on_did_dispose` listener fixes the
regression and unlocks in-place refresh in one move. Building a standalone
extension to escape this bug would have been solving the wrong problem.

### Revised direction: CodeLLDB-native webview for the MVP

The MVP is delivered **inside CodeLLDB's Python**, not as a separate published
extension:

- A `WebviewSession` manager (`LLDB_Formatters/rendering/webview_session.py`) owns the
  panel lifecycle: it creates the panel on first use, recreates it after the
  user closes the tab (`on_did_dispose`), and pushes refreshed snapshots through
  `post_message`. It degrades to the legacy file/browser display when CodeLLDB
  is absent.
- `rendering/render_bundles.py` produces each `RenderBundle(html, message)`:
  the full document for panel creation and a structured `pretty-lldb/update`
  message for in-place refresh. The `web_visualizer.py` commands route those
  bundles through a single `_present_render_bundle(view_key, ...)` helper.
- The bundled templates share `registerLiveUpdates(view, loadSnapshot)` in
  `common.js`; each SVG/D3 template adapts the streamed schema payload into its
  renderer scene while preserving camera, layout, and theme.

This pattern is now the standard for the `list`, `tree`, and `graph` views.

A standalone VS Code extension is **deferred**, not cancelled. It becomes worth
building only to support Microsoft `cppdbg` or to publish on the marketplace.
The versioned schema contract keeps that door open without redoing extraction.

### How to proceed from here

1. Add a `target stop-hook` that re-extracts pinned variables and calls
   `WebviewSession.post_message` so panels refresh on every debugger stop.
2. Use `on_did_receive_message` for webview-to-Python controls (pin a variable,
   change traversal, toggle directed/undirected) — read-only, no debuggee
   mutation.
3. Extend the `RenderBundle` pattern to the next model families (table, matrix,
   heap) as they land, reusing `_present_render_bundle` and a shared template
   update path.
4. Define the snapshot diffing contract before adding animation (see below).

### Snapshot diffing and identity for animation

Honest animation requires matching nodes/items across snapshots without
inventing history:

- primary key: stable address when `id_stability == "address"`;
- fallback: a `(value + structural position)` heuristic, with the match marked
  uncertain;
- animate inserts/deletes/moves/value-changes only for high-confidence matches;
  show uncertain matches with a neutral fade rather than a fabricated motion.

This keeps the renderer aligned with the core's truthfulness constraint.

## Snapshot Contract Requirements

Pretty LLDB schema snapshots should provide:

- `schema_version`, `producer`, `structure_kind`, `type_name`, and
  `display_name`.
- Stable node, item, edge, and relationship identifiers where debugger data
  permits them.
- Capabilities that tell the extension which views and interactions are safe.
- Limits such as truncation, cycle detection, depth bounds, and degraded layout.
- Diagnostics with extractor source, adapter source, missing fields, warnings,
  and plugin provenance.
- Metadata for structure-specific facts such as size, root, buckets, matrix
  dimensions, load factor, traversal mode, or non-zero count.

The extension must tolerate unknown fields and must reject unsupported schema
versions explicitly rather than failing inside the renderer.

## Refresh And Interactivity

The extension should refresh snapshots on:

- debugger stop events;
- explicit visualizer refresh;
- variable expression changes;
- setting changes that affect limits or view preferences.

The first version can use one-way debugger-to-webview data flow. Later versions
may add webview commands that ask the extension to run debugger expressions, but
mutation should remain explicit and disabled by default.

## Renderer Requirements

The renderer should support:

- linear sequence and linked-list views;
- binary and n-ary tree layouts;
- directed and undirected graph layouts;
- future hash-table bucket views;
- future sparse-matrix CSR and coordinate views;
- animated snapshot diffs;
- selected-node inspection;
- diagnostics panels;
- compact and classroom-display modes.

The renderer should never depend on raw LLDB objects. It consumes only schema
snapshots and extension-provided view settings.

## Safety And Performance

- Respect Pretty LLDB extraction limits and surface truncation clearly.
- Bound snapshot history by count and serialized size.
- Avoid running debugger commands while the target is executing.
- Treat debugger command failures as recoverable UI states.
- Keep webview scripts local and avoid remote assets.
- Never execute arbitrary code from schema payloads.

## Phases

### Phase 0: Core Readiness

- Stabilize schema identities, capabilities, diagnostics, and provenance.
- Keep LLDB command output deterministic and testable.
- Add core model concepts only when existing linear, tree, or graph models are
  insufficient.

### Phase 1: Snapshot Viewer

- Build a VS Code command that opens one variable as a schema-backed webview.
- Support manual refresh and diagnostics display.
- Reuse existing visual concepts for list, tree, and graph.

### Phase 2: Live Refresh And Diff

- Refresh on debugger stop events.
- Preserve prior snapshots for diffing.
- Highlight inserted, removed, moved, and changed nodes or entries.

### Phase 3: Teaching Controls

- Add traversal overlays, heap-order hints, bucket-load summaries, and matrix
  sparsity views.
- Add timeline stepping through recent snapshots.
- Add export of snapshot JSON and rendered images.

### Phase 4: Advanced AlgoDataStruct Coverage

- Add hash table and associative views.
- Add sparse matrix views.
- Add probabilistic structures such as Bloom filters.
- Add richer tree families where their semantics require specialized overlays.

## Non-Goals

- Replacing LLDB, CodeLLDB, or the VS Code debug adapter.
- Making Pretty LLDB extraction depend on VS Code APIs.
- Mutating debuggee data from the visualizer in the first implementation.
- Creating plugin-specific renderers before generic schema models prove
  insufficient.

## Open Design Questions

- ~~Whether the extension should call only LLDB commands or also load a small
  Python bridge module with a narrower machine-readable API.~~ **Resolved
  (2026-06-30):** the MVP runs in CodeLLDB's Python and pushes snapshots to a
  `create_webview` panel via `post_message`; no separate transport is needed.
  See "Implementation Findings And Revised Direction".
- How much expression evaluation should be allowed for selected variables and
  nested fields.
- Which schema changes require a major version once external extension builds
  depend on the contract.
- How to represent hash tables, matrices, and probabilistic structures without
  overfitting the first AlgoDataStruct implementation.
- Whether `on_did_receive_message` controls should ever be allowed to evaluate
  debugger expressions, and how to keep that strictly read-only by default.
