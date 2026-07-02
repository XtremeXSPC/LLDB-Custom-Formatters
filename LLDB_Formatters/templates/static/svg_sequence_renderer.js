/* ================== SVG Sequence Renderer (Pretty LLDB) =================== */
// Rendering and interaction primitives for the contiguous-container (grid)
// view: arrays, vectors, stacks, queues, and ring/deque buffers. Like the list
// renderer this module owns the canvas only (layout, drawing, highlight state,
// export); panel orchestration lives in sequence_controller.js.
//
// Layout is deterministic: cells flow left-to-right and wrap into rows. Stored
// elements are drawn as filled cells; capacity beyond the size is drawn as free
// slots so the size-vs-capacity gap is visible. Front/rear markers are drawn
// only when the extractor provides them.

const SEQUENCE_GEOMETRY = {
  cellWidth: 72,
  cellHeight: 56,
  gap: 12,
  marginX: 48,
  marginY: 64,
  markerRise: 34,
  maxColumns: 16,
  duration: 380,
};

function _sequenceColors() {
  return typeof colorPalette !== 'undefined'
    ? colorPalette
    : {
        nodeDefault: '#7aa2f7',
        nodeBorder: '#565f89',
        nodeSelected: '#bb9af7',
        nodeSelectedBorder: '#9d7cd8',
        nodeAnimated: '#9ece6a',
        nodeSearchResult: '#f7768e',
        orange: '#e0af68',
        purple: '#bb9af7',
        textDefault: '#fff',
      };
}

function _columnCount(total, available) {
  const G = SEQUENCE_GEOMETRY;
  let fit = G.maxColumns;
  if (available && available > 0) {
    fit = Math.max(1, Math.floor((available - G.marginX) / (G.cellWidth + G.gap)));
  }
  return Math.max(1, Math.min(total || 1, fit, G.maxColumns));
}

function buildSequenceScene(payload, available) {
  const G = SEQUENCE_GEOMETRY;
  const rawCells = payload.cells || [];
  const columns = _columnCount(rawCells.length, available);

  const byId = new Map();
  const cells = rawCells.map((raw, i) => {
    const row = Math.floor(i / columns);
    const col = i % columns;
    const rawValue = String(raw.value ?? '');
    const labelInfo = makeSvgNodeLabel(rawValue, { maxLines: 2, maxChars: 9 });
    const cell = {
      id: String(raw.id ?? raw.index ?? i),
      index: raw.index ?? i,
      value: rawValue,
      labelLines: raw.state === 'free' ? [''] : labelInfo.lines,
      labelStructured: labelInfo.structured,
      address: String(raw.address ?? ''),
      state: raw.state === 'free' ? 'free' : 'filled',
      x: G.marginX + col * (G.cellWidth + G.gap),
      y: G.marginY + row * (G.cellHeight + G.gap + G.markerRise),
    };
    byId.set(cell.id, cell);
    return cell;
  });

  const markers = [];
  for (const raw of payload.markers || []) {
    const target = cells[raw.index];
    if (!target) continue;
    markers.push({
      id: `marker:${raw.label}:${raw.index}`,
      label: raw.label,
      x: target.x + G.cellWidth / 2,
      y: target.y - G.markerRise,
    });
  }

  const usedColumns = Math.min(columns, cells.length || 1);
  const rows = Math.max(1, Math.ceil(cells.length / columns));
  const width = G.marginX * 2 + usedColumns * (G.cellWidth + G.gap);
  const height = G.marginY * 2 + rows * (G.cellHeight + G.gap + G.markerRise);
  return { cells, markers, byId, width, height, columns };
}

function createSequenceView(container, options = {}) {
  const G = SEQUENCE_GEOMETRY;
  const C = _sequenceColors();
  const onCellClick = options.onCellClick || (() => {});

  let scene = { cells: [], markers: [], byId: new Map(), width: 0, height: 0 };
  let highlight = { selected: null, current: null, search: new Set() };
  let lastPayload = { cells: [], markers: [] };

  const svg = d3
    .select(container)
    .append('svg')
    .attr('class', 'sequence-svg')
    .attr('width', '100%')
    .attr('height', '100%');

  const defs = svg.append('defs');
  defs
    .append('marker')
    .attr('id', 'seq-marker-arrow')
    .attr('viewBox', '0 0 10 10')
    .attr('refX', 9)
    .attr('refY', 5)
    .attr('markerWidth', 7)
    .attr('markerHeight', 7)
    .attr('orient', 'auto-start-reverse')
    .append('path')
    .attr('d', 'M0,0 L10,5 L0,10 z')
    .attr('fill', C.orange);

  // Shared scene chrome (dot-grid backdrop + cell gloss), matching the tree,
  // graph, and list views so all four canvases read as one product.
  const defPrefix =
    typeof uniqueSvgDefPrefix === 'function' ? uniqueSvgDefPrefix('sequence') : 'pretty-lldb-seq';
  let cellGlossId = `${defPrefix}-node-gloss`;
  if (typeof installNodeGlossDef === 'function') cellGlossId = installNodeGlossDef(defs, defPrefix);
  if (typeof installCanvasBackdrop === 'function') installCanvasBackdrop(svg, defs, defPrefix);

  const root = svg.append('g').attr('class', 'sequence-root');
  const markerLayer = root.append('g').attr('class', 'marker-layer');
  const cellLayer = root.append('g').attr('class', 'cell-layer');

  const zoom = d3
    .zoom()
    .scaleExtent([0.2, 2.5])
    .on('zoom', (event) => root.attr('transform', event.transform));
  svg.call(zoom);

  function _cellFill(d) {
    if (d.state === 'free') return 'transparent';
    if (d.id === highlight.selected) return C.nodeSelected;
    if (d.id === highlight.current) return C.nodeAnimated;
    if (highlight.search.has(d.id)) return C.nodeSearchResult;
    return C.nodeDefault;
  }

  function _cellStroke(d) {
    if (d.state === 'free') return C.nodeBorder;
    if (d.id === highlight.selected) return C.nodeSelectedBorder || C.purple;
    return C.nodeBorder;
  }

  function draw(animate) {
    const dur = animate ? G.duration : 0;

    // ----- Markers (front/rear) ----- //
    const markers = markerLayer.selectAll('g.seq-marker').data(scene.markers, (d) => d.id);
    markers.exit().transition().duration(dur).style('opacity', 0).remove();
    const markerEnter = markers.enter().append('g').attr('class', 'seq-marker').style('opacity', 0);
    markerEnter
      .append('text')
      .attr('class', 'seq-marker-label')
      .attr('text-anchor', 'middle')
      .attr('font-size', 12)
      .attr('font-weight', 700)
      .attr('fill', C.orange)
      .attr('dy', '-0.6em')
      .text((d) => d.label);
    markerEnter
      .append('line')
      .attr('class', 'seq-marker-stem')
      .attr('stroke', C.orange)
      .attr('stroke-width', 2)
      .attr('marker-end', 'url(#seq-marker-arrow)')
      .attr('y1', 4)
      .attr('y2', G.markerRise - 4);
    markerEnter
      .merge(markers)
      .transition()
      .duration(dur)
      .style('opacity', 1)
      .attr('transform', (d) => `translate(${d.x},${d.y})`);

    // ----- Cells ----- //
    const cells = cellLayer.selectAll('g.seq-cell').data(scene.cells, (d) => d.id);
    cells.exit().transition().duration(dur).style('opacity', 0).remove();
    const cellEnter = cells
      .enter()
      .append('g')
      .attr('class', 'seq-cell')
      .style('cursor', (d) => (d.state === 'free' ? 'default' : 'pointer'))
      .style('opacity', 0)
      .on('click', (event, d) => {
        if (d.state !== 'free') onCellClick(d);
      });
    cellEnter
      .append('rect')
      .attr('class', 'seq-box')
      .attr('width', G.cellWidth)
      .attr('height', G.cellHeight)
      .attr('rx', 6)
      .attr('stroke-width', 2)
      .attr('stroke-dasharray', (d) => (d.state === 'free' ? '5 4' : null));
    // Gloss sheen over stored cells only; free (capacity) slots stay flat so the
    // size-vs-capacity gap reads clearly.
    cellEnter
      .append('rect')
      .attr('class', 'seq-gloss')
      .attr('width', G.cellWidth)
      .attr('height', G.cellHeight)
      .attr('rx', 6)
      .attr('fill', `url(#${cellGlossId})`)
      .attr('pointer-events', 'none');
    cellEnter
      .append('text')
      .attr('class', 'seq-index')
      .attr('x', 6)
      .attr('y', 14)
      .attr('font-size', 11)
      .attr('fill', C.nodeBorder)
      .text((d) => d.index);
    cellEnter
      .append('text')
      .attr('class', 'seq-value')
      .attr('text-anchor', 'middle')
      .attr('x', G.cellWidth / 2)
      .attr('y', G.cellHeight / 2 + 6)
      .attr('font-size', 15);
    cellEnter.append('title');

    const cellAll = cellEnter.merge(cells);
    cellAll
      .transition()
      .duration(dur)
      .style('opacity', 1)
      .attr('transform', (d) => `translate(${d.x},${d.y})`);
    cellAll
      .select('text.seq-value')
      .attr('font-size', (d) => (d.labelStructured ? 12 : 15))
      .call(applySvgMultilineLabel, {
        x: G.cellWidth / 2,
        y: G.cellHeight / 2 + 7,
        lineHeight: 12,
      });
    cellAll.select('text.seq-index').text((d) => d.index);
    cellAll.select('rect.seq-gloss').style('display', (d) => (d.state === 'free' ? 'none' : null));
    cellAll
      .select('title')
      .text((d) =>
        d.state === 'free'
          ? `index: ${d.index}\n(free slot)`
          : `index: ${d.index}\nvalue: ${d.value}\naddress: ${d.address}`
      );
    applyColors();
  }

  function applyColors() {
    cellLayer
      .selectAll('g.seq-cell')
      .select('rect.seq-box')
      .transition('recolor')
      .duration(160)
      .attr('fill', (d) => _cellFill(d))
      .attr('stroke', (d) => _cellStroke(d));
    cellLayer
      .selectAll('g.seq-cell')
      .select('text.seq-value')
      .attr('fill', (d) => (d.id === highlight.selected ? '#1a1b26' : C.textDefault));
  }

  function fit() {
    const node = svg.node();
    if (!node) return;
    const w = node.clientWidth || scene.width;
    const h = node.clientHeight || scene.height;
    const scale = Math.min(
      1.4,
      (w - 40) / Math.max(1, scene.width),
      (h - 40) / Math.max(1, scene.height)
    );
    const tx = (w - scene.width * scale) / 2;
    const ty = (h - scene.height * scale) / 2;
    svg
      .transition()
      .duration(G.duration)
      .call(
        zoom.transform,
        d3.zoomIdentity.translate(Math.max(16, tx), Math.max(16, ty)).scale(scale)
      );
  }

  function _available() {
    const node = svg.node();
    return node ? node.clientWidth : 0;
  }

  return {
    render(payload) {
      lastPayload = payload;
      scene = buildSequenceScene(payload, _available());
      highlight = { selected: null, current: null, search: new Set() };
      draw(false);
      fit();
    },
    update(payload) {
      lastPayload = payload;
      const keep = highlight.selected;
      scene = buildSequenceScene(payload, _available());
      highlight.selected = scene.byId.has(keep) ? keep : null;
      highlight.current = null;
      draw(true);
    },
    fit,
    zoomBy(factor) {
      svg.transition().duration(180).call(zoom.scaleBy, factor);
    },
    metrics() {
      const capacity = scene.cells.length;
      const size = scene.cells.filter((c) => c.state === 'filled').length;
      return { size, capacity, load: capacity ? size / capacity : 0 };
    },
    orderedCells() {
      return scene.cells.filter((c) => c.state === 'filled').map((c) => ({ ...c }));
    },
    neighbors(id) {
      const cell = scene.byId.get(id);
      if (!cell) return { prev: null, next: null };
      const prev = scene.byId.get(String(cell.index - 1));
      const next = scene.byId.get(String(cell.index + 1));
      return {
        prev: prev && prev.state === 'filled' ? prev : null,
        next: next && next.state === 'filled' ? next : null,
      };
    },
    select(id) {
      highlight.selected = id;
      applyColors();
    },
    clearSelection() {
      highlight.selected = null;
      applyColors();
    },
    setSearch(ids) {
      highlight.search = new Set(ids || []);
      applyColors();
    },
    setCurrent(id) {
      highlight.current = id;
      applyColors();
    },
    exportPNG(filename = 'sequence.png') {
      _exportSequencePng(svg.node(), scene, filename);
    },
  };
}

function _exportSequencePng(svgNode, scene, filename) {
  try {
    const clone = svgNode.cloneNode(true);
    clone.setAttribute('width', scene.width);
    clone.setAttribute('height', scene.height);
    clone.querySelector('.sequence-root')?.removeAttribute('transform');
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
