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
    classList: makeClassList(),
    listeners: {},
    addEventListener(event, handler) {
      this.listeners[event] = handler;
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
    __elements: elements,
  };
  context.globalThis = context;
  return vm.createContext(context);
}

function loadStaticScripts(context) {
  for (const filename of [
    'common.js',
    'svg_list_renderer.js',
    'svg_sequence_renderer.js',
    'svg_tree_renderer.js',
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

console.log('webview smoke tests passed');
