/* ==================== SVG Tree Renderer (Pretty LLDB) ===================== */
// Rendering and interaction primitives for the tree view. Trees carry an exact
// semantic geometry (left child on the left, right child on the right, with the
// correct gaps for missing children). Positions are computed here from the node
// relations using the same rule as the Python layout (in-order rank for binary
// trees, child-average for n-ary trees), so the full tree reproduces the honest
// server-side coordinates while a collapsed subtree can be re-tidied client-side
// without a generic layout engine. The module owns the canvas only; panel
// orchestration lives in tree_controller.js.

const TREE_GEOMETRY = {
  nodeHeight: 44,
  minNodeWidth: 54,
  charWidth: 9,
  padX: 20,
  marginX: 60,
  marginY: 60,
  duration: 400,
  // Mirrors _TREE_WEB_X_SPACING / _TREE_WEB_Y_SPACING in rendering/tree_layout.py
  // so a fully expanded tree lands on the same coordinates as the payload.
  xSpacing: 90,
  ySpacing: 125,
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

// Build the relational model used both for layout and for collapse/expand:
// ordered children (with slot), parent links, BFS depth, descendant counts, and
// whether the tree is binary (slots carry left/right).
function buildTreeModel(payload) {
  const childrenById = new Map();
  const parentById = new Map();
  for (const raw of payload.edges || []) {
    if (!childrenById.has(raw.from)) childrenById.set(raw.from, []);
    childrenById.get(raw.from).push({ id: raw.to, slot: raw.slot || 'child' });
    parentById.set(raw.to, raw.from);
  }
  const ids = (payload.nodes || []).map((n) => n.id);
  let root = ids.find((id) => !parentById.has(id));
  if (root == null) root = ids.length ? ids[0] : null;

  const isBinary = (payload.edges || []).some((e) => e.slot === 'left' || e.slot === 'right');

  const depthById = new Map();
  if (root != null) {
    const queue = [[root, 0]];
    for (let cursor = 0; cursor < queue.length; cursor += 1) {
      const [id, d] = queue[cursor];
      if (depthById.has(id)) continue;
      depthById.set(id, d);
      for (const child of childrenById.get(id) || []) queue.push([child.id, d + 1]);
    }
  }

  const descById = new Map();
  if (root != null) {
    const stack = [[root, false]];
    const entered = new Set();
    while (stack.length) {
      const [id, exiting] = stack.pop();
      if (exiting) {
        let total = 0;
        for (const child of childrenById.get(id) || []) {
          if (depthById.has(child.id)) total += 1 + (descById.get(child.id) || 0);
        }
        descById.set(id, total);
        continue;
      }
      if (entered.has(id)) continue;
      entered.add(id);
      stack.push([id, true]);
      const kids = childrenById.get(id) || [];
      for (let i = kids.length - 1; i >= 0; i -= 1) {
        if (depthById.has(kids[i].id)) stack.push([kids[i].id, false]);
      }
    }
  }

  return { childrenById, parentById, depthById, descById, root, isBinary };
}

// Ids reachable without passing through a collapsed node (collapsed nodes are
// themselves visible; their descendants are not).
function _visibleTreeIds(model, collapsed) {
  const visible = new Set();
  const stack = model.root == null ? [] : [[model.root, false]];
  const seen = new Set();
  while (stack.length) {
    const [id, hidden] = stack.pop();
    if (seen.has(id)) continue;
    seen.add(id);
    if (!hidden) visible.add(id);
    const childHidden = hidden || collapsed.has(id);
    const kids = model.childrenById.get(id) || [];
    for (let i = kids.length - 1; i >= 0; i -= 1) stack.push([kids[i].id, childHidden]);
  }
  return visible;
}

// Assign an x-index to every visible node, reproducing the server layout: binary
// trees use the in-order rank, n-ary trees place leaves sequentially and center
// parents over their children. A collapsed node is treated as a leaf.
function _assignTreeX(model, collapsed) {
  const xIndex = new Map();
  let counter = 0;
  const expanded = (id) => !collapsed.has(id);

  if (model.isBinary) {
    const stack = model.root == null ? [] : [[model.root, false]];
    const entered = new Set();
    while (stack.length) {
      const [id, visiting] = stack.pop();
      const kids = model.childrenById.get(id) || [];
      const left = kids.find((k) => k.slot === 'left');
      const right = kids.find((k) => k.slot === 'right');
      if (visiting || !expanded(id)) {
        xIndex.set(id, counter++);
        continue;
      }
      if (entered.has(id)) continue;
      entered.add(id);
      if (right) stack.push([right.id, false]);
      stack.push([id, true]);
      if (left) stack.push([left.id, false]);
    }
  } else {
    const stack = model.root == null ? [] : [[model.root, false]];
    const subtreeX = new Map();
    const entered = new Set();
    while (stack.length) {
      const [id, exiting] = stack.pop();
      const kids = model.childrenById.get(id) || [];
      if (exiting) {
        let sum = 0;
        let count = 0;
        for (const child of kids) {
          if (!subtreeX.has(child.id)) continue;
          sum += subtreeX.get(child.id);
          count += 1;
        }
        const mean = count ? sum / count : counter++;
        xIndex.set(id, mean);
        subtreeX.set(id, mean);
        continue;
      }
      if (!expanded(id) || kids.length === 0) {
        const value = counter++;
        xIndex.set(id, value);
        subtreeX.set(id, value);
        continue;
      }
      if (entered.has(id)) continue;
      entered.add(id);
      stack.push([id, true]);
      for (let i = kids.length - 1; i >= 0; i -= 1) stack.push([kids[i].id, false]);
    }
  }
  return xIndex;
}

// Compose model + collapse state into a drawable scene (visible nodes/edges with
// resolved geometry).
function buildTreeScene(payload, model, collapsed) {
  const G = TREE_GEOMETRY;
  const visible = _visibleTreeIds(model, collapsed);
  const xIndex = _assignTreeX(model, collapsed);

  const byId = new Map();
  const nodes = [];
  for (const raw of payload.nodes || []) {
    if (!visible.has(raw.id)) continue;
    const rawLabel = String(raw.label ?? raw.value ?? '');
    const labelInfo = makeSvgNodeLabel(rawLabel, { maxLines: 2, maxChars: 22 });
    const depth = model.depthById.get(raw.id) ?? 0;
    const node = {
      id: raw.id,
      label: labelInfo.text,
      labelLines: labelInfo.lines,
      labelStructured: labelInfo.structured,
      value: String(raw.value ?? raw.label ?? ''),
      address: String(raw.address ?? raw.id),
      order: raw.order ?? null,
      width: Math.max(G.minNodeWidth, labelInfo.longest * G.charWidth + G.padX),
      height: Math.max(G.nodeHeight, labelInfo.lines.length * 15 + 22),
      depth,
      hasChildren: (model.childrenById.get(raw.id) || []).length > 0,
      collapsed: collapsed.has(raw.id),
      hiddenCount: collapsed.has(raw.id) ? model.descById.get(raw.id) || 0 : 0,
      cx: G.marginX + (xIndex.get(raw.id) || 0) * G.xSpacing,
      cy: G.marginY + depth * G.ySpacing,
    };
    byId.set(node.id, node);
    nodes.push(node);
  }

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
  const onCollapseChange = options.onCollapseChange || (() => {});

  let payload = { nodes: [], edges: [] };
  let model = buildTreeModel(payload);
  const collapsed = new Set();
  // Positions of nodes the user has dragged, keyed by id. They survive live
  // refreshes (a debugger step re-tidies only the untouched nodes) until the
  // view is reopened or the layout is explicitly reset.
  const pinned = new Map();
  let scene = { nodes: [], edges: [], byId: new Map(), width: 0, height: 0 };
  let highlight = { selected: null, search: new Set(), neighbors: new Set() };

  const svg = d3
    .select(container)
    .append('svg')
    .attr('class', 'tree-svg')
    .attr('width', '100%')
    .attr('height', '100%');

  const defs = svg.append('defs');
  const defPrefix =
    typeof uniqueSvgDefPrefix === 'function' ? uniqueSvgDefPrefix('tree') : 'pretty-lldb-tree';
  const arrowId = `${defPrefix}-arrow`;
  const selectedArrowId = `${defPrefix}-arrow-selected`;
  let nodeGlossId = `${defPrefix}-node-gloss`;
  // Default and selected-color arrowheads sized in user space, so the head keeps
  // a constant size when the edge thickens on selection and matches the edge
  // color instead of staying grey.
  function _defArrow(id, color) {
    defs
      .append('marker')
      .attr('id', id)
      .attr('viewBox', '0 0 10 10')
      .attr('refX', 8.5)
      .attr('refY', 5)
      .attr('markerUnits', 'userSpaceOnUse')
      .attr('markerWidth', 9)
      .attr('markerHeight', 9)
      .attr('orient', 'auto-start-reverse')
      .append('path')
      .attr('d', 'M0,0 L10,5 L0,10 z')
      .attr('fill', color);
  }
  _defArrow(arrowId, C.edgeDefault);
  _defArrow(selectedArrowId, C.nodeSelectedBorder || C.purple);

  if (typeof installNodeGlossDef === 'function') nodeGlossId = installNodeGlossDef(defs, defPrefix);
  if (typeof installCanvasBackdrop === 'function') installCanvasBackdrop(svg, defs, defPrefix);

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
    if (highlight.neighbors.has(d.id)) return C.nodeHighlighted;
    return C.nodeDefault;
  }

  function _nodeStroke(d) {
    if (d.id === highlight.selected) return C.nodeSelectedBorder || C.purple;
    if (highlight.neighbors.has(d.id)) return C.nodeHighlightedBorder || C.orange;
    return C.nodeBorder;
  }

  // Ids of the nodes directly linked to `id` (parent and children), so selecting
  // a node lifts its immediate relations out of the background.
  function _neighborIds(id) {
    const set = new Set();
    if (id == null) return set;
    for (const e of scene.edges) {
      if (e.from === id) set.add(e.to);
      else if (e.to === id) set.add(e.from);
    }
    return set;
  }

  function _edgeSelected(d) {
    return !!highlight.selected && (d.from === highlight.selected || d.to === highlight.selected);
  }

  function _edgeColor(d) {
    return _edgeSelected(d) ? C.nodeSelectedBorder || C.purple : C.edgeDefault;
  }

  function _edgeWidth(d) {
    return _edgeSelected(d) ? 3 : 2;
  }

  function _edgeMarker(d) {
    return _edgeSelected(d) ? `url(#${selectedArrowId})` : `url(#${arrowId})`;
  }

  // Override the layout positions of dragged nodes with their pinned coordinates
  // and re-route the edges touching them, so a manual arrangement is preserved
  // across refreshes while everything else follows the deterministic layout.
  function _applyPins() {
    if (!pinned.size) return;
    for (const n of scene.nodes) {
      const p = pinned.get(n.id);
      if (p) {
        n.cx = p.cx;
        n.cy = p.cy;
      }
    }
    for (const e of scene.edges) {
      const a = scene.byId.get(e.from);
      const b = scene.byId.get(e.to);
      if (a && b) e.path = _treeEdgePath(a, b);
    }
  }

  function _rebuildScene() {
    const keepSelected = highlight.selected;
    scene = buildTreeScene(payload, model, collapsed);
    if (keepSelected != null && !scene.byId.has(keepSelected)) {
      highlight.selected = null;
    }
    highlight.neighbors = _neighborIds(highlight.selected);
    _applyPins();
  }

  function _toggleCollapse(id) {
    if (collapsed.has(id)) collapsed.delete(id);
    else collapsed.add(id);
    _rebuildScene();
    draw(true);
    onCollapseChange();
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
      .attr('stroke-linecap', 'round')
      .attr('d', (d) => d.path)
      .style('opacity', 0);
    edgeEnter
      .merge(edges)
      .attr('marker-end', (d) => _edgeMarker(d))
      .transition()
      .duration(dur)
      .style('opacity', 0.9)
      .attr('stroke-width', (d) => _edgeWidth(d))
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
      .attr('transform', (d) => `translate(${d.cx},${d.cy})`)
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

    // Visit-order badge pinned to the top-left corner of the node. It is a light
    // visual cue for the traversal sequence, kept out of the node label so the
    // box shows only the value. Base colors are presentation attributes so the
    // PNG export renders it; CSS overrides them in the themed live view.
    const badge = nodeEnter
      .append('g')
      .attr('class', 'order-badge')
      .attr('pointer-events', 'none');
    badge
      .append('circle')
      .attr('class', 'order-badge-bg')
      .attr('r', 11)
      .attr('fill', '#1a1b26')
      .attr('stroke', '#7aa2f7')
      .attr('stroke-width', 1.5);
    badge
      .append('text')
      .attr('class', 'order-badge-label')
      .attr('text-anchor', 'middle')
      .attr('dy', '0.32em')
      .attr('font-size', 10)
      .attr('font-weight', 700)
      .attr('fill', '#c0caf5');

    // Collapse/expand handle anchored to the bottom edge of the node.
    const toggle = nodeEnter
      .append('g')
      .attr('class', 'collapse-toggle')
      .style('cursor', 'pointer')
      .on('mousedown', (event) => event.stopPropagation())
      .on('click', (event, d) => {
        event.stopPropagation();
        _toggleCollapse(d.id);
      });
    // Base colors as presentation attributes so a standalone PNG export (which
    // carries no stylesheet) still renders the handle; CSS overrides them in the
    // live view for theming and hover/collapsed states.
    toggle
      .append('circle')
      .attr('class', 'collapse-toggle-bg')
      .attr('r', 9)
      .attr('fill', '#414868')
      .attr('stroke', '#565f89');
    toggle
      .append('text')
      .attr('class', 'collapse-toggle-label')
      .attr('text-anchor', 'middle')
      .attr('dy', '0.32em')
      .attr('font-size', 10)
      .attr('font-weight', 700)
      .attr('fill', '#c0caf5');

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

    nodeAll
      .select('g.order-badge')
      .attr('transform', (d) => `translate(${-d.width / 2},${-d.height / 2})`)
      .style('display', (d) => (d.order != null ? null : 'none'));
    nodeAll.select('text.order-badge-label').text((d) => (d.order != null ? d.order : ''));

    nodeAll
      .select('g.collapse-toggle')
      .attr('transform', (d) => `translate(0,${d.height / 2})`)
      .style('display', (d) => (d.hasChildren ? null : 'none'))
      .classed('is-collapsed', (d) => d.collapsed);
    nodeAll
      .select('text.collapse-toggle-label')
      .text((d) => (d.collapsed ? `+${d.hiddenCount}` : '–'));

    if (typeof makeNodeDraggable === 'function') {
      makeNodeDraggable(nodeAll, (d) => {
        pinned.set(d.id, { cx: d.cx, cy: d.cy });
        _rerouteIncidentEdges(d.id);
      });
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
    const allEdges = edgeLayer.selectAll('path.edge');
    allEdges.attr('marker-end', (d) => _edgeMarker(d));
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

  return {
    render(nextPayload) {
      payload = nextPayload || { nodes: [], edges: [] };
      model = buildTreeModel(payload);
      collapsed.clear();
      pinned.clear();
      highlight = { selected: null, search: new Set(), neighbors: new Set() };
      _rebuildScene();
      draw(false);
      fit();
    },
    update(nextPayload) {
      const keep = highlight.selected;
      payload = nextPayload || { nodes: [], edges: [] };
      model = buildTreeModel(payload);
      // Drop collapse and pin state for nodes that no longer exist after the
      // refresh, so stale ids do not linger across steps.
      for (const id of [...collapsed]) {
        if (!model.depthById.has(id)) collapsed.delete(id);
      }
      for (const id of [...pinned.keys()]) {
        if (!model.depthById.has(id)) pinned.delete(id);
      }
      highlight.selected = model.depthById.has(keep) ? keep : null;
      _rebuildScene();
      draw(true);
    },
    fit,
    zoomBy(factor) {
      svg.transition().duration(180).call(zoom.scaleBy, factor);
    },
    collapseAll() {
      for (const [id, kids] of model.childrenById) {
        if (kids.length) collapsed.add(id);
      }
      _rebuildScene();
      draw(true);
      onCollapseChange();
    },
    expandAll() {
      collapsed.clear();
      _rebuildScene();
      draw(true);
      onCollapseChange();
    },
    resetLayout() {
      pinned.clear();
      _rebuildScene();
      draw(true);
    },
    metrics() {
      const total = model.depthById.size;
      let maxDepth = 0;
      let leaves = 0;
      for (const id of model.depthById.keys()) {
        maxDepth = Math.max(maxDepth, model.depthById.get(id));
        if (!(model.childrenById.get(id) || []).length) leaves += 1;
      }
      const edges = total ? total - 1 : 0;
      const internal = total - leaves;
      return {
        nodes: total,
        edges,
        leaves,
        depth: total ? maxDepth + 1 : 0,
        collapsed: collapsed.size,
        avgBranching: internal ? edges / internal : 0,
      };
    },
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
    exportPNG(filename = 'tree.png') {
      _exportSvgPng(svg.node(), scene, '.tree-root', filename);
    },
  };
}
