/* ============== Sequence Visualizer Controller (Pretty LLDB) ============== */
// Orchestration layer for the SVG grid view. The renderer owns the canvas; the
// shared panel controller in common.js owns selection, search, traversal, and
// live refresh. This file only supplies the sequence-specific pieces: metrics,
// detail rows, and previous/next element inspection.

function initSequenceVisualizer(initialPayload) {
  const canvas = document.getElementById('canvas');
  const view = createSequenceView(canvas, { onCellClick: (cell) => controller.selectItem(cell.id) });
  const traversal = createTraversalController(view, { itemsFn: () => view.orderedCells() });

  const controller = createPanelController(view, {
    viewKey: 'sequence',
    pngName: 'sequence.png',
    jsonName: 'sequence-data.json',
    jsonData: (payload) => ({ cells: payload.cells, markers: payload.markers }),
    items: () => view.orderedCells(),
    searchFields: ['value'],
    traversal,
    emptyRelationsHint: 'No adjacent elements',
    metricsRows: () => {
      const m = typeof view.metrics === 'function' ? view.metrics() : null;
      if (!m) return null;
      return [
        ['Size', m.size],
        ['Capacity', m.capacity],
        ['Load', `${Math.round(m.load * 100)}%`],
      ];
    },
    detailRows: (cell) =>
      createStatRow('Index', cell.index) +
      createStatRow('Value', cell.value) +
      createStatRowHtml('Address', createAddressChip(cell.address)),
    relationsHtml: (id) => {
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
      return html;
    },
  });

  controller.start(initialPayload);
}
