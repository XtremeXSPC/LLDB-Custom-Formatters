/* ============== Sequence Visualizer Controller (Pretty LLDB) ============== */
// Orchestration layer for the SVG grid view: wires the side-panel controls to
// the renderer and keeps the inspection panels in sync. The renderer owns the
// canvas; this controller owns selection, search, animated traversal, and
// export. Shared scaffolding (search, panel toggles, traversal engine, standard
// controls) comes from common.js, mirroring list_controller.js.

function initSequenceVisualizer(initialPayload) {
  const canvas = document.getElementById('canvas');
  const view = createSequenceView(canvas, { onCellClick: (cell) => selectCell(cell.id) });

  let payload = initialPayload;
  let selectedId = null;
  const traversal = createTraversalController(view, { itemsFn: () => view.orderedCells() });

  view.render(payload);
  renderMetrics();

  // ----- Statistics ----- //
  function renderMetrics() {
    const m = typeof view.metrics === 'function' ? view.metrics() : null;
    if (!m) return;
    const loadPct = `${Math.round(m.load * 100)}%`;
    renderMetricsRows([
      ['Size', m.size],
      ['Capacity', m.capacity],
      ['Load', loadPct],
    ]);
  }

  // ----- Selection + neighbor inspection ----- //
  function selectCell(id) {
    traversal.stop();
    const cell = view.orderedCells().find((c) => c.id === id);
    if (!cell) return;
    selectedId = id;
    view.select(id);
    renderSelectedCell(cell);
    renderNeighbors(id);
  }

  function renderSelectedCell(cell) {
    const details = document.getElementById('node-details');
    if (!details) return;
    details.innerHTML =
      createStatRow('Index', cell.index) +
      createStatRow('Value', cell.value) +
      createStatRowHtml('Address', createAddressChip(cell.address));
    showPanel('node-info');
  }

  function renderNeighbors(id) {
    const box = document.getElementById('connected-nodes');
    const list = document.getElementById('connected-list');
    if (!box || !list) return;
    const { prev, next } = view.neighbors(id);
    let html = '';
    if (prev) {
      html += `<div class="rel-group-label">Previous (index ${prev.index})</div>`;
      html += createNodeChip('←', `${prev.value}`, createAddressChip(prev.address));
    }
    if (next) {
      if (html) html += `<div style="margin-top:8px"></div>`;
      html += `<div class="rel-group-label">Next (index ${next.index})</div>`;
      html += createNodeChip('→', `${next.value}`, createAddressChip(next.address));
    }
    if (!html) html = `<em class="hint-text">No adjacent elements</em>`;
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

  // ----- Search by element value ----- //
  function search(query) {
    const matches = runValueSearch(view.orderedCells(), query, ['value']);
    if (matches === null) {
      view.setSearch([]);
      setSearchCount(null);
      return;
    }
    view.setSearch(matches.map((c) => c.id));
    setSearchCount(matches.length);
  }

  // ----- Control wiring ----- //
  installStandardControls(view, {
    pngName: 'sequence.png',
    jsonName: 'sequence-data.json',
    jsonData: () => ({ cells: payload.cells, markers: payload.markers }),
    onClear: clearSelection,
    onSearch: search,
  });
  bindControl('btn-play', 'click', traversal.play);
  bindControl('btn-step', 'click', traversal.step);
  bindControl('btn-stop', 'click', traversal.stop);
  traversal.bindSpeed();

  // ----- Live updates from Python (post_message) ----- //
  registerLiveUpdates('sequence', (message) => {
    payload = message;
    view.update(message);
    renderMetrics();
    const stillExists = selectedId && view.orderedCells().some((c) => c.id === selectedId);
    if (stillExists) {
      const cell = view.orderedCells().find((c) => c.id === selectedId);
      renderSelectedCell(cell);
      renderNeighbors(selectedId);
    } else {
      selectedId = null;
      hidePanel('node-info');
      hidePanel('connected-nodes');
    }
    search(document.getElementById('search-input')?.value || '');
  });
}
