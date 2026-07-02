/* ==================== SVG Graph Renderer (Pretty LLDB) ==================== */
// Rendering and interaction primitives for the graph view. Unlike trees and
// lists, a graph has no intrinsic geometry, so layout is delegated to ELK
// (vendored elk.bundled.js, runs in the main thread). ELK returns node
// positions and routed edge sections, which are drawn with d3. The module owns
// the canvas only; panel orchestration lives in graph_controller.js.

const GRAPH_GEOMETRY = {
  nodeHeight: 44,
  minNodeWidth: 54,
  charWidth: 9,
  padX: 20,
  duration: 400,
};

function _graphColors() {
  return typeof colorPalette !== 'undefined'
    ? colorPalette
    : {
        nodeDefault: '#7aa2f7',
        nodeBorder: '#565f89',
        nodeSelected: '#bb9af7',
        nodeSelectedBorder: '#9d7cd8',
        nodeSearchResult: '#f7768e',
        edgeDefault: '#565f89',
        purple: '#bb9af7',
        textDefault: '#fff',
      };
}

function _elkInstance() {
  if (typeof ELK === 'undefined') {
    throw new Error('ELK library is not loaded');
  }
  return new ELK();
}

// Lay out the payload with ELK and return a drawable scene (async).
async function buildGraphScene(payload, directed) {
  const G = GRAPH_GEOMETRY;
  const rawNodes = payload.nodes || [];
  const rawEdges = payload.edges || [];

  const meta = new Map();
  const children = rawNodes.map((raw) => {
    const rawLabel = String(raw.label ?? raw.value ?? '');
    const labelInfo = makeSvgNodeLabel(rawLabel, { maxLines: 2, maxChars: 22 });
    const width = Math.max(G.minNodeWidth, labelInfo.longest * G.charWidth + G.padX);
    const height = Math.max(G.nodeHeight, labelInfo.lines.length * 15 + 22);
    meta.set(raw.id, {
      id: raw.id,
      label: labelInfo.text,
      labelLines: labelInfo.lines,
      labelStructured: labelInfo.structured,
      value: String(raw.value ?? raw.label ?? raw.id),
      address: String(raw.address ?? raw.id),
    });
    return { id: raw.id, width, height };
  });

  const elkEdges = rawEdges.map((raw, i) => ({
    id: `e${i}`,
    sources: [raw.from],
    targets: [raw.to],
  }));

  const elkGraph = {
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'org.eclipse.elk.layered',
      'elk.direction': 'DOWN',
      'elk.spacing.nodeNode': '55',
      'elk.layered.spacing.nodeNodeBetweenLayers': '100',
      'elk.layered.spacing.edgeNodeBetweenLayers': '34',
      'elk.edgeRouting': 'POLYLINE',
    },
    children,
    edges: elkEdges,
  };

  const result = await _elkInstance().layout(elkGraph);

  const byId = new Map();
  const nodes = (result.children || []).map((c) => {
    const info = meta.get(c.id) || { id: c.id, label: c.id, value: c.id, address: c.id };
    const node = {
      ...info,
      width: c.width,
      height: c.height,
      x: c.x,
      y: c.y,
      cx: c.x + c.width / 2,
      cy: c.y + c.height / 2,
    };
    byId.set(node.id, node);
    return node;
  });

  // ELK positions the nodes; edges are drawn here (not from ELK's routed
  // sections) so that a reciprocal pair collapses into one edge, self-loops are
  // handled, and the geometry stays identical before and after a manual drag.
  const adjacency = _buildAdjacency(rawEdges, byId);
  const edges = _buildDisplayEdges(rawEdges, byId, directed);

  return {
    nodes,
    edges,
    byId,
    adjacency,
    directed,
    width: (result.width || 1) + 80,
    height: (result.height || 1) + 80,
  };
}

// Directed adjacency kept separate from the merged display edges, so neighbor
// inspection still reports true incoming/outgoing relations.
function _buildAdjacency(rawEdges, byId) {
  const adjacency = new Map();
  const ensure = (id) => {
    if (!adjacency.has(id)) adjacency.set(id, { out: new Set(), in: new Set() });
    return adjacency.get(id);
  };
  for (const raw of rawEdges) {
    if (!byId.has(raw.from) || !byId.has(raw.to)) continue;
    ensure(raw.from).out.add(raw.to);
    ensure(raw.to).in.add(raw.from);
  }
  return adjacency;
}

// Collapse the raw directed edges into one display edge per unordered pair (and
// per self-loop). Multigraphs are not represented: repeated edges between the
// same endpoints fold into a single edge. Arrowheads encode which directions
// actually exist, so A->B, B->A, and A<->B are each shown faithfully.
function _buildDisplayEdges(rawEdges, byId, directed) {
  const pairs = new Map();
  for (const raw of rawEdges) {
    const from = raw.from;
    const to = raw.to;
    if (!byId.has(from) || !byId.has(to)) continue;
    if (from === to) {
      const key = `loop|${from}`;
      const entry = pairs.get(key) || { key, u: from, v: from, selfLoop: true, fwd: true, bwd: false };
      pairs.set(key, entry);
      continue;
    }
    const [u, v] = from < to ? [from, to] : [to, from];
    const key = `${u}|${v}`;
    const entry = pairs.get(key) || { key, u, v, selfLoop: false, fwd: false, bwd: false };
    if (from === u) entry.fwd = true;
    else entry.bwd = true;
    pairs.set(key, entry);
  }

  const centroid = _centroid(byId);
  const edges = [];
  for (const entry of pairs.values()) {
    const a = byId.get(entry.u);
    const b = byId.get(entry.v);
    edges.push({
      id: entry.key,
      u: entry.u,
      v: entry.v,
      selfLoop: entry.selfLoop,
      // In undirected mode there are no arrowheads; in directed mode an arrow
      // marks each direction that exists (both => bidirectional).
      arrowStart: directed && entry.bwd,
      arrowEnd: directed && entry.fwd,
      path: _graphEdgePath(a, b, entry.selfLoop, centroid),
    });
  }
  return edges;
}

function _centroid(byId) {
  let x = 0;
  let y = 0;
  let n = 0;
  for (const node of byId.values()) {
    x += node.cx;
    y += node.cy;
    n += 1;
  }
  return n ? { x: x / n, y: y / n } : { x: 0, y: 0 };
}

function _graphEdgePath(a, b, selfLoop, centroid) {
  if (!a || !b) return '';
  if (selfLoop) {
    // Bow the loop outward, away from the layout centroid, so it does not point
    // back into the cluster of nodes.
    const c = centroid || { x: a.cx, y: a.cy };
    const away = a.cy <= c.y ? -1 : 1;
    const edgeY = a.cy + away * (a.height / 2);
    const lift = away * 54;
    return `M${a.cx - 14},${edgeY} C${a.cx - 46},${edgeY + lift} ${a.cx + 46},${edgeY + lift} ${a.cx + 14},${edgeY}`;
  }
  // Gentle quadratic curve. The control point is offset perpendicular to the
  // line of centers, on the side facing away from the layout centroid, so edges
  // fan outward instead of all bowing the same direction. The endpoints are then
  // taken where the node borders face the control point (not the opposite
  // center), so the curve's tangent at each end runs straight through the
  // control point: the arrowhead stays continuous with the stroke and enters the
  // node along the curve rather than a few degrees off.
  const dx = b.cx - a.cx;
  const dy = b.cy - a.cy;
  const len = Math.hypot(dx, dy) || 1;
  const bow = Math.min(26, len * 0.16);
  let nx = -dy / len;
  let ny = dx / len;
  const midX = (a.cx + b.cx) / 2;
  const midY = (a.cy + b.cy) / 2;
  if (centroid && nx * (midX - centroid.x) + ny * (midY - centroid.y) < 0) {
    nx = -nx;
    ny = -ny;
  }
  const mx = midX + nx * bow;
  const my = midY + ny * bow;
  const p1 = rectBorderPoint(a, mx, my);
  const p2 = rectBorderPoint(b, mx, my);
  return `M${p1.x},${p1.y} Q${mx},${my} ${p2.x},${p2.y}`;
}

function createGraphView(container, options = {}) {
  const G = GRAPH_GEOMETRY;
  const C = _graphColors();
  const onNodeClick = options.onNodeClick || (() => {});
  let directed = options.directed !== false;

  let scene = { nodes: [], edges: [], byId: new Map(), adjacency: new Map(), width: 0, height: 0 };
  let highlight = { selected: null, search: new Set(), neighbors: new Set() };
  // Positions of nodes the user has dragged, keyed by id. They survive live
  // refreshes (a debugger step re-lays out only the untouched nodes) until the
  // view is reopened or the layout is explicitly reset. The last payload is kept
  // so a reset can re-run ELK from scratch.
  const pinned = new Map();
  let currentPayload = { nodes: [], edges: [] };

  const svg = d3
    .select(container)
    .append('svg')
    .attr('class', 'graph-svg')
    .attr('width', '100%')
    .attr('height', '100%');

  const defs = svg.append('defs');
  const defPrefix =
    typeof uniqueSvgDefPrefix === 'function' ? uniqueSvgDefPrefix('graph') : 'pretty-lldb-graph';
  const arrowId = `${defPrefix}-arrow`;
  const selectedArrowId = `${defPrefix}-arrow-selected`;
  let nodeGlossId = `${defPrefix}-node-gloss`;
  // Two arrowheads (default + selected color) sized in user space, so the head
  // never grows when the edge thickens on selection and always matches the edge
  // color. orient keeps it tangent to the curve at the endpoint.
  function _defArrow(id, color) {
    defs
      .append('marker')
      .attr('id', id)
      .attr('viewBox', '0 0 10 10')
      .attr('refX', 8.5)
      .attr('refY', 5)
      .attr('markerUnits', 'userSpaceOnUse')
      .attr('markerWidth', 10)
      .attr('markerHeight', 10)
      .attr('orient', 'auto-start-reverse')
      .append('path')
      .attr('d', 'M0,0 L10,5 L0,10 z')
      .attr('fill', color);
  }
  _defArrow(arrowId, C.edgeDefault);
  _defArrow(selectedArrowId, C.nodeSelectedBorder || C.purple);

  if (typeof installNodeGlossDef === 'function') nodeGlossId = installNodeGlossDef(defs, defPrefix);
  if (typeof installCanvasBackdrop === 'function') installCanvasBackdrop(svg, defs, defPrefix);

  const root = svg.append('g').attr('class', 'graph-root');
  const edgeLayer = root.append('g').attr('class', 'edge-layer');
  const nodeLayer = root.append('g').attr('class', 'node-layer');

  const zoom = d3
    .zoom()
    .scaleExtent([0.1, 2.5])
    .on('zoom', (event) => root.attr('transform', event.transform));
  svg.call(zoom);

  function _nodeFill(d) {
    if (d.id === highlight.selected) return C.nodeSelected;
    if (highlight.search.has(d.id)) return C.nodeSearchResult;
    if (highlight.neighbors.has(d.id)) return C.nodeHighlighted;
    return C.nodeDefault;
  }

  function _nodeStroke(d) {
    if (d.id === highlight.selected) return C.nodeSelectedBorder || C.purple;
    if (highlight.neighbors.has(d.id)) return C.nodeHighlightedBorder || C.orange;
    return C.nodeBorder;
  }

  // Ids adjacent to `id` in either direction, so selecting a node lifts its
  // immediate neighborhood out of the background.
  function _neighborIds(id) {
    const set = new Set();
    const entry = id == null ? null : scene.adjacency.get(id);
    if (entry) {
      for (const other of entry.out) set.add(other);
      for (const other of entry.in) set.add(other);
    }
    return set;
  }

  function _edgeSelected(d) {
    return !!highlight.selected && (d.u === highlight.selected || d.v === highlight.selected);
  }

  function _edgeColor(d) {
    return _edgeSelected(d) ? C.nodeSelectedBorder || C.purple : C.edgeDefault;
  }

  function _edgeWidth(d) {
    return _edgeSelected(d) ? 3 : 2;
  }

  // Pick the matching-color arrowhead for one end, or null when that end has no
  // arrow (undirected edge, or a one-directional edge's tail).
  function _markerUrl(d, isEnd) {
    const present = isEnd ? d.arrowEnd : d.arrowStart;
    if (!present) return null;
    return _edgeSelected(d) ? `url(#${selectedArrowId})` : `url(#${arrowId})`;
  }

  function draw(animate) {
    const dur = animate ? G.duration : 0;

    const edges = edgeLayer.selectAll('path.edge').data(scene.edges, (d) => d.id);
    edges.exit().remove();
    const edgeEnter = edges
      .enter()
      .append('path')
      .attr('class', 'edge')
      .attr('fill', 'none')
      .style('opacity', 0);
    edgeEnter
      .merge(edges)
      .attr('stroke-linecap', 'round')
      .attr('marker-start', (d) => _markerUrl(d, false))
      .attr('marker-end', (d) => _markerUrl(d, true))
      .attr('d', (d) => d.path)
      .transition()
      .duration(dur)
      .style('opacity', 0.9)
      .attr('stroke-width', (d) => _edgeWidth(d))
      .attr('stroke', (d) => _edgeColor(d));

    const nodes = nodeLayer.selectAll('g.node').data(scene.nodes, (d) => d.id);
    nodes.exit().remove();
    const nodeEnter = nodes
      .enter()
      .append('g')
      .attr('class', 'node')
      .style('cursor', 'pointer')
      .style('opacity', 0)
      .on('click', (event, d) => onNodeClick(d));
    nodeEnter
      .append('rect')
      .attr('class', 'node-box')
      .attr('rx', 9)
      .attr('stroke-width', 2)
      .attr('filter', 'drop-shadow(0 4px 8px rgba(0,0,0,0.35))');
    nodeEnter
      .append('rect')
      .attr('class', 'node-gloss')
      .attr('rx', 9)
      .attr('fill', `url(#${nodeGlossId})`)
      .attr('pointer-events', 'none');
    nodeEnter
      .append('text')
      .attr('class', 'node-value')
      .attr('text-anchor', 'middle')
      .attr('dy', '0.34em')
      .attr('font-size', 14)
      .attr('font-weight', 600)
      .attr('fill', C.textDefault);
    nodeEnter.append('title');

    const nodeAll = nodeEnter.merge(nodes);
    nodeAll
      .transition()
      .duration(dur)
      .style('opacity', 1)
      .attr('transform', (d) => `translate(${d.cx},${d.cy})`);
    for (const cls of ['rect.node-box', 'rect.node-gloss']) {
      nodeAll
        .select(cls)
        .attr('width', (d) => d.width)
        .attr('height', (d) => d.height)
        .attr('x', (d) => -d.width / 2)
        .attr('y', (d) => -d.height / 2);
    }
    nodeAll
      .select('text.node-value')
      .attr('font-size', (d) => (d.labelStructured ? 13 : 14))
      .call(applySvgMultilineLabel, {
        x: 0,
        y: 0,
        lineHeight: 15,
      });
    nodeAll.select('title').text((d) => `value: ${d.value}\naddress: ${d.address}`);
    if (typeof makeNodeDraggable === 'function') {
      makeNodeDraggable(nodeAll, (d) => {
        pinned.set(d.id, { cx: d.cx, cy: d.cy });
        _rerouteIncidentEdges(d.id);
      });
    }
    applyColors();
  }

  // When a node is dragged its ELK-routed bend points become stale, so redraw
  // the touched edges as straight border-to-border segments that follow the
  // node. Untouched edges keep their ELK routing until the next layout.
  function _rerouteIncidentEdges(id) {
    const centroid = _centroid(scene.byId);
    for (const e of scene.edges) {
      if (e.u !== id && e.v !== id) continue;
      e.path = _graphEdgePath(scene.byId.get(e.u), scene.byId.get(e.v), e.selfLoop, centroid);
    }
    edgeLayer
      .selectAll('path.edge')
      .filter((e) => e.u === id || e.v === id)
      .attr('d', (e) => e.path);
  }

  // Override the ELK positions of dragged nodes with their pinned coordinates
  // and re-route every edge (the centroid shifts), so a manual arrangement is
  // preserved across refreshes while the untouched nodes follow ELK.
  function _applyPins() {
    if (!pinned.size) return;
    for (const n of scene.nodes) {
      const p = pinned.get(n.id);
      if (p) {
        n.cx = p.cx;
        n.cy = p.cy;
        n.x = p.cx - n.width / 2;
        n.y = p.cy - n.height / 2;
      }
    }
    const centroid = _centroid(scene.byId);
    for (const e of scene.edges) {
      e.path = _graphEdgePath(scene.byId.get(e.u), scene.byId.get(e.v), e.selfLoop, centroid);
    }
  }

  function applyColors() {
    nodeLayer
      .selectAll('g.node')
      .select('rect.node-box')
      .transition('recolor')
      .duration(160)
      .attr('fill', (d) => _nodeFill(d))
      .attr('stroke', (d) => _nodeStroke(d));
    const allEdges = edgeLayer.selectAll('path.edge');
    allEdges
      .attr('marker-start', (d) => _markerUrl(d, false))
      .attr('marker-end', (d) => _markerUrl(d, true));
    allEdges
      .transition('recolor')
      .duration(160)
      .attr('stroke-width', (d) => _edgeWidth(d))
      .attr('stroke', (d) => _edgeColor(d));
  }

  function fit() {
    const node = svg.node();
    if (!node) return;
    const w = node.clientWidth || scene.width;
    const h = node.clientHeight || scene.height;
    const scale = Math.min(
      1.3,
      (w - 40) / Math.max(1, scene.width),
      (h - 40) / Math.max(1, scene.height)
    );
    const tx = (w - scene.width * scale) / 2;
    const ty = (h - scene.height * scale) / 2;
    svg
      .transition()
      .duration(G.duration)
      .call(
        zoom.transform,
        d3.zoomIdentity.translate(Math.max(16, tx), Math.max(16, ty)).scale(scale)
      );
  }

  // Monotonic token so that, when live updates arrive faster than ELK can lay
  // out (e.g. holding down "step"), only the most recent layout is applied and
  // stale results are discarded instead of flickering in out of order.
  let layoutToken = 0;

  async function _layoutAndDraw(payload, animate) {
    const token = ++layoutToken;
    try {
      currentPayload = payload;
      const keep = highlight.selected;
      const nextScene = await buildGraphScene(payload, directed);
      if (token !== layoutToken) return;
      scene = nextScene;
      // Drop pins for nodes that no longer exist, then re-apply the survivors on
      // top of the fresh ELK layout.
      for (const id of [...pinned.keys()]) {
        if (!scene.byId.has(id)) pinned.delete(id);
      }
      _applyPins();
      highlight.selected = scene.byId.has(keep) ? keep : null;
      highlight.neighbors = _neighborIds(highlight.selected);
      draw(animate);
      if (!animate) fit();
    } catch (error) {
      console.error('Graph layout failed:', error);
    }
  }

  return {
    async render(payload) {
      highlight = { selected: null, search: new Set(), neighbors: new Set() };
      pinned.clear();
      await _layoutAndDraw(payload, false);
    },
    async update(payload) {
      await _layoutAndDraw(payload, true);
    },
    async resetLayout() {
      pinned.clear();
      await _layoutAndDraw(currentPayload, true);
    },
    setDirected(value) {
      directed = !!value;
    },
    fit,
    zoomBy(factor) {
      svg.transition().duration(180).call(zoom.scaleBy, factor);
    },
    orderedNodes() {
      return scene.nodes.map((n) => ({ ...n }));
    },
    neighbors(id) {
      const entry = scene.adjacency.get(id);
      if (!entry) return { out: [], incoming: [] };
      const lookup = (set) => [...set].map((other) => scene.byId.get(other)).filter(Boolean);
      return { out: lookup(entry.out), incoming: lookup(entry.in) };
    },
    select(id) {
      highlight.selected = id;
      highlight.neighbors = _neighborIds(id);
      applyColors();
    },
    clearSelection() {
      highlight.selected = null;
      highlight.neighbors = new Set();
      applyColors();
    },
    setSearch(ids) {
      highlight.search = new Set(ids || []);
      applyColors();
    },
    exportPNG(filename = 'graph.png') {
      _exportSvgPng(svg.node(), scene, '.graph-root', filename);
    },
  };
}
