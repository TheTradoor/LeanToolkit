import { MAX_BYTES, compareRuns } from './portable.js';

const $ = s => document.querySelector(s);
function element(tag, text, cls) { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; if (cls) e.className = cls; return e; }
function saveJSON(value, name) { const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2) + '\n'], { type: 'application/json' })); const a = element('a'); a.href = url; a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
function validate(text) {
  return new Promise((resolve, reject) => {
    const worker = new Worker('/assets/report-worker.js', { type: 'module' });
    const timer = setTimeout(() => { worker.terminate(); reject(new Error('Report validation exceeded 30 seconds. Try a smaller report.')); }, 30000);
    const finish = () => { clearTimeout(timer); worker.terminate(); };
    worker.onmessage = ({ data }) => { finish(); if (data.error) reject(new Error(data.error)); else resolve(data.result); };
    worker.onerror = () => { finish(); reject(new Error('The report validator could not start. Reload this page.')); };
    worker.postMessage({ id: 1, text });
  });
}
export function initWorkspace(onDataset, onInspect, onFailure) {
  const reports = { a: null, b: null }, serial = { a: 0, b: 0 };
  let selected = 'a', comparison = null, page = 0;
  function inspect() {
    if (reports[selected]) onDataset(reports[selected].data, reports[selected].origin, selected);
    document.querySelectorAll('[data-slot]').forEach(b => { b.classList.toggle('active', b.dataset.slot === selected); b.setAttribute('aria-pressed', String(b.dataset.slot === selected)); });
  }
  function metadata(slot) {
    const { data, origin, name } = reports[slot]; const r = data.report;
    $(`#report-${slot}-title`).textContent = name;
    $(`#report-${slot}-meta`).textContent = `${r.upstream_revision.slice(0, 12)} · ${r.fixture_count} cases · ${r.status.toUpperCase()}`;
    $(`#report-${slot}-origin`).textContent = origin === 'bundled' ? 'Bundled execution evidence · integrity checked' : 'Local import · consistency checked · origin unverified';
    const select = $(`#compare-mode-${slot}`), oldMode = select.value; select.replaceChildren();
    for (const mode of data.modes) { const option = element('option', mode === 'fixed' ? 'Patched model' : 'Upstream model'); option.value = mode; select.append(option); }
    select.value = data.modes.includes(oldMode) ? oldMode : data.modes.includes('fixed') ? 'fixed' : data.modes[0];
  }
  async function load(slot, text, name, origin, token, preferredMode = null) {
    $(`#report-${slot}-error`).textContent = 'Checking report…';
    try {
      const data = await validate(text);
      if (serial[slot] !== token) return;
      reports[slot] = { data, name, origin }; metadata(slot);
      if (data.modes.includes(preferredMode)) $(`#compare-mode-${slot}`).value = preferredMode; $(`#report-${slot}-error`).textContent = '';
      inspect(); recompute();
    } catch (e) {
      if (serial[slot] !== token) return;
      $(`#report-${slot}-error`).textContent = `Report rejected: ${e.message} ${reports[slot] ? 'The previous report is still loaded.' : ''}`;
      if (!reports.a && !reports.b) onFailure(e);
    }
  }
  async function bundled(slot, url, name, preferredMode = null) {
    const token = ++serial[slot];
    try { const response = await fetch(url); if (!response.ok) throw new Error(`Request returned ${response.status}.`); await load(slot, await response.text(), name, 'bundled', token, preferredMode); }
    catch (e) { if (serial[slot] === token) { $(`#report-${slot}-error`).textContent = `Bundled report unavailable: ${e.message}`; if (!reports.a && !reports.b) onFailure(e); } }
  }
  function restore() {
    selected = 'a';
    for (const slot of ['a', 'b']) $(`#import-${slot}`).value = '';
    bundled('a', '/downloads/reference-portable.json', 'Reference · 29a39bb');
    bundled('b', '/downloads/candidate-portable.json', 'Candidate · 3362ad7');
  }
  for (const slot of ['a', 'b']) $(`#import-${slot}`).addEventListener('change', async event => {
    const file = event.target.files[0]; if (!file) return;
    const token = ++serial[slot];
    if (file.size > MAX_BYTES) { $(`#report-${slot}-error`).textContent = 'Report exceeds 64 MiB. The previous report is unchanged.'; event.target.value = ''; return; }
    try { await load(slot, await file.text(), file.name, 'local', token); }
    catch (e) { if (serial[slot] === token) $(`#report-${slot}-error`).textContent = `Could not read file: ${e.message}`; }
    event.target.value = '';
  });
  document.querySelectorAll('[data-slot]').forEach(b => b.addEventListener('click', () => { selected = b.dataset.slot; inspect(); }));
  $('#reset-bundled').addEventListener('click', restore);
  $('#compare-upstream-fix').addEventListener('click', () => {
    selected = 'b';
    bundled('a', '/downloads/pre-fix-portable.json', 'Before fix · 5e12d4a');
    bundled('b', '/downloads/latest-portable.json', 'Upstream fix · 1a7b89d');
  });
  $('#compare-native-fix').addEventListener('click', () => {
    selected = 'b';
    bundled('a', '/downloads/historical-native-portable.json', 'Historical model · 29a39bb', 'baseline');
    bundled('b', '/downloads/native-portable.json', 'Native model · dd409de', 'baseline');
  });
  function recompute() {
    page = 0;
    if (!reports.a || !reports.b) return;
    try { comparison = compareRuns(reports.a.data, $('#compare-mode-a').value, reports.b.data, $('#compare-mode-b').value); }
    catch (e) { comparison = { compatible: false, reasons: [e.message], rows: [], artifacts: [] }; }
    const summary = $('#comparison-summary'); summary.replaceChildren();
    const notice = $('#comparison-notice'); notice.classList.toggle('blocked', !comparison.compatible);
    $('#download-comparison').disabled = !comparison.compatible;
    $('#artifact-deltas').replaceChildren();
    if (!comparison.compatible) notice.textContent = 'Comparison withheld. ' + comparison.reasons.join(' ');
    else {
      const c = comparison;
      notice.textContent = `${c.rows.length} identical-input cases compared. ${c.changedInputs} changed inputs excluded; ${c.added} added; ${c.removed} removed. ` + c.reasons.join(' ');
      for (const [name, count, cls] of [['REGRESSIONS', c.rows.filter(r => r.verdict === 'regression').length, 'coral-text'], ['RESOLVED', c.rows.filter(r => r.verdict === 'resolved').length, 'lime-text'], ['OUTPUT CHANGES', c.rows.filter(r => r.outputChanged).length, ''], ['CU CHANGES', c.performanceComparable ? c.rows.filter(r => r.cuDelta !== 0).length : 'N/A', '']]) {
        const div = element('div'); div.append(element('span', name, 'mono muted'), element('strong', String(count), cls)); summary.append(div);
      }
      for (const a of c.artifacts) {
        const block = element('div'); block.append(element('span', a.name, 'mono'));
        const available = a.before !== null && a.after !== null;
        block.append(element('strong', available ? `${a.before.toLocaleString()} → ${a.after.toLocaleString()} bytes` : 'Size metadata unavailable'));
        const delta = available ? a.after - a.before : null;
        block.append(element('small', available ? `${delta > 0 ? '+' : ''}${delta} bytes · ${a.beforeHash === a.afterHash ? 'same' : 'different'} binary hash` : 'Older reports may not include binary sizes.'));
        $('#artifact-deltas').append(block);
      }
    }
    renderComparison();
  }
  function renderComparison() {
    const tbody = $('#comparison-rows'); tbody.replaceChildren();
    const value = $('#comparison-filter').value, query = $('#comparison-search').value.trim().toLowerCase();
    const filtered = (comparison?.rows ?? []).filter(r => r.id.toLowerCase().includes(query) && (value === 'all' || value === 'changed' && (r.verdict !== 'unchanged' || r.cuDelta !== null && r.cuDelta !== 0) || value === 'output-changed' && r.outputChanged || value === 'cu-changed' && r.cuDelta !== null && r.cuDelta !== 0 || r.verdict === value));
    page = Math.max(0, Math.min(page, Math.ceil(filtered.length / 8) - 1));
    for (const row of filtered.slice(page * 8, page * 8 + 8)) {
      const tr = element('tr'); const id = element('td', row.id, 'case-id'); id.title = row.id; tr.append(id);
      const status = element('td', row.verdict.replaceAll('-', ' ').toUpperCase(), row.verdict === 'regression' ? 'coral-text' : row.verdict === 'resolved' ? 'lime-text' : ''); tr.append(status);
      tr.append(element('td', row.cuDelta === null ? 'N/A' : `${row.cuDelta > 0 ? '+' : ''}${row.cuDelta}`, 'mono'));
      const action = element('td'), button = element('button', 'Inspect', 'inspect-button'); button.setAttribute('aria-label', `Inspect candidate ${row.id}`);
      button.addEventListener('click', () => { selected = 'b'; inspect(); const data = reports.b.data; onInspect(data.cases.find(c => c.fixture.id === row.id), $('#compare-mode-b').value); });
      action.append(button); tr.append(action); tbody.append(tr);
    }
    if (!filtered.length) { const tr = element('tr'), td = element('td', comparison?.compatible ? 'No comparable cases match this filter.' : 'Load two compatible reports to compare their results.', 'empty-state'); td.colSpan = 4; tr.append(td); tbody.append(tr); }
    $('#comparison-page').textContent = filtered.length ? `${page * 8 + 1}–${Math.min(page * 8 + 8, filtered.length)} of ${filtered.length} cases` : '0 cases';
    $('#comparison-prev').disabled = page === 0; $('#comparison-next').disabled = (page + 1) * 8 >= filtered.length;
  }
  for (const slot of ['a', 'b']) $(`#compare-mode-${slot}`).addEventListener('change', recompute);
  $('#comparison-filter').addEventListener('change', () => { page = 0; renderComparison(); });
  $('#comparison-search').addEventListener('input', () => { page = 0; renderComparison(); });
  $('#comparison-prev').addEventListener('click', () => { page--; renderComparison(); });
  $('#comparison-next').addEventListener('click', () => { page++; renderComparison(); });
  $('#download-comparison').addEventListener('click', () => {
    if (!comparison?.compatible) return;
    saveJSON({ format: 'lean-svm-check/comparison', version: 1, origin: 'browser-derived; imported execution origin not authenticated', reference: { revision: reports.a.data.report.upstream_revision, mode: $('#compare-mode-a').value, fixture_sha256: reports.a.data.report.fixture_sha256 }, candidate: { revision: reports.b.data.report.upstream_revision, mode: $('#compare-mode-b').value, fixture_sha256: reports.b.data.report.fixture_sha256 }, comparison }, 'lean-svm-comparison.json');
  });
  restore();
}
