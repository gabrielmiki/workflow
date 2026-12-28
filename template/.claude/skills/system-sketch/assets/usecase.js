// Draws a UML use case diagram in the style of Documenting Software
// Architectures, Figure 8.2: grey system boundary, oval use cases, stick-figure
// actors (primary on the left, secondary on the right), and a key.
// Pure function: works in the review board and in Node
// (node -e 'require("./usecase.js")...') to write the .svg for the view file.
//
// spec = {
//   system: "Phone System",
//   primary:   [{ id: "A1", name: "Caller" }],
//   secondary: [{ id: "A2", name: "Callee" }],
//   cases:     [{ id: "UC-01", name: "Make a basic call" }],
//   links:     [["A1", "UC-01"], ["UC-01", "A2"]],        // associations
//   generalizations: [["A3", "A2"]],                       // child, parent (actors on one side)
//   relations: [["UC-03", "UC-01", "extend"]]              // from, to, "include" | "extend"
// }
(function (root) {
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  function wrap(text, max) {
    const words = String(text).split(/\s+/), lines = [];
    let line = '';
    for (const w of words) {
      if ((line + ' ' + w).trim().length > max && line) { lines.push(line); line = w; }
      else line = (line + ' ' + w).trim();
    }
    if (line) lines.push(line);
    return lines;
  }

  function actor(x, y, a) {
    const label = wrap(a.name, 14).map((l, i) => `<text x="${x}" y="${y + 44 + i * 15}" text-anchor="middle">${esc(l)}</text>`).join('');
    return `<g class="uc-actor" data-id="${esc(a.id)}">
      <circle cx="${x}" cy="${y - 22}" r="7" fill="#fff" stroke="#000"/>
      <line x1="${x}" y1="${y - 15}" x2="${x}" y2="${y + 8}" stroke="#000"/>
      <line x1="${x - 14}" y1="${y - 8}" x2="${x + 14}" y2="${y - 8}" stroke="#000"/>
      <line x1="${x}" y1="${y + 8}" x2="${x - 11}" y2="${y + 26}" stroke="#000"/>
      <line x1="${x}" y1="${y + 8}" x2="${x + 11}" y2="${y + 26}" stroke="#000"/>
      ${label}</g>`;
  }

  function renderUseCaseSvg(spec) {
    const cases = spec.cases || [], prim = spec.primary || [], sec = spec.secondary || [];
    const rx = 92, ry = 30, gap = 84;
    const rels = spec.relations || [];
    const boxX = 150, boxW = 360 + 56 * rels.length, cx = boxX + 180, top = 70;
    const caseY = {}, actorPos = {};
    cases.forEach((c, i) => { caseY[c.id] = top + 40 + i * gap; });
    const boxH = Math.max(cases.length * gap + 40, 160);
    const mid = top + boxH / 2;
    const place = (list, x) => list.forEach((a, i) => {
      const span = (list.length - 1) * 120;
      actorPos[a.id] = { x, y: mid - span / 2 + i * 120 };
    });
    place(prim, 70);
    place(sec, boxX + boxW + 90);
    const keyX = boxX + boxW + (sec.length ? 170 : 50);
    const width = keyX + 230, height = Math.max(top + boxH + 30, 380);

    const out = [];
    out.push(`<rect x="${boxX}" y="${top}" width="${boxW}" height="${boxH}" fill="#efefef" stroke="#000"/>`);
    out.push(`<text x="${cx}" y="${top + 22}" text-anchor="middle">${esc(spec.system)}</text>`);

    // associations: actor edge to oval edge
    for (const [a, b] of spec.links || []) {
      const [act, uc] = actorPos[a] ? [a, b] : [b, a];
      const p = actorPos[act], y = caseY[uc];
      if (!p || y == null) continue;
      const left = p.x < cx;
      const x1 = p.x + (left ? 16 : -16), y1 = p.y - 6;
      const dx = cx - x1, dy = y - y1, s = 1 / Math.sqrt((dx / rx) ** 2 + (dy / ry) ** 2);
      out.push(`<line x1="${x1}" y1="${y1}" x2="${cx - dx * s}" y2="${y - dy * s}" stroke="#000"/>`);
    }
    // include / extend between ovals: from the right end of one oval, around
    // the right side, into the right end of the other, entering horizontally
    // endpoints shared by several relations are spread vertically
    const ends = {};
    rels.forEach(([f, to]) => { ends[f] = (ends[f] || 0) + 1; ends[to] = (ends[to] || 0) + 1; });
    const used = {};
    const endY = id => { const n = ends[id], k = used[id] = (used[id] || 0) + 1; return caseY[id] + (k - (n + 1) / 2) * 12; };
    const span = r => Math.abs((caseY[r[0]] ?? 0) - (caseY[r[1]] ?? 0));
    [...rels].sort((a, b) => span(a) - span(b)).forEach(([from, to, kind], i) => {
      if (caseY[from] == null || caseY[to] == null) return;
      const y1 = endY(from), y2 = endY(to);
      const x1 = cx + rx * Math.sqrt(Math.max(0, 1 - ((y1 - caseY[from]) / ry) ** 2));
      const x2 = cx + rx * Math.sqrt(Math.max(0, 1 - ((y2 - caseY[to]) / ry) ** 2));
      const ctrl = cx + rx + 44 + i * 56, peak = Math.max(x1, x2) + 0.75 * (ctrl - Math.max(x1, x2));
      out.push(`<path d="M ${x1} ${y1} C ${ctrl} ${y1}, ${ctrl} ${y2}, ${x2 + 1} ${y2}" fill="none" stroke="#000" stroke-dasharray="6 4" marker-end="url(#uc-open)"/>`);
      out.push(`<text x="${peak}" y="${(y1 + y2) / 2 + 4}" text-anchor="middle" font-size="11" fill="#000" stroke="#efefef" stroke-width="3" paint-order="stroke">«${esc(kind)}»</text>`);
    });
    // ovals
    for (const c of cases) {
      const y = caseY[c.id], lines = wrap(c.name, 18);
      const text = lines.map((l, i) => `<text x="${cx}" y="${y + 5 + (i - (lines.length - 1) / 2) * 16}" text-anchor="middle">${esc(l)}</text>`).join('');
      out.push(`<g class="uc-case" data-id="${esc(c.id)}"><ellipse cx="${cx}" cy="${y}" rx="${rx}" ry="${ry}" fill="#fff" stroke="#000"/>${text}</g>`);
    }
    // generalizations between actors
    for (const [child, parent] of spec.generalizations || []) {
      const c = actorPos[child], p = actorPos[parent];
      if (!c || !p) continue;
      const down = c.y > p.y;
      out.push(`<line x1="${c.x}" y1="${c.y + (down ? -32 : 30)}" x2="${p.x}" y2="${p.y + (down ? 62 : -32)}" stroke="#000" marker-end="url(#uc-hollow)"/>`);
    }
    for (const a of prim.concat(sec)) out.push(actor(actorPos[a.id].x, actorPos[a.id].y, a));

    // key
    const keyUse = { gen: (spec.generalizations || []).length, rel: rels.length };
    const rows = [
      `<ellipse cx="${keyX + 40}" cy="ROW" rx="26" ry="11" fill="#fff" stroke="#000"/><text x="${keyX + 82}" y="ROW+4">Use case</text>`,
      `${actor(keyX + 40, 0, { id: '', name: '' }).replace(/<g[^>]*>/, '<g transform="translate(0,ROW) scale(1)">')}<text x="${keyX + 82}" y="ROW+4">Actor</text>`,
      `<line x1="${keyX + 14}" y1="ROW" x2="${keyX + 66}" y2="ROW" stroke="#000"/><text x="${keyX + 82}" y="ROW+4">Association</text>`,
    ];
    if (keyUse.gen) rows.push(`<line x1="${keyX + 14}" y1="ROW" x2="${keyX + 66}" y2="ROW" stroke="#000" marker-end="url(#uc-hollow)"/><text x="${keyX + 82}" y="ROW+4">Generalization</text>`);
    if (keyUse.rel) rows.push(`<line x1="${keyX + 14}" y1="ROW" x2="${keyX + 66}" y2="ROW" stroke="#000" stroke-dasharray="5 4" marker-end="url(#uc-open)"/><text x="${keyX + 82}" y="ROW+4">Include / extend</text>`);
    rows.push(`<rect x="${keyX + 28}" y="ROW-14" width="24" height="30" fill="#efefef" stroke="#000"/><text x="${keyX + 82}" y="ROW+4">System boundary</text>`);
    const keyTop = top + 10, rowH = 46, keyH = 40 + rows.length * rowH;
    out.push(`<path d="M ${keyX} ${keyTop} h 198 l 12 12 v ${keyH - 12} h -210 z" fill="#fff" stroke="#000"/><path d="M ${keyX + 198} ${keyTop} v 12 h 12" fill="none" stroke="#000"/>`);
    out.push(`<text x="${keyX + 12}" y="${keyTop + 24}"><tspan font-weight="bold">Key</tspan> (UML)</text>`);
    rows.forEach((r, i) => {
      const y = keyTop + 56 + i * rowH;
      out.push(r.replace(/ROW([+-]\d+)?/g, (m, d) => String(y + (d ? Number(d) : 0))));
    });

    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${Math.max(height, keyTop + keyH + 20)}" width="${width}" font-family="Helvetica, Arial, sans-serif" font-size="13">
<defs>
  <marker id="uc-hollow" viewBox="0 0 12 12" refX="11" refY="6" markerWidth="12" markerHeight="12" orient="auto"><path d="M1 1 L11 6 L1 11 z" fill="#fff" stroke="#000"/></marker>
  <marker id="uc-open" viewBox="0 0 12 12" refX="11" refY="6" markerWidth="11" markerHeight="11" markerUnits="userSpaceOnUse" orient="auto"><path d="M1 1.5 L11 6 L1 10.5" fill="none" stroke="#000" stroke-width="1.2"/></marker>
</defs>
${out.join('\n')}
</svg>`;
  }

  root.renderUseCaseSvg = renderUseCaseSvg;
  if (typeof module !== 'undefined') module.exports = { renderUseCaseSvg };
})(typeof window !== 'undefined' ? window : globalThis);
