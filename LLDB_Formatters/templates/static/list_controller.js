/* ================ List Visualizer Controller (Pretty LLDB) ================ */
// Orchestration layer for the SVG list view: it wires the side-panel controls
// to the renderer and keeps the inspection panels in sync. The renderer owns
// the canvas; this controller owns selection, search, animated traversal, and
// export, so the two concerns stay cleanly separated and reusable.

function initListVisualizer(initialPayload) {
  const canvas = document.getElementById('canvas');
  const view = createListView(canvas, { onNodeClick: (node) => selectNode(node.id) });

  let payload = initialPayload;
  let selectedId = null;
  let traversal = { timer: null, index: 0, playing: false };

  view.render(payload);

  // ----- Selection + neighbor inspection ----- //
  function selectNode(id) {
    stopTraversal();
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
    document.getElementById('node-info').style.display = 'block';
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

  // ----- Search by node content ----- //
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

  // ----- Animated traversal (head -> tail) ----- //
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
    const nodes = view.orderedNodes();
    if (traversal.index >= nodes.length) {
      stopTraversal();
      return;
    }
    view.setCurrent(nodes[traversal.index].id);
    traversal.index += 1;
  }

  function playTraversal() {
    if (traversal.playing) {
      pauseTraversal();
      return;
    }
    const nodes = view.orderedNodes();
    if (!nodes.length) return;
    if (traversal.index >= nodes.length) traversal.index = 0;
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
    const nodes = view.orderedNodes();
    if (!nodes.length) return;
    if (traversal.index >= nodes.length) traversal.index = 0;
    tick();
  }

  function stopTraversal() {
    pauseTraversal();
    traversal.index = 0;
    view.setCurrent(null);
  }

  // ----- Layout orientation ----- //
  function setOrientation(value) {
    view.setOrientation(value);
    const isVertical = value === 'vertical';
    document.getElementById('layout-horizontal-btn')?.classList.toggle('active', !isVertical);
    document.getElementById('layout-vertical-btn')?.classList.toggle('active', isVertical);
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
  bind('layout-horizontal-btn', 'click', () => setOrientation('horizontal'));
  bind('layout-vertical-btn', 'click', () => setOrientation('vertical'));
  bind('btn-play', 'click', playTraversal);
  bind('btn-step', 'click', stepTraversal);
  bind('btn-stop', 'click', stopTraversal);
  bind('btn-png', 'click', () => view.exportPNG('list.png'));
  bind('btn-json', 'click', () =>
    exportJSON(
      { nodes: payload.nodes, edges: payload.edges, anchors: payload.anchors },
      'list-data.json'
    )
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
  registerLiveUpdates('list', (message) => {
    payload = message;
    view.update(message);
    // Re-sync inspection panels against the refreshed snapshot.
    const stillExists = selectedId && view.orderedNodes().some((n) => n.id === selectedId);
    if (stillExists) {
      const node = view.orderedNodes().find((n) => n.id === selectedId);
      renderSelectedNode(node);
      renderNeighbors(selectedId);
    } else {
      selectedId = null;
      hide('node-info');
      hide('connected-nodes');
    }
    search(document.getElementById('search-input')?.value || '');
  });
}
