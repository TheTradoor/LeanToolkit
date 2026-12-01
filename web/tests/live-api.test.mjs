import test from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {ingest,status,evidence,runState,validateUpdate,STALE_MS,network,createNetworkReader} from '../live/api.mjs';
const now=Date.now(), key='test-publisher-key';
function fixture() {return {format:'leantoolkit-live-v1',run_id:'gha-12345-1',sequence:1,state:'running',started_at:new Date(now).toISOString(),updated_at:new Date(now).toISOString(),source_commit:'a'.repeat(40),run_url:'https://github.com/TheTradoor/LeanToolkit/actions/runs/12345',seed:'test',completed:0,passed:0,mismatches:0,unique_inputs:0,controls_checked:0,controls_failed:0,round:0,round_completed:0,round_total:12,provenance:{runtime:'LiteSVM 0.18.2',crate_sha256:'b'.repeat(64),runner_sha256:'c'.repeat(64),source_sha256:{'upgrade.py':'d'.repeat(64)},programs:{baseline:{name:'a.so',sha256:'e'.repeat(64)},candidate:{name:'b.so',sha256:'f'.repeat(64)}}},event:null};}
function db() {
  const sqlite=new DatabaseSync(':memory:'); sqlite.exec(readFileSync(new URL('../live/schema.sql',import.meta.url),'utf8'));
  return {prepare(sql){let values=[];return {bind(...v){values=v;return this;},async first(){return sqlite.prepare(sql).get(...values)||null;},async all(){return {results:sqlite.prepare(sql).all(...values)};},execute(){return sqlite.prepare(sql).run(...values);}};},async batch(queries){sqlite.exec('BEGIN');try{const out=queries.map(q=>q.execute());sqlite.exec('COMMIT');return out;}catch(e){sqlite.exec('ROLLBACK');throw e;}}};
}
const request=(s,extra={})=>new Request('https://example.com/api/live/ingest',{method:'POST',headers:{'content-type':'application/json','x-leantoolkit-publisher':'Bearer '+key,...extra},body:JSON.stringify(s)});
const publish=(d,s,extra={})=>ingest(request(s,extra),d,now,key);
function executed(s,sequence=2) {return {...s,sequence,round:1,round_completed:1,completed:1,passed:1,unique_inputs:1,event:{kind:'probe',case_id:'token/transfer',passed:true,evidence:{input_sha256:'f'.repeat(64),manifest:{fixtures:[{id:'token/transfer'}]},result:{id:'token/transfer',passed:true}}}};}
test('first run starts empty; counters only change on accepted execution',async()=>{const d=db();assert.equal((await(await status(d,now)).json()).state,'waiting');const s=fixture();assert.equal((await publish(d,s)).status,200);assert.equal((await publish(d,executed(s))).status,200);const view=await(await status(d,now)).json();assert.equal(view.latest.completed,1);assert.equal(view.total.completed,1);assert.equal(view.events.length,1);assert.equal(view.state,'running');});
test('duplicate and out-of-order updates do not inflate totals',async()=>{const d=db(),s=fixture(),e=executed(s);await publish(d,s);await publish(d,e);await publish(d,e);await publish(d,s);const view=await(await status(d,now)).json();assert.equal(view.total.completed,1);assert.equal(view.events.length,1);assert.equal((await publish(d,{...e,unique_inputs:0})).status,409);});
test('rejects regressing counters, changed provenance, and terminal restart',async()=>{const d=db(),s=fixture(),e=executed(s);await publish(d,s);await publish(d,e);assert.equal((await publish(d,{...s,sequence:3})).status,409);assert.equal((await publish(d,{...e,sequence:3,seed:'different'})).status,409);assert.equal((await publish(d,{...e,event:null,sequence:3,state:'completed'})).status,200);assert.equal((await publish(d,{...e,sequence:4})).status,409);});
test('publisher authentication and browser write protection',async()=>{const d=db(),s=fixture();assert.equal((await ingest(request(s),d,now)).status,401);assert.equal((await publish(d,s,{'x-leantoolkit-publisher':'Bearer wrong'})).status,401);assert.equal((await publish(d,s,{'oai-authenticated-user-id':'browser'})).status,403);});
test('rejects invalid counters, stale/future timestamps and arbitrary links',()=>{for(const change of [{completed:4},{unique_inputs:1},{round_total:500},{run_url:'https://attacker.invalid'},{updated_at:new Date(now+180000).toISOString()},{completed:-1},{sequence:0}]) assert.throws(()=>validateUpdate({...fixture(),...change},now));});
test('heartbeat expiry freezes observed values and reports stale',async()=>{const d=db(),s=fixture();await publish(d,executed(s));const view=await(await status(d,now+STALE_MS+1)).json();assert.equal(view.state,'stale');assert.equal(view.latest.completed,1);assert.equal(runState({...s,state:'completed'},now,now+1e8),'waiting');assert.equal(runState({...s,state:'error'},now,now),'error');});
test('expected negative control failures are not unexpected mismatches',async()=>{const d=db(),s=executed(fixture());s.event={kind:'control',case_id:'control/wrong',passed:true,evidence:{input_sha256:'f'.repeat(64),manifest:{fixtures:[{id:'control/wrong'}]},result:{id:'control/wrong',passed:false,reasons:['candidate_vs_expected','baseline_vs_expected']}}};s.controls_checked=1;await publish(d,s);const view=await(await status(d,now)).json();assert.equal(view.latest.mismatches,0);assert.equal(view.latest.controls_checked,1);assert.equal(view.events[0].kind,'control');const proof=await(await evidence(d,'gha-12345-1:2')).json();assert.equal(proof.evidence.result.passed,false);assert.equal((await evidence(d,'bad/id')).status,400);});
test('network fetch failure does not fabricate a slot',async()=>{const r=await network(async()=>{throw new Error('offline');});const body=await r.json();assert.equal(body.state,'unavailable');assert.equal(body.slot,null);});

test('network cache reports a received slot and marks it stale after a failed refresh',async()=>{
  const network=createNetworkReader(), receivedAt=Date.now();let requests=0;
  const fetcher=async(url,options)=>{requests++;assert.equal(url,'https://api.mainnet.solana.com');assert.equal(JSON.parse(options.body).method,'getSlot');return Response.json({jsonrpc:'2.0',id:1,result:123456});};
  const fresh=await(await network(fetcher,receivedAt)).json();assert.equal(fresh.state,'fresh');assert.equal(fresh.slot,123456);
  const cached=await(await network(fetcher,receivedAt+1000)).json();assert.equal(cached.slot,123456);assert.equal(requests,1);
  const stale=await(await network(async()=>{throw new Error('offline');},receivedAt+6000)).json();assert.equal(stale.state,'stale');assert.equal(stale.slot,123456);assert.equal(stale.observed_at,fresh.observed_at);
});

test('RPC fallback reports its source, caches failures, and rejects regressing slots',async()=>{
 const read=createNetworkReader(),start=Date.now();let calls=[];
 const fetcher=async url=>{calls.push(url);return url.includes('publicnode')?Response.json({result:500}):new Response('',{status:403});};
 const fresh=await(await read(fetcher,start)).json();assert.equal(fresh.slot,500);assert.equal(fresh.source,'PublicNode RPC');assert.equal(calls.length,2);
 calls=[];const newer=await(await read(async url=>{calls.push(url);return Response.json({result:501});},start+6000)).json();assert.equal(newer.slot,501);assert.match(calls[0],/publicnode/);assert.equal(calls.length,1);
 const stale=await(await read(async()=>Response.json({result:499}),start+12000)).json();assert.equal(stale.state,'stale');assert.equal(stale.slot,501);assert.equal(stale.failures.length,2);assert.equal(stale.failures[0].code,'slot_regression');
});
test('concurrent network readers share one request and unavailable responses are cached',async()=>{
 const read=createNetworkReader();let calls=0,release;const gate=new Promise(r=>release=r);
 const fetcher=async()=>{calls++;await gate;return new Response('',{status:503});};
 const a=read(fetcher),b=read(fetcher);release();
 const [first,second]=await Promise.all([a.then(r=>r.json()),b.then(r=>r.json())]);assert.deepEqual(first,second);assert.equal(calls,2);assert.equal(first.slot,null);
 await read(fetcher);assert.equal(calls,2);
});
