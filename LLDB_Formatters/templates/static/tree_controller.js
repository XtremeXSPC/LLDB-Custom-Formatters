/* ================ Tree Visualizer Controller (Pretty LLDB) ================ */
// Orchestration layer for the SVG tree view: wires the side-panel controls to
// the renderer and keeps the inspection panels in sync. The renderer owns the
// canvas (deterministic layout, drawing, highlight); this controller owns
// selection, parent/child inspection, search, export, and live refresh.

function initTreeVisualizer(initialPayload) {
  const canvas = document.getElementById('canvas');
  const view = createTreeView(canvas, {
    onNodeClick: (node) => selectNode(node.id),
    onCollapseChange: () => renderMetrics(),
  });

  let payload = initialPayload;
  let selectedId = null;

  view.render(payload);
  renderMetrics();

  function renderMetrics() {
    const el = document.getElementById('metrics');
    if (!el || typeof view.metrics !== 'function') return;
    const m = view.metrics();
    el.innerHTML =
      createStatRow('Nodes', m.nodes) +
      createStatRow('Edges', m.edges) +
      createStatRow('Height', m.depth) +
      createStatRow('Leaf Nodes', m.leaves) +
      createStatRow('Collapsed', m.collapsed) +
      createStatRow('Avg Branching', m.avgBranching.toFixed(2));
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
    const { parents, children } = view.neighbors(id);
    let html = '';
    for (const parent of parents) {
      if (!parent) continue;
      html += `<div class="rel-group-label">Parent</div>`;
      html += createNodeChip('↑', `${parent.value}`, createAddressChip(parent.address));
    }
    for (const child of children) {
      if (!child.node) continue;
      const slot = child.slot && child.slot !== 'child' ? ` (${child.slot})` : '';
      html += `<div class="rel-group-label">Child${slot}</div>`;
      html += createNodeChip('↓', `${child.node.value}`, createAddressChip(child.node.address));
    }
    if (!html) html = `<em class="hint-text">No linked nodes</em>`;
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
  bind('btn-collapse-all', 'click', () => view.collapseAll());
  bind('btn-expand-all', 'click', () => view.expandAll());
  bind('btn-png', 'click', () => view.exportPNG('tree.png'));
  bind('btn-json', 'click', () =>
    exportJSON({ nodes: payload.nodes, edges: payload.edges }, 'tree-data.json')
  );
  bind('search-input', 'input', (event) => search(event.target.value));

  registerLiveUpdates('tree', (message) => {
    payload = message;
    view.update(message);
    renderMetrics();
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
