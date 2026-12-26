// Home page globe: spins slowly, markers glide over it, centre icon reads like a monitor.
// Without JavaScript, or with reduced motion, the static illustration is shown.
(() => {
  const svg = document.querySelector('svg.network');
  if (!svg || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const make = name => document.createElementNS(svg.namespaceURI, name);

  const R = 154;
  const SPIN = 0.16;      // globe speed, radians per second
  const REACH = 112;      // marker length when fully extended
  const OUT = 2.4, HOLD = 1.6, BACK = 2.4, REST = 0.4;  // marker timing, seconds
  const CYCLE = OUT + HOLD + BACK + REST;
  const AIMS = [0, -0.28, 0.2, -0.12, 0.28];  // directions, radians from centre
  const BEAT = 56;        // width of one heartbeat
  const BEAT_SPEED = 26;  // trace speed, units per second

  // Globe: swap the fixed meridians for 16 half-meridians that can turn.
  const grid = svg.querySelector('g[transform^="rotate"] > g[opacity]');
  grid.querySelectorAll('ellipse:not([cy]), path').forEach(el => el.remove());
  const meridians = Array.from({ length: 16 }, () => grid.appendChild(make('path')));

  // Markers: the label and elbow stay put; only the pointer arm moves.
  const markers = [...svg.querySelectorAll(':scope > g')]
    .filter(g => g.querySelector('text'))
    .map((g, i) => {
      const text = g.querySelector('text');
      const dx = Math.sign(text.getAttribute('x'));
      const dy = Math.sign(+text.getAttribute('y') + 10);
      return { line: g.querySelector('path'), dot: g.querySelector('use'),
               dx, dy, angle: Math.atan2(-dy, -dx), index: i };
    });

  // Centre icon: a repeating heartbeat that scrolls inside the lime circle.
  const icon = svg.querySelector('path[stroke-linejoin="round"]');
  const clip = make('clipPath');
  clip.id = 'reading-window';
  const hole = clip.appendChild(make('circle'));
  hole.setAttribute('r', 36);
  const screen = make('g');
  screen.setAttribute('clip-path', 'url(#reading-window)');
  icon.before(clip, screen);
  screen.appendChild(icon);
  let beats = 'M-84 0';
  for (let n = 0; n < 4; n++) beats += 'h14l8 -23l12 46l8 -23h14';
  icon.setAttribute('d', beats);

  // Starts and ends gently, so the arm never jerks.
  const ease = x => x * x * x * (x * (x * 6 - 15) + 10);

  let start = null;
  function frame(now) {
    start ??= now;
    const t = (now - start) / 1000;

    meridians.forEach((path, i) => {
      const a = SPIN * t + i * Math.PI / 8;
      const rx = Math.abs(R * Math.sin(a));
      path.setAttribute('d', `M0 -${R}A${rx} ${R} 0 0 ${Math.sin(a) > 0 ? 1 : 0} 0 ${R}`);
      // Fade gradually between front and back so lines never blink.
      path.setAttribute('opacity', 0.65 + 0.35 * Math.cos(a));
    });

    for (const m of markers) {
      // Extend, hold, pull all the way back, then aim somewhere new.
      const local = t + m.index * CYCLE / 4;
      const s = local % CYCLE;
      const length = REACH * (s < OUT ? ease(s / OUT)
        : s < OUT + HOLD ? 1
        : s < OUT + HOLD + BACK ? 1 - ease((s - OUT - HOLD) / BACK)
        : 0);
      // The direction only changes while the arm is fully pulled in.
      const angle = m.angle + AIMS[(Math.floor(local / CYCLE) + m.index) % AIMS.length];
      const ex = m.dx * 43, ey = m.dy * 43;
      const tx = ex + length * Math.cos(angle);
      const ty = ey + length * Math.sin(angle);
      m.line.setAttribute('d', `M${ex} ${ey}h${m.dx * 98}M${ex} ${ey}L${tx} ${ty}`);
      m.dot.setAttribute('x', tx);
      m.dot.setAttribute('y', ty);
    }

    icon.setAttribute('transform', `translate(${-(t * BEAT_SPEED % BEAT)} 0)`);
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
})();
