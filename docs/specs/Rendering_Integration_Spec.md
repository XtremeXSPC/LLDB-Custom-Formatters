# Rendering Integration Specification

Status: Implemented for the current 0.5.x milestone
Date: 2026-07-04
Scope: The Pretty LLDB representation-generation layer — how extraction models
become honest, animatable visualizations inside the CodeLLDB webview, and the
completed migration from vis.js to an ELK + SVG/D3 pipeline.

## 1. Purpose

The webview currently renders trees and graphs acceptably but linked lists
poorly: backward pointers were *synthesized* from traversal order instead of
read from memory, and external entry pointers (head/tail) were not represented
at all. The root cause was an impoverished representation, not the renderer.

This document defines how the representation layer should be structured so that:

- every structure family produces an honest, complete representation;
- the renderer never invents data it cannot extract;
- visualizations can update in place while stepping the debugger;
- the rendering backend is replaceable per view without rewriting extraction.

## 2. Architecture: a lowering pipeline

The representation layer is a lowering chain, like a compiler. Truth is computed
in Python; layout and drawing happen in JS; the versioned JSON schema stays the
single contract between them.

```text
extraction models        (Python: SequenceModel / LinkedModel / Tree / Graph / ...)
  -> enriched schema     (Python: versioned JSON, the contract)
  -> schema -> ELK IR    (JS: a thin adapter, no second contract)
  -> ELK layout          (JS: positions, port coordinates, edge routing)
  -> SVG render + diff   (JS: cells/slots/anchors, D3 transitions)
```

Key consequence: the renderer consumes only the schema. The "intermediate
representation" is the schema shaped for ELK, not a separate model.

## 3. Schema vocabulary

The schema gains a small, generic vocabulary that every family maps onto:

- **node.slots/ports** — the anchorable fields of a node (`value`, `prev`,
  `next`, `left`, `right`, ...). Edges attach to a port, not the node border.
- **typed edges** — `kind ∈ {next, prev, child, cycle, pointer}` with
  `from{node,port}` / `to{node,port}`, read from real pointers.
- **externals/anchors** — labeled entry pointers (`head, tail, top, front,
  rear, root`) drawn as arrows from a handle into a node/port.
- **regions/slots** — arrays (size vs capacity), buckets, matrix rows, gap
  buffer segments.
- **integrity** — per-edge/per-node state (`ok | dangling | mismatch`) so
  corruption is shown, never hidden (honors the truthfulness constraint).

### 3.1 Linked-list contract (implemented in Slice 1a)

The linear schema now carries, in addition to the prior `next` data:

- `items[].prev_address` / `prev_address_value` / `prev_id`;
- `metadata.prev_field`, `metadata.is_circular`, `metadata.head_address`,
  `metadata.tail_address`;
- `relationships` with `kind ∈ {next, prev, cycle}` — `cycle` marks a `next`
  pointer that targets an already-visited node;
- `externals`: `head` and `tail` entry-pointer descriptors.

Backward edges come from the real `prev_` member, so a corrupted prev link is
visible instead of mirrored. A `next` pointer back to the head is reported as a
circular back-edge, which restores the missing entry arrow for circular lists.

## 4. Rendering backend

### 4.1 Decision

- **Render: custom SVG + D3 transitions** — full control over cells, slots, and
  anchors, and best-in-class honest diff animation.
- **Layout: chosen per view by complexity.** Views with exact geometry use a
  deterministic in-renderer layout: lists/sequences (a straight line or grid)
  and **trees** — a binary/n-ary tree has a known left/right placement with
  gaps, so the deterministic Python layout is both exact and honest, where a
  generic engine would reorder children and lose left/right meaning. **ELK
  (elkjs)** is used where there is no intrinsic geometry — **graphs** today,
  hash tables and matrices later. Each view's scene builder keeps layout
  swappable without touching the drawing code.

### 4.2 Rejected alternatives

- **vis.js**: a network renderer with no node ports, weak structured/grid
  layouts, and crude incremental animation. Removed: every view (list, sequence,
  tree, graph) is now SVG/D3, and the library and its templates are deleted.
- **React/Svelte Flow**: built-in ports and pan/zoom, but pulls a UI framework
  and build toolchain into the webview, is node-graph centric (weak for
  arrays/matrices), and fights structural diff animation. Reconsider only for a
  future standalone marketplace extension; if chosen, prefer Svelte Flow.

### 4.3 Pipeline (JS)

```text
buildScene(payload)   // positioned nodes with port cells, typed edges, anchors
  (linear: deterministic | non-trivial: ELK layout)
  -> renderSVG(scene)  // cells/slots/anchors per view kind
  -> diff(prev, next)  // D3 transitions for insert/delete/move/value-change
```

The backend remains selectable per view, but the active list, sequence, tree,
and graph templates now all render through the SVG/D3 path.

### 4.4 Component structure (templates/static)

Concerns are split into reusable modules so views compose rather than duplicate:

- `common.js` — shared chrome: color tokens, SVG icons, theme toggle, panel
  toggle, stat/chip/export helpers, and `registerLiveUpdates`.
- `<view>_renderer.js` — the canvas only: layout, drawing, highlight state,
  and export. Exposes an interaction API (`select`, `neighbors`, `setSearch`,
  `setCurrent`, `fit`, `exportPNG`) and a click callback; owns no panel DOM.
- `<view>_controller.js` — orchestration: wires panel controls to the renderer,
  drives selection, search, animated traversal, and live refresh.
- The HTML template is thin: panel markup (reusing `style.css`) plus a bootstrap
  call. The panel chrome should graduate to a shared partial when a second SVG
  view lands, not before (avoid premature abstraction).

## 5. Live update while stepping (implemented in Slice 2)

When a `weblist`/`webtree`/`webgraph` command opens a panel, the view is
*pinned* in `live_refresh.py`: the variable expression, the owning
`WebviewSession`, and a recompute closure are recorded. A scripted
`target stop-hook add -P LLDB_Formatters.live_refresh.PrettyLLDBStopHook`
(installed lazily, once per target) re-resolves each pinned variable in the
current frame on every stop, rebuilds the schema, and posts the fresh snapshot.

Behavior contract:

- updates flow only into panels the user left open; closing a tab unpins the
  view (re-run the command to pin again);
- `WebviewSession.post_update` posts without `reveal`, so a refresh never steals
  focus and never recreates a closed panel;
- a pinned variable that is out of scope at the current stop is skipped without
  error, so stepping out of a function pauses updates instead of breaking them;
- the hook is observational (`handle_stop` returns `True`), so it never alters
  whether the process stays stopped, and one view's failure never aborts others.

### 5.1 Honest diff/identity

Match nodes across snapshots without inventing history:

- primary key: stable address when `id_stability == "address"`;
- fallback: `(value + structural position)` heuristic, marked uncertain;
- animate only high-confidence matches; show uncertain ones with a neutral fade.

## 6. Canonical representations (target)

- singly list: nodes in a row, `head` anchor, `next` arrows; circular adds a
  back-edge to the first node while keeping the head anchor.
- doubly list: `next` (top) and real `prev` (bottom) between adjacent nodes;
  `head` and `tail` anchors.
- array/vector/sequence: contiguous cells, index ruler, filled vs free slots.
- ring buffer/deque: cells with `front`/`rear` markers and wrap indication.
- stack/queue: vertical/horizontal cells with top or front/rear markers.
- tree (BST/AVL/RB): layered layout with balance/color/priority badges.
- heap: array plus the implied tree (parent/child by index).
- hash table: bucket array; chaining → per-bucket chains; open addressing →
  slot states with tombstones.
- trie: tree with edge labels and terminal markers.
- disjoint set: parent forest plus component grouping.
- sparse matrix / bloom filter: grid / bit array with stored cells highlighted.

## 7. Slice plan (vertical)

1. **1a — Linked-list data foundation (done):** real prev pointers, head/tail,
   circular semantics in model + schema + renderer payload, with unit tests.
2. **1b — SVG/D3 list view (done):** vendored d3 locally; `buildListScene`
   adapter + `svg_list_renderer.js` (port cells, real prev edges, head/tail
   anchors, circular back-edge, horizontal/vertical layout, D3 transitions) +
   `list_controller.js` (selection with prev/next inspection, content search,
   animated traversal play/step/stop, layout toggle, fit, PNG/JSON export).
   Complex node labels are compacted into bounded multi-line SVG labels and list
   node boxes expand within a capped width so aggregate payloads remain readable
   without destabilizing layout. `weblist` renders the SVG template. The head/tail
   anchor is guaranteed core-side: `ExtractedLinearStructure.resolved_head_address`
   falls back to the first node, so custom extractors that omit `head_address`
   still render the entry pointer.

   Note: a list that is semantically circular but physically null-terminated
   (e.g. ADS `CircularLinkedList`) is reported as circular without a fabricated
   back-edge — the back-edge is drawn only when a real next pointer targets the
   head, honoring the truthfulness constraint.
3. **2 — stop-hook live refresh (done):** `live_refresh.py` pins opened views
   and a scripted `target stop-hook` re-renders them into the open panel on each
   stop (list/tree/graph), with unit tests. Honest diff animation (5.1) on top
   of the live feed remains future work. The JavaScript update handler awaits
   async renderer updates before resynchronizing panels, which keeps graph
   relayouts from racing the details panel.
4. **3 — sequence (grid) view (done):** the normalized linear model carries
   optional sequence metadata (`capacity`, `sequence_kind`, `front_index`,
   `rear_index`, `is_contiguous`); `build_sequence_renderer_payload` emits filled
   cells plus free slots for the size-vs-capacity gap and front/rear markers.
   `svg_sequence_renderer.js` + `sequence_controller.js` draw an indexed,
   wrapping grid with selection, search, traversal, and export; the new `webseq`
   command (alias `webs`) routes contiguous containers there and pins them for
   live refresh. The plugin populates the enriched fields (Codex).
5. **4 — tree + graph SVG, vis.js retired (done):** vis.js and its templates are
   removed. Trees render from the existing deterministic Python layout
   (`svg_tree_renderer.js`), which preserves exact left/right placement and gaps
   that a generic layout engine would not — honest BST/AVL/RB geometry. Graphs
   use vendored **elkjs** (`elk.bundled.js`, main thread) for layered layout and
   routed edges (`svg_graph_renderer.js`, async). Both share the panel chrome,
   selection, search, and PNG/JSON export; `webtree`/`webgraph` render the SVG
   templates and pin for live refresh.
6. **5 — table, heap, matrix, trie, disjoint set** canonical views.

## 8. Constraints

- **Offline**: bundled assets live under `templates/static/` (no remote
  assets) and are injected only when a template references their placeholder, so
  a view never carries an unused library. `d3.min.js` and `elk.bundled.js` are
  vendored; ELK runs in the main thread (the bundled build needs no separate
  worker file), which keeps it CSP-safe inside the webview.
- **Compatibility**: `build_*_renderer_payload_from_schema` remains the stable
  adapter boundary between schema snapshots and SVG/D3 renderer payloads; every
  slice keeps the test suite green.
- **Embedded Python**: core modules imported by LLDB must avoid syntax the
  embedded runtime cannot parse.

## 9. Testing

- Renderer payloads and schema serialization are tested from hand-built models
  and schema-backed fixtures under `LLDB_Formatters/tests/rendering`.
- Each migrated view keeps focused renderer/webview coverage, and
  `LLDB_Formatters/tests/js/webview_smoke.test.js` loads the bundled JavaScript
  assets in one VM context to catch global collisions, dependency regressions,
  adaptive label behavior, and live-update registration issues.
- Browser rendering should still be verified manually in a trusted CodeLLDB IDE
  session before a public release tag. The local automation path can be blocked
  by host trust boundaries, so this remains release evidence rather than a unit
  test requirement.
