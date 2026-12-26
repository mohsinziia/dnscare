// Home page globe: spins slowly, markers glide over it, centre icon reads like a monitor.
// Without JavaScript, or with reduced motion, the static illustration is shown.
(() => {
  const svg = document.querySelector('svg.network');
  if (!svg || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const make = name => document.createElementNS(svg.namespaceURI, name);

  const R = 154;
  const SPIN = 0.12;      // globe speed, radians per second
  const OUT = 2.4, HOLD = 2.4, BACK = 2.4, REST = 0.4;  // marker timing, seconds
  const CYCLE = OUT + HOLD + BACK + REST;
  const TILT = -22 * Math.PI / 180;  // same tilt as the drawing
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
      const [, x, y] = g.getAttribute('transform').match(/translate\((\S+) (\S+)\)/).map(Number);
      return { line: g.querySelector('path'), dot: g.querySelector('use'),
               x, y, dx, dy, index: i, cycle: null, place: null };
    });

  // Where a place (lat, lon) sits on screen once the globe has turned by `turn`.
  function project(place, turn) {
    const r = R * Math.cos(place.lat), a = place.lon + turn;
    const px = r * Math.sin(a);
    const py = R * Math.sin(place.lat) + 0.16 * r * Math.cos(a);
    return {
      x: 270 + px * Math.cos(TILT) - py * Math.sin(TILT),
      y: 220 + px * Math.sin(TILT) + py * Math.cos(TILT),
      front: Math.cos(a)
    };
  }

  // A random point on the globe that stays visible, inside the rim and reachable
  // without the arm crossing the centre icon for as long as it is tracked.
  function pickPlace(m, from) {
    const turns = [0, 0.25, 0.5, 0.75, 1].map(k => SPIN * (from + k * (OUT + HOLD + BACK)));
    const ex = m.x + m.dx * 43 - 270, ey = m.y + m.dy * 43 - 220;  // elbow, from centre
    for (let n = 0; n < 2000; n++) {
      // asin spreads the points evenly over the sphere instead of bunching at the poles.
      const place = { lat: Math.asin(Math.random() * 2 - 1),
                      lon: Math.random() * 2 * Math.PI };
      const good = turns.every(turn => {
        const p = project(place, turn);
        const sx = p.x - 270, sy = p.y - 220;
        const vx = sx - ex, vy = sy - ey;
        const k = Math.max(0, Math.min(1, -(ex * vx + ey * vy) / (vx * vx + vy * vy)));
        return p.front > 0.15 && Math.hypot(sx, sy) <= R - 14
          && Math.hypot(ex + k * vx, ey + k * vy) > 58;
      });
      if (good) return place;
    }
    return null;  // no suitable point: stay pulled in until the next cycle
  }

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
      // Extend to a place, follow it as the globe turns, pull back, pick another.
      const local = t + m.index * CYCLE / 4;
      const cycle = Math.floor(local / CYCLE);
      const s = local - cycle * CYCLE;
      if (cycle !== m.cycle) {
        m.cycle = cycle;
        m.place = pickPlace(m, t - s);
      }
      const reach = !m.place ? 0
        : s < OUT ? ease(s / OUT)
        : s < OUT + HOLD ? 1
        : s < OUT + HOLD + BACK ? 1 - ease((s - OUT - HOLD) / BACK)
        : 0;
      const p = m.place ? project(m.place, SPIN * t) : { x: m.x, y: m.y };
      const ex = m.dx * 43, ey = m.dy * 43;
      const tx = ex + (p.x - m.x - ex) * reach;
      const ty = ey + (p.y - m.y - ey) * reach;
      m.line.setAttribute('d', `M${ex} ${ey}h${m.dx * 98}M${ex} ${ey}L${tx} ${ty}`);
      m.dot.setAttribute('x', tx);
      m.dot.setAttribute('y', ty);
    }

    icon.setAttribute('transform', `translate(${-(t * BEAT_SPEED % BEAT)} 0)`);
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
})();
