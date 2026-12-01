const panel = document.querySelector('#live-validation');
const $ = id => document.getElementById(id);
const number = value => Number.isSafeInteger(value) ? value.toLocaleString('en-US') : '—';
let lastSnapshot = null, lastSeen = 0, pollTimer, networkTimer;
let pollGeneration = 0, networkGeneration = 0;
function value(id, text) {
  const el = $(id); if (!el || el.textContent === text) return;
  el.textContent = text;
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
    el.animate([{opacity:.35,transform:'translateY(5px)'},{opacity:1,transform:'translateY(0)'}],{duration:260,easing:'ease-out'});
  }
}
function badge(state, label) { panel.dataset.liveState=state; $('live-state').textContent=label; }
function safeRunURL(url) { return typeof url==='string' && /^https:\/\/github\.com\/TheTradoor\/LeanToolkit\/actions\/runs\/\d+$/.test(url); }
function render(data) {
  lastSnapshot=data; lastSeen=Date.now();
  const labels={running:'Running',waiting:data.latest?'Between runs':'Waiting for first run',stale:'Heartbeat lost',error:'Runner error'};
  badge(data.state,labels[data.state]||'Unavailable');
  const run=data.latest;
  if (!run) { $('live-caption').textContent='The next verified runner update will appear here.'; return; }
  value('live-completed',number(run.completed)); value('live-distinct',number(run.unique_inputs)); value('live-mismatches',number(run.mismatches));
  $('live-mismatch-metric').classList.toggle('has-failure',run.mismatches>0);
  $('live-caption').textContent=`${number(data.total.completed)} probe executions recorded across ${number(data.total.runs)} ${data.total.runs===1?'run':'runs'}. Repeated inputs are counted separately from distinct inputs.`;
  $('live-round').textContent=`Round ${run.round} · ${run.round_completed} / ${run.round_total} probes`;
  $('live-controls').textContent=`${run.controls_checked} negative ${run.controls_checked===1?'control':'controls'} checked${run.controls_failed ? ` · ${run.controls_failed} failed detection` : ''}`;
  $('live-controls').classList.toggle('has-failure',run.controls_failed>0);
  $('live-run-source').textContent=run.run_id.startsWith('gha-')?'GitHub Actions · LiteSVM 0.18.2':'Local verification · LiteSVM 0.18.2';
  const link=$('live-run-link'); link.hidden=!safeRunURL(run.run_url); if(!link.hidden) link.href=run.run_url;
  $('live-commit').textContent=run.source_commit.slice(0,7);
  $('live-commit').href=`https://github.com/TheTradoor/LeanToolkit/commit/${run.source_commit}`;
  const cells=$('live-segments').children;
  for(let i=0;i<cells.length;i++) { cells[i].classList.toggle('is-done',i<run.round_completed); cells[i].classList.toggle('is-current',i===run.round_completed&&data.state==='running'); }
  $('live-segments').setAttribute('aria-valuenow',String(run.round_completed));
  const list=$('live-events'), ids=data.events.map(e=>e.event_id).join('|');
  if (list.dataset.ids!==ids) {
    list.dataset.ids=ids;
    list.replaceChildren(...data.events.slice(0,6).map(e=>{
      const row=document.createElement('li'), mark=document.createElement('span'), name=document.createElement('span'), button=document.createElement('button');
      row.className='live-event'; mark.className=`live-verdict ${e.passed?'is-pass':'is-fail'}`;
      mark.textContent=e.kind==='control'?(e.passed?'DETECTED':'MISSED'):(e.passed?'MATCH':'MISMATCH');
      name.className='live-case'; name.textContent=e.case_id;
      button.textContent='Evidence'; button.type='button'; button.dataset.eventId=e.event_id;
      button.setAttribute('aria-label',`Inspect ${e.case_id}`);
      row.append(mark,name,button); return row;
    }));
  }
  updateAge();
}
function updateAge() {
  const data=lastSnapshot; if(!data?.last_received_at) return;
  const age=Math.max(0,Date.parse(data.server_time)-Date.parse(data.last_received_at)+Date.now()-lastSeen);
  const seconds=Math.floor(age/1000);
  $('live-updated').textContent=seconds<60?`Updated ${seconds}s ago`:`Updated ${Math.floor(seconds/60)}m ago`;
  if(data.state==='running'&&age>75000) badge('stale','Heartbeat lost');
}
async function poll() {
  const generation = ++pollGeneration;
  clearTimeout(pollTimer);
  if(document.hidden) return;
  try {
    const r=await fetch('/api/live/status',{cache:'no-store',signal:AbortSignal.timeout(8000)});
    if(!r.ok) throw new Error();
    const data=await r.json(); if(generation!==pollGeneration || document.hidden) return;
    if(data.format!=='leantoolkit-live-v1') throw new Error(); render(data);
  } catch { if(generation!==pollGeneration || document.hidden) return; badge('stale','Connection unavailable'); $('live-updated').textContent=lastSnapshot?'Showing last received result':'Waiting for connection'; }
  if(generation===pollGeneration && !document.hidden) pollTimer=setTimeout(poll,2500);
}
async function pollNetwork() {
  const generation = ++networkGeneration;
  clearTimeout(networkTimer);
  if(document.hidden) return;
  try {
    const r=await fetch('/api/live/network',{cache:'no-store',signal:AbortSignal.timeout(15000)});
    if(!r.ok) throw new Error(); const data=await r.json();
    if(generation!==networkGeneration || document.hidden) return;
    if(data.slot!==null) value('live-slot',number(data.slot));
    $('live-network-state').textContent=data.state==='fresh'?`Finalized · ${data.source||'public RPC'}`:data.state==='stale'?'Last received slot · RPC stale':'RPC unavailable';
    $('live-network').dataset.networkState=data.state;
  } catch { if(generation!==networkGeneration || document.hidden) return; $('live-network-state').textContent='RPC connection unavailable'; $('live-network').dataset.networkState='unavailable'; }
  if(generation===networkGeneration && !document.hidden) networkTimer=setTimeout(pollNetwork,5000);
}
if(panel) {
  $('live-events').addEventListener('click',async e=>{
    const button=e.target.closest('[data-event-id]'); if(!button) return;
    const dialog=$('live-evidence-dialog'); $('live-evidence-body').textContent='Loading execution evidence…'; $('live-evidence-download').hidden=true; dialog.showModal();
    try {
      const path='/api/live/evidence/'+encodeURIComponent(button.dataset.eventId);
      const r=await fetch(path,{cache:'no-store',signal:AbortSignal.timeout(8000)}); const data=await r.json();
      if(!r.ok) throw new Error(data.error||'Evidence unavailable');
      const outcome=data.evidence.result;
      $('live-evidence-body').textContent=JSON.stringify({case:outcome.id,kind:data.kind,observed_at:data.observed_at,source_commit:data.source_commit,seed:data.seed,input_sha256:data.evidence.input_sha256,programs:data.provenance.programs,duration_ms:data.evidence.duration_ms,passed:outcome.passed,reasons:outcome.reasons,baseline_compute_units:outcome.baseline.compute_units,candidate_compute_units:outcome.candidate.compute_units,differences:outcome.differences},null,2);
      $('live-evidence-download').href=path; $('live-evidence-download').hidden=false;
    } catch(error) { $('live-evidence-body').textContent=error.message; }
  });
  $('live-evidence-close').addEventListener('click',()=>$('live-evidence-dialog').close());
  $('live-evidence-dialog').addEventListener('click',e=>{if(e.target===$('live-evidence-dialog')) e.target.close();});
  setInterval(updateAge,1000);
  document.addEventListener('visibilitychange',()=>{pollGeneration++;networkGeneration++;clearTimeout(pollTimer);clearTimeout(networkTimer);if(!document.hidden){poll();pollNetwork();}});
  poll(); pollNetwork();
}
