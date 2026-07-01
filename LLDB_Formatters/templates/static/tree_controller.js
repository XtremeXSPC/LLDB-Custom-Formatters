/* ================ Tree Visualizer Controller (Pretty LLDB) ================ */
// Orchestration layer for the SVG tree view: wires the side-panel controls to
// the renderer and keeps the inspection panels in sync. The renderer owns the
// canvas (deterministic layout, drawing, highlight); this controller owns
// selection, parent/child inspection, search, export, and live refresh. Shared
// scaffolding comes from common.js so all four views stay consistent.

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
    if (typeof view.metrics !== 'function') return;
    const m = view.metrics();
    renderMetricsRows([
      ['Nodes', m.nodes],
      ['Edges', m.edges],
      ['Height', m.depth],
      ['Leaf Nodes', m.leaves],
      ['Collapsed', m.collapsed],
      ['Avg Branching', m.avgBranching.toFixed(2)],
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
    pngName: 'tree.png',
    jsonName: 'tree-data.json',
    jsonData: () => ({ nodes: payload.nodes, edges: payload.edges }),
    onClear: clearSelection,
    onSearch: search,
  });
  bindControl('btn-collapse-all', 'click', () => view.collapseAll());
  bindControl('btn-expand-all', 'click', () => view.expandAll());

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
      hidePanel('node-info');
      hidePanel('connected-nodes');
    }
    search(document.getElementById('search-input')?.value || '');
  });
}
