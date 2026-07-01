/* =============== Graph Visualizer Controller (Pretty LLDB) ================ */
// Orchestration layer for the SVG graph view: wires the side-panel controls to
// the ELK-backed renderer and keeps the inspection panels in sync. The renderer
// owns the canvas (ELK layout, drawing, highlight); this controller owns
// selection, neighbor inspection, search, export, and live refresh. Rendering
// is asynchronous because ELK computes the layout off the synchronous path.

function initGraphVisualizer(initialPayload) {
  const canvas = document.getElementById('canvas');
  const view = createGraphView(canvas, {
    directed: initialPayload.directed !== false,
    onNodeClick: (node) => selectNode(node.id),
  });

  let payload = initialPayload;
  let selectedId = null;

  view.render(payload);
  renderMetrics();

  function renderMetrics() {
    const el = document.getElementById('metrics');
    if (!el) return;
    const nodeCount = (payload.nodes || []).length;
    const edgeCount = (payload.edges || []).length;
    const avgDegree = nodeCount ? (2 * edgeCount) / nodeCount : 0;
    el.innerHTML =
      createStatRow('Nodes', nodeCount) +
      createStatRow('Edges', edgeCount) +
      createStatRow('Type', payload.directed !== false ? 'directed' : 'undirected') +
      createStatRow('Avg Degree', avgDegree.toFixed(2));
  }

  function selectNode(id) {
    const node = view.orderedNodes().find((n) => n.id === id);
    if (!node) return;
    selectedId = id;
    view.select(id);
    renderSelectedNode(node);
    renderNeighbors(id);
  }

  function renderSelectedNode(node) {
    const details = document.getElementById('node-details');
    if (!details) return;
    details.innerHTML =
      createStatRow('Value', node.value) +
      createStatRowHtml('Address', createAddressChip(node.address));
    document.getElementById('node-info').style.display = 'block';
  }

  function renderNeighbors(id) {
    const box = document.getElementById('connected-nodes');
    const list = document.getElementById('connected-list');
    if (!box || !list) return;
    const { out, incoming } = view.neighbors(id);
    let html = '';
    for (const node of out) {
      if (!node) continue;
      html += `<div class="rel-group-label">Outgoing</div>`;
      html += createNodeChip('→', `${node.value}`, createAddressChip(node.address));
    }
    for (const node of incoming) {
      if (!node) continue;
      html += `<div class="rel-group-label">Incoming</div>`;
      html += createNodeChip('←', `${node.value}`, createAddressChip(node.address));
    }
    if (!html) html = `<em class="hint-text">No adjacent nodes</em>`;
    list.innerHTML = html;
    box.style.display = 'block';
  }

  function clearSelection() {
    selectedId = null;
    view.clearSelection();
    view.setSearch([]);
    const search = document.getElementById('search-input');
    if (search) search.value = '';
    updateSearchCount(null);
    hide('node-info');
    hide('connected-nodes');
  }

  function search(query) {
    const q = (query || '').trim().toLowerCase();
    if (!q) {
      view.setSearch([]);
      updateSearchCount(null);
      return;
    }
    const matches = view
      .orderedNodes()
      .filter((n) => n.value.toLowerCase().includes(q) || n.label.toLowerCase().includes(q));
    view.setSearch(matches.map((n) => n.id));
    updateSearchCount(matches.length);
  }

  function updateSearchCount(count) {
    const el = document.getElementById('search-count');
    if (el) el.textContent = count === null ? '' : `${count} match${count === 1 ? '' : 'es'}`;
  }

  function hide(id) {
    const el = document.getElementById(id);
    if (el) el.style.display = 'none';
  }

  function bind(id, event, handler) {
    const el = document.getElementById(id);
    if (el) el.addEventListener(event, handler);
  }

  bind('btn-center', 'click', () => view.fit());
  bind('btn-clear', 'click', clearSelection);
  bind('btn-zoom-in', 'click', () => view.zoomBy(1.25));
  bind('btn-zoom-out', 'click', () => view.zoomBy(0.8));
  bind('btn-zoom-reset', 'click', () => view.fit());
  bind('btn-reset-layout', 'click', () => view.resetLayout());
  bind('btn-png', 'click', () => view.exportPNG('graph.png'));
  bind('btn-json', 'click', () =>
    exportJSON({ nodes: payload.nodes, edges: payload.edges }, 'graph-data.json')
  );
  bind('search-input', 'input', (event) => search(event.target.value));

  registerLiveUpdates('graph', async (message) => {
    payload = message;
    renderMetrics();
    view.setDirected(message.directed !== false);
    // ELK layout is asynchronous, so wait for it before re-syncing the panels
    // against the refreshed scene; otherwise the inspection reads the old nodes.
    await view.update(message);
    const stillExists = selectedId && view.orderedNodes().some((n) => n.id === selectedId);
    if (stillExists) {
      renderSelectedNode(view.orderedNodes().find((n) => n.id === selectedId));
      renderNeighbors(selectedId);
    } else {
      selectedId = null;
      hide('node-info');
      hide('connected-nodes');
    }
    search(document.getElementById('search-input')?.value || '');
  });
}
