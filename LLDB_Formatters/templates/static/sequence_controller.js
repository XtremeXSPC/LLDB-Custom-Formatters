/* ============== Sequence Visualizer Controller (Pretty LLDB) ============== */
// Orchestration layer for the SVG grid view: wires the side-panel controls to
// the renderer and keeps the inspection panels in sync. The renderer owns the
// canvas; this controller owns selection, search, animated traversal, and
// export, mirroring list_controller.js so the two views feel consistent.

function initSequenceVisualizer(initialPayload) {
  const canvas = document.getElementById('canvas');
  const view = createSequenceView(canvas, { onCellClick: (cell) => selectCell(cell.id) });

  let payload = initialPayload;
  let selectedId = null;
  let traversal = { timer: null, index: 0, playing: false };

  view.render(payload);

  // ----- Selection + neighbor inspection ----- //
  function selectCell(id) {
    stopTraversal();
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
    document.getElementById('node-info').style.display = 'block';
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
    stopTraversal();
    selectedId = null;
    view.clearSelection();
    view.setSearch([]);
    const search = document.getElementById('search-input');
    if (search) search.value = '';
    updateSearchCount(null);
    hide('node-info');
    hide('connected-nodes');
  }

  // ----- Search by element value ----- //
  function search(query) {
    const q = (query || '').trim().toLowerCase();
    if (!q) {
      view.setSearch([]);
      updateSearchCount(null);
      return;
    }
    const matches = view.orderedCells().filter((c) => c.value.toLowerCase().includes(q));
    view.setSearch(matches.map((c) => c.id));
    updateSearchCount(matches.length);
  }

  function updateSearchCount(count) {
    const el = document.getElementById('search-count');
    if (el) el.textContent = count === null ? '' : `${count} match${count === 1 ? '' : 'es'}`;
  }

  // ----- Animated traversal (index 0 -> end) ----- //
  function speed() {
    const el = document.getElementById('speed-range');
    return el ? parseInt(el.value, 10) : 500;
  }

  function setPlayLabel(playing) {
    const btn = document.getElementById('btn-play');
    if (!btn) return;
    const icon = playing ? svgIcons.pause : svgIcons.play;
    btn.innerHTML = `<span class="button-icon">${icon}</span> ${playing ? 'Pause' : 'Play Traversal'}`;
  }

  function tick() {
    const cells = view.orderedCells();
    if (traversal.index >= cells.length) {
      stopTraversal();
      return;
    }
    view.setCurrent(cells[traversal.index].id);
    traversal.index += 1;
  }

  function playTraversal() {
    if (traversal.playing) {
      pauseTraversal();
      return;
    }
    const cells = view.orderedCells();
    if (!cells.length) return;
    if (traversal.index >= cells.length) traversal.index = 0;
    traversal.playing = true;
    setPlayLabel(true);
    tick();
    traversal.timer = setInterval(tick, speed());
  }

  function pauseTraversal() {
    traversal.playing = false;
    setPlayLabel(false);
    if (traversal.timer) clearInterval(traversal.timer);
    traversal.timer = null;
  }

  function stepTraversal() {
    pauseTraversal();
    const cells = view.orderedCells();
    if (!cells.length) return;
    if (traversal.index >= cells.length) traversal.index = 0;
    tick();
  }

  function stopTraversal() {
    pauseTraversal();
    traversal.index = 0;
    view.setCurrent(null);
  }

  // ----- Helpers ----- //
  function hide(id) {
    const el = document.getElementById(id);
    if (el) el.style.display = 'none';
  }

  function bind(id, event, handler) {
    const el = document.getElementById(id);
    if (el) el.addEventListener(event, handler);
  }

  // ----- Control wiring ----- //
  bind('btn-center', 'click', () => view.fit());
  bind('btn-clear', 'click', clearSelection);
  bind('btn-play', 'click', playTraversal);
  bind('btn-step', 'click', stepTraversal);
  bind('btn-stop', 'click', stopTraversal);
  bind('btn-png', 'click', () => view.exportPNG('sequence.png'));
  bind('btn-json', 'click', () =>
    exportJSON({ cells: payload.cells, markers: payload.markers }, 'sequence-data.json')
  );
  bind('search-input', 'input', (event) => search(event.target.value));
  bind('speed-range', 'input', (event) => {
    const label = document.getElementById('speed-value');
    if (label) label.textContent = `${event.target.value}ms`;
    if (traversal.playing) {
      clearInterval(traversal.timer);
      traversal.timer = setInterval(tick, speed());
    }
  });

  // ----- Live updates from Python (post_message) ----- //
  registerLiveUpdates('sequence', (message) => {
    payload = message;
    view.update(message);
    const stillExists = selectedId && view.orderedCells().some((c) => c.id === selectedId);
    if (stillExists) {
      const cell = view.orderedCells().find((c) => c.id === selectedId);
      renderSelectedCell(cell);
      renderNeighbors(selectedId);
    } else {
      selectedId = null;
      hide('node-info');
      hide('connected-nodes');
    }
    search(document.getElementById('search-input')?.value || '');
  });
}
