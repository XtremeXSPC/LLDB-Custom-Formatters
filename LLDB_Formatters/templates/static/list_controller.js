/* ================ List Visualizer Controller (Pretty LLDB) ================ */
// Orchestration layer for the SVG list view. The renderer owns the canvas; the
// shared panel controller in common.js owns selection, search, traversal, and
// live refresh. This file only supplies the list-specific pieces: metrics,
// detail rows, prev/next inspection, and the orientation toggle.

function initListVisualizer(initialPayload) {
  const canvas = document.getElementById('canvas');
  const view = createListView(canvas, { onNodeClick: (node) => controller.selectItem(node.id) });
  const traversal = createTraversalController(view, { itemsFn: () => view.orderedNodes() });

  const controller = createPanelController(view, {
    viewKey: 'list',
    pngName: 'list.png',
    jsonName: 'list-data.json',
    jsonData: (payload) => ({
      nodes: payload.nodes,
      edges: payload.edges,
      anchors: payload.anchors,
    }),
    items: () => view.orderedNodes(),
    traversal,
    emptyRelationsHint: 'No linked neighbors',
    metricsRows: () => {
      const m = typeof view.metrics === 'function' ? view.metrics() : null;
      if (!m) return null;
      return [
        ['Nodes', m.nodes],
        ['Links', m.links],
        ['Doubly Linked', m.doubly ? 'Yes' : 'No'],
        ['Circular', m.circular ? 'Yes' : 'No'],
      ];
    },
    detailRows: (node) =>
      createStatRow('Value', node.value) +
      createStatRow('Index', node.index) +
      createStatRowHtml('Address', createAddressChip(node.address)),
    relationsHtml: (id) => {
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
      return html;
    },
  });

  // ----- Layout orientation (list-specific) ----- //
  function setOrientation(value) {
    view.setOrientation(value);
    const isVertical = value === 'vertical';
    document.getElementById('layout-horizontal-btn')?.classList.toggle('active', !isVertical);
    document.getElementById('layout-vertical-btn')?.classList.toggle('active', isVertical);
  }
  bindControl('layout-horizontal-btn', 'click', () => setOrientation('horizontal'));
  bindControl('layout-vertical-btn', 'click', () => setOrientation('vertical'));

  controller.start(initialPayload);
}
