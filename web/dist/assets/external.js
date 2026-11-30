import { canonical, safeTree, rejectDuplicateKeys } from './portable.js';
export const REPORT_LIMIT = 4 * 1024 * 1024;
export const MANIFEST_LIMIT = 512 * 1024;
const format = 'lean-svm-check/external-v1';
const check = (ok, message) => { if (!ok) throw new Error(message); };
const same = (a, b) => canonical(a) === canonical(b);
const object = x => x !== null && typeof x === 'object' && !Array.isArray(x);
const keys = (x, k) => object(x) && same(Object.keys(x).sort(), k.split(' ').sort());
const uint = x => Number.isSafeInteger(x) && x >= 0;
const bytes = (x, max) => Array.isArray(x) && x.length <= max && x.every(b => uint(b) && b < 256);
const hash = (x, n = 64) => typeof x === 'string' && new RegExp(`^[0-9a-f]{${n}}$`).test(x);
const codes = new Set([0, 2, 3, 4, 5, 24].map(x => x * 2 ** 32));
const scope = { accounts: 1, binary_refinement: 'not_established', cpi: 'not_covered', initial_lamports: 2000000, max_instruction_bytes: 136, max_state_bytes: 64, resizing: 'not_covered', signer: false };
function parse(buffer, limit) {
  check(buffer instanceof ArrayBuffer && buffer.byteLength <= limit, 'File exceeds size limit or has an invalid encoding.');
  const text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(buffer);
  const value = JSON.parse(text); rejectDuplicateKeys(text); safeTree(value); return value;
}
const projection = x => ({ code: x.code, data: x.data, lamports: x.lamports });
export async function readExternal(reportBytes, manifestBytes) {
  const r = parse(reportBytes, REPORT_LIMIT), m = parse(manifestBytes, MANIFEST_LIMIT);
  check(keys(m, 'format source entrypoint fixtures') && m.format === format && m.source === 'UserFixture.lean', 'Unsupported manifest.');
  check(typeof m.entrypoint === 'string' && /^UserFixture\.[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$/.test(m.entrypoint), 'Invalid entrypoint.');
  check(Array.isArray(m.fixtures) && m.fixtures.length > 0 && m.fixtures.length <= 256, 'Expected 1 to 256 fixtures.');
  check(object(r) && r.format === format && r.entrypoint === m.entrypoint && r.oracle === 'fixture_author_expectations', 'Unsupported report contract.');
  check(same(r.scope, scope) && ['sbpf-v0', 'sbpf-v3'].includes(r.target), 'Unsupported execution scope.');
  check(hash(r.upstream_revision, 40) && hash(r.runner_sha256) && (r.compiler_patch_sha256 === null || hash(r.compiler_patch_sha256)), 'Invalid execution hashes.');
  check(r.model_correction === '0001-memcmp-model.patch' ||
    r.model_correction === 'upstream_native' && ['dd409de0246dbf6ca132a1c615575f659d00e64c', '0b534f9df7dbb53c39579a1c89f827b26ae20e42'].includes(r.upstream_revision), 'Unsupported model correction.');
  for (const map of [r.artifact_sha256, r.source_sha256]) check(object(map) && Object.keys(map).length > 0 && Object.values(map).every(x => hash(x)), 'Invalid source or artifact hashes.');
  for (const key of ['NativeAdapter.lean', 'UserFixture.lean', 'fixtures.jsonl', 'manifest.json', 'programs/arithmetic.so']) check(hash(r.artifact_sha256[key]), 'Missing artifact hash.');
  check(typeof r.created_at === 'string' && Number.isFinite(Date.parse(r.created_at)), 'Invalid report timestamp.');
  check(typeof r.runtime === 'string' && r.runtime.length > 0 && r.runtime.length <= 256, 'Invalid runtime.');
  check(object(r.versions) && ['lean', 'rust', 'python'].every(k => typeof r.versions[k] === 'string' && r.versions[k].length > 0 && r.versions[k].length <= 512), 'Invalid toolchain versions.');
  const digest = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', manifestBytes)), b => b.toString(16).padStart(2, '0')).join('');
  check(digest === r.artifact_sha256['manifest.json'], 'Manifest checksum mismatch. Select the exact manifest saved with this report.');
  check(Array.isArray(r.results) && r.results.length === m.fixtures.length && r.fixture_count === m.fixtures.length, 'Fixture count mismatch.');
  const seen = new Set();
  const cases = m.fixtures.map((f, i) => {
    check(keys(f, 'id data state writable expected') && typeof f.id === 'string' && /^[A-Za-z0-9][A-Za-z0-9_./-]{0,119}$/.test(f.id) && !seen.has(f.id), 'Invalid or duplicate fixture ID.'); seen.add(f.id);
    check(bytes(f.data, 136) && bytes(f.state, 64) && typeof f.writable === 'boolean', 'Invalid fixture input.');
    check(keys(f.expected, 'code data lamports') && codes.has(f.expected.code) && bytes(f.expected.data, 64) && f.expected.data.length === f.state.length && f.expected.lamports === 2000000, 'Invalid expected outcome.');
    check(f.expected.code === 0 || same(f.expected.data, f.state), 'Failed expectation must preserve account state.');
    const row = r.results[i];
    check(keys(row, 'id expected model runtime passed reasons') && row.id === f.id && same(row.expected, f.expected), 'Result does not match fixture expectation.');
    check(keys(row.model, 'id code data lamports') && keys(row.runtime, 'id code data lamports compute_units owner_unchanged executable_unchanged runtime_error'), 'Invalid outcome fields.');
    for (const [label, result] of [['model', row.model], ['runtime', row.runtime]]) {
      check(result.id === f.id && bytes(result.data, 64) && uint(result.lamports), 'Invalid outcome or result order.');
      check(result.code === null ? label === 'runtime' : uint(result.code), 'Invalid outcome code.');
    }
    const rt = row.runtime;
    check(uint(rt.compute_units) && typeof rt.owner_unchanged === 'boolean' && typeof rt.executable_unchanged === 'boolean' && (rt.runtime_error === null || typeof rt.runtime_error === 'string' && rt.runtime_error.length <= 4096), 'Invalid runtime metadata.');
    const reasons = [];
    if (!same(projection(row.model), f.expected)) reasons.push('model_vs_expected');
    if (!same(projection(rt), f.expected)) reasons.push('runtime_vs_expected');
    if (!same(projection(row.model), projection(rt))) reasons.push('model_vs_runtime');
    if (!rt.owner_unchanged || !rt.executable_unchanged) reasons.push('account_metadata_changed');
    if (rt.code === null || rt.code === 0 && rt.runtime_error !== null) reasons.push('unexpected_runtime_error');
    check(same(row.reasons, reasons) && row.passed === (reasons.length === 0), 'Result verdict or reasons are inconsistent.');
    return { fixture: f, ...row };
  });
  const passed = cases.filter(x => x.passed).length;
  check(r.passed === passed && r.failed === cases.length - passed && r.status === (passed === cases.length ? 'passed' : 'failed'), 'Summary does not match results.');
  return { report: r, cases };
}
