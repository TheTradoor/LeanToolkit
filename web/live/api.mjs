// Authenticated Site service updates; no browser-generated counters.
export const STALE_MS = 75_000;
const FORMAT = 'leantoolkit-live-v1';
const json = (value, status = 200) => new Response(JSON.stringify(value), {status, headers:{'content-type':'application/json; charset=utf-8','cache-control':'no-store','x-content-type-options':'nosniff'}});
const fail = (message) => { throw new Error(message); };
const integer = (n, max = 1e8) => Number.isSafeInteger(n) && n >= 0 && n <= max;
const hex = s => typeof s === 'string' && /^[a-f0-9]{64}$/.test(s);
export function validateUpdate(s, now = Date.now()) {
  if (!s || s.format !== FORMAT || !/^(gha-\d{1,20}-\d{1,4}|local-[a-f0-9]{16})$/.test(s.run_id)) fail('Invalid run identity');
  if (!/^[a-f0-9]{40}$/.test(s.source_commit) || typeof s.seed !== 'string' || !/^[a-zA-Z0-9_-]{1,80}$/.test(s.seed)) fail('Invalid provenance');
  if (s.run_url !== null && s.run_url !== `https://github.com/TheTradoor/LeanToolkit/actions/runs/${s.run_id.split('-')[1]}`) fail('Invalid run URL');
  if (!['running','completed','error'].includes(s.state) || !integer(s.sequence, 100000) || s.sequence < 1) fail('Invalid sequence/state');
  for (const k of ['completed','passed','mismatches','unique_inputs','controls_checked','controls_failed','round','round_completed','round_total']) if (!integer(s[k])) fail('Invalid counter');
  if (s.completed !== s.passed + s.mismatches || s.unique_inputs > s.completed || s.controls_failed > s.controls_checked || s.round_total !== 12 || s.round_completed > s.round_total || s.completed !== Math.max(0,s.round - 1) * 12 + s.round_completed) fail('Inconsistent counts');
  const started = Date.parse(s.started_at), updated = Date.parse(s.updated_at);
  if (!Number.isFinite(started) || !Number.isFinite(updated) || updated < started || started > now + 120000 || Math.abs(updated - now) > 120000 || updated - started > 7200000) fail('Invalid timestamp');
  const p = s.provenance;
  if (!p || p.runtime !== 'LiteSVM 0.18.2' || !hex(p.runner_sha256) || !hex(p.crate_sha256) || !p.source_sha256 || Object.values(p.source_sha256).some(v=>!hex(v))) fail('Missing executable provenance');
  for (const role of ['baseline','candidate']) if (!p.programs?.[role] || !hex(p.programs[role].sha256)) fail('Invalid binary provenance');
  if (s.event !== null) {
    const e = s.event;
    if (!e || !['probe','control'].includes(e.kind) || !/^[a-zA-Z0-9/_-]{1,160}$/.test(e.case_id) || typeof e.passed !== 'boolean' || !e.evidence?.result || !hex(e.evidence.input_sha256) || e.evidence.result.id !== e.case_id || e.evidence.manifest?.fixtures?.length !== 1 || e.evidence.manifest.fixtures[0].id !== e.case_id) fail('Invalid case evidence');
    if (e.kind === 'probe' && e.passed !== e.evidence.result.passed) fail('Case verdict differs');
    if (e.kind === 'control') {
      const reasons = [...(e.evidence.result.reasons || [])].sort().join(',');
      if (e.passed !== (reasons === 'baseline_vs_expected,candidate_vs_expected')) fail('Control verdict differs');
    }
  }
  return s;
}
export function runState(snapshot, receivedMs, now = Date.now()) {
  if (!snapshot) return 'waiting';
  if (snapshot.state === 'error') return 'error';
  if (snapshot.state === 'completed') return 'waiting';
  return now - receivedMs > STALE_MS ? 'stale' : 'running';
}
function summary(s) { const {event, ...rest} = s; return rest; }
export async function ingest(request, db, now = Date.now(), publisherKey = '') {
  const supplied = request.headers.get('x-leantoolkit-publisher') || '';
  if (!publisherKey || supplied.length > 4096) return json({error:'Publisher authorization required'},401);
  const keyHash = async text => new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(text)));
  const [a,b] = await Promise.all([keyHash(supplied),keyHash('Bearer '+publisherKey)]);
  let difference=0; for(let i=0;i<a.length;i++) difference |= a[i]^b[i];
  if(difference) return json({error:'Publisher authorization required'},401);
  // Dispatch validates the service bearer. A signed-in browser cannot publish.
  if (request.headers.has('oai-authenticated-user-id')) return json({error:'Service updates only'},403);
  if (!request.headers.get('content-type')?.startsWith('application/json')) return json({error:'JSON required'},415);
  if (Number(request.headers.get('content-length')) > 65536) return json({error:'Payload too large'},413);
  const raw = await request.text();
  if (new TextEncoder().encode(raw).length > 65536) return json({error:'Payload too large'},413);
  let s;
  try { s = validateUpdate(JSON.parse(raw),now); } catch { return json({error:'Invalid telemetry update'},400); }
  const hash = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(raw))), n=>n.toString(16).padStart(2,'0')).join('');
  const previous = await db.prepare('SELECT * FROM live_runs WHERE run_id = ?').bind(s.run_id).first();
  if (previous) {
    if (s.sequence < previous.sequence) return json({accepted:true,duplicate:true});
    if (s.sequence === previous.sequence) return json(previous.payload_hash === hash ? {accepted:true,duplicate:true} : {error:'Conflicting sequence'}, previous.payload_hash === hash ? 200:409);
    const p = JSON.parse(previous.snapshot);
    if (p.state !== 'running' || p.started_at !== s.started_at || p.seed !== s.seed || p.source_commit !== s.source_commit || JSON.stringify(p.provenance) !== JSON.stringify(s.provenance)) return json({error:'Run identity or terminal state changed'},409);
    for (const k of ['completed','passed','mismatches','unique_inputs','controls_checked','controls_failed','round']) if (s[k] < p[k]) return json({error:'Counter regression'},409);
  }
  const snapshot = JSON.stringify(summary(s));
  const queries = [db.prepare(`INSERT INTO live_runs(run_id,sequence,started_ms,received_ms,completed,mismatches,snapshot,payload_hash)
      VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(run_id) DO UPDATE SET sequence=excluded.sequence,received_ms=excluded.received_ms,completed=excluded.completed,mismatches=excluded.mismatches,snapshot=excluded.snapshot,payload_hash=excluded.payload_hash
      WHERE excluded.sequence > live_runs.sequence AND excluded.completed >= live_runs.completed AND excluded.mismatches >= live_runs.mismatches
      AND json_extract(live_runs.snapshot,'$.state') = 'running'
      AND json_extract(excluded.snapshot,'$.passed') >= json_extract(live_runs.snapshot,'$.passed')
      AND json_extract(excluded.snapshot,'$.unique_inputs') >= json_extract(live_runs.snapshot,'$.unique_inputs')
      AND json_extract(excluded.snapshot,'$.controls_checked') >= json_extract(live_runs.snapshot,'$.controls_checked')
      AND json_extract(excluded.snapshot,'$.controls_failed') >= json_extract(live_runs.snapshot,'$.controls_failed')
      AND json_extract(excluded.snapshot,'$.round') >= json_extract(live_runs.snapshot,'$.round')`)
    .bind(s.run_id,s.sequence,Date.parse(s.started_at),now,s.completed,s.mismatches,snapshot,hash)];
  if (s.event) queries.push(db.prepare(`INSERT OR IGNORE INTO live_events(event_id,run_id,sequence,received_ms,case_id,kind,passed,evidence)
    SELECT ?,?,?,?,?,?,?,? WHERE EXISTS(SELECT 1 FROM live_runs WHERE run_id=? AND sequence=? AND payload_hash=?)`)
    .bind(`${s.run_id}:${s.sequence}`,s.run_id,s.sequence,now,s.event.case_id,s.event.kind,s.event.passed ? 1:0,JSON.stringify(s.event.evidence),s.run_id,s.sequence,hash));
  queries.push(db.prepare('DELETE FROM live_events WHERE event_id NOT IN (SELECT event_id FROM live_events ORDER BY received_ms DESC, sequence DESC LIMIT 120)'));
  await db.batch(queries);
  return json({accepted:true});
}
export async function status(db, now = Date.now()) {
  const run = await db.prepare('SELECT snapshot,received_ms FROM live_runs ORDER BY started_ms DESC LIMIT 1').first();
  const total = await db.prepare('SELECT COALESCE(SUM(completed),0) AS completed, COUNT(*) AS runs FROM live_runs').first();
  const events = await db.prepare('SELECT event_id,run_id,sequence,received_ms,case_id,kind,passed FROM live_events ORDER BY received_ms DESC,sequence DESC LIMIT 8').all();
  const latest = run ? JSON.parse(run.snapshot) : null;
  return json({format:FORMAT,server_time:new Date(now).toISOString(),state:runState(latest,run?.received_ms,now),last_received_at:run?new Date(run.received_ms).toISOString():null,latest,total,events:events.results});
}
export async function evidence(db, eventId) {
  if (!/^(gha-\d{1,20}-\d{1,4}|local-[a-f0-9]{16}):\d{1,6}$/.test(eventId)) return json({error:'Invalid evidence ID'},400);
  const row = await db.prepare('SELECT e.*,r.snapshot FROM live_events e JOIN live_runs r ON r.run_id=e.run_id WHERE e.event_id=?').bind(eventId).first();
  if (!row) return json({error:'This case has left the live window. Use the run artifact.'},404);
  const run=JSON.parse(row.snapshot);
  return json({format:FORMAT,run_id:row.run_id,sequence:row.sequence,observed_at:new Date(row.received_ms).toISOString(),source_commit:run.source_commit,seed:run.seed,provenance:run.provenance,run_url:run.run_url,kind:row.kind,evidence:JSON.parse(row.evidence)});
}
const NETWORK_SOURCES = [
  {url:'https://api.mainnet.solana.com', name:'Solana public RPC'},
  {url:'https://solana-rpc.publicnode.com', name:'PublicNode RPC'},
];
export function createNetworkReader() {
  let observed=null, lastResult=null, lastChecked=0, pending=null, preferred=0;
  return async function readNetwork(fetcher=fetch, now=Date.now()) {
    if(lastResult && now-lastChecked<5000) return json(lastResult);
    if(pending) return json(await pending);
    pending=(async()=>{
      const failures=[];
      for(const index of [preferred,1-preferred]) {
        const source=NETWORK_SOURCES[index];
        try {
          const response=await fetcher(source.url,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',id:1,method:'getSlot',params:[{commitment:'finalized'}]}),signal:AbortSignal.timeout(6000)});
          if(!response.ok) { failures.push({source:source.name,code:'http_'+response.status}); continue; }
          const payload=await response.json();
          if(payload.error || !Number.isSafeInteger(payload.result) || payload.result<0) { failures.push({source:source.name,code:'invalid_slot'}); continue; }
          if(observed && payload.result<observed.slot) { failures.push({source:source.name,code:'slot_regression'}); continue; }
          preferred=index;
          observed={state:'fresh',slot:payload.result,observed_at:new Date().toISOString(),cluster:'mainnet-beta',commitment:'finalized',source:source.name};
          return observed;
        } catch(error) { failures.push({source:source.name,code:error?.name==='TimeoutError'?'timeout':'request_failed'}); }
      }
      return {...(observed||{slot:null,observed_at:null,cluster:'mainnet-beta',commitment:'finalized',source:null}),state:observed?'stale':'unavailable',failures};
    })();
    try { lastResult=await pending;lastChecked=Date.now();return json(lastResult); } finally { pending=null; }
  };
}
export const network=createNetworkReader();
