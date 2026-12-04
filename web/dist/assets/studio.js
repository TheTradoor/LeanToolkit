const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const reduce = matchMedia('(prefers-reduced-motion: reduce)');
let flowTimer = null;
let toastTimer;
function toast(text) { const t=$('#studio-toast'); if(!t) return; t.textContent=text;t.classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.classList.remove('show'),3000); }
const menu=$('.menu-toggle'), nav=$('#main-nav');
function closeMenu(){menu?.setAttribute('aria-expanded','false');menu?.setAttribute('aria-label','Open navigation');nav?.classList.remove('open');}
menu?.addEventListener('click',()=>{const open=menu.getAttribute('aria-expanded')!=='true';menu.setAttribute('aria-expanded',String(open));menu.setAttribute('aria-label',open?'Close navigation':'Open navigation');nav.classList.toggle('open',open);});
$$('#main-nav a').forEach(a=>{if(a.dataset.nav===document.body.dataset.page)a.setAttribute('aria-current','page');a.addEventListener('click',closeMenu);});
document.addEventListener('click',e=>{if(!e.target.closest('.studio-header'))closeMenu();});
const destinations=[['Owned Lean compiler and typed source language','/docs.html#compiler','Compiler'],['Standalone weighted-records application','https://github.com/TheTradoor/LeanToolkit/tree/main/apps/weighted-records','Application'],['Owned compiler qualification','/downloads/owned-compiler-2026-12-04.json','Evidence'],['ELF loader, profile, entrypoint and native execution','/docs.html#elf-loader','Engine'],['ELF qualification and rejection controls','/downloads/elf-loader-2026-12-03.json','Evidence'],['Owned Lean engine, native build and nested counter','/docs.html#engine','Engine'],['Stack, function calls and qualification','/docs.html#stack-calls','Engine'],['Independent system architecture','/downloads/INDEPENDENT_SYSTEM.md','Architecture'],['429 recorded engine comparisons','/downloads/stack-calls-2026-12-03.json','Evidence'],['CPI contracts, rollback and privilege proofs','/docs.html#cpi-spec','Lean'],['Lean verdict checker and proof boundaries','/docs.html#lean-checker','Lean'],['Evidence workspace','/workspace.html','Workspace'],['Compare two reports','/workspace.html#comparison','Compare'],['External program reports','/external.html','Programs'],['Program upgrade checks','/upgrades.html','Upgrade'],['State capture and offline replay','/upgrades.html#capture','Capture'],['Failure reduction','/upgrades.html#reduction','Reducer'],['Setup and documentation','/docs.html','Docs'],['Three-runtime v3 account comparison','/runtime-v3.html','Runtime'],['Historical v0 runtime matrix','/runtime.html','History'],['Capture request contract','/downloads/STATE_CAPTURE.md','Guide'],['Download source package','https://github.com/TheTradoor/LeanToolkit/archive/refs/heads/main.zip','Source']];
const command=$('#command-dialog'),search=$('#command-search'),results=$('#command-results');
function renderDestinations(){if(!results)return;results.replaceChildren();const q=search.value.trim().toLowerCase();for(const [title,url,tag] of destinations.filter(d=>d.join(' ').toLowerCase().includes(q))){const a=document.createElement('a');a.href=url;const span=document.createElement('span');span.textContent=title;const small=document.createElement('small');small.textContent=tag;a.append(span,small);results.append(a);}if(!results.children.length){const p=document.createElement('p');p.className='command-empty';p.textContent='No matching page. Try “capture” or “reports”.';results.append(p);}}
function openCommand(){closeMenu();search.value='';renderDestinations();command.showModal();search.focus();}
$$('[data-command-open]').forEach(b=>b.addEventListener('click',openCommand));
$$('[data-command-close]').forEach(b=>b.addEventListener('click',()=>command.close()));
search?.addEventListener('input',renderDestinations);
search?.addEventListener('keydown',e=>{if(e.key==='ArrowDown'){e.preventDefault();results.querySelector('a')?.focus();}if(e.key==='Enter'){const a=results.querySelector('a');if(a)location.href=a.href;}});
results?.addEventListener('click',e=>{if(e.target.closest('a'))command.close();});
results?.addEventListener('keydown',e=>{const links=[...results.querySelectorAll('a')],i=links.indexOf(document.activeElement);if(e.key==='ArrowDown'){e.preventDefault();links[(i+1)%links.length]?.focus();}if(e.key==='ArrowUp'){e.preventDefault();if(i===0)search.focus();else links[i-1]?.focus();}});
command?.addEventListener('click',e=>{if(e.target!==command)return;const r=command.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)command.close();});
document.addEventListener('keydown',e=>{if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'&&command){e.preventDefault();command.open?command.close():openCommand();}if(e.key==='Escape')closeMenu();});
$$('[data-copy]').forEach(b=>b.addEventListener('click',async()=>{const text=document.getElementById(b.dataset.copy)?.textContent;if(!text)return;try{await navigator.clipboard.writeText(text);const old=b.textContent;b.textContent='Copied';setTimeout(()=>b.textContent=old,1800);toast('Command copied.');}catch{toast('Select the command text to copy it.');}}));
const stages=[['CAPTURED INPUT','Start with one recorded state.','3 accounts · 254 bytes · explicit expectations'],['BASELINE EXECUTION','The baseline returns the expected value.','baseline.so · data[32] = 15 · local VM'],['CANDIDATE EXECUTION','A one-byte behavior change appears.','candidate.so · data[32] = 16 · expected 15'],['COMPARISON RESULT','Pinpoint the exact disagreement.','Account data[32] · expected 15 · observed 16'],['REDUCED FIXTURE','Same failure. Less to debug.','2 accounts · 40 bytes · exact offline replay']];
const flow=$('.execution-window');
function setStage(i){if(!flow)return;flow.dataset.flowStage=String(i);$('#flow-label').textContent=stages[i][0];$('#flow-title').textContent=stages[i][1];$('#flow-description').textContent=stages[i][2];$$('[data-stage]').forEach(b=>{const current=Number(b.dataset.stage)===i;b.classList.toggle('active',current);b.classList.toggle('selected',current);b.setAttribute('aria-pressed',String(current));});}
// Recorded sequence repeats while visible. Manual inspection gets time to read.
let flowVisible = false;
function stopFlow(){clearTimeout(flowTimer);flowTimer=null;flow?.classList.remove('playing');}
function scheduleFlow(delay=2400){
  stopFlow();
  if(!flow||!flowVisible||document.hidden||reduce.matches)return;
  flow.classList.add('playing');
  flowTimer=setTimeout(()=>{flowTimer=null;setStage((Number(flow.dataset.flowStage)+1)%stages.length);scheduleFlow();},delay);
}
$$('[data-stage]').forEach(b=>b.addEventListener('click',()=>{setStage(Number(b.dataset.stage));scheduleFlow(10000);}));
if(flow)setStage(0);
document.addEventListener('visibilitychange',()=>scheduleFlow());
reduce.addEventListener('change',()=>{if(reduce.matches){stopFlow();$$('.studio-reveal').forEach(el=>el.classList.add('is-visible'));}else scheduleFlow();});
const suiteInfo={corpus:['Conformance','Source model and compiled execution.','Explicit fixture expectations'],external:['External programs','Six bounded external program suites.','Developer-authored expectations'],sha256:['SHA-256','Independent digest expectations.','Exact digest bytes'],accounts:['Accounts','Authorization and state observations.','Account contract and rollback'],cpi:['CPI','Caller/callee execution cases.','Bounded dependency contract'],token_upgrade:['Token upgrades','Supplied token binary comparisons.','State, errors and compute budgets']};
let evaluation;
async function initSuites(){if(!$('#suite-heatmap'))return;try{const r=await fetch('/downloads/v3-evaluation-report.json');if(!r.ok)throw Error('Unavailable');evaluation=await r.json();if(evaluation.status!=='passed'||!evaluation.positive_cases)throw Error('Invalid report');showSuite('corpus');}catch{$('#suite-heatmap').textContent='Recorded report unavailable. Open the evidence workspace or download the report.';$('#suite-count').textContent='Unavailable';$('.suite-verdict strong').textContent='Not loaded';$('.suite-verdict>.mint-tick').textContent='?';}}
function showSuite(key){if(!evaluation)return;const count=evaluation.positive_cases[key],info=suiteInfo[key];if(!Number.isInteger(count)||count<0||count>2000)return;$('#suite-title').textContent=info[0];$('#suite-subtitle').textContent=info[1];$('#suite-contract').textContent=info[2];$('#suite-count').replaceChildren(document.createTextNode(String(count)));const denominator=document.createElement('span');denominator.textContent='/ '+count;$('#suite-count').append(denominator);const fragment=document.createDocumentFragment();for(let i=0;i<count;i++){const cell=document.createElement('i');cell.style.animationDelay=reduce.matches?'0ms':`${Math.min(i%64,20)*10}ms`;fragment.append(cell);}$('#suite-heatmap').replaceChildren(fragment);$$('[data-suite]').forEach(b=>{const current=b.dataset.suite===key;b.classList.toggle('active',current);b.setAttribute('aria-pressed',String(current));});}
$$('[data-suite]').forEach(b=>b.addEventListener('click',()=>showSuite(b.dataset.suite)));
if(!reduce.matches&&'IntersectionObserver'in window){const observer=new IntersectionObserver(entries=>entries.forEach(e=>{if(e.isIntersecting){e.target.classList.add('is-visible');observer.unobserve(e.target);}}),{threshold:.08});$$('.studio-section,.capture-content').forEach(el=>{el.classList.add('studio-reveal');observer.observe(el);});}
// Keep previous homepage deep links usable after separating the report workspace.
if(document.body.dataset.page==='home'&&['#evidence','#comparison','#finding','#method','#scope','#quickstart'].includes(location.hash)){const target=['#evidence','#comparison'].includes(location.hash)?'/workspace.html'+location.hash:location.hash==='#quickstart'?'/docs.html#setup':location.hash==='#scope'?'/docs.html#scope-guide':'/workspace.html';location.replace(target);}
initSuites();

// Reference-inspired cards use recorded values, never projected progress.
$$('[data-profile-suite]').forEach(a=>a.addEventListener('click',()=>showSuite(a.dataset.profileSuite)));
const reductionMeter=$('.reduction-meter');
function setReductionView(view){
  if(!reductionMeter)return;
  const before=Number(reductionMeter.dataset.before),after=Number(reductionMeter.dataset.after);
  if(!Number.isFinite(before)||!Number.isFinite(after)||before<=0||after<0||after>before)return;
  const retained=view==='retained',bytes=retained?after:before-after,percentage=bytes/before*100;
  $('#meter-value').replaceChildren(document.createTextNode(percentage.toFixed(1)),Object.assign(document.createElement('span'),{textContent:'%'}));
  $('#meter-change').textContent=`${bytes} B ${retained?'retained':'removed'}`;
  $('#meter-caption').textContent=`of the original ${before} bytes`;
  $('#meter-bar-label').textContent=`${bytes} bytes ${retained?'retained':'removed'}`;
  $('#reduction-cells').setAttribute('aria-label',`${percentage.toFixed(1)} percent of account data ${retained?'retained':'removed'}; ${after} of ${before} bytes retained.`);
  const cells=$$('#reduction-cells>i');
  cells.forEach((cell,i)=>cell.style.setProperty('--cell-fill',`${Math.max(0,Math.min(100,(percentage/100*cells.length-i)*100))}%`));
  $$('[data-reduction-view]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.reductionView===view)));
}
$$('[data-reduction-view]').forEach(b=>b.addEventListener('click',()=>setReductionView(b.dataset.reductionView)));
// One observer keeps decorative loops running on screen, including touch layouts.
const motionRegions=$$('.execution-window,.profile-card,.reduction-meter,.evidence-preview');
if('IntersectionObserver'in window){
  const motionObserver=new IntersectionObserver(entries=>entries.forEach(({target,isIntersecting})=>{
    target.classList.toggle('motion-visible',isIntersecting);
    if(target===flow){flowVisible=isIntersecting;scheduleFlow();}
  }),{threshold:0});
  motionRegions.forEach(el=>motionObserver.observe(el));
}else{motionRegions.forEach(el=>el.classList.add('motion-visible'));flowVisible=true;scheduleFlow();}
