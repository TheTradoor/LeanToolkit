export function startScene(canvas, button) {
  const ctx = canvas.getContext('2d');
  if (!ctx) { button.hidden = true; return; }
  const media = matchMedia('(prefers-reduced-motion: reduce)');
  let paused = media.matches, onscreen = true, width = 0, height = 0, time = 0, last = 0, pointerX = 0, pointerY = 0;
  const glyphs = '.:+*=01#';
  const points = [];
  // Two independent surfaces, sampled as glyphs. No raster or video assets.
  for (let u = 0; u < Math.PI * 2; u += .049) {
    for (let v = 0; v < Math.PI * 2; v += .085) {
      const radial = 1.24 + .47 * Math.cos(v);
      points.push({x: radial * Math.cos(u), y: radial * Math.sin(u), z: .47 * Math.sin(v), n: Math.sin(u * 3 + v * 2)});
    }
  }
  function resize() {
    width = canvas.clientWidth; height = canvas.clientHeight;
    const dpr = Math.min(devicePixelRatio || 1, 1.6);
    canvas.width = Math.round(width * dpr); canvas.height = Math.round(height * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); draw();
  }
  function draw() {
    ctx.clearRect(0, 0, width, height);
    const mobile = width < 760;
    const unit = Math.min(width * (mobile ? .27 : .16), height * .28);
    const glyphSize = mobile ? 7 : 8;
    const cellW = mobile ? 6 : 6.8, cellH = mobile ? 8 : 9;
    const grid = new Map();
    for (let side = 0; side < 2; side++) {
      const rot = time * (side ? -.12 : .12) + (side ? 1.3 : -.3) + pointerX * .10;
      const tilt = (side ? -.72 : .68) + Math.sin(time * .14) * .16 + pointerY * .10;
      const ca = Math.cos(rot), sa = Math.sin(rot), cb = Math.cos(tilt), sb = Math.sin(tilt);
      const cx = width * (mobile ? (side ? .86 : .14) : (side ? .88 : .12));
      const cy = height * (mobile ? (side ? .57 : .50) : (side ? .50 : .54));
      for (let i = 0; i < points.length; i++) {
        const p = points[i];
        const x1 = p.x * ca - p.z * sa;
        const z1 = p.x * sa + p.z * ca;
        const y1 = p.y * cb - z1 * sb;
        const z2 = p.y * sb + z1 * cb;
        const skew = side ? -.25 : .25;
        const x2 = x1 * Math.cos(skew) - y1 * Math.sin(skew);
        const y2 = x1 * Math.sin(skew) + y1 * Math.cos(skew);
        const perspective = 4.4 / (4.4 + z2);
        const gx = Math.round((cx + x2 * unit * perspective) / cellW);
        const gy = Math.round((cy + y2 * unit * perspective) / cellH);
        if (gx < 0 || gy < 0 || gx * cellW > width || gy * cellH > height) continue;
        const key = `${gx}:${gy}`;
        const prev = grid.get(key);
        if (prev && prev.z < z2) continue;
        const light = Math.max(.12, Math.min(.85, .52 - z2 * .17 + p.n * .13));
        const scan = Math.abs(y2 - Math.sin(time * .32 + side) * 1.6) < .025;
        grid.set(key, {x: gx * cellW, y: gy * cellH, z: z2, light, glyph: glyphs[Math.min(7, Math.floor(light * 8))], scan});
      }
    }
    ctx.font = `${glyphSize}px "Courier New",monospace`; ctx.textAlign = 'center';
    for (const p of grid.values()) {
      ctx.fillStyle = p.scan ? 'rgba(198,255,94,.8)' : `rgba(172,189,145,${p.light * .78})`;
      ctx.fillText(p.glyph, p.x, p.y);
    }
  }
  function syncButton() {
    button.setAttribute('aria-pressed', String(paused));
    button.textContent = paused ? 'Resume motion' : 'Pause motion';
  }
  button.addEventListener('click', () => { paused = !paused; syncButton(); });
  media.addEventListener('change', () => { paused = media.matches; syncButton(); draw(); });
  canvas.parentElement.addEventListener('pointermove', event => {
    if (paused) return;
    const r = canvas.getBoundingClientRect(); pointerX = (event.clientX - r.left) / r.width - .5; pointerY = (event.clientY - r.top) / r.height - .5;
  }, { passive: true });
  new ResizeObserver(resize).observe(canvas);
  if ('IntersectionObserver' in window) new IntersectionObserver(entries => { onscreen = entries[0].isIntersecting; }).observe(canvas);
  document.addEventListener('visibilitychange', () => { last = 0; });
  function frame(now) {
    if (now - last > 48) {
      if (!paused && onscreen && !document.hidden) { time += Math.min((now - (last || now)) / 1000, .1); draw(); }
      last = now;
    }
    requestAnimationFrame(frame);
  }
  resize(); syncButton(); requestAnimationFrame(frame);
}
