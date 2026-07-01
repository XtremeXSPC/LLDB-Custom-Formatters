/* ================ List Visualizer Controller (Pretty LLDB) ================ */
// Orchestration layer for the SVG list view: it wires the side-panel controls
// to the renderer and keeps the inspection panels in sync. The renderer owns
// the canvas; this controller owns selection, search, animated traversal, and
// export. Shared scaffolding (search, panel toggles, traversal engine, standard
// controls) comes from common.js so all four views stay consistent.

function initListVisualizer(initialPayload) {
  const canvas = document.getElementById('canvas');
  const view = createListView(canvas, { onNodeClick: (node) => selectNode(node.id) });

  let payload = initialPayload;
  let selectedId = null;
  const traversal = createTraversalController(view, { itemsFn: () => view.orderedNodes() });

  view.render(payload);
  renderMetrics();

  // ----- Statistics ----- //
  function renderMetrics() {
    const m = typeof view.metrics === 'function' ? view.metrics() : null;
    if (!m) return;
    renderMetricsRows([
      ['Nodes', m.nodes],
      ['Links', m.links],
      ['Doubly Linked', m.doubly ? 'Yes' : 'No'],
      ['Circular', m.circular ? 'Yes' : 'No'],
    ]);
  }

  // ----- Selection + neighbor inspection ----- //
  function selectNode(id) {
    traversal.stop();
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
      createStatRow('Index', node.index) +
      createStatRowHtml('Address', createAddressChip(node.address));
    showPanel('node-info');
  }

  function renderNeighbors(id) {
    const box = document.getElementById('connected-nodes');
    const list = document.getElementById('connected-list');
    if (!box || !list) return;
    const { prev, next } = view.neighbors(id);
    let html = '';
    if (prev) {
      html += `<div class="rel-group-label">Previous</div>`;
      html += createNodeChip('↑', `${prev.value}`, createAddressChip(prev.address));
    }
    if (next) {
      if (html) html += `<div style="margin-top:8px"></div>`;
      html += `<div class="rel-group-label">Next</div>`;
      html += createNodeChip('↓', `${next.value}`, createAddressChip(next.address));
    }
    if (!html) html = `<em class="hint-text">No linked neighbors</em>`;
    list.innerHTML = html;
    box.style.display = 'block';
  }

  function clearSelection() {
    traversal.stop();
    selectedId = null;
    view.clearSelection();
    view.setSearch([]);
    const box = document.getElementById('search-input');
    if (box) box.value = '';
    setSearchCount(null);
    hidePanel('node-info');
    hidePanel('connected-nodes');
  }

  // ----- Search by node content ----- //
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

  // ----- Layout orientation ----- //
  function setOrientation(value) {
    view.setOrientation(value);
    const isVertical = value === 'vertical';
    document.getElementById('layout-horizontal-btn')?.classList.toggle('active', !isVertical);
    document.getElementById('layout-vertical-btn')?.classList.toggle('active', isVertical);
  }

  // ----- Control wiring ----- //
  installStandardControls(view, {
    pngName: 'list.png',
    jsonName: 'list-data.json',
    jsonData: () => ({ nodes: payload.nodes, edges: payload.edges, anchors: payload.anchors }),
    onClear: clearSelection,
    onSearch: search,
  });
  bindControl('layout-horizontal-btn', 'click', () => setOrientation('horizontal'));
  bindControl('layout-vertical-btn', 'click', () => setOrientation('vertical'));
  bindControl('btn-play', 'click', traversal.play);
  bindControl('btn-step', 'click', traversal.step);
  bindControl('btn-stop', 'click', traversal.stop);
  traversal.bindSpeed();

  // ----- Live updates from Python (post_message) ----- //
  registerLiveUpdates('list', (message) => {
    payload = message;
    view.update(message);
    renderMetrics();
    // Re-sync inspection panels against the refreshed snapshot.
    const stillExists = selectedId && view.orderedNodes().some((n) => n.id === selectedId);
    if (stillExists) {
      const node = view.orderedNodes().find((n) => n.id === selectedId);
      renderSelectedNode(node);
      renderNeighbors(selectedId);
    } else {
      selectedId = null;
      hidePanel('node-info');
      hidePanel('connected-nodes');
    }
    search(document.getElementById('search-input')?.value || '');
  });
}
