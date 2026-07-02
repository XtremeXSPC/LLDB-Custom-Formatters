/* ================= SVG Linked-List Renderer (Pretty LLDB) ================= */
// Rendering and interaction primitives for the list view. This module owns the
// canvas only: layout, drawing, highlight state, and export. Higher-level
// orchestration (selection wiring, search, animated traversal, panel updates)
// lives in list_controller.js, so the renderer stays a reusable component.
//
// The `buildListScene` adapter turns a payload into a positioned scene. Lists
// are intrinsically linear, so layout is deterministic here; ELK is reserved
// for views whose layout is non-trivial (trees, graphs, hash tables).

// Distinct hue for the "logical wrap" back-edge of a semantically circular list
// (one with no physical tail->head pointer). Kept apart from the red physical
// cycle color so the two cases never read as the same thing.
const LIST_SEMANTIC_CYCLE_COLOR = '#7dcfff';

const LIST_GEOMETRY = {
  nodeWidth: 132,
  nodeHeight: 52,
  sideCell: 26,
  gapX: 80,
  gapY: 60,
  marginX: 110,
  marginY: 160,
  anchorRise: 72,
  duration: 420,
};

function _listColors() {
  return typeof colorPalette !== 'undefined'
    ? colorPalette
    : {
        nodeDefault: '#7aa2f7',
        nodeBorder: '#565f89',
        nodeSelected: '#bb9af7',
        nodeSelectedBorder: '#9d7cd8',
        nodeHighlighted: '#e0af68',
        nodeAnimated: '#9ece6a',
        nodeSearchResult: '#f7768e',
        edgeDefault: '#565f89',
        purple: '#bb9af7',
        red: '#f7768e',
        orange: '#e0af68',
        green: '#9ece6a',
        textDefault: '#fff',
      };
}

function _ports(G, n) {
  return {
    left: { x: n.x, y: n.y + G.nodeHeight / 2 },
    right: { x: n.x + G.nodeWidth, y: n.y + G.nodeHeight / 2 },
    top: { x: n.x + G.nodeWidth / 2, y: n.y },
    bottom: { x: n.x + G.nodeWidth / 2, y: n.y + G.nodeHeight },
  };
}

function buildListScene(payload, orientation = 'horizontal') {
  const G = LIST_GEOMETRY;
  const vertical = orientation === 'vertical';
  const isDoubly = !!payload.isDoublyLinked;
  const ordered = (payload.nodes || []).slice().sort((a, b) => (a.index ?? 0) - (b.index ?? 0));

  const byId = new Map();
  const nodes = ordered.map((raw, i) => {
    const rawLabel = String(raw.label ?? raw.value ?? '');
    const labelInfo = makeSvgNodeLabel(rawLabel, { maxLines: 2, maxChars: 15 });
    const node = {
      id: raw.id,
      label: labelInfo.text,
      labelLines: labelInfo.lines,
      labelStructured: labelInfo.structured,
      value: String(raw.value ?? raw.label ?? ''),
      address: String(raw.address ?? raw.id),
      x: vertical ? G.marginX : G.marginX + i * (G.nodeWidth + G.gapX),
      y: vertical ? G.marginY + i * (G.nodeHeight + G.gapY) : G.marginY,
      index: i,
      doubly: isDoubly,
      nextId: null,
      prevId: null,
    };
    byId.set(node.id, node);
    return node;
  });

  const edges = [];
  for (const raw of payload.edges || []) {
    const a = byId.get(raw.from);
    const b = byId.get(raw.to);
    if (!a || !b) continue;
    const kind = raw.kind || 'next';
    if (kind === 'next' || kind === 'cycle') a.nextId = b.id;
    if (kind === 'prev') a.prevId = b.id;
    edges.push({
      id: `${raw.from}|${raw.to}|${kind}`,
      from: a.id,
      to: b.id,
      kind,
      path: _edgePath(G, a, b, kind, vertical),
    });
  }

  const anchors = [];
  for (const raw of payload.anchors || []) {
    const target = byId.get(raw.to);
    if (!target) continue;
    // The anchor sits above (horizontal) or to the left (vertical) of its node;
    // the link path is precomputed in the anchor's local frame so drawing stays
    // orientation-agnostic.
    const pos = vertical
      ? { x: target.x - G.anchorRise, y: target.y + G.nodeHeight / 2 }
      : { x: target.x + G.nodeWidth / 2, y: target.y - G.anchorRise };
    const start = vertical ? { x: 28, y: 0 } : { x: 0, y: 13 };
    const end = vertical ? { x: target.x - pos.x, y: 0 } : { x: 0, y: target.y - pos.y };
    const linkPath = vertical
      ? `M${start.x},${start.y} C${(start.x + end.x) / 2},${start.y} ${(start.x + end.x) / 2},${end.y} ${end.x},${end.y}`
      : `M${start.x},${start.y} C${start.x},${(start.y + end.y) / 2} ${end.x},${(start.y + end.y) / 2} ${end.x},${end.y}`;
    anchors.push({
      id: `anchor:${raw.label}`,
      label: raw.label,
      x: pos.x,
      y: pos.y,
      target,
      linkPath,
    });
  }

  const width = vertical
    ? G.marginX * 2 + G.nodeWidth + 100
    : G.marginX * 2 + nodes.length * (G.nodeWidth + G.gapX);
  const height = vertical
    ? G.marginY * 2 + nodes.length * (G.nodeHeight + G.gapY)
    : G.marginY + G.nodeHeight + G.marginY;
  return { nodes, edges, anchors, byId, width, height, vertical };
}

function _edgePath(G, a, b, kind, vertical) {
  const pa = _ports(G, a);
  const pb = _ports(G, b);
  if (kind === 'prev') {
    if (vertical) {
      const p1 = pa.right;
      const p2 = pb.right;
      const bulge = 54;
      return `M${p1.x},${p1.y} C${p1.x + bulge},${p1.y} ${p2.x + bulge},${p2.y} ${p2.x},${p2.y}`;
    }
    const p1 = pa.left;
    const p2 = pb.right;
    const dip = 48;
    return `M${p1.x},${p1.y} C${p1.x - 36},${p1.y + dip} ${p2.x + 36},${p2.y + dip} ${p2.x},${p2.y}`;
  }
  if (kind === 'cycle' || kind === 'cycle_semantic') {
    if (vertical) {
      // Route the wrap arc down the right-hand side: the head anchor already
      // occupies the left in vertical layout, so a left-side loop would collide
      // with it. Both ends attach to the nodes' right ports and bulge outward.
      const p1 = pa.right;
      const p2 = pb.right;
      const bulge = 90;
      return `M${p1.x},${p1.y} C${p1.x + bulge},${p1.y} ${p2.x + bulge},${p2.y} ${p2.x},${p2.y}`;
    }
    const p1 = pa.right;
    const p2 = pb.left;
    const rise = 96;
    return `M${p1.x},${p1.y} C${p1.x + 72},${a.y - rise} ${p2.x - 72},${b.y - rise} ${p2.x},${p2.y}`;
  }
  if (vertical) {
    const p1 = pa.bottom;
    const p2 = pb.top;
    const dy = Math.max(24, (p2.y - p1.y) / 2);
    return `M${p1.x},${p1.y} C${p1.x},${p1.y + dy} ${p2.x},${p2.y - dy} ${p2.x},${p2.y}`;
  }
  const p1 = pa.right;
  const p2 = pb.left;
  return `M${p1.x},${p1.y} C${p1.x + 34},${p1.y} ${p2.x - 34},${p2.y} ${p2.x},${p2.y}`;
}

function createListView(container, options = {}) {
  const G = LIST_GEOMETRY;
  const C = _listColors();
  const onNodeClick = options.onNodeClick || (() => {});

  let scene = { nodes: [], edges: [], anchors: [], byId: new Map(), width: 0, height: 0 };
  // highlight = { selected, prevId, nextId, current, search:Set } applied on draw.
  let highlight = { selected: null, prevId: null, nextId: null, current: null, search: new Set() };
  let orientation = 'horizontal';
  let lastPayload = { nodes: [], edges: [], anchors: [] };

  const svg = d3
    .select(container)
    .append('svg')
    .attr('class', 'list-svg')
    .attr('width', '100%')
    .attr('height', '100%');

  const defs = svg.append('defs');
  for (const [name, color] of [
    ['arrow-next', C.edgeDefault],
    ['arrow-prev', C.purple],
    ['arrow-cycle', C.red],
    ['arrow-cycle_semantic', LIST_SEMANTIC_CYCLE_COLOR],
    ['arrow-sel', C.nodeSelectedBorder || C.purple],
  ]) {
    defs
      .append('marker')
      .attr('id', name)
      .attr('viewBox', '0 0 10 10')
      .attr('refX', 9)
      .attr('refY', 5)
      .attr('markerWidth', 7)
      .attr('markerHeight', 7)
      .attr('orient', 'auto-start-reverse')
      .append('path')
      .attr('d', 'M0,0 L10,5 L0,10 z')
      .attr('fill', color);
  }

  // Shared scene chrome (dot-grid backdrop + node gloss), matching the tree and
  // graph views so all four canvases read as one product.
  const defPrefix =
    typeof uniqueSvgDefPrefix === 'function' ? uniqueSvgDefPrefix('list') : 'pretty-lldb-list';
  let nodeGlossId = `${defPrefix}-node-gloss`;
  if (typeof installNodeGlossDef === 'function') nodeGlossId = installNodeGlossDef(defs, defPrefix);
  if (typeof installCanvasBackdrop === 'function') installCanvasBackdrop(svg, defs, defPrefix);

  const root = svg.append('g').attr('class', 'list-root');
  const edgeLayer = root.append('g').attr('class', 'edge-layer');
  const anchorLayer = root.append('g').attr('class', 'anchor-layer');
  const nodeLayer = root.append('g').attr('class', 'node-layer');

  const zoom = d3
    .zoom()
    .scaleExtent([0.2, 2.5])
    .on('zoom', (event) => root.attr('transform', event.transform));
  svg.call(zoom);

  function _nodeFill(d) {
    if (d.id === highlight.selected) return C.nodeSelected;
    if (d.id === highlight.current) return C.nodeAnimated;
    if (highlight.search.has(d.id)) return C.nodeSearchResult;
    if (d.id === highlight.prevId || d.id === highlight.nextId) return C.nodeHighlighted;
    return C.nodeDefault;
  }

  function _nodeStroke(d) {
    if (d.id === highlight.selected) return C.nodeSelectedBorder || C.purple;
    return C.nodeBorder;
  }

  function _edgeColor(d) {
    const incidentToSelected =
      highlight.selected && (d.from === highlight.selected || d.to === highlight.selected);
    if (incidentToSelected) return C.nodeSelectedBorder || C.purple;
    if (d.kind === 'prev') return C.purple;
    if (d.kind === 'cycle') return C.red;
    if (d.kind === 'cycle_semantic') return LIST_SEMANTIC_CYCLE_COLOR;
    return C.edgeDefault;
  }

  function draw(animate) {
    const dur = animate ? G.duration : 0;

    const edges = edgeLayer.selectAll('path.edge').data(scene.edges, (d) => d.id);
    edges.exit().transition().duration(dur).style('opacity', 0).remove();
    const edgeEnter = edges
      .enter()
      .append('path')
      .attr('class', (d) => `edge edge-${d.kind}`)
      .attr('fill', 'none')
      .attr('d', (d) => d.path)
      .style('opacity', 0);
    edgeEnter
      .merge(edges)
      .attr('stroke-width', (d) => (d.kind === 'cycle' ? 2.5 : 2))
      .attr('stroke-dasharray', (d) =>
        d.kind === 'prev' ? '6 4' : d.kind === 'cycle_semantic' ? '3 5' : null
      )
      .attr('marker-end', (d) => `url(#arrow-${d.kind})`)
      .transition()
      .duration(dur)
      .style('opacity', 0.95)
      .attr('stroke', (d) => _edgeColor(d))
      .attr('d', (d) => d.path);

    const anchors = anchorLayer.selectAll('g.anchor').data(scene.anchors, (d) => d.id);
    anchors.exit().transition().duration(dur).style('opacity', 0).remove();
    const anchorEnter = anchors.enter().append('g').attr('class', 'anchor').style('opacity', 0);
    anchorEnter
      .append('rect')
      .attr('width', 56)
      .attr('height', 26)
      .attr('x', -28)
      .attr('y', -13)
      .attr('rx', 6)
      .attr('fill', C.orange);
    anchorEnter
      .append('text')
      .attr('text-anchor', 'middle')
      .attr('dy', '0.34em')
      .attr('font-size', 12)
      .attr('font-weight', 700)
      .attr('fill', '#1a1b26')
      .text((d) => d.label);
    anchorEnter
      .append('path')
      .attr('class', 'anchor-link')
      .attr('fill', 'none')
      .attr('stroke', C.orange)
      .attr('stroke-width', 2)
      .attr('marker-end', 'url(#arrow-cycle)');
    const anchorAll = anchorEnter.merge(anchors);
    anchorAll
      .transition()
      .duration(dur)
      .style('opacity', 1)
      .attr('transform', (d) => `translate(${d.x},${d.y})`);
    anchorAll
      .select('path.anchor-link')
      .transition()
      .duration(dur)
      .attr('d', (d) => d.linkPath);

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
      .attr('width', G.nodeWidth)
      .attr('height', G.nodeHeight)
      .attr('rx', 7)
      .attr('stroke-width', 2)
      .attr('filter', 'drop-shadow(3px 4px 6px rgba(0,0,0,0.35))');
    // Gloss overlay: a fixed top-highlight sheen painted over the (recolored)
    // box fill, giving nodes subtle depth without touching the state color.
    nodeEnter
      .append('rect')
      .attr('class', 'node-gloss')
      .attr('width', G.nodeWidth)
      .attr('height', G.nodeHeight)
      .attr('rx', 7)
      .attr('fill', `url(#${nodeGlossId})`)
      .attr('pointer-events', 'none');
    nodeEnter
      .append('line')
      .attr('class', 'cell-left')
      .attr('y1', 0)
      .attr('y2', G.nodeHeight)
      .attr('stroke', C.nodeBorder)
      .attr('stroke-width', 1);
    nodeEnter
      .append('line')
      .attr('class', 'cell-right')
      .attr('y1', 0)
      .attr('y2', G.nodeHeight)
      .attr('stroke', C.nodeBorder)
      .attr('stroke-width', 1);
    nodeEnter
      .append('text')
      .attr('class', 'node-value')
      .attr('text-anchor', 'middle')
      .attr('dy', '0.34em')
      .attr('font-size', 15)
      .attr('fill', C.textDefault);
    nodeEnter.append('title');

    const nodeAll = nodeEnter.merge(nodes);
    nodeAll
      .transition()
      .duration(dur)
      .style('opacity', 1)
      .attr('transform', (d) => `translate(${d.x},${d.y})`);
    nodeAll
      .select('line.cell-left')
      .attr('x1', G.sideCell)
      .attr('x2', G.sideCell)
      .attr('opacity', (d) => (d.doubly ? 0.7 : 0));
    nodeAll
      .select('line.cell-right')
      .attr('x1', G.nodeWidth - G.sideCell)
      .attr('x2', G.nodeWidth - G.sideCell)
      .attr('opacity', 0.7);
    nodeAll
      .select('text.node-value')
      .attr('x', (d) => (d.doubly ? G.nodeWidth / 2 : (G.nodeWidth - G.sideCell) / 2))
      .attr('y', G.nodeHeight / 2)
      .attr('font-size', (d) => (d.labelStructured ? 13 : 15))
      .call(applySvgMultilineLabel, {
        x: (d) => (d.doubly ? G.nodeWidth / 2 : (G.nodeWidth - G.sideCell) / 2),
        y: G.nodeHeight / 2,
        lineHeight: 15,
      });
    nodeAll
      .select('title')
      .text((d) => `value: ${d.value}\naddress: ${d.address}\nindex: ${d.index}`);
    applyColors();
  }

  function applyColors() {
    // Use a named transition ('recolor') so it never cancels the default,
    // unnamed geometry transition started in draw(). On an orientation toggle
    // the edge `d` is animated by that default transition on the same
    // path.edge elements; a second default transition here would interrupt it
    // and freeze edges at their previous (e.g. horizontal) geometry.
    nodeLayer
      .selectAll('g.node')
      .select('rect.node-box')
      .transition('recolor')
      .duration(180)
      .attr('fill', (d) => _nodeFill(d))
      .attr('stroke', (d) => _nodeStroke(d));
    edgeLayer
      .selectAll('path.edge')
      .transition('recolor')
      .duration(180)
      .attr('stroke', (d) => _edgeColor(d));
  }

  function fit() {
    const node = svg.node();
    if (!node) return;
    const w = node.clientWidth || scene.width;
    const h = node.clientHeight || scene.height;
    const scale = Math.min(
      1.4,
      (w - 40) / Math.max(1, scene.width),
      (h - 40) / Math.max(1, scene.height)
    );
    const tx = (w - scene.width * scale) / 2;
    const ty = (h - scene.height * scale) / 2;
    svg
      .transition()
      .duration(G.duration)
      .call(zoom.transform, d3.zoomIdentity.translate(tx, Math.max(24, ty)).scale(scale));
  }

  return {
    render(payload) {
      lastPayload = payload;
      scene = buildListScene(payload, orientation);
      highlight = { selected: null, prevId: null, nextId: null, current: null, search: new Set() };
      draw(false);
      fit();
    },
    update(payload) {
      lastPayload = payload;
      const keep = highlight.selected;
      scene = buildListScene(payload, orientation);
      // Preserve selection across a live refresh when the node still exists.
      highlight.selected = scene.byId.has(keep) ? keep : null;
      highlight.current = null;
      _recomputeNeighbors();
      draw(true);
    },
    setOrientation(value) {
      const next = value === 'vertical' ? 'vertical' : 'horizontal';
      if (next === orientation) return;
      orientation = next;
      scene = buildListScene(lastPayload, orientation);
      _recomputeNeighbors();
      draw(true);
      fit();
    },
    orientation() {
      return orientation;
    },
    fit,
    zoomBy(factor) {
      svg.transition().duration(180).call(zoom.scaleBy, factor);
    },
    metrics() {
      const cyclic = scene.edges.some((e) => e.kind === 'cycle');
      return {
        nodes: scene.nodes.length,
        links: scene.edges.length,
        doubly: !!lastPayload.isDoublyLinked,
        circular: !!lastPayload.isCircular || cyclic,
      };
    },
    orderedNodes() {
      return scene.nodes.map((n) => ({ ...n }));
    },
    neighbors(id) {
      const node = scene.byId.get(id);
      if (!node) return { prev: null, next: null };
      return {
        prev: node.prevId ? scene.byId.get(node.prevId) || null : null,
        next: node.nextId ? scene.byId.get(node.nextId) || null : null,
      };
    },
    select(id) {
      highlight.selected = id;
      _recomputeNeighbors();
      applyColors();
    },
    clearSelection() {
      highlight = { ...highlight, selected: null, prevId: null, nextId: null };
      applyColors();
    },
    setSearch(ids) {
      highlight.search = new Set(ids || []);
      applyColors();
    },
    setCurrent(id) {
      highlight.current = id;
      applyColors();
    },
    exportPNG(filename = 'list.png') {
      _exportPng(svg.node(), scene, filename);
    },
  };

  function _recomputeNeighbors() {
    if (!highlight.selected) {
      highlight.prevId = null;
      highlight.nextId = null;
      return;
    }
    const node = scene.byId.get(highlight.selected);
    highlight.prevId = node ? node.prevId : null;
    highlight.nextId = node ? node.nextId : null;
  }
}

function _exportPng(svgNode, scene, filename) {
  try {
    const clone = svgNode.cloneNode(true);
    clone.setAttribute('width', scene.width);
    clone.setAttribute('height', scene.height);
    clone.querySelector('.list-root')?.removeAttribute('transform');
    const xml = new XMLSerializer().serializeToString(clone);
    const blob = new Blob([xml], { type: 'image/svg+xml;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const image = new Image();
    image.onload = () => {
      const canvas = document.createElement('canvas');
      canvas.width = scene.width;
      canvas.height = scene.height;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#1a1b26';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(image, 0, 0);
      URL.revokeObjectURL(url);
      const link = document.createElement('a');
      link.download = filename;
      link.href = canvas.toDataURL('image/png');
      link.click();
    };
    image.src = url;
  } catch (error) {
    console.error('PNG export failed:', error);
  }
}
