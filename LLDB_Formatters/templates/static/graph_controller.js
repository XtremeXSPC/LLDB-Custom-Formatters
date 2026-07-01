/* =============== Graph Visualizer Controller (Pretty LLDB) ================ */
// Orchestration layer for the SVG graph view: wires the side-panel controls to
// the ELK-backed renderer and keeps the inspection panels in sync. The renderer
// owns the canvas (ELK layout, drawing, highlight); this controller owns
// selection, neighbor inspection, search, export, and live refresh. Rendering
// is asynchronous because ELK computes the layout off the synchronous path.
// Shared scaffolding comes from common.js so all four views stay consistent.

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
    const nodeCount = (payload.nodes || []).length;
    const edgeCount = (payload.edges || []).length;
    const avgDegree = nodeCount ? (2 * edgeCount) / nodeCount : 0;
    renderMetricsRows([
      ['Nodes', nodeCount],
      ['Edges', edgeCount],
      ['Type', payload.directed !== false ? 'directed' : 'undirected'],
      ['Avg Degree', avgDegree.toFixed(2)],
    ]);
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
    showPanel('node-info');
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
    const box = document.getElementById('search-input');
    if (box) box.value = '';
    setSearchCount(null);
    hidePanel('node-info');
    hidePanel('connected-nodes');
  }

  function search(query) {
    const matches = runValueSearch(view.orderedNodes(), query);
    if (matches === null) {
      view.setSearch([]);
      setSearchCount(null);
      return;
    }
    view.setSearch(matches.map((n) => n.id));
    setSearchCount(matches.length);
  }

  // ----- Control wiring ----- //
  installStandardControls(view, {
    pngName: 'graph.png',
    jsonName: 'graph-data.json',
    jsonData: () => ({ nodes: payload.nodes, edges: payload.edges }),
    onClear: clearSelection,
    onSearch: search,
  });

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
      hidePanel('node-info');
      hidePanel('connected-nodes');
    }
    search(document.getElementById('search-input')?.value || '');
  });
}
