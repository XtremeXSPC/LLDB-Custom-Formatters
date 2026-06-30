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

function _graphNodeWidth(label) {
  const G = GRAPH_GEOMETRY;
  return Math.max(G.minNodeWidth, String(label).length * G.charWidth + G.padX);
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
    const width = _graphNodeWidth(raw.label ?? raw.value ?? '');
    meta.set(raw.id, {
      id: raw.id,
      label: String(raw.label ?? raw.value ?? ''),
      value: String(raw.value ?? raw.label ?? raw.id),
      address: String(raw.address ?? raw.id),
    });
    return { id: raw.id, width, height: G.nodeHeight };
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
      'elk.spacing.nodeNode': '45',
      'elk.layered.spacing.nodeNodeBetweenLayers': '70',
      'elk.layered.spacing.edgeNodeBetweenLayers': '30',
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
  // segment, on the side facing away from the layout centroid, so edges fan
  // outward instead of all bowing the same direction. The offset is capped and
  // scales down for short edges; the marker stays oriented along the tangent.
  const p1 = rectBorderPoint(a, b.cx, b.cy);
  const p2 = rectBorderPoint(b, a.cx, a.cy);
  const dx = p2.x - p1.x;
  const dy = p2.y - p1.y;
  const len = Math.hypot(dx, dy) || 1;
  const bow = Math.min(26, len * 0.16);
  let nx = -dy / len;
  let ny = dx / len;
  if (centroid) {
    // Flip the perpendicular so it points away from the centroid.
    const midX = (p1.x + p2.x) / 2;
    const midY = (p1.y + p2.y) / 2;
    if (nx * (midX - centroid.x) + ny * (midY - centroid.y) < 0) {
      nx = -nx;
      ny = -ny;
    }
  }
  const mx = (p1.x + p2.x) / 2 + nx * bow;
  const my = (p1.y + p2.y) / 2 + ny * bow;
  return `M${p1.x},${p1.y} Q${mx},${my} ${p2.x},${p2.y}`;
}

function createGraphView(container, options = {}) {
  const G = GRAPH_GEOMETRY;
  const C = _graphColors();
  const onNodeClick = options.onNodeClick || (() => {});
  let directed = options.directed !== false;

  let scene = { nodes: [], edges: [], byId: new Map(), adjacency: new Map(), width: 0, height: 0 };
  let highlight = { selected: null, search: new Set() };

  const svg = d3
    .select(container)
    .append('svg')
    .attr('class', 'graph-svg')
    .attr('width', '100%')
    .attr('height', '100%');

  const defs = svg.append('defs');
  defs
    .append('marker')
    .attr('id', 'graph-arrow')
    .attr('viewBox', '0 0 10 10')
    .attr('refX', 9)
    .attr('refY', 5)
    .attr('markerWidth', 7)
    .attr('markerHeight', 7)
    .attr('orient', 'auto-start-reverse')
    .append('path')
    .attr('d', 'M0,0 L10,5 L0,10 z')
    .attr('fill', C.edgeDefault);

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
    return C.nodeDefault;
  }

  function _nodeStroke(d) {
    if (d.id === highlight.selected) return C.nodeSelectedBorder || C.purple;
    return C.nodeBorder;
  }

  function _edgeColor(d) {
    if (highlight.selected && (d.u === highlight.selected || d.v === highlight.selected)) {
      return C.nodeSelectedBorder || C.purple;
    }
    return C.edgeDefault;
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
      .attr('stroke-width', 2)
      .attr('marker-start', (d) => (d.arrowStart ? 'url(#graph-arrow)' : null))
      .attr('marker-end', (d) => (d.arrowEnd ? 'url(#graph-arrow)' : null))
      .attr('d', (d) => d.path)
      .transition()
      .duration(dur)
      .style('opacity', 0.9)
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
      .attr('rx', 8)
      .attr('stroke-width', 2)
      .attr('filter', 'drop-shadow(2px 3px 5px rgba(0,0,0,0.3))');
    nodeEnter
      .append('text')
      .attr('class', 'node-value')
      .attr('text-anchor', 'middle')
      .attr('dy', '0.34em')
      .attr('font-size', 14)
      .attr('fill', C.textDefault);
    nodeEnter.append('title');

    const nodeAll = nodeEnter.merge(nodes);
    nodeAll
      .transition()
      .duration(dur)
      .style('opacity', 1)
      .attr('transform', (d) => `translate(${d.cx},${d.cy})`);
    nodeAll
      .select('rect.node-box')
      .attr('width', (d) => d.width)
      .attr('height', (d) => d.height)
      .attr('x', (d) => -d.width / 2)
      .attr('y', (d) => -d.height / 2);
    nodeAll.select('text.node-value').text((d) => d.label);
    nodeAll.select('title').text((d) => `value: ${d.value}\naddress: ${d.address}`);
    if (typeof makeNodeDraggable === 'function') {
      makeNodeDraggable(nodeAll, (d) => _rerouteIncidentEdges(d.id));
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

  function applyColors() {
    nodeLayer
      .selectAll('g.node')
      .select('rect.node-box')
      .transition('recolor')
      .duration(160)
      .attr('fill', (d) => _nodeFill(d))
      .attr('stroke', (d) => _nodeStroke(d));
    edgeLayer
      .selectAll('path.edge')
      .transition('recolor')
      .duration(160)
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
      const keep = highlight.selected;
      const nextScene = await buildGraphScene(payload, directed);
      if (token !== layoutToken) return;
      scene = nextScene;
      highlight.selected = scene.byId.has(keep) ? keep : null;
      draw(animate);
      if (!animate) fit();
    } catch (error) {
      console.error('Graph layout failed:', error);
    }
  }

  return {
    async render(payload) {
      highlight = { selected: null, search: new Set() };
      await _layoutAndDraw(payload, false);
    },
    async update(payload) {
      await _layoutAndDraw(payload, true);
    },
    setDirected(value) {
      directed = !!value;
    },
    fit,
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
      applyColors();
    },
    clearSelection() {
      highlight.selected = null;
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
