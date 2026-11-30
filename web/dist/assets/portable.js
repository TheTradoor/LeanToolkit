// Portable evidence is untrusted input. Validation checks consistency, not origin.
export const MAX_BYTES = 64 * 1024 * 1024;
const CONTRACT = 'lean-svm-check/fixtures-v1';
const MAX_CASES = 25000;
const REASONS = ['model_vs_reference', 'runtime_vs_reference', 'model_vs_runtime', 'unexpected_account_metadata'];
const UINT64 = (1n << 64n) - 1n;
const invalid = message => { throw new Error(message); };
const require = (condition, message) => { if (!condition) invalid(message); };
const uint = (n, max = Number.MAX_SAFE_INTEGER) => Number.isSafeInteger(n) && n >= 0 && n <= max;
const hash = (s, length = 64) => typeof s === 'string' && new RegExp(`^[0-9a-f]{${length}}$`).test(s);
const object = o => o !== null && typeof o === 'object' && !Array.isArray(o);
const bytes = (a, max) => Array.isArray(a) && a.length <= max && a.every(n => uint(n, 255));
const same = (a, b) => canonical(a) === canonical(b);
const keys = (o, expected) => object(o) && same(Object.keys(o).sort(), [...expected].sort());
export function canonical(value) {
  if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']';
  if (object(value)) return '{' + Object.keys(value).sort().map(k => JSON.stringify(k) + ':' + canonical(value[k])).join(',') + '}';
  return JSON.stringify(value);
}
export function safeTree(value, depth = 0) {
  require(depth <= 40, 'JSON nesting exceeds supported depth.');
  if (typeof value === 'number') require(Number.isSafeInteger(value), 'Unsafe or non-integer JSON number.');
  else if (typeof value === 'string') require(!/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/u.test(value), 'Invalid Unicode string.');
  else if (Array.isArray(value)) value.forEach(v => safeTree(v, depth + 1));
  else if (object(value)) for (const [k, v] of Object.entries(value)) {
    require(/^[\x00-\x7F]{0,256}$/.test(k) && !['__proto__', 'constructor', 'prototype'].includes(k), 'Unsupported object key.');
    safeTree(v, depth + 1);
  }
}
async function sha(text) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('');
}
function readUInt(a) { return a.reduceRight((n, b) => (n << 8n) | BigInt(b), 0n); }
function sqrt(n) {
  if (n < 2n) return n;
  let a = n, b = (a + 1n) >> 1n;
  while (b < a) { a = b; b = (a + n / a) >> 1n; }
  return a;
}
export function oracle(f) {
  let code = 0, value = null;
  const data = [...f.state];
  if (!f.writable) code = 4 * 2 ** 32;
  else if (data.length < 16) code = 5 * 2 ** 32;
  else if (f.kind === 'memcmp') {
    if (f.data.length !== 136 || readUInt(f.data.slice(0, 8)) > 64n) code = 3 * 2 ** 32;
    else {
      const n = Number(readUInt(f.data.slice(0, 8))); value = 0n;
      for (let i = 0; i < n; i++) if (f.data[8 + i] !== f.data[72 + i]) { value = BigInt(f.data[8 + i] - f.data[72 + i]); break; }
      value = BigInt.asUintN(32, value);
    }
  } else if (f.data.length !== 25) code = 3 * 2 ** 32;
  else {
    const [op, a, b, d] = [f.data[0], readUInt(f.data.slice(1, 9)), readUInt(f.data.slice(9, 17)), readUInt(f.data.slice(17, 25))];
    if (op === 0) value = a + b;
    else if (op === 1) value = a - b;
    else if (op === 2) { if (d === 0n) code = 24 * 2 ** 32; else value = a * b / d; }
    else if (op === 4) value = sqrt(a);
    else code = 3 * 2 ** 32;
    if (value !== null && (value < 0n || value > UINT64)) code = 24 * 2 ** 32;
  }
  if (code === 0) for (let i = 0; i < (f.kind === 'memcmp' ? 4 : 8); i++) data[4 + i] = Number((value >> BigInt(i * 8)) & 255n);
  return { id: f.id, code, data, lamports: 2000000 };
}
function projection(record) { return { id: record.id, code: record.code, data: record.data, lamports: record.lamports }; }
export function validatePayload(payload) {
  safeTree(payload);
  require(keys(payload, ['contract', 'report', 'fixtures_jsonl', 'runs']) && payload.contract === CONTRACT, 'Unsupported fixture contract or payload fields.');
  const r = payload.report;
  require(object(r) && r.schema_version === 1 && hash(r.upstream_revision, 40), 'Invalid execution report or upstream revision.');
  require(['sbpf-v0', 'sbpf-v3'].includes(r.target) && typeof r.runtime === 'string' && r.runtime.length > 0 && r.runtime.length <= 256, 'Unsupported target or runtime.');
  require(typeof r.strict_proof_dependencies === 'boolean' && hash(r.runner_sha256), 'Missing proof policy or runtime hash.');
  require(object(r.source_sha256) && Object.keys(r.source_sha256).length > 0 && Object.values(r.source_sha256).every(v => hash(v)), 'Invalid source hashes.');
  require(object(r.versions) && ['lean', 'rust', 'cargo', 'python'].every(k => typeof r.versions[k] === 'string'), 'Missing toolchain versions.');
  require(typeof payload.fixtures_jsonl === 'string', 'Missing fixture bytes.');
  const fixtures = payload.fixtures_jsonl.split(/\r?\n/).filter(Boolean).map(line => {
    const f = JSON.parse(line);
    safeTree(f);
    require(keys(f, ['id', 'kind', 'writable', 'state', 'data']), 'Unexpected fixture fields.');
    require(typeof f.id === 'string' && /^[A-Za-z0-9_./-]{1,200}$/.test(f.id), 'Invalid case ID.');
    require(['memcmp', 'arithmetic'].includes(f.kind) && typeof f.writable === 'boolean' && bytes(f.state, 64) && bytes(f.data, 136), 'Invalid fixture data or bounds.');
    // Duplicate fixture keys cannot survive a canonical representation round trip.
    // Exporter accepts legacy key ordering; a token scanner below checks duplicates.
    rejectDuplicateKeys(line);
    return f;
  });
  require(fixtures.length > 0 && fixtures.length <= MAX_CASES && fixtures.length === r.fixture_count && new Set(fixtures.map(f => f.id)).size === fixtures.length, 'Missing, duplicated, or inconsistent fixtures.');
  require(Array.isArray(payload.runs) && payload.runs.length >= 1 && payload.runs.length <= 2 && Array.isArray(r.runs) && payload.runs.length === r.runs.length, 'One or two matching execution modes are required.');
  const modes = new Set();
  for (const [index, run] of payload.runs.entries()) {
    const summary = r.runs[index];
    require(keys(run, ['mode', 'results']) && ['baseline', 'fixed'].includes(run.mode) && !modes.has(run.mode) && summary?.mode === run.mode, 'Duplicate or inconsistent execution modes.');
    modes.add(run.mode);
    require(Array.isArray(run.results) && run.results.length === fixtures.length, 'Missing execution rows.');
    let passed = 0;
    const failures = [];
    run.results.forEach((row, i) => {
      const f = fixtures[i];
      require(object(row) && row.id === f.id && row.kind === f.kind && typeof row.passed === 'boolean' && Array.isArray(row.reasons), 'Invalid or reordered case result.');
      for (const name of ['model', 'runtime', 'expected']) {
        const out = row[name];
        require(object(out) && out.id === f.id && (uint(out.code) || (name === 'runtime' && out.code === null)) && bytes(out.data, 64) && uint(out.lamports), 'Invalid execution record.');
      }
      require(uint(row.runtime.compute_units, 1e9) && ['owner_unchanged', 'executable_unchanged'].every(k => typeof row.runtime[k] === 'boolean') && (row.runtime.runtime_error === null || typeof row.runtime.runtime_error === 'string'), 'Invalid runtime metadata.');
      const expected = oracle(f), model = projection(row.model), runtime = projection(row.runtime);
      const reasons = [];
      if (!same(model, expected)) reasons.push(REASONS[0]);
      if (!same(runtime, expected)) reasons.push(REASONS[1]);
      if (!same(model, runtime)) reasons.push(REASONS[2]);
      if (!row.runtime.owner_unchanged || !row.runtime.executable_unchanged) reasons.push(REASONS[3]);
      require(same(row.expected, expected) && same(row.reasons, reasons) && row.passed === (reasons.length === 0), 'Recorded verdict or reference disagrees with execution bytes.');
      if (row.passed) passed++; else failures.push({ id: row.id, reasons });
    });
    require(summary.total === fixtures.length && summary.passed === passed && summary.failed === fixtures.length - passed && same(summary.failures, failures), 'Summary totals or failure list disagree.');
    require(Array.isArray(summary.proofs) && summary.proofs.every(p => object(p) && Array.isArray(p.additional_axioms)), 'Invalid recorded proof inventory.');
    require(object(summary.artifact_sha256) && Object.values(summary.artifact_sha256).every(v => hash(v)) && hash(summary.runtime_model_sha256), 'Invalid artifact or model hashes.');
    const sizes = summary.artifact_size_bytes ?? {};
    require(object(sizes) && Object.entries(sizes).every(([k, v]) => uint(v) && Object.hasOwn(summary.artifact_sha256, k)), 'Invalid artifact sizes.');
  }
  const baseline = r.runs.find(s => s.mode === 'baseline'), fixed = r.runs.find(s => s.mode === 'fixed');
  const reproduced = !!baseline && baseline.failures.some(f => f.id === 'memcmp/equal-prefix' && f.reasons.includes('model_vs_runtime'));
  let passed = fixed ? fixed.failed === 0 && (!baseline || reproduced) : baseline.failed === 0;
  if (r.strict_proof_dependencies && r.runs.some(s => s.proofs.some(p => p.additional_axioms.length))) passed = false;
  require(r.baseline_counterexample_reproduced === reproduced && r.status === (passed ? 'passed' : 'failed'), 'Overall report status disagrees.');
  const cases = fixtures.map((fixture, i) => {
    const c = { fixture };
    for (const run of payload.runs) c[run.mode] = run.results[i];
    return c;
  });
  return { contract: payload.contract, report: r, cases, modes: [...modes] };
}
// JSON.parse accepts repeated object keys. This scanner rejects them before use.
export function rejectDuplicateKeys(text) {
  let i = 0;
  const ws = () => { while (/\s/.test(text[i] ?? '') && i < text.length) i++; };
  function string() {
    const start = i++;
    while (i < text.length) { if (text[i] === '\\') i += 2; else if (text[i++] === '"') return JSON.parse(text.slice(start, i)); }
    invalid('Unterminated JSON string.');
  }
  function value(depth = 0) {
    require(depth <= 40, 'JSON nesting exceeds supported depth.'); ws();
    if (text[i] === '"') { string(); return; }
    if (text[i] === '{') {
      i++; ws(); const seen = new Set();
      if (text[i] === '}') { i++; return; }
      for (;;) { ws(); require(text[i] === '"', 'Invalid object key.'); const key = string(); require(!seen.has(key), 'Duplicate JSON key.'); seen.add(key); ws(); require(text[i++] === ':', 'Invalid object separator.'); value(depth + 1); ws(); const end = text[i++]; if (end === '}') return; require(end === ',', 'Invalid object separator.'); }
    }
    if (text[i] === '[') {
      i++; ws(); if (text[i] === ']') { i++; return; }
      for (;;) { value(depth + 1); ws(); const end = text[i++]; if (end === ']') return; require(end === ',', 'Invalid array separator.'); }
    }
    const start = i; while (i < text.length && !/[\s,\]}]/.test(text[i])) i++;
    require(i > start, 'Invalid JSON value.');
  }
  value(); ws(); require(i === text.length, 'Trailing JSON content.');
}
export async function readPortable(text) {
  require(new TextEncoder().encode(text).byteLength <= MAX_BYTES, 'Report exceeds the 64 MiB limit.');
  const envelope = JSON.parse(text);
  rejectDuplicateKeys(text);
  require(keys(envelope, ['format', 'version', 'payload_json', 'payload_sha256']) && envelope.format === 'lean-svm-check/portable' && envelope.version === 1, 'Unsupported portable format. Export with Lean SVM Check v0.2.0.');
  require(typeof envelope.payload_json === 'string' && hash(envelope.payload_sha256) && await sha(envelope.payload_json) === envelope.payload_sha256, 'Payload checksum mismatch.');
  const payload = JSON.parse(envelope.payload_json);
  safeTree(payload);
  require(canonical(payload) === envelope.payload_json, 'Payload must use canonical JSON; duplicate keys are not accepted.');
  require(typeof payload.fixtures_jsonl === 'string' && await sha(payload.fixtures_jsonl) === payload.report?.fixture_sha256, 'Fixture checksum mismatch.');
  return validatePayload(payload);
}
const semanticSources = ['fixtures.py', 'overlay/Conformance.lean', 'overlay/Conformance/Programs.lean', 'overlay/ConformanceMain.lean', 'runner/Cargo.toml', 'runner/Cargo.lock', 'runner/src/main.rs'];
export function compareRuns(left, leftMode, right, rightMode) {
  const reasons = [];
  if (left.contract !== right.contract) reasons.push('Fixture contracts differ.');
  for (const key of ['target', 'runtime']) if (left.report[key] !== right.report[key]) reasons.push(`${key} differs.`);
  if (left.report.versions.lean !== right.report.versions.lean) reasons.push('Lean toolchain versions differ.');
  for (const key of semanticSources) if (!left.report.source_sha256[key] || left.report.source_sha256[key] !== right.report.source_sha256[key]) reasons.push(`Harness source differs: ${key}`);
  require(left.modes.includes(leftMode) && right.modes.includes(rightMode), 'Selected execution mode is not available.');
  if (reasons.length) return { compatible: false, reasons, rows: [], artifacts: [] };
  const perf = left.report.runner_sha256 === right.report.runner_sha256 && left.report.versions.rust === right.report.versions.rust;
  const before = new Map(left.cases.map(c => [c.fixture.id, c]));
  const rows = []; let changedInputs = 0, added = 0, removed = 0;
  for (const c of right.cases) {
    const prior = before.get(c.fixture.id);
    if (!prior) { added++; continue; }
    before.delete(c.fixture.id);
    if (!same(prior.fixture, c.fixture)) { changedInputs++; continue; }
    const a = prior[leftMode], b = c[rightMode];
    const outputChanged = !same(projection(a.model), projection(b.model)) || !same(projection(a.runtime), projection(b.runtime)) || a.runtime.owner_unchanged !== b.runtime.owner_unchanged || a.runtime.executable_unchanged !== b.runtime.executable_unchanged;
    const verdict = a.passed && !b.passed ? 'regression' : !a.passed && b.passed ? 'resolved' : outputChanged ? 'output-changed' : 'unchanged';
    rows.push({ id: c.fixture.id, kind: c.fixture.kind, fixture: c.fixture, before: a, after: b, verdict, outputChanged, cuDelta: perf ? b.runtime.compute_units - a.runtime.compute_units : null });
  }
  removed = before.size;
  const a = left.report.runs.find(r => r.mode === leftMode), b = right.report.runs.find(r => r.mode === rightMode);
  const artifacts = ['memcmp.so', 'arithmetic.so'].map(name => ({ name, before: a.artifact_size_bytes?.[name] ?? null, after: b.artifact_size_bytes?.[name] ?? null, beforeHash: a.artifact_sha256[name], afterHash: b.artifact_sha256[name] }));
  return { compatible: true, performanceComparable: perf, reasons: perf ? [] : ['Compute-unit deltas are withheld because the runtime runner or Rust toolchain differs.'], rows, artifacts, changedInputs, added, removed };
}
