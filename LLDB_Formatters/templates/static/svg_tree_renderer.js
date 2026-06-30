/* ==================== SVG Tree Renderer (Pretty LLDB) ===================== */
// Rendering and interaction primitives for the tree view. Trees carry an exact
// semantic geometry (left child on the left, right child on the right, with the
// correct gaps for missing children), so layout is deterministic and comes
// straight from the Python layout embedded in the payload (node.x / node.y).
// This keeps BST/AVL/RB structure honest, where a generic graph layout engine
// would not preserve left/right placement. The module owns the canvas only;
// panel orchestration lives in tree_controller.js.

const TREE_GEOMETRY = {
  nodeHeight: 44,
  minNodeWidth: 54,
  charWidth: 9,
  padX: 20,
  marginX: 60,
  marginY: 60,
  duration: 400,
};

function _treeColors() {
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
        green: '#9ece6a',
        textDefault: '#fff',
      };
}

function _nodeWidth(label) {
  const G = TREE_GEOMETRY;
  return Math.max(G.minNodeWidth, String(label).length * G.charWidth + G.padX);
}

function buildTreeScene(payload) {
  const G = TREE_GEOMETRY;
  const rawNodes = payload.nodes || [];

  // Fall back to a simple breadth ordering if the payload lacks coordinates.
  const hasCoords = rawNodes.every((n) => typeof n.x === 'number' && typeof n.y === 'number');

  const byId = new Map();
  const nodes = rawNodes.map((raw, i) => {
    const width = _nodeWidth(raw.label ?? raw.value ?? '');
    const node = {
      id: raw.id,
      label: String(raw.label ?? raw.value ?? ''),
      value: String(raw.value ?? raw.label ?? ''),
      address: String(raw.address ?? raw.id),
      width,
      height: G.nodeHeight,
      cx: hasCoords ? G.marginX + raw.x : G.marginX + i * (G.minNodeWidth + 24),
      cy: hasCoords ? G.marginY + raw.y : G.marginY,
    };
    byId.set(node.id, node);
    return node;
  });

  const edges = [];
  for (const raw of payload.edges || []) {
    const a = byId.get(raw.from);
    const b = byId.get(raw.to);
    if (!a || !b) continue;
    edges.push({
      id: `${raw.from}|${raw.to}`,
      from: a.id,
      to: b.id,
      slot: raw.slot || 'child',
      path: _treeEdgePath(a, b),
    });
  }

  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const n of nodes) {
    minX = Math.min(minX, n.cx - n.width / 2);
    maxX = Math.max(maxX, n.cx + n.width / 2);
    minY = Math.min(minY, n.cy - n.height / 2);
    maxY = Math.max(maxY, n.cy + n.height / 2);
  }
  if (!nodes.length) {
    minX = minY = 0;
    maxX = maxY = 1;
  }
  return {
    nodes,
    edges,
    byId,
    width: maxX - minX + G.marginX * 2,
    height: maxY - minY + G.marginY * 2,
  };
}

function _treeEdgePath(a, b) {
  const x1 = a.cx;
  const y1 = a.cy + a.height / 2;
  const x2 = b.cx;
  const y2 = b.cy - b.height / 2;
  const my = (y1 + y2) / 2;
  return `M${x1},${y1} C${x1},${my} ${x2},${my} ${x2},${y2}`;
}

function createTreeView(container, options = {}) {
  const G = TREE_GEOMETRY;
  const C = _treeColors();
  const onNodeClick = options.onNodeClick || (() => {});

  let scene = { nodes: [], edges: [], byId: new Map(), width: 0, height: 0 };
  let highlight = { selected: null, search: new Set() };

  const svg = d3
    .select(container)
    .append('svg')
    .attr('class', 'tree-svg')
    .attr('width', '100%')
    .attr('height', '100%');

  const defs = svg.append('defs');
  defs
    .append('marker')
    .attr('id', 'tree-arrow')
    .attr('viewBox', '0 0 10 10')
    .attr('refX', 9)
    .attr('refY', 5)
    .attr('markerWidth', 6)
    .attr('markerHeight', 6)
    .attr('orient', 'auto-start-reverse')
    .append('path')
    .attr('d', 'M0,0 L10,5 L0,10 z')
    .attr('fill', C.edgeDefault);

  const root = svg.append('g').attr('class', 'tree-root');
  const edgeLayer = root.append('g').attr('class', 'edge-layer');
  const nodeLayer = root.append('g').attr('class', 'node-layer');

  const zoom = d3
    .zoom()
    .scaleExtent([0.15, 2.5])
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
    if (highlight.selected && (d.from === highlight.selected || d.to === highlight.selected)) {
      return C.nodeSelectedBorder || C.purple;
    }
    return C.edgeDefault;
  }

  function draw(animate) {
    const dur = animate ? G.duration : 0;

    const edges = edgeLayer.selectAll('path.edge').data(scene.edges, (d) => d.id);
    edges.exit().transition().duration(dur).style('opacity', 0).remove();
    const edgeEnter = edges
      .enter()
      .append('path')
      .attr('class', 'edge')
      .attr('fill', 'none')
      .attr('d', (d) => d.path)
      .style('opacity', 0);
    edgeEnter
      .merge(edges)
      .attr('stroke-width', 2)
      .attr('marker-end', 'url(#tree-arrow)')
      .transition()
      .duration(dur)
      .style('opacity', 0.9)
      .attr('stroke', (d) => _edgeColor(d))
      .attr('d', (d) => d.path);

    const nodes = nodeLayer.selectAll('g.node').data(scene.nodes, (d) => d.id);
    nodes.exit().transition().duration(dur).style('opacity', 0).remove();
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

  // Recompute the paths of edges touching a dragged node and update them in
  // place, so connections follow the node without a full relayout.
  function _rerouteIncidentEdges(id) {
    for (const e of scene.edges) {
      if (e.from !== id && e.to !== id) continue;
      const a = scene.byId.get(e.from);
      const b = scene.byId.get(e.to);
      if (a && b) e.path = _treeEdgePath(a, b);
    }
    edgeLayer
      .selectAll('path.edge')
      .filter((e) => e.from === id || e.to === id)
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

  return {
    render(payload) {
      scene = buildTreeScene(payload);
      highlight = { selected: null, search: new Set() };
      draw(false);
      fit();
    },
    update(payload) {
      const keep = highlight.selected;
      scene = buildTreeScene(payload);
      highlight.selected = scene.byId.has(keep) ? keep : null;
      draw(true);
    },
    fit,
    orderedNodes() {
      return scene.nodes.map((n) => ({ ...n }));
    },
    neighbors(id) {
      const parents = scene.edges.filter((e) => e.to === id).map((e) => scene.byId.get(e.from));
      const children = scene.edges
        .filter((e) => e.from === id)
        .map((e) => ({ node: scene.byId.get(e.to), slot: e.slot }));
      return { parents, children };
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
    exportPNG(filename = 'tree.png') {
      _exportSvgPng(svg.node(), scene, '.tree-root', filename);
    },
  };
}
