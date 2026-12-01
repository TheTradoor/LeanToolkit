import { outputValue, filterCases, hex, littleEndian } from './evidence-utils.js';
import { initWorkspace } from './workspace.js';
import { startScene } from './motion.js';

const $ = selector => document.querySelector(selector);
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
if (!reduced.matches && 'IntersectionObserver' in window) {
  document.documentElement.classList.add('js-motion');
  const observer = new IntersectionObserver(entries => entries.forEach(e => {
    if (e.isIntersecting) { e.target.classList.add('visible'); observer.unobserve(e.target); }
  }), { threshold: 0.07 });
  document.querySelectorAll('.reveal').forEach(el => observer.observe(el));
}
if ($('#ascii-scene')) startScene($('#ascii-scene'), $('#motion-toggle'));

let evidence = null;
let mode = 'baseline';
let filter = 'all';
let page = 0;
let selected = null;
const pageSize = 8;
let toastTimer;
function toast(message) {
  $('#toast').textContent = message; $('#toast').classList.add('show');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $('#toast').classList.remove('show'), 3500);
}
function el(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (className) element.className = className;
  return element;
}
function setActive(selector, target) {
  document.querySelectorAll(selector).forEach(button => {
    const active = button === target;
    button.classList.toggle('active', active); button.setAttribute('aria-pressed', String(active));
  });
}
function renderCases() {
  if (!evidence) return;
  const cases = filterCases(evidence.cases, mode, filter, $('#case-search').value);
  const run = evidence.report.runs.find(r => r.mode === mode);
  $('#count-total').replaceChildren(document.createTextNode(String(run.total)));
  $('#inspected-revision').textContent = evidence.report.upstream_revision.slice(0, 12);
  $('#count-passed').textContent = run.passed;
  $('#count-failed').textContent = run.failed;
  $('#count-failed').classList.toggle('coral-text', run.failed > 0);
  $('#count-failed').classList.toggle('lime-text', run.failed === 0);
  page = Math.max(0, Math.min(page, Math.ceil(cases.length / pageSize) - 1));
  const rows = $('#case-rows'); rows.replaceChildren();
  for (const c of cases.slice(page * pageSize, (page + 1) * pageSize)) {
    const r = c[mode]; const tr = el('tr');
    const id = el('td', c.fixture.id, 'case-id'); id.title = c.fixture.id; tr.append(id);
    for (const record of [r.model, r.runtime]) {
      const value = outputValue(record, c.fixture.kind);
      const td = el('td', value, 'operation-value'); td.title = value; tr.append(td);
    }
    const status = el('td'); status.append(el('span', r.passed ? 'MATCHED' : 'MISMATCH', `result-badge${r.passed ? '' : ' fail'}`)); tr.append(status);
    const action = el('td'); const button = el('button', 'Inspect', 'inspect-button');
    button.setAttribute('aria-label', `Inspect ${c.fixture.id}`); button.addEventListener('click', () => showCase(c));
    action.append(button); tr.append(action); rows.append(tr);
  }
  if (!cases.length) {
    const tr = el('tr'); const td = el('td', 'No cases match these filters. Try another case ID or result filter.', 'empty-state');
    td.colSpan = 5; tr.append(td); rows.append(tr);
  }
  $('#page-status').textContent = cases.length ? `${page * pageSize + 1}–${Math.min((page + 1) * pageSize, cases.length)} of ${cases.length} cases` : '0 cases';
  $('#prev-page').disabled = page === 0;
  $('#next-page').disabled = (page + 1) * pageSize >= cases.length;
}
function addInfo(container, label, value, cls = '') {
  const p = el('p'); p.append(el('b', `${label}: `), el('span', value, cls)); container.append(p);
}
function showCase(c) {
  selected = { ...c, displayed_mode: mode };
  const r = c[mode];
  $('#case-title').textContent = c.fixture.id;
  $('#case-context').textContent = `${mode === 'baseline' ? 'Upstream' : 'Patched'} model · ${r.passed ? 'Matched independent reference' : 'Mismatch recorded'} · ${r.runtime.compute_units} compute units`;
  const detail = $('#case-detail'); detail.replaceChildren();
  const outputs = el('div', undefined, 'detail-results');
  for (const [label, record] of [['LEAN MODEL', r.model], ['sBPF RUNTIME', r.runtime], ['REFERENCE', r.expected]]) {
    const block = el('div'); block.append(el('span', label), el('strong', outputValue(record, c.fixture.kind)), el('small', `Exit code: ${record.code} · Lamports: ${record.lamports}`)); outputs.append(block);
  }
  detail.append(outputs);
  const info = el('div', undefined, 'detail-info');
  if (c.fixture.kind === 'memcmp' && c.fixture.data.length === 136) {
    const n = Number(littleEndian(c.fixture.data.slice(0, 8)));
    addInfo(info, 'Comparison length', `${n} bytes`);
    if (n <= 64) { addInfo(info, 'Input A (hex)', hex(c.fixture.data.slice(8, 8 + n)) || '(empty)'); addInfo(info, 'Input B (hex)', hex(c.fixture.data.slice(72, 72 + n)) || '(empty)'); }
  } else if (c.fixture.kind === 'arithmetic' && c.fixture.data.length === 25) {
    const names = { 0: 'checked addition', 1: 'checked subtraction', 2: 'floor multiply/divide', 4: 'integer square root' };
    addInfo(info, 'Operation', names[c.fixture.data[0]] || `invalid opcode ${c.fixture.data[0]}`);
    addInfo(info, 'Operands', `a=${littleEndian(c.fixture.data.slice(1, 9))} · b=${littleEndian(c.fixture.data.slice(9, 17))} · denominator=${littleEndian(c.fixture.data.slice(17, 25))}`);
  }
  addInfo(info, 'State account writable', String(c.fixture.writable));
  addInfo(info, 'State before (hex)', hex(c.fixture.state), 'state-hex');
  addInfo(info, 'Model state after (hex)', hex(r.model.data), 'state-hex');
  addInfo(info, 'Runtime state after (hex)', hex(r.runtime.data), 'state-hex');
  addInfo(info, 'Reference state after (hex)', hex(r.expected.data), 'state-hex');
  addInfo(info, 'Runtime owner / executable preserved', `${r.runtime.owner_unchanged} / ${r.runtime.executable_unchanged}`);
  if (r.reasons.length) addInfo(info, 'Disagreements', r.reasons.join(', '));
  if (r.model.code !== 0 || r.runtime.code !== 0) addInfo(info, 'Error comparison', 'Program state is compared after rollback. Transaction fees are outside this projection.');
  detail.append(info);
  $('#case-raw').textContent = JSON.stringify(selected, null, 2);
  $('#case-dialog details').open = false;
  $('#case-dialog').showModal();
}
document.querySelectorAll('[data-mode]').forEach(button => button.addEventListener('click', () => {
  mode = button.dataset.mode; page = 0; setActive('[data-mode]', button); renderCases();
}));
document.querySelectorAll('[data-filter]').forEach(button => button.addEventListener('click', () => {
  filter = button.dataset.filter; page = 0; setActive('[data-filter]', button); renderCases();
}));
$('#case-search').addEventListener('input', () => { page = 0; renderCases(); });
$('#prev-page').addEventListener('click', () => { page--; renderCases(); });
$('#next-page').addEventListener('click', () => { page++; renderCases(); });
$('#close-case').addEventListener('click', () => $('#case-dialog').close());
$('#case-dialog').addEventListener('click', event => {
  if (event.target === $('#case-dialog')) {
    const r = event.target.getBoundingClientRect();
    if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) event.target.close();
  }
});
$('#download-case').addEventListener('click', () => {
  if (!selected) return;
  const blob = new Blob([JSON.stringify(selected, null, 2) + '\n'], { type: 'application/json' });
  const url = URL.createObjectURL(blob); const a = el('a'); a.href = url;
  a.download = selected.fixture.id.replace(/[^a-z0-9_-]/gi, '-') + '.json';
  a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
});
for (const [id, fixed] of [['#witness-original', false], ['#witness-fixed', true]]) {
  $(id)?.addEventListener('click', () => {
    setActive('.comparison-tabs button', $(id));
    $('#witness-model').textContent = fixed ? '−1' : '0';
    $('#witness-sign').textContent = fixed ? '=' : '≠';
    $('#witness-sign').classList.toggle('lime-text', fixed);
    const verdict = $('#witness-verdict'); verdict.replaceChildren();
    verdict.append(el('i', '', `status-dot${fixed ? '' : ' coral'}`), document.createTextNode(fixed ? 'MATCHES INDEPENDENT REFERENCE' : 'MISMATCH REPRODUCED'));
    verdict.classList.toggle('fixed', fixed);
  });
}
$('#inspect-witness')?.addEventListener('click', event => {
  if (!evidence) return;
  event.preventDefault(); const witness = evidence.cases.find(c => c.fixture.id === 'memcmp/equal-prefix');
  if (!witness) { toast('This imported report does not contain the example case.'); return; }
  if (evidence.modes.includes('baseline')) mode = 'baseline';
  setActive('[data-mode]', $(`[data-mode="${mode}"]`)); renderCases(); showCase(witness);
});
$('#copy-command')?.addEventListener('click', async () => {
  const text = 'unzip LeanToolkit-main.zip\ncd LeanToolkit-main\n' + $('#run-command').textContent;
  try { await navigator.clipboard.writeText(text); toast('Quickstart commands copied.'); }
  catch { toast('Copy is unavailable here. Select the commands in the panel.'); }
});
initWorkspace((data, origin, slot) => {
  evidence = data; page = 0;
  if (!data.modes.includes(mode)) mode = data.modes[0];
  document.querySelectorAll('[data-mode]').forEach(button => { button.disabled = !data.modes.includes(button.dataset.mode); });
  setActive('[data-mode]', $(`[data-mode="${mode}"]`));
  $('#inspected-origin').textContent = `${slot.toUpperCase()} / ${origin === 'bundled' ? 'BUNDLED EVIDENCE' : 'LOCAL · ORIGIN UNVERIFIED'}`;
  renderCases();
}, (c, selectedMode) => {
  mode = selectedMode; setActive('[data-mode]', $(`[data-mode="${mode}"]`)); renderCases(); showCase(c);
}, () => {
  if (evidence) return;
  $('#case-rows').replaceChildren(); const tr = el('tr'); const td = el('td', 'Evidence could not be loaded. Reload, import a valid portable report, or download the release.', 'empty-state'); td.colSpan = 5; tr.append(td); $('#case-rows').append(tr); $('#page-status').textContent = 'Evidence unavailable';
});
