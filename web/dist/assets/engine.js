const panel = document.querySelector('#engine-replay');
const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
let trace = [], cursor = 0, timer, visible = false;
function render() {
  const frame = trace[cursor];
  if (!frame) return;
  panel.querySelector('#engine-opcode').textContent = frame.opcode;
  panel.querySelector('#engine-pc').textContent = String(frame.pc);
  panel.querySelector('#engine-r2').textContent = frame.registers[2];
  panel.querySelector('#engine-r6').textContent = frame.registers[6];
  panel.querySelector('#engine-r10').textContent = '0x' + BigInt(frame.registers[10]).toString(16);
  panel.querySelector('#engine-step').textContent = `Recorded step ${cursor + 1} / ${trace.length}`;
  panel.querySelectorAll('[data-engine-depth]').forEach(node => {
    node.classList.toggle('active', Number(node.dataset.engineDepth) === frame.call_depth);
  });
  panel.querySelectorAll('#engine-track i').forEach((node, index) => {
    node.classList.toggle('active', index === cursor);
    node.classList.toggle('visited', index < cursor);
  });
}
function schedule() {
  clearTimeout(timer);
  if (!trace.length || !visible || document.hidden || reduceMotion.matches) return;
  timer = setTimeout(() => { cursor = (cursor + 1) % trace.length; render(); schedule(); }, cursor === trace.length - 1 ? 2400 : 950);
}
async function initialize() {
  try {
    const response = await fetch('/downloads/nested-counter-trace.json');
    if (!response.ok) throw new Error('Trace unavailable');
    const record = await response.json();
    const result = record.result;
    if (record.format !== 'leantoolkit/engine-demo-v1' || result.status !== 'committed' || result.steps !== 20 || result.trace.length !== 20 || result.trace_truncated || result.memory[0] !== 42 || result.return_code !== 0) throw new Error('Unexpected trace');
    if (!result.trace.every(frame => Number.isInteger(frame.pc) && [0,1,2].includes(frame.call_depth) && typeof frame.opcode === 'string' && frame.registers.length === 11 && frame.registers.every(value => typeof value === 'string' && /^\d+$/.test(value) && BigInt(value) <= 18446744073709551615n))) throw new Error('Invalid registers');
    trace = result.trace;
    panel.querySelector('#engine-track').replaceChildren(...trace.map(() => document.createElement('i')));
    render(); schedule();
  } catch {
    panel.querySelector('#engine-step').textContent = 'Trace unavailable';
    panel.querySelector('#engine-caption').textContent = 'Replay could not load. The recorded result remains visible; use the trace JSON link or reproduce the native demo.';
  }
}
if (panel) {
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(entries => { visible = entries[0].isIntersecting; schedule(); }, { threshold: 0 }).observe(panel);
  } else visible = true;
  document.addEventListener('visibilitychange', schedule);
  reduceMotion.addEventListener('change', schedule);
  initialize();
}
