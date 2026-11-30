import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { webcrypto } from 'node:crypto';
import { readExternal, REPORT_LIMIT, MANIFEST_LIMIT } from '../dist/assets/external.js';
globalThis.crypto ??= webcrypto;
const buf = x => new TextEncoder().encode(typeof x === 'string' ? x : JSON.stringify(x)).buffer;
const rt = await readFile(new URL('../dist/downloads/external-counter-report.json', import.meta.url), 'utf8');
const mt = await readFile(new URL('../dist/downloads/external-counter-manifest.json', import.meta.url), 'utf8');
async function pair(r, m) { const b = buf(m); r.artifact_sha256['manifest.json'] = Buffer.from(await crypto.subtle.digest('SHA-256', b)).toString('hex'); return readExternal(buf(r), b); }
test('external recorded Counter: 13 cases and exact u64 boundary', async () => {
 const d = await readExternal(buf(rt), buf(mt)); assert.equal(d.report.passed,13);
 assert.deepEqual(d.cases.find(x=>x.id.endsWith('/maximum-result')).runtime.data.slice(0,8),Array(8).fill(255));
});
test('manifest raw checksum', async()=>{await assert.rejects(readExternal(buf(rt),buf(mt+'\n')),/checksum/);});
for(const [name,edit,error] of [
 ['forged total',r=>r.passed++,/Summary/],
 ['forged outcome',r=>r.results[0].runtime.data[0]++,/verdict/],
 ['forged reasons',r=>r.results[0].reasons.push('model_vs_expected'),/verdict/],
 ['reordered results',r=>r.results.reverse(),/match/],
 ['changed expectation',r=>r.results[0].expected.code=3*2**32,/match/],
 ['metadata changed',r=>r.results[0].runtime.owner_unchanged=false,/verdict/],
 ['runtime error',r=>r.results[0].runtime.runtime_error='failure',/verdict/],
 ['unsafe integer',r=>r.results[0].runtime.lamports=2**64,/Unsafe/],
 ['unsupported scope',r=>r.scope.signer=true,/scope/],
]) test(name,async()=>{const r=JSON.parse(rt);edit(r);await assert.rejects(readExternal(buf(r),buf(mt)),error);});
test('duplicate fixture IDs with recomputed checksum',async()=>{const r=JSON.parse(rt),m=JSON.parse(mt);m.fixtures[1].id=m.fixtures[0].id;await assert.rejects(pair(r,m),/duplicate/);});
test('duplicate keys, excessive nesting, invalid UTF8 and BOM',async()=>{
 await assert.rejects(readExternal(buf(rt.replace('"failed": 0','"failed": 0, "failed": 0')),buf(mt)),/Duplicate/);
 await assert.rejects(readExternal(buf('['.repeat(42)+'0'+']'.repeat(42)),buf(mt)),/depth/);
 await assert.rejects(readExternal(new Uint8Array([255]).buffer,buf(mt)));
 await assert.rejects(readExternal(buf('\ufeff'+rt),buf(mt)));
});
test('file bounds',async()=>{await assert.rejects(readExternal(new ArrayBuffer(REPORT_LIMIT+1),buf(mt)),/size/);await assert.rejects(readExternal(buf(rt),new ArrayBuffer(MANIFEST_LIMIT+1)),/size/);});
test('consistent negative control remains a failed result',async()=>{
 const r=JSON.parse(rt),m=JSON.parse(mt);m.fixtures[0].expected.data[0]=1;r.results[0].expected.data[0]=1;r.results[0].passed=false;r.results[0].reasons=['model_vs_expected','runtime_vs_expected'];r.passed--;r.failed++;r.status='failed';assert.equal((await pair(r,m)).cases[0].passed,false);
});
test('undecoded runtime failure remains visible',async()=>{
 const r=JSON.parse(rt);r.results[0].runtime.code=null;r.results[0].runtime.runtime_error='ComputationalBudgetExceeded';r.results[0].passed=false;r.results[0].reasons=['runtime_vs_expected','model_vs_runtime','unexpected_runtime_error'];r.passed--;r.failed++;r.status='failed';assert.equal((await readExternal(buf(r),buf(mt))).report.failed,1);
});

for (const [prefix, count] of [['current-counter', 19], ['ceiling', 155], ['sha256', 154]]) {
 test(`current native-model ${prefix} sample has ${count} valid cases`, async () => {
  const report = await readFile(new URL(`../dist/downloads/${prefix}-report.json`, import.meta.url), 'utf8');
  const manifest = await readFile(new URL(`../dist/downloads/${prefix}-manifest.json`, import.meta.url), 'utf8');
  const data = await readExternal(buf(report), buf(manifest));
  assert.equal(data.report.model_correction, 'upstream_native');
  assert.equal(data.report.passed, count);
  assert.equal(data.report.failed, 0);
 });
}
test('native-model label is rejected for a historical revision', async () => {
 const report = JSON.parse(rt); report.model_correction = 'upstream_native';
 await assert.rejects(readExternal(buf(report), buf(mt)), /model correction/);
});

test('v3 native model uses the pinned current revision', async () => {
  const r = JSON.parse(rt);
  r.target = 'sbpf-v3'; r.upstream_revision = '0b534f9df7dbb53c39579a1c89f827b26ae20e42';
  r.model_correction = 'upstream_native';
  assert.equal((await readExternal(buf(r), buf(mt))).report.target, 'sbpf-v3');
  r.target = 'sbpf-v2';
  await assert.rejects(readExternal(buf(r), buf(mt)), /scope/);
});
