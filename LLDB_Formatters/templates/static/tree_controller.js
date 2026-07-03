/* ================ Tree Visualizer Controller (Pretty LLDB) ================ */
// Orchestration layer for the SVG tree view. The renderer owns the canvas
// (deterministic layout, drawing, highlight); the shared panel controller in
// common.js owns selection, search, and live refresh. This file only supplies
// the tree-specific pieces: metrics, detail rows, parent/child inspection, and
// the collapse/expand controls.

function initTreeVisualizer(initialPayload) {
  const canvas = document.getElementById('canvas');
  const view = createTreeView(canvas, {
    onNodeClick: (node) => controller.selectItem(node.id),
    onCollapseChange: () => controller.renderMetrics(),
  });

  const controller = createPanelController(view, {
    viewKey: 'tree',
    pngName: 'tree.png',
    jsonName: 'tree-data.json',
    jsonData: (payload) => ({ nodes: payload.nodes, edges: payload.edges }),
    items: () => view.orderedNodes(),
    emptyRelationsHint: 'No linked nodes',
    metricsRows: () => {
      if (typeof view.metrics !== 'function') return null;
      const m = view.metrics();
      return [
        ['Nodes', m.nodes],
        ['Edges', m.edges],
        ['Height', m.depth],
        ['Leaf Nodes', m.leaves],
        ['Collapsed', m.collapsed],
        ['Avg Branching', m.avgBranching.toFixed(2)],
      ];
    },
    detailRows: (node) =>
      createStatRow('Value', node.value) +
      createStatRowHtml('Address', createAddressChip(node.address)),
    relationsHtml: (id) => {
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
      return html;
    },
  });

  // ----- Collapse controls (tree-specific) ----- //
  bindControl('btn-collapse-all', 'click', () => view.collapseAll());
  bindControl('btn-expand-all', 'click', () => view.expandAll());

  controller.start(initialPayload);
}
