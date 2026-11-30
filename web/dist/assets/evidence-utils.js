export function outputValue(record, kind) {
  if (record.code !== 0) return `error ${record.code}`;
  const size = kind === 'memcmp' ? 4 : 8;
  if (!Array.isArray(record.data) || record.data.length < 4 + size) return 'no output';
  let n = 0n;
  for (let i = 0; i < size; i++) n |= BigInt(record.data[4 + i]) << BigInt(8 * i);
  if (kind === 'memcmp') n = BigInt.asIntN(32, n);
  return n.toString();
}
export function filterCases(cases, mode, filter, query) {
  const text = query.trim().toLowerCase();
  return cases.filter(c => (!text || c.fixture.id.toLowerCase().includes(text)) && (filter === 'all' || (filter === 'matched' ? c[mode].passed : !c[mode].passed)));
}
export function hex(bytes) { return bytes.map(b => b.toString(16).padStart(2, '0')).join(' '); }
export function littleEndian(bytes) {
  let n = 0n;
  bytes.forEach((b, i) => { n |= BigInt(b) << BigInt(i * 8); });
  return n.toString();
}
export function checkEvidence(data) {
  if (!data || !Array.isArray(data.cases) || data.cases.length !== data.report?.fixture_count) throw new Error('Evidence count does not match the run metadata.');
  const ids = new Set();
  for (const c of data.cases) {
    const id = c.fixture?.id;
    if (!id || ids.has(id) || c.baseline?.id !== id || c.fixed?.id !== id) throw new Error('Case identities do not match.');
    ids.add(id);
    for (const mode of ['baseline', 'fixed']) {
      const result = c[mode];
      if (typeof result.passed !== 'boolean' || !Array.isArray(result.reasons)) throw new Error('Malformed comparison result.');
      for (const record of [result.model, result.runtime, result.expected]) {
        if (!record || record.id !== id || !Number.isSafeInteger(record.code) || !Number.isSafeInteger(record.lamports) || !Array.isArray(record.data) || !record.data.every(n => Number.isInteger(n) && n >= 0 && n < 256)) throw new Error('Malformed execution record.');
      }
    }
  }
  for (const mode of ['baseline', 'fixed']) {
    const run = data.report.runs.find(r => r.mode === mode);
    const passed = data.cases.filter(c => c[mode].passed).length;
    if (!run || run.passed !== passed || run.failed !== data.cases.length - passed || run.total !== data.cases.length) throw new Error('Summary does not match case evidence.');
  }
  return data;
}
