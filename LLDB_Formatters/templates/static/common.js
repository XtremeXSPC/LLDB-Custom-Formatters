/* =====----- Common JS - Shared Functions -----------------------------===== */
// common.js — Shared functions and configuration for all Pretty LLDB visualizers.

// ----- Tokyo Night Color Palette ----- //
const colorPalette = {
  nodeDefault: '#7aa2f7',
  nodeBorder: '#565f89',
  nodeSelected: '#bb9af7',
  nodeSelectedBorder: '#9d7cd8',
  nodeHighlighted: '#e0af68',
  nodeHighlightedBorder: '#c49a61',
  nodeAnimated: '#9ece6a',
  nodeAnimatedBorder: '#73a84c',
  nodeSearchResult: '#f7768e',
  nodeSearchBorder: '#e06b83',
  nodeHover: '#9ece6a',

  edgeDefault: '#565f89',
  edgeSelected: '#bb9af7',
  edgeHighlighted: '#e0af68',

  textDefault: '#ffffffff',

  blue: '#7aa2f7',
  purple: '#bb9af7',
  red: '#f7768e',
  orange: '#e0af68',
  green: '#9ece6a',

  dark: { text: '#c0caf5', surface: '#24283b', border: '#414868' },
  light: { text: '#1a1b26', surface: '#c0caf5', border: '#a9b1d6' },
};

// ----- SVG Icons ----- //
const svgIcons = {
  theme: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path></svg>`,
  expand: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="12" y1="18" x2="12" y2="12"></line><line x1="9" y1="15" x2="15" y2="15"></line></svg>`,
  collapse: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="9" y1="15" x2="15" y2="15"></line></svg>`,
  center: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"></circle><line x1="12" y1="1" x2="12" y2="4"></line><line x1="12" y1="20" x2="12" y2="23"></line><line x1="4" y1="12" x2="1" y2="12"></line><line x1="23" y1="12" x2="20" y2="12"></line><line x1="19.07" y1="4.93" x2="16.95" y2="7.05"></line><line x1="7.05" y1="16.95" x2="4.93" y2="19.07"></line><line x1="19.07" y1="19.07" x2="16.95" y2="16.95"></line><line x1="7.05" y1="7.05" x2="4.93" y2="4.93"></line></svg>`,
  clear: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 4H8l-7 8 7 8h13a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2z"></path><line x1="18" y1="9" x2="12" y2="15"></line><line x1="12" y1="9" x2="18" y2="15"></line></svg>`,
  png: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><circle cx="8.5" cy="8.5" r="1.5"></circle><polyline points="21 15 16 10 5 21"></polyline></svg>`,
  json: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><polyline points="16 18 22 12 16 6"></polyline><polyline points="8 6 2 12 8 18"></polyline></svg>`,
  play: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><polygon points="5 3 19 12 5 21 5 3"></polygon></svg>`,
  pause: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect x="6" y="4" width="4" height="16"></rect><rect x="14" y="4" width="4" height="16"></rect></svg>`,
  stop: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect x="4" y="4" width="16" height="16"></rect></svg>`,
  step: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><polygon points="5 4 15 12 5 20 5 4"></polygon><line x1="19" y1="5" x2="19" y2="19"></line></svg>`,
};

/* =====----- STRUCTURED UI HELPERS ------------------------------------===== */

/**
 * Returns an HTML string for one stat row: key on the left, value on the right.
 * @param {string} key   - Label for the row.
 * @param {string|number} value - Value to display (may contain inner HTML).
 */
// Escape text destined for innerHTML. Node values and addresses come from
// debuggee memory, so any panel string built with template literals must be
// escaped to prevent DOM-based XSS inside the webview (e.g. a std::string whose
// value contains markup).
function escapeHtml(value) {
  return String(value == null ? '' : value).replace(/[&<>"']/g, (ch) => {
    switch (ch) {
      case '&':
        return '&amp;';
      case '<':
        return '&lt;';
      case '>':
        return '&gt;';
      case '"':
        return '&quot;';
      default:
        return '&#39;';
    }
  });
}

// Stat row with a plain-text value (escaped). Use createStatRowHtml when the
// value is already-built, trusted HTML (e.g. an address chip).
function createStatRow(key, value) {
  return `<div class="stat-row"><span class="stat-key">${escapeHtml(key)}</span><span class="stat-value">${escapeHtml(value)}</span></div>`;
}

function createStatRowHtml(key, valueHtml) {
  return `<div class="stat-row"><span class="stat-key">${escapeHtml(key)}</span><span class="stat-value">${valueHtml}</span></div>`;
}

/**
 * Returns an HTML string for a monospace address chip.
 * @param {string} address - The address string to display.
 */
function createAddressChip(address) {
  return `<span class="address-mono">${escapeHtml(address)}</span>`;
}

/**
 * Returns an HTML string for a connected-node chip entry.
 * @param {string} arrow   - Direction indicator (e.g. "↑", "↓", "→").
 * @param {string} label   - Node label text.
 * @param {string} [extra] - Optional extra HTML appended after the label.
 */
function createNodeChip(arrow, label, extra) {
  // `extra` is already-built, trusted HTML (an address chip); arrow and label
  // are escaped because the label carries a debuggee value.
  const extraHtml = extra ? ` ${extra}` : '';
  return `<div class="connected-node-item"><span class="rel-arrow">${escapeHtml(arrow)}</span>${escapeHtml(label)}${extraHtml}</div>`;
}

/* =====----- SVG LABEL HELPERS ----------------------------------------===== */
// Compact debugger values for SVG nodes/cells. The full value stays available
// in the native <title> hover text and the side panel; the label drawn inside
// the box is bounded so complex struct payloads cannot overflow the shape.

function truncateSvgLabelLine(value, maxChars) {
  const text = String(value == null ? '' : value).trim();
  if (!maxChars || text.length <= maxChars) return text;
  if (maxChars <= 3) return text.slice(0, maxChars);
  return `${text.slice(0, maxChars - 3).trimEnd()}...`;
}

function splitTopLevelFields(value) {
  const text = String(value == null ? '' : value).trim();
  if (!(text.startsWith('{') && text.endsWith('}'))) return null;

  const inner = text.slice(1, -1).trim();
  if (!inner) return [];

  const fields = [];
  let start = 0;
  let depth = 0;
  let quote = null;
  for (let i = 0; i < inner.length; i += 1) {
    const ch = inner[i];
    const prev = i > 0 ? inner[i - 1] : '';
    if (quote) {
      if (ch === quote && prev !== '\\') quote = null;
      continue;
    }
    if (ch === '"' || ch === "'") {
      quote = ch;
      continue;
    }
    if (ch === '{' || ch === '[' || ch === '(') depth += 1;
    else if (ch === '}' || ch === ']' || ch === ')') depth = Math.max(0, depth - 1);
    else if (ch === ',' && depth === 0) {
      fields.push(inner.slice(start, i).trim());
      start = i + 1;
    }
  }
  fields.push(inner.slice(start).trim());
  return fields.filter(Boolean);
}

function wrapSvgPlainLabel(value, maxLines, maxChars) {
  const words = String(value == null ? '' : value).trim().split(/\s+/).filter(Boolean);
  if (!words.length) return [''];

  const lines = [];
  let current = '';
  for (const word of words) {
    const candidate = current ? `${current} ${word}` : word;
    if (candidate.length <= maxChars || !current) {
      current = candidate;
      continue;
    }
    lines.push(truncateSvgLabelLine(current, maxChars));
    current = word;
    if (lines.length === maxLines) break;
  }
  if (lines.length < maxLines && current) lines.push(truncateSvgLabelLine(current, maxChars));

  if (lines.length > maxLines) lines.length = maxLines;
  const original = String(value == null ? '' : value).trim();
  if (lines.join(' ').length < original.length && lines.length) {
    lines[lines.length - 1] = truncateSvgLabelLine(`${lines[lines.length - 1]} ...`, maxChars);
  }
  return lines.length ? lines : [truncateSvgLabelLine(original, maxChars)];
}

function makeSvgNodeLabel(value, options = {}) {
  const maxLines = Math.max(1, options.maxLines || 2);
  const maxChars = Math.max(4, options.maxChars || 18);
  const fullText = String(value == null ? '' : value);
  const fields = splitTopLevelFields(fullText);

  let lines;
  let structured = false;
  if (fields) {
    structured = true;
    lines = fields.slice(0, maxLines).map((field) => truncateSvgLabelLine(field, maxChars));
    if (fields.length > maxLines && lines.length) {
      lines[lines.length - 1] = truncateSvgLabelLine(`${lines[lines.length - 1]} ...`, maxChars);
    }
    if (!lines.length) lines = ['{}'];
  } else {
    lines = wrapSvgPlainLabel(fullText, maxLines, maxChars);
  }

  const longest = Math.max(...lines.map((line) => line.length), 0);
  return {
    fullText,
    lines,
    text: lines.join(' '),
    structured,
    longest,
    truncated: lines.join(' ') !== fullText.trim(),
  };
}

function applySvgMultilineLabel(selection, options = {}) {
  const lineHeight = options.lineHeight || 14;
  const linesAccessor = options.lines || ((d) => d.labelLines || [d.label || '']);
  const xAccessor = options.x || (() => 0);
  const yAccessor = options.y || (() => 0);

  selection.each(function (d) {
    const lines = linesAccessor(d);
    const x = typeof xAccessor === 'function' ? xAccessor(d) : xAccessor;
    const y = typeof yAccessor === 'function' ? yAccessor(d) : yAccessor;
    const firstY = y - ((lines.length - 1) * lineHeight) / 2;
    const text = d3.select(this);
    text
      .selectAll('tspan')
      .data(lines)
      .join('tspan')
      .attr('x', x)
      .attr('y', (_line, i) => firstY + i * lineHeight)
      .attr('dy', '0.34em')
      .text((line) => line);
  });
}

/* =====----- CONTROLLER PRIMITIVES ------------------------------------===== */
// Small shared helpers that every visualizer controller uses to wire the side
// panel. They exist so the per-view controllers stay thin and consistent: the
// four controllers previously duplicated these verbatim.

// Hide/show a panel block by id, no-op when the element is absent.
function hidePanel(id) {
  const el = document.getElementById(id);
  if (el) el.style.display = 'none';
}

function showPanel(id) {
  const el = document.getElementById(id);
  if (el) el.style.display = 'block';
}

// Attach one event listener, guarded so a view lacking the control is skipped.
function bindControl(id, event, handler) {
  const el = document.getElementById(id);
  if (el) el.addEventListener(event, handler);
}

// Update the `#search-count` caption. `null` clears it; a number pluralizes.
function setSearchCount(count) {
  const el = document.getElementById('search-count');
  if (el) el.textContent = count == null ? '' : `${count} match${count === 1 ? '' : 'es'}`;
}

// Case-insensitive substring match over the given string accessors of each item.
// Returns the matching items, or `null` for an empty query so callers can tell
// "no active search" apart from "search with zero matches".
function runValueSearch(items, query, accessors = ['value', 'label']) {
  const q = (query || '').trim().toLowerCase();
  if (!q) return null;
  return (items || []).filter((item) =>
    accessors.some((key) => {
      const v = item[key];
      return typeof v === 'string' && v.toLowerCase().includes(q);
    })
  );
}

// Render the Statistics panel from `[label, value]` pairs, reusing createStatRow.
function renderMetricsRows(rows) {
  const el = document.getElementById('metrics');
  if (!el) return;
  el.innerHTML = (rows || []).map(([key, value]) => createStatRow(key, value)).join('');
}

// Wire the controls every view shares (fit, clear, zoom, reset-layout, export,
// search). Each binding is guarded, so a view that omits a button — or a view
// method — simply skips it. View-specific controls stay in each controller.
function installStandardControls(view, options = {}) {
  const {
    pngName = 'view.png',
    jsonName = 'data.json',
    jsonData = () => ({}),
    onClear = () => {},
    onSearch = null,
  } = options;
  bindControl('btn-center', 'click', () => view.fit && view.fit());
  bindControl('btn-clear', 'click', onClear);
  bindControl('btn-zoom-in', 'click', () => view.zoomBy && view.zoomBy(1.25));
  bindControl('btn-zoom-out', 'click', () => view.zoomBy && view.zoomBy(0.8));
  bindControl('btn-zoom-reset', 'click', () => view.fit && view.fit());
  bindControl('btn-reset-layout', 'click', () => view.resetLayout && view.resetLayout());
  bindControl('btn-png', 'click', () => view.exportPNG && view.exportPNG(pngName));
  bindControl('btn-json', 'click', () => exportJSON(jsonData(), jsonName));
  if (onSearch) bindControl('search-input', 'input', (event) => onSearch(event.target.value));
}

// Shared animated-traversal engine for the ordered views (list, sequence). The
// `view` must expose `setCurrent(id|null)`; `itemsFn()` returns the ordered
// items (each with an `.id`) to walk. Speed is read live from `#speed-range`
// and the `#btn-play` label toggles between Play/Pause with the shared icons.
function createTraversalController(view, options = {}) {
  const itemsFn = options.itemsFn || (() => []);
  const playLabel = options.playLabel || 'Play Traversal';
  const state = { timer: null, index: 0, playing: false };

  function speed() {
    const el = document.getElementById('speed-range');
    return el ? parseInt(el.value, 10) : 500;
  }
  function setPlayLabel(playing) {
    const btn = document.getElementById('btn-play');
    if (!btn) return;
    const icon = playing ? svgIcons.pause : svgIcons.play;
    btn.innerHTML = `<span class="button-icon">${icon}</span> ${playing ? 'Pause' : playLabel}`;
  }
  function tick() {
    const items = itemsFn();
    if (state.index >= items.length) {
      stop();
      return;
    }
    view.setCurrent(items[state.index].id);
    state.index += 1;
  }
  function play() {
    if (state.playing) {
      pause();
      return;
    }
    const items = itemsFn();
    if (!items.length) return;
    if (state.index >= items.length) state.index = 0;
    state.playing = true;
    setPlayLabel(true);
    tick();
    state.timer = setInterval(tick, speed());
  }
  function pause() {
    state.playing = false;
    setPlayLabel(false);
    if (state.timer) clearInterval(state.timer);
    state.timer = null;
  }
  function step() {
    pause();
    const items = itemsFn();
    if (!items.length) return;
    if (state.index >= items.length) state.index = 0;
    tick();
  }
  function stop() {
    pause();
    state.index = 0;
    view.setCurrent(null);
  }
  // Wire the speed slider so its caption tracks the value and a running
  // traversal re-arms at the new interval.
  function bindSpeed() {
    bindControl('speed-range', 'input', (event) => {
      const label = document.getElementById('speed-value');
      if (label) label.textContent = `${event.target.value}ms`;
      if (state.playing) {
        clearInterval(state.timer);
        state.timer = setInterval(tick, speed());
      }
    });
  }
  return { play, pause, step, stop, bindSpeed, isPlaying: () => state.playing };
}

/* =====----- SHARED PANEL CONTROLLER ----------------------------------===== */

// Orchestration skeleton shared by all four visualizer controllers: selection
// state, the inspection panels, value search, optional traversal wiring, the
// standard controls, and live-update re-sync. Each controller supplies only
// its view-specific pieces through `config`:
//   viewKey            live-update channel key ('list', 'tree', ...)
//   pngName/jsonName   export file names
//   jsonData(payload)  object serialized by the JSON export button
//   items()            ordered selectable items (each with `.id`)
//   metricsRows(payload)  `[label, value]` pairs, or null to skip
//   detailRows(item)   HTML rows for the selected-item panel
//   relationsHtml(id)  HTML for the connected-items panel ('' -> hint)
//   emptyRelationsHint hint text when relationsHtml returns nothing
//   searchFields       optional accessor list for runValueSearch
//   traversal          optional traversal controller (bound and stopped here)
//   onMessage(message) optional pre-update hook for live refreshes
function createPanelController(view, config) {
  let payload = null;
  let selectedId = null;

  function renderMetrics() {
    const rows = config.metricsRows(payload);
    if (rows) renderMetricsRows(rows);
  }

  function renderSelectedItem(item) {
    const details = document.getElementById('node-details');
    if (!details) return;
    details.innerHTML = config.detailRows(item);
    showPanel('node-info');
  }

  function renderRelations(id) {
    const box = document.getElementById('connected-nodes');
    const list = document.getElementById('connected-list');
    if (!box || !list) return;
    list.innerHTML =
      config.relationsHtml(id) || `<em class="hint-text">${config.emptyRelationsHint}</em>`;
    box.style.display = 'block';
  }

  function selectItem(id) {
    if (config.traversal) config.traversal.stop();
    const item = config.items().find((entry) => entry.id === id);
    if (!item) return;
    selectedId = id;
    view.select(id);
    renderSelectedItem(item);
    renderRelations(id);
  }

  function clearSelection() {
    if (config.traversal) config.traversal.stop();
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
    const matches = runValueSearch(config.items(), query, config.searchFields);
    if (matches === null) {
      view.setSearch([]);
      setSearchCount(null);
      return;
    }
    view.setSearch(matches.map((item) => item.id));
    setSearchCount(matches.length);
  }

  function start(initialPayload) {
    payload = initialPayload;
    view.render(payload);
    renderMetrics();

    installStandardControls(view, {
      pngName: config.pngName,
      jsonName: config.jsonName,
      jsonData: () => config.jsonData(payload),
      onClear: clearSelection,
      onSearch: search,
    });
    if (config.traversal) {
      bindControl('btn-play', 'click', config.traversal.play);
      bindControl('btn-step', 'click', config.traversal.step);
      bindControl('btn-stop', 'click', config.traversal.stop);
      config.traversal.bindSpeed();
    }

    registerLiveUpdates(config.viewKey, async (message) => {
      payload = message;
      if (config.onMessage) config.onMessage(message);
      // The graph view relayouts asynchronously (ELK); await so the panel
      // re-sync below reads the refreshed scene instead of the stale one.
      await view.update(message);
      renderMetrics();
      const current = selectedId && config.items().find((entry) => entry.id === selectedId);
      if (current) {
        renderSelectedItem(current);
        renderRelations(selectedId);
      } else {
        selectedId = null;
        hidePanel('node-info');
        hidePanel('connected-nodes');
      }
      search(document.getElementById('search-input')?.value || '');
    });
  }

  return {
    start,
    selectItem,
    clearSelection,
    search,
    renderMetrics,
    getPayload: () => payload,
  };
}

/* =====----- ICON INJECTION -------------------------------------------===== */

/**
 * Injects SVG icons into buttons that have a matching `id="btn-<key>"`.
 */
function applyIcons() {
  for (const [key, svg] of Object.entries(svgIcons)) {
    const button = document.getElementById(`btn-${key}`);
    if (button) {
      const originalText = button.textContent.trim();
      button.innerHTML = `<span class="button-icon">${svg}</span> ${originalText}`;
    }
  }
}

/* =====----- THEME TOGGLE ---------------------------------------------===== */

function toggleTheme() {
  const body = document.body;
  body.classList.toggle('light-theme');
  const isLight = body.classList.contains('light-theme');
  try {
    localStorage.setItem('theme', isLight ? 'light' : 'dark');
  } catch (e) {
    console.warn('localStorage not available for theme persistence');
  }
  updateThemeButton(isLight);
}

function updateThemeButton(isLight) {
  const btn = document.getElementById('theme-toggle-btn');
  if (btn) {
    const themeName = isLight ? 'Dark' : 'Light';
    btn.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path></svg>`;
    btn.title = `Switch to ${themeName} theme`;
  }
}

(function () {
  let savedTheme = 'dark';
  try {
    savedTheme = localStorage.getItem('theme') || 'dark';
  } catch (e) {
    console.warn('localStorage not available for theme persistence');
  }
  const isLight = savedTheme === 'light';
  if (isLight) document.body.classList.add('light-theme');

  document.addEventListener('DOMContentLoaded', () => {
    updateThemeButton(isLight);
    applyIcons();
  });
})();

/* =====----- INFO PANEL TOGGLE ----------------------------------------===== */

function toggleInfoBox() {
  const infoBox = document.getElementById('info-box');
  const toggleBtn = document.getElementById('toggle-info-btn');
  if (!infoBox || !toggleBtn) return;

  infoBox.classList.toggle('hidden');
  if (infoBox.classList.contains('hidden')) {
    toggleBtn.classList.remove('info-visible');
    toggleBtn.innerHTML = '⚙';
    toggleBtn.title = 'Show Info Panel';
  } else {
    toggleBtn.classList.add('info-visible');
    toggleBtn.innerHTML = '✕';
    toggleBtn.title = 'Hide Info Panel';
  }
}

/* =====----- EXPORT FUNCTIONS -----------------------------------------===== */

function exportJSON(dataToExport, filename = 'data.json') {
  const blob = new Blob([JSON.stringify(dataToExport, null, 2)], {
    type: 'application/json',
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

// Rasterize an SVG-based view to PNG. Shared by the SVG renderers (tree/graph);
// `rootSelector` is the pan/zoom group whose transform is stripped so the export
// captures the whole scene at natural size.
function _exportSvgPng(svgNode, scene, rootSelector, filename) {
  try {
    const clone = svgNode.cloneNode(true);
    clone.setAttribute('width', scene.width);
    clone.setAttribute('height', scene.height);
    clone.querySelector(rootSelector)?.removeAttribute('transform');
    const xml = new XMLSerializer().serializeToString(clone);
    const blob = new Blob([xml], { type: 'image/svg+xml;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const image = new Image();
    image.onload = () => {
      const canvas = document.createElement('canvas');
      canvas.width = scene.width;
      canvas.height = scene.height;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#1a1b26';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(image, 0, 0);
      URL.revokeObjectURL(url);
      const link = document.createElement('a');
      link.download = filename;
      link.href = canvas.toDataURL('image/png');
      link.click();
    };
    image.src = url;
  } catch (error) {
    console.error('PNG export failed:', error);
  }
}

/* =====----- NODE DRAGGING (SVG views) -------------------------------===== */
// Make SVG node groups draggable so the user can rearrange a tree/graph by hand
// (a feature the ELK/deterministic layouts do not provide on their own). The
// selection holds <g> groups positioned via transform=translate(cx,cy) bound to
// a datum carrying {cx,cy,width,height}; on drag we update the datum, reposition
// the group, and invoke `onMove(d)` so the caller re-routes incident edges.
//
// d3-drag computes event.x/event.y in the parent group's local coordinate
// system (the zoom transform is accounted for via the CTM), so positions stay
// correct at any zoom level. clickDistance keeps plain clicks (selection)
// working, and stopPropagation on start prevents the canvas pan from competing.
function makeNodeDraggable(nodeSelection, onMove) {
  if (typeof d3 === 'undefined' || typeof d3.drag !== 'function') return;
  const drag = d3
    .drag()
    .clickDistance(5)
    .on('start', (event) => {
      if (event.sourceEvent) event.sourceEvent.stopPropagation();
    })
    .on('drag', function (event, d) {
      d.cx = event.x;
      d.cy = event.y;
      d.x = d.cx - (d.width || 0) / 2;
      d.y = d.cy - (d.height || 0) / 2;
      d3.select(this).attr('transform', `translate(${d.cx},${d.cy})`);
      if (typeof onMove === 'function') onMove(d);
    });
  nodeSelection.call(drag).style('cursor', 'grab');
}

// Point where the segment from a node's center toward (tx,ty) exits the node's
// rectangle, so a straight edge meets the box border instead of its center.
function rectBorderPoint(node, tx, ty) {
  const dx = tx - node.cx;
  const dy = ty - node.cy;
  if (dx === 0 && dy === 0) return { x: node.cx, y: node.cy };
  const hw = (node.width || 0) / 2;
  const hh = (node.height || 0) / 2;
  const sx = dx !== 0 ? hw / Math.abs(dx) : Infinity;
  const sy = dy !== 0 ? hh / Math.abs(dy) : Infinity;
  const s = Math.min(sx, sy);
  return { x: node.cx + dx * s, y: node.cy + dy * s };
}

/* =====----- SHARED SVG SCENE CHROME ----------------------------------===== */
let _svgDefSequence = 0;

function uniqueSvgDefPrefix(viewName) {
  _svgDefSequence += 1;
  const safeName = String(viewName || 'view').replace(/[^A-Za-z0-9_-]/g, '-');
  return `pretty-lldb-${safeName}-${_svgDefSequence}`;
}

// Install a faint dotted backdrop behind the scene to give the canvas depth and
// a sense of space, like a professional graph editor. The rect is fixed to the
// viewport (outside the pan/zoom group) so the texture stays calm while the
// scene moves. The dot color is a neutral mid-tone that reads on both themes.
function installCanvasBackdrop(svg, defs, idPrefix = 'pretty-lldb') {
  const patternId = `${idPrefix}-dot-grid`;
  const pattern = defs
    .append('pattern')
    .attr('id', patternId)
    .attr('width', 24)
    .attr('height', 24)
    .attr('patternUnits', 'userSpaceOnUse');
  pattern
    .append('circle')
    .attr('cx', 2)
    .attr('cy', 2)
    .attr('r', 1.3)
    .attr('fill', '#565f89')
    .attr('fill-opacity', 0.22);
  svg
    .append('rect')
    .attr('class', 'bg-dots')
    .attr('x', 0)
    .attr('y', 0)
    .attr('width', '100%')
    .attr('height', '100%')
    .attr('fill', `url(#${patternId})`)
    .attr('pointer-events', 'none');
  return patternId;
}

// Define a state-independent "gloss" gradient: a soft top highlight fading to a
// faint bottom shade. Painted as an overlay rect on top of the flat state color,
// it gives every node a subtle 3D sheen regardless of its (changing) fill, so
// selection/search recoloring still works underneath.
function installNodeGlossDef(defs, idPrefix = 'pretty-lldb') {
  const gradientId = `${idPrefix}-node-gloss`;
  const gradient = defs
    .append('linearGradient')
    .attr('id', gradientId)
    .attr('x1', 0)
    .attr('y1', 0)
    .attr('x2', 0)
    .attr('y2', 1);
  const stops = [
    ['0%', '#ffffff', 0.22],
    ['46%', '#ffffff', 0.05],
    ['100%', '#000000', 0.13],
  ];
  for (const [offset, color, opacity] of stops) {
    gradient
      .append('stop')
      .attr('offset', offset)
      .attr('stop-color', color)
      .attr('stop-opacity', opacity);
  }
  return gradientId;
}

/* =====----- LIVE SNAPSHOT UPDATES ------------------------------------===== */
// A retained CodeLLDB webview streams refreshed snapshots through
// window.postMessage instead of reloading the document, so view state (camera,
// layout, theme) survives a refresh. Each visualizer supplies a
// `loadSnapshot(message)` that rebuilds its own datasets from the new payload;
// the shared handler takes care of filtering, info-panel refresh, and re-fit.

const LIVE_UPDATE_MESSAGE_TYPE = 'pretty-lldb/update';

function refreshInfoPanel(infoHtml) {
  if (typeof infoHtml !== 'string') return;
  const target = document.querySelector('.type-info-display');
  if (target) target.innerHTML = infoHtml;
}

function registerLiveUpdates(view, loadSnapshot) {
  // Live updates are only ever delivered by the CodeLLDB webview host. The
  // browser-fallback page (file://) can never legitimately receive one, so do
  // not listen there: any window holding a reference could otherwise inject a
  // snapshot whose infoHtml lands in innerHTML.
  if (typeof acquireVsCodeApi !== 'function') return;
  window.addEventListener('message', async (event) => {
    const message = event && event.data;
    if (!message || message.type !== LIVE_UPDATE_MESSAGE_TYPE || message.view !== view) {
      return;
    }
    try {
      await loadSnapshot(message);
      refreshInfoPanel(message.infoHtml);
    } catch (error) {
      console.error('Pretty LLDB live update failed:', error);
    }
  });
}

/* =====----- STARTUP DEPENDENCY CHECK ---------------------------------===== */
// The visualizer scripts share one global scope wired by template placeholder
// order; a missing bundled library otherwise fails with a console error nobody
// sees. Surface it on the page itself and return the missing names for tests.

function assertWebviewDependencies() {
  const missing = [];
  if (typeof d3 === 'undefined') missing.push('d3');
  if (typeof initGraphVisualizer === 'function' && typeof ELK === 'undefined') {
    missing.push('ELK');
  }
  if (!missing.length) return missing;

  const banner = document.createElement('div');
  banner.id = 'dependency-error';
  banner.textContent =
    `Pretty LLDB visualizer failed to load bundled libraries: ${missing.join(', ')}. ` +
    'The generated document is incomplete; re-run the LLDB command.';
  banner.style.cssText =
    'position:fixed;top:0;left:0;right:0;z-index:9999;padding:10px 16px;' +
    'background:#f7768e;color:#1a1b26;font:13px sans-serif;';
  document.body.appendChild(banner);
  console.error('Missing webview dependencies:', missing.join(', '));
  return missing;
}

/* =====----- INITIAL UI STATE -----------------------------------------===== */

document.addEventListener('DOMContentLoaded', () => {
  assertWebviewDependencies();
  const infoBox = document.getElementById('info-box');
  const toggleBtn = document.getElementById('toggle-info-btn');
  if (infoBox && toggleBtn) {
    infoBox.classList.add('hidden');
    toggleBtn.classList.remove('info-visible');
    toggleBtn.innerHTML = '⚙';
    toggleBtn.title = 'Show Info Panel';
  }
});
