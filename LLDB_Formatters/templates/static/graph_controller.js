/* =============== Graph Visualizer Controller (Pretty LLDB) ================ */
// Orchestration layer for the SVG graph view. The ELK-backed renderer owns the
// canvas and relayouts asynchronously; the shared panel controller in
// common.js owns selection, search, and live refresh (awaiting the async
// update before re-syncing the panels). This file only supplies the
// graph-specific pieces: payload-derived metrics, detail rows, and
// incoming/outgoing neighbor inspection.

function initGraphVisualizer(initialPayload) {
  const canvas = document.getElementById('canvas');
  const view = createGraphView(canvas, {
    directed: initialPayload.directed !== false,
    onNodeClick: (node) => controller.selectItem(node.id),
  });

  const controller = createPanelController(view, {
    viewKey: 'graph',
    pngName: 'graph.png',
    jsonName: 'graph-data.json',
    jsonData: (payload) => ({ nodes: payload.nodes, edges: payload.edges }),
    items: () => view.orderedNodes(),
    emptyRelationsHint: 'No adjacent nodes',
    onMessage: (message) => view.setDirected(message.directed !== false),
    metricsRows: (payload) => {
      const nodeCount = (payload.nodes || []).length;
      const edgeCount = (payload.edges || []).length;
      const avgDegree = nodeCount ? (2 * edgeCount) / nodeCount : 0;
      return [
        ['Nodes', nodeCount],
        ['Edges', edgeCount],
        ['Type', payload.directed !== false ? 'directed' : 'undirected'],
        ['Avg Degree', avgDegree.toFixed(2)],
      ];
    },
    detailRows: (node) =>
      createStatRow('Value', node.value) +
      createStatRowHtml('Address', createAddressChip(node.address)),
    relationsHtml: (id) => {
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
      return html;
    },
  });

  controller.start(initialPayload);
}
