import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createHash} from 'node:crypto';
import {readPortable,canonical,compareRuns,oracle} from '../dist/assets/portable.js';
const aText=fs.readFileSync(new URL('../dist/downloads/reference-portable.json',import.meta.url),'utf8');
const bText=fs.readFileSync(new URL('../dist/downloads/candidate-portable.json',import.meta.url),'utf8');
const a=await readPortable(aText), b=await readPortable(bText);
const payload=()=>JSON.parse(JSON.parse(aText).payload_json);
const encode=p=>{const raw=canonical(p);return JSON.stringify({format:'lean-svm-check/portable',version:1,payload_json:raw,payload_sha256:createHash('sha256').update(raw).digest('hex')});};
test('Python export is accepted and all 771 independent reference calculations agree',()=>{assert.equal(a.cases.length,771);assert.equal(b.cases.length,771);assert.deepEqual(a.modes,['baseline','fixed']);});
test('real compiler update produces exactly six regressions without model changes',()=>{const c=compareRuns(a,'fixed',b,'fixed');assert.equal(c.compatible,true);assert.equal(c.rows.filter(r=>r.verdict==='regression').length,6);assert.equal(c.changedInputs,0);assert.equal(c.performanceComparable,true);assert.equal(c.artifacts.find(x=>x.name==='arithmetic.so').after-c.artifacts.find(x=>x.name==='arithmetic.so').before,80);});
test('same-revision correction resolves 198 memcmp disagreements',()=>{assert.equal(compareRuns(a,'baseline',a,'fixed').rows.filter(r=>r.verdict==='resolved').length,198);});
test('fixed-only portable reports are supported',async()=>{const p=payload();p.runs=p.runs.filter(r=>r.mode==='fixed');p.report.runs=p.report.runs.filter(r=>r.mode==='fixed');p.report.baseline_counterexample_reproduced=false;const d=await readPortable(encode(p));assert.deepEqual(d.modes,['fixed']);});
test('baseline-only failed reports are supported',async()=>{const p=payload();p.runs=p.runs.filter(r=>r.mode==='baseline');p.report.runs=p.report.runs.filter(r=>r.mode==='baseline');p.report.status='failed';const d=await readPortable(encode(p));assert.deepEqual(d.modes,['baseline']);});
test('checksum detects changed bytes before ingestion',async()=>{const e=JSON.parse(aText);e.payload_sha256='0'.repeat(64);await assert.rejects(readPortable(JSON.stringify(e)),/checksum/);});
test('a forged pass and forged reference fail even with a recalculated checksum',async()=>{const p=payload();const r=p.runs[0].results[0];r.model.data=r.runtime.data;r.passed=true;r.reasons=[];await assert.rejects(readPortable(encode(p)),/Summary/);const q=payload();q.runs[0].results[0].expected.data[4]=123;await assert.rejects(readPortable(encode(q)),/reference/);});
test('reordered identities, duplicates, unsafe integers and malformed bytes fail closed',async()=>{for(const mutate of [p=>p.runs[0].results.reverse(),p=>p.runs.push(p.runs[0]),p=>p.report.seed=2**53,p=>p.runs[0].results[0].runtime.data[0]=256]){const p=payload();mutate(p);await assert.rejects(readPortable(encode(p)));}});
test('duplicate envelope and embedded fixture keys are rejected',async()=>{const e=JSON.parse(aText);await assert.rejects(readPortable('{"version":1,'+JSON.stringify(e).slice(1)),/Duplicate/);const p=payload();p.fixtures_jsonl=p.fixtures_jsonl.replace('"kind":"memcmp"','"kind":"memcmp","kind":"memcmp"');p.report.fixture_sha256=createHash('sha256').update(p.fixtures_jsonl).digest('hex');await assert.rejects(readPortable(encode(p)),/Duplicate/);});
test('strict proof policy is reflected in overall report status',async()=>{const p=payload();p.report.strict_proof_dependencies=true;await assert.rejects(readPortable(encode(p)),/status/);p.report.status='failed';await readPortable(encode(p));});
test('different runtime or oracle source withholds comparison',()=>{let d=structuredClone(b);d.report.runtime='other';assert.equal(compareRuns(a,'fixed',d,'fixed').compatible,false);d=structuredClone(b);d.report.source_sha256['fixtures.py']='0'.repeat(64);assert.equal(compareRuns(a,'fixed',d,'fixed').compatible,false);});
test('same IDs with different fixture bytes are excluded, added and removed cases counted',()=>{const d=structuredClone(b);d.cases[0].fixture.data[9]^=1;d.cases.pop();d.cases.push({...structuredClone(d.cases[1]),fixture:{...d.cases[1].fixture,id:'new-case'}});const c=compareRuns(a,'fixed',d,'fixed');assert.equal(c.changedInputs,1);assert.equal(c.added,1);assert.equal(c.removed,1);assert.equal(c.rows.length,769);});
test('runner differences withhold CU deltas without hiding correctness results',()=>{const d=structuredClone(b);d.report.runner_sha256='0'.repeat(64);const c=compareRuns(a,'fixed',d,'fixed');assert.equal(c.compatible,true);assert.equal(c.performanceComparable,false);assert.ok(c.rows.every(r=>r.cuDelta===null));});
test('64-bit reference is precise and reserved operation 3 is rejected',()=>{const c=structuredClone(a.cases.find(c=>c.fixture.kind==='arithmetic').fixture);c.data=[0,...Array(8).fill(255),...Array(8).fill(0),1,...Array(7).fill(0)];assert.equal(oracle(c).code,0);assert.deepEqual(oracle(c).data.slice(4,12),Array(8).fill(255));c.data[0]=3;assert.equal(oracle(c).code,3*2**32);});

const latest = await readPortable(fs.readFileSync(new URL('../dist/downloads/pre-fix-portable.json', import.meta.url), 'utf8'));
test('historical pre-fix upstream retains the six arithmetic regressions', () => {
  assert.equal(latest.report.upstream_revision, '5e12d4a00f62edc2f6d0b8d72b154fc786dd64b7');
  const compared = compareRuns(a, 'fixed', latest, 'fixed');
  assert.equal(compared.compatible, true);
  assert.deepEqual(compared.rows.filter(r => r.verdict === 'regression').map(r => r.id).sort(),
    [23, 24, 25, 51, 52, 53].map(n => `arithmetic/wide/2/${n}`).sort());
});
test('external reports are rejected instead of being interpreted as built-in evidence', async () => {
  await assert.rejects(readPortable(JSON.stringify({format: 'lean-svm-check/external-v1', status: 'passed'})));
});

const upstreamFixed = await readPortable(fs.readFileSync(new URL('../dist/downloads/latest-portable.json', import.meta.url), 'utf8'));
test('upstream correction resolves exactly six regressions with identical inputs', () => {
  assert.equal(upstreamFixed.report.upstream_revision, '1a7b89d57008e2e5cd60a1400cb9ba8dbf0cfc08');
  const compared = compareRuns(latest, 'fixed', upstreamFixed, 'fixed');
  assert.equal(compared.compatible, true);
  assert.equal(compared.rows.length, 771);
  assert.equal(compared.changedInputs, 0);
  assert.equal(compared.rows.filter(r => r.verdict === 'regression').length, 0);
  assert.deepEqual(compared.rows.filter(r => r.verdict === 'resolved').map(r => r.id).sort(),
    [23,24,25,51,52,53].map(n => `arithmetic/wide/2/${n}`).sort());
  assert.equal(upstreamFixed.report.runs.find(r => r.mode === 'fixed').failed, 0);
});

const currentNative = await readPortable(fs.readFileSync(new URL('../dist/downloads/native-portable.json', import.meta.url), 'utf8'));
const historicalNative = await readPortable(fs.readFileSync(new URL('../dist/downloads/historical-native-portable.json', import.meta.url), 'utf8'));
test('native upstream memcmp resolves 198 historical mismatches without a model patch', () => {
  assert.equal(currentNative.report.upstream_revision, 'dd409de0246dbf6ca132a1c615575f659d00e64c');
  assert.deepEqual(currentNative.modes, ['baseline']);
  assert.equal(currentNative.report.runs[0].passed, 771);
  const compared = compareRuns(historicalNative, 'baseline', currentNative, 'baseline');
  assert.equal(compared.compatible, true);
  assert.equal(compared.rows.length, 771);
  assert.equal(compared.changedInputs, 0);
  assert.equal(compared.rows.filter(r => r.verdict === 'regression').length, 0);
  const resolved = compared.rows.filter(r => r.verdict === 'resolved');
  assert.equal(resolved.length, 198);
  assert.ok(resolved.every(r => r.id.startsWith('memcmp/')));
});

test('v3 reports are accepted and different targets withhold comparisons', async () => {
  const p = payload(); p.report.target = 'sbpf-v3';
  const data = await readPortable(encode(p));
  assert.equal(data.report.target, 'sbpf-v3');
  assert.equal(compareRuns(a, 'fixed', data, 'fixed').compatible, false);
  p.report.target = 'sbpf-v2';
  await assert.rejects(readPortable(encode(p)), /target/);
});
