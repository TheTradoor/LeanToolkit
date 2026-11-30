import { REPORT_LIMIT, MANIFEST_LIMIT } from './external.js';
const $ = id => document.getElementById(id);
let loaded = null;
const status = message => { $('external-status').textContent = message; };
const node = (tag, text) => { const el = document.createElement(tag); el.textContent = text; return el; };
function render() {
  const query = $('external-search').value.trim().toLowerCase(), filter = $('external-filter').value;
  const rows = loaded.cases.filter(row => row.id.toLowerCase().includes(query) && (filter === 'all' || row.passed === (filter === 'passed')));
  $('external-count').textContent = `${rows.length} of ${loaded.cases.length} cases`;
  $('external-cases').replaceChildren(...rows.map(row => {
    const details = document.createElement('details');
    details.append(node('summary', `${row.passed ? 'PASS' : 'FAIL'} · ${row.id} · ${row.runtime.compute_units} CU`));
    details.append(node('pre', JSON.stringify({ input: row.fixture, expected: row.expected, model: row.model, runtime: row.runtime, reasons: row.reasons }, null, 2)));
    return details;
  }));
}
async function validate(report, manifest) {
  return new Promise((resolve, reject) => {
    const worker = new Worker('/assets/external-worker.js', { type: 'module' });
    const finish = () => { clearTimeout(timer); worker.terminate(); };
    const timer = setTimeout(() => { finish(); reject(new Error('Validation timed out.')); }, 30000);
    worker.onmessage = ({ data }) => { finish(); data.error ? reject(new Error(data.error)) : resolve(data.result); };
    worker.onerror = () => { finish(); reject(new Error('Could not start report validation.')); };
    worker.postMessage({ report, manifest }, [report, manifest]);
  });
}
async function load(getFiles) {
  for (const id of ['external-submit', 'external-demo', 'external-current', 'external-ceiling', 'external-sha256']) $(id).disabled = true; status('Checking file integrity and every outcome…');
  try {
    const [report, manifest] = await getFiles();
    loaded = await validate(report, manifest);
    const r = loaded.report;
    $('external-results').hidden = false;
    $('external-summary').textContent = `${r.passed}/${r.fixture_count} passed · ${r.failed} failed · ${r.upstream_revision.slice(0, 12)}`;
    const { results, ...provenance } = r;
    $('external-provenance').textContent = JSON.stringify(provenance, null, 2);
    $('external-filter').value = 'all'; $('external-search').value = ''; render();
    status('Loaded. Manifest checksum, fixture expectations, verdicts, and totals are consistent. Execution origin remains unverified.');
  } catch (error) { status(`Report rejected: ${error.message}${loaded ? ' The previous report remains loaded.' : ''}`); }
  finally { for (const id of ['external-submit', 'external-demo', 'external-current', 'external-ceiling', 'external-sha256']) $(id).disabled = false; }
}
$('external-form').addEventListener('submit', event => {
  event.preventDefault(); load(async () => {
    const report = $('external-report').files[0], manifest = $('external-manifest').files[0];
    if (!report || !manifest) throw new Error('Select both report.json and manifest.json.');
    if (report.size > REPORT_LIMIT || manifest.size > MANIFEST_LIMIT) throw new Error('File exceeds the size limit.');
    return Promise.all([report.arrayBuffer(), manifest.arrayBuffer()]);
  });
});
for (const [id, prefix] of [['external-demo', 'external-counter'], ['external-current', 'current-counter'], ['external-ceiling', 'ceiling'], ['external-sha256', 'sha256']]) $(id).addEventListener('click', () => load(async () => Promise.all(['report', 'manifest'].map(async name => {
  const response = await fetch(`/downloads/${prefix}-${name}.json`);
  if (!response.ok) throw new Error(`Sample request returned ${response.status}.`);
  const data = await response.arrayBuffer();
  if (data.byteLength > (name === 'report' ? REPORT_LIMIT : MANIFEST_LIMIT)) throw new Error('Sample exceeds size limit.');
  return data;
}))));
$('external-filter').addEventListener('change', render);
$('external-search').addEventListener('input', render);
