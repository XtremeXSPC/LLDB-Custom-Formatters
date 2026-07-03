/* Headless runtime smoke tests for Pretty LLDB webview JavaScript. */

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const repoRoot = path.resolve(__dirname, '../../..');
const staticDir = path.join(repoRoot, 'LLDB_Formatters/templates/static');

function makeClassList() {
  const values = new Set();
  return {
    add: (name) => values.add(name),
    remove: (name) => values.delete(name),
    contains: (name) => values.has(name),
    toggle(name, force) {
      if (force === true) {
        values.add(name);
        return true;
      }
      if (force === false) {
        values.delete(name);
        return false;
      }
      if (values.has(name)) {
        values.delete(name);
        return false;
      }
      values.add(name);
      return true;
    },
  };
}

function makeElement(id) {
  return {
    id,
    value: '',
    textContent: '',
    innerHTML: '',
    style: {},
    children: [],
    classList: makeClassList(),
    listeners: {},
    addEventListener(event, handler) {
      this.listeners[event] = handler;
    },
    appendChild(child) {
      this.children.push(child);
      return child;
    },
  };
}

function createContext() {
  const elements = new Map();
  const body = makeElement('body');
  const context = {
    Blob,
    Image: function Image() {},
    URL: {
      createObjectURL: () => 'blob:pretty-lldb-test',
      revokeObjectURL: () => {},
    },
    XMLSerializer: function XMLSerializer() {},
    clearInterval,
    console,
    document: {
      body,
      addEventListener: () => {},
      createElement: (tag) => makeElement(tag),
      getElementById: (id) => elements.get(id) || null,
      querySelector: () => null,
    },
    localStorage: {
      getItem: () => null,
      setItem: () => {},
    },
    setInterval,
    setTimeout,
    clearTimeout,
    __elements: elements,
  };
  const vmContext = vm.createContext(context);
  // In a browser `window` IS the global object (with all intrinsics — the ELK
  // bundle reads window.Error / window.Math); mirror that inside the vm and
  // capture message-listener registration for the live-update tests.
  vm.runInContext(
    `window = globalThis;
     __windowListeners = {};
     window.addEventListener = (event, handler) => {
       __windowListeners[event] = handler;
     };`,
    vmContext
  );
  return vmContext;
}

// Every hand-written static asset is loaded into ONE shared context, the same
// way the templates concatenate them into one page. Beyond exercising the
// helpers below, this catches cross-file global collisions (duplicate consts,
// missing definitions) that per-file `node --check` cannot see.
function loadStaticScripts(context) {
  for (const filename of [
    'common.js',
    'elk.bundled.js',
    'svg_list_renderer.js',
    'svg_sequence_renderer.js',
    'svg_tree_renderer.js',
    'svg_graph_renderer.js',
    'list_controller.js',
    'sequence_controller.js',
    'tree_controller.js',
    'graph_controller.js',
  ]) {
    const source = fs.readFileSync(path.join(staticDir, filename), 'utf8');
    vm.runInContext(source, context, { filename });
  }
}

function run(context, source) {
  return vm.runInContext(source, context);
}

function plain(value) {
  return JSON.parse(JSON.stringify(value));
}

const context = createContext();
loadStaticScripts(context);

const label = run(
  context,
  `makeSvgNodeLabel('{name: Bob, age: 25, city: Rome}', { maxLines: 2, maxChars: 12 })`
);
assert.equal(label.structured, true);
assert.equal(label.lines.length, 2);
assert.equal(label.truncated, true);
assert(label.lines.every((line) => line.length <= 12));

context.listPayload = {
  isDoublyLinked: true,
  isCircular: false,
  nodes: [
    {
      id: '0x10',
      index: 0,
      label: '{name: Bob, age: 25}',
      value: '{name: Bob, age: 25}',
      address: '0x10',
    },
    {
      id: '0x20',
      index: 1,
      label: '{name: Alice, age: 30}',
      value: '{name: Alice, age: 30}',
      address: '0x20',
    },
  ],
  edges: [
    { from: '0x10', to: '0x20', kind: 'next' },
    { from: '0x20', to: '0x10', kind: 'prev' },
  ],
  anchors: [{ label: 'head', to: '0x10' }],
};
const listScene = run(context, `buildListScene(listPayload, 'horizontal')`);
assert.equal(listScene.nodes.length, 2);
assert.equal(listScene.edges.length, 2);
assert.equal(listScene.anchors.length, 1);
assert.equal(listScene.nodes[0].labelStructured, true);
assert(listScene.nodes[0].labelLines.every((line) => line.length <= 15));
assert(listScene.nodes[0].width > 132);
assert.equal(
  listScene.nodes[1].x,
  listScene.nodes[0].x + listScene.nodes[0].width + 80
);
assert.equal(listScene.byId.get('0x10').nextId, '0x20');
assert.equal(listScene.byId.get('0x20').prevId, '0x10');

context.sequencePayload = {
  cells: [
    { id: '0', index: 0, value: '{x: 1, y: 2}', address: '0x100', state: 'filled' },
    { id: '1', index: 1, value: 'plain value', address: '0x108', state: 'filled' },
    { id: '2', index: 2, value: '', address: '', state: 'free' },
  ],
  markers: [{ label: 'front', index: 0 }],
};
const sequenceScene = run(context, `buildSequenceScene(sequencePayload, 420)`);
assert.equal(sequenceScene.cells.length, 3);
assert.equal(sequenceScene.markers.length, 1);
assert.equal(sequenceScene.cells[0].labelStructured, true);
assert.deepEqual(plain(sequenceScene.cells[2].labelLines), ['']);

context.treePayload = {
  nodes: [
    { id: 'root', label: '2', value: '2', address: '0x20' },
    { id: 'left', label: '1', value: '1', address: '0x10' },
    { id: 'right', label: '3', value: '3', address: '0x30' },
  ],
  edges: [
    { from: 'root', to: 'left', slot: 'left' },
    { from: 'root', to: 'right', slot: 'right' },
  ],
};
const treeSceneSummary = run(
  context,
  `(() => {
    const model = buildTreeModel(treePayload);
    const expanded = buildTreeScene(treePayload, model, new Set());
    const collapsed = buildTreeScene(treePayload, model, new Set(['root']));
    return {
      expandedEdges: expanded.edges.length,
      expandedNodes: expanded.nodes.length,
      collapsedNodes: collapsed.nodes.length,
      rootHiddenCount: collapsed.byId.get('root').hiddenCount,
    };
  })()`
);
assert.deepEqual(plain(treeSceneSummary), {
  expandedEdges: 2,
  expandedNodes: 3,
  collapsedNodes: 1,
  rootHiddenCount: 2,
});

const searchMatches = run(
  context,
  `runValueSearch([{ id: 'a', value: 'Alice' }, { id: 'b', label: 'Bob' }], 'bo').map((item) => item.id)`
);
assert.deepEqual(plain(searchMatches), ['b']);

context.__elements.set('btn-play', makeElement('btn-play'));
context.__elements.set('speed-range', { ...makeElement('speed-range'), value: '250' });
context.__elements.set('speed-value', makeElement('speed-value'));
const traversalSummary = run(
  context,
  `(() => {
    const calls = [];
    const traversal = createTraversalController(
      { setCurrent: (id) => calls.push(id) },
      { itemsFn: () => [{ id: 'n1' }, { id: 'n2' }] }
    );
    traversal.step();
    traversal.step();
    traversal.stop();
    traversal.bindSpeed();
    document.getElementById('speed-range').listeners.input({ target: { value: '125' } });
    return {
      calls,
      playing: traversal.isPlaying(),
      speedText: document.getElementById('speed-value').textContent,
      playButtonText: document.getElementById('btn-play').innerHTML,
    };
  })()`
);
assert.deepEqual(plain(traversalSummary.calls), ['n1', 'n2', null]);
assert.equal(traversalSummary.playing, false);
assert.equal(traversalSummary.speedText, '125ms');
assert(traversalSummary.playButtonText.includes('Play Traversal'));

// ----- Graph scene building through the vendored ELK layout (async) ----- //
async function testGraphScene() {
  const graphPayload = {
    directed: true,
    nodes: [
      { id: '0xa', label: '10', value: '10', address: '0xa' },
      { id: '0xb', label: '20', value: '20', address: '0xb' },
      { id: '0xc', label: '30', value: '30', address: '0xc' },
    ],
    edges: [
      { from: '0xa', to: '0xb' },
      { from: '0xa', to: '0xc' },
    ],
  };
  // The payload must be built inside the vm realm: the GWT-compiled ELK
  // bundle rejects arrays created in the host realm.
  const graphScene = await run(
    context,
    `buildGraphScene(${JSON.stringify(graphPayload)}, true)`
  );
  assert.equal(graphScene.nodes.length, 3);
  assert.equal(graphScene.edges.length, 2);
  for (const node of graphScene.nodes) {
    assert(Number.isFinite(node.cx), `node ${node.id} received no ELK position`);
    assert(Number.isFinite(node.cy), `node ${node.id} received no ELK position`);
  }
  const positions = new Set(graphScene.nodes.map((n) => `${n.cx},${n.cy}`));
  assert.equal(positions.size, 3, 'ELK must assign distinct node positions');
}

// ----- Live-update registration guard ----- //
async function testLiveUpdateGuard() {
  // Outside a VS Code webview (no acquireVsCodeApi) no listener may be bound.
  run(context, `registerLiveUpdates('tree', () => {})`);
  assert.equal(context.__windowListeners.message, undefined);

  // Inside the webview host the handler must fire for matching messages only.
  context.acquireVsCodeApi = function acquireVsCodeApi() {
    return {};
  };
  const received = [];
  context.__recordSnapshot = (message) => received.push(message.view);
  run(context, `registerLiveUpdates('tree', __recordSnapshot)`);
  const handler = context.__windowListeners.message;
  assert.equal(typeof handler, 'function');
  handler({ data: { type: 'pretty-lldb/update', view: 'graph' } });
  handler({ data: { type: 'other', view: 'tree' } });
  handler({ data: { type: 'pretty-lldb/update', view: 'tree' } });
  assert.deepEqual(received, ['tree']);

  // Async renderers (graph layout, future heavy views) must finish before the
  // live-update promise resolves, so panel re-sync reads the refreshed scene.
  const asyncReceived = [];
  context.__recordAsyncSnapshot = async (message) => {
    await new Promise((resolve) => setTimeout(resolve, 0));
    asyncReceived.push(message.view);
  };
  run(context, `registerLiveUpdates('graph', __recordAsyncSnapshot)`);
  const asyncHandler = context.__windowListeners.message;
  await asyncHandler({ data: { type: 'pretty-lldb/update', view: 'graph' } });
  assert.deepEqual(asyncReceived, ['graph']);

  delete context.acquireVsCodeApi;
}

// ----- Shared panel controller (selection, search, live re-sync) ----- //
async function testPanelController() {
  for (const id of [
    'node-details',
    'connected-nodes',
    'connected-list',
    'search-input',
    'search-count',
    'metrics',
  ]) {
    context.__elements.set(id, makeElement(id));
  }
  context.acquireVsCodeApi = function acquireVsCodeApi() {
    return {};
  };

  const summary = await run(
    context,
    `(async () => {
      const calls = [];
      let items = [
        { id: 'a', value: 'alpha', address: '0x1' },
        { id: 'b', value: 'beta', address: '0x2' },
      ];
      const view = {
        render: (payload) => calls.push('render:' + payload.version),
        update: (payload) => calls.push('update:' + payload.version),
        select: (id) => calls.push('select:' + id),
        clearSelection: () => calls.push('clearSelection'),
        setSearch: (ids) => calls.push('setSearch:' + ids.join(',')),
      };
      const controller = createPanelController(view, {
        viewKey: 'stub',
        pngName: 'stub.png',
        jsonName: 'stub.json',
        jsonData: (payload) => ({ version: payload.version }),
        items: () => items,
        emptyRelationsHint: 'nothing linked',
        metricsRows: (payload) => [['Version', payload.version]],
        detailRows: (item) => 'detail:' + item.id,
        relationsHtml: (id) => (id === 'a' ? 'relations:a' : ''),
      });
      controller.start({ version: 1 });

      controller.selectItem('a');
      const afterSelect = {
        detail: document.getElementById('node-details').innerHTML,
        relations: document.getElementById('connected-list').innerHTML,
      };

      controller.search('bet');
      const searchCount = document.getElementById('search-count').textContent;

      // Live update keeping the selection: panels re-sync to the new payload.
      items = [{ id: 'a', value: 'alpha-v2', address: '0x1' }];
      await __windowListeners.message({
        data: { type: 'pretty-lldb/update', view: 'stub', version: 2 },
      });
      const afterUpdate = {
        metrics: document.getElementById('metrics').innerHTML,
        detail: document.getElementById('node-details').innerHTML,
        exported: JSON.stringify(controller.getPayload().version),
      };

      // Live update dropping the selection: the panels must hide.
      items = [{ id: 'b', value: 'beta', address: '0x2' }];
      await __windowListeners.message({
        data: { type: 'pretty-lldb/update', view: 'stub', version: 3 },
      });
      const nodeInfoHidden =
        document.getElementById('node-info') === null ||
        document.getElementById('node-info').style.display === 'none';

      controller.clearSelection();
      return {
        calls,
        afterSelect,
        searchCount,
        afterUpdate,
        nodeInfoHidden,
        searchCleared: document.getElementById('search-input').value,
      };
    })()`
  );

  const result = plain(summary);
  assert.deepEqual(result.afterSelect, {
    detail: 'detail:a',
    relations: 'relations:a',
  });
  assert.equal(result.searchCount, '1 match');
  assert(result.calls.includes('render:1'));
  assert(result.calls.includes('select:a'));
  assert(result.calls.includes('setSearch:b'));
  assert(result.calls.includes('update:2'));
  assert(result.calls.includes('update:3'));
  assert(result.calls.includes('clearSelection'));
  assert(result.afterUpdate.metrics.includes('Version'));
  assert.equal(result.afterUpdate.detail, 'detail:a');
  assert.equal(result.afterUpdate.exported, '2');
  assert.equal(result.nodeInfoHidden, true);
  assert.equal(result.searchCleared, '');
  delete context.acquireVsCodeApi;
}

// ----- Startup dependency check ----- //
function testDependencyCheck() {
  // d3 is absent in this harness (ELK is loaded), so exactly d3 must be
  // reported and a visible banner appended to the body.
  const missing = run(context, `assertWebviewDependencies()`);
  assert.deepEqual(plain(missing), ['d3']);
  const body = context.document.body;
  assert(body.children.some((child) => child.id === 'dependency-error'));

  // With both libraries present nothing is reported.
  context.d3 = {};
  const bannerCount = body.children.length;
  const nowMissing = run(context, `assertWebviewDependencies()`);
  assert.equal(nowMissing.length, 0);
  assert.equal(body.children.length, bannerCount);
  delete context.d3;
}

async function main() {
  await testGraphScene();
  await testLiveUpdateGuard();
  await testPanelController();
  testDependencyCheck();
  console.log('webview smoke tests passed');
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
