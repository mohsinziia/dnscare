/* Decorative actions only. Input, focus, clipboard and submission stay native. */
(() => {
  'use strict';
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const change = document.querySelector('.buddy-change');
  const stage = document.querySelector('.buddy-stage');
  const root = document.documentElement;
  const pick = choices => choices[Math.floor(Math.random() * choices.length)];
  // Keep one outfit through checks, navigation and back/forward restores.
  window.addEventListener('pageshow', event => {
    if (event.persisted) {
      try { root.dataset.cap = sessionStorage.getItem('dnscare-cap') || 'none'; } catch {}
    }
  });

  let finishChange;
  function changeTheme(button, apply) {
    // A second press settles the previous request before toggling again.
    if (finishChange) {
      finishChange();
      apply();
      return;
    }
    if (reduced.matches || !change || !change.animate) return apply();
    if (stage) resume();
    const target = button.getBoundingClientRect();
    const actor = stage || document.querySelector('.buddy-title > .buddy, .buddy-arrival');
    const box = actor?.getBoundingClientRect();
    const visible = box && box.top > 72 && box.bottom < innerHeight;
    const width = visible ? box.width : 76;
    const left = visible ? box.left : target.right - width - 32;
    const top = visible ? box.top : 80;
    const dx = target.left + target.width/2 - (left + width*.79);
    const dy = target.top + target.height/2 - (top + width*.48);
    change.style.setProperty('--angle', Math.atan2(dy,dx) + 'rad');
    Object.assign(change.style, {left:left+'px', top:top+'px', width:width+'px'});
    if (visible) actor.classList.add('buddy-changing');
    change.hidden = false;
    button.animate?.([{}, {boxShadow:'0 0 0 5px var(--text-accent)'}, {}],
                     {delay:410, duration:330});
    const timer = setTimeout(finish, 650);
    function finish() {
      clearTimeout(timer);
      apply();
      actor?.classList.remove('buddy-changing');
      change.hidden = true;
      finishChange = null;
    }
    finishChange = finish;
  }
  window.dnsBuddy = {changeTheme};
  for (const event of ['resize','scroll','pagehide','submit']) {
    window.addEventListener(event, () => finishChange?.(), {passive:true});
  }
  reduced.addEventListener('change', () => finishChange?.());

  if (!stage || !stage.animate) return;
  const search = stage.closest('.search');
  const input = search.querySelector('input');
  const button = search.querySelector('button');
  const copy = search.querySelector('.buddy-copy');
  const key = stage.querySelector('.buddy-key');
  const ink = stage.querySelector('.doodle');
  const artist = stage.querySelector('.buddy-check .figure');
  const timers = new Set();
  let frame, cancelFit, onScreen = false, scene = 0;

  function later(ms, callback) {
    const timer = setTimeout(() => {
      timers.delete(timer);
      callback();
    }, ms);
    timers.add(timer);
  }
  function reset() {
    timers.forEach(clearTimeout);
    timers.clear();
    cancelAnimationFrame(frame);
    cancelFit?.();
    for (const el of [key,copy,artist,ink]) el?.getAnimations().forEach(a => a.cancel());
    stage.classList.remove('sitting','pasted','drawing');
    copy.classList.remove('flying');
    key.textContent = copy.textContent = '';
    artist?.removeAttribute('transform');
    ink?.replaceChildren();
  }
  function active() {
    return onScreen && !document.hidden && !reduced.matches;
  }

  // Each marker stroke has its own dash pattern. Drive the tip and the
  // revealed ink from the same path length, even on slower displays.
  const sketches = [
    ['M-78 27l-6 28','M-80 41l20-3','M-57 24l-6 29','M-49 39l-3 13',
     'M-47 29h.1','M-33 22l-4 18','M-39 50h.1'],
    ['M-85 32l-3 24q20-4 16-18-2-7-13-6','M-65 54l4-25 11 22 4-25',
     'M-24 28c-9-6-24 5-11 10s7 15-8 12'],
    ['M-86 47v10','M-91 52h10','M-58 55C-99 32-68 16-58 33C-42 10-22 31-58 55Z',
     'M-26 19v14','M-33 26h14']
  ];
  function draw() {
    const pen = stage.querySelector('.pen');
    const sleeve = stage.querySelector('.sleeve');
    let total = 0;
    const strokes = pick(sketches).map(d => {
      const path = document.createElementNS(ink.namespaceURI,'path');
      path.setAttribute('d',d);
      ink.append(path);
      const length = path.getTotalLength();
      path.style.strokeDasharray = length;
      path.style.strokeDashoffset = length;
      total += length;
      return {path,length,end:total};
    });
    let start;
    function write(now) {
      start ??= now;
      const distance = Math.min(total, (now-start)*.074);
      const step = -48 * (1-distance/total);
      artist.setAttribute('transform', 'translate('+step+' 0)');
      for (const {path,length,end} of strokes) {
        const remaining = Math.max(0,end-distance);
        path.style.strokeDashoffset = remaining;
        if (!remaining) continue;
        const {x,y} = path.getPointAtLength(length-remaining);
        pen.setAttribute('transform', 'translate('+x+' '+y+')');
        sleeve.setAttribute('d', 'M'+(step+49)+' 55 Q'+(x+35)+' 68 '+(x+12)+' '+(y+6));
        frame = requestAnimationFrame(write);
        return;
      }
      stage.classList.remove('drawing');
      artist.removeAttribute('transform');
      if (Math.random() < .5) {
        ink.animate([{opacity:1},{opacity:0}], {delay:900,duration:600,fill:'forwards'});
      }
      scheduleIdle(5700);
    }
    artist.animate([{}, {transform:'translate(-48px,-4px)'}], {duration:350,easing:'ease-in-out'});
    later(350, () => {
      stage.classList.add('drawing');
      frame = requestAnimationFrame(write);
    });
  }

  // The same gesture plays backwards to put the cap on. The grip anchors
  // both the cap band and the hand, even as the character ducks underneath.
  // time, wrist x/y, cap angle, elbow x/y, knee bend, cap scale
  const takeOff = [
    [0,    89, 30,   0, 78, 48,  0, 1],
    [.17,  68, 14,   0, 78, 37,  4, 1],
    [.31,  68, -3,   0, 76, 28, 14, 1],
    [.43,  91,  2,   8, 83, 34, 15, 1],
    [.55, 105, 19,  26, 84, 46, 13, 1],
    [.68,  98, 43,  63, 78, 58,  5, 1],
    [.79,  85, 65,  94, 69, 65,  0, 1],
    [.89,  56, 72, 125, 68, 69,  0, 0],
    [1,    89, 30, 125, 78, 48,  0, 0]
  ];

  function changeCap(done) {
    const from = root.dataset.cap || 'none';
    const to = from === 'none' ? pick(['front','back'])
      : pick(['none', from === 'front' ? 'back' : 'front']);
    const turning = from !== 'none' && to !== 'none';
    const torso = artist.querySelector('.torso');
    const legs = artist.querySelector('.legs');
    const arm = artist.querySelector('.arm path');
    const hand = artist.querySelector('.hand');
    const grip = artist.querySelector('.grip');
    const cap = artist.querySelector('.cap');
    const brim = cap.querySelector('.brim');
    const paths = [legs,arm,hand].map(el => [el,el.getAttribute('d')]);
    stage.classList.add('fitting');
    cancelFit = () => {
      stage.classList.remove('fitting');
      for (const [el,d] of paths) el.setAttribute('d',d);
      for (const el of [torso,cap,brim]) el.style.removeProperty('transform');
      cancelFit = null;
    };

    const start = performance.now();
    function pose(now) {
      const t = Math.min(1, Math.max(0, (now-start)/1700));
      // For a reversal, lift just clear of the head and swivel the brim.
      const phase = turning ? Math.min(.31,t,1-t) : from === 'none' ? 1-t : t;
      const i = takeOff.findIndex(row => row[0] >= phase && row[0] > 0);
      const a = takeOff[i-1], b = takeOff[i];
      const u = (phase-a[0])/(b[0]-a[0]);
      const mix = u*u*(3-2*u);
      const [,x,y,angle,ex,ey,bend,scale] = a.map((v,j) => v+(b[j]-v)*mix);
      const direction = (from === 'none' ? to : from) === 'back' ? -1 : 1;
      const turn = turning ? Math.max(0,Math.min(1,(t-.34)/.32)) : 0;
      brim.style.transform = 'scaleX('+direction*Math.cos(turn*Math.PI)+')';
      const held = phase >= .17;
      cap.style.transform = held
        ? `translate(${x-68}px,${y-14}px) rotate(${angle}deg) scale(${scale})` : 'none';
      torso.style.transform = `translateY(${bend}px)`;
      legs.setAttribute('d', `M49 ${75+bend}Q${48-bend} ${87+bend/2} 36 104M49 ${75+bend}Q${56+bend} ${89+bend/2} 64 103`);
      arm.setAttribute('d', `M49 55Q${24+ex/2} ${(55+ey)/2+4} ${ex} ${ey}`);
      hand.setAttribute('d', `M${ex} ${ey}Q${(ex+x)/2+4} ${(ey+y)/2} ${x} ${y}`);
      grip.setAttribute('cx',x);
      grip.setAttribute('cy',y);
      if (t < 1) {
        frame = requestAnimationFrame(pose);
        return;
      }
      root.dataset.cap = to;
      try { sessionStorage.setItem('dnscare-cap',to); } catch {}
      cancelFit();
      done();
    }
    pose(start);
  }

  function scheduleIdle(ms) {
    if (!active()) return;
    later(ms, () => {
      if (finishChange || button.matches(':hover,:focus-visible')) return scheduleIdle(2500);
      reset();
      const action = scene++ % 3;
      if (artist && action === 0) changeCap(() => scheduleIdle(3700));
      else if (ink && action === 1) draw();
      else {
        stage.classList.add('sitting');
        later(3900, () => { reset(); scheduleIdle(5200); });
      }
    });
  }

  function shortcut(text) {
    key.textContent = text;
    key.animate([{transform:'translateY(-5px)',opacity:0}, {transform:'translateY(2px)',opacity:1},
                 {transform:'none',opacity:1}], {duration:210});
  }
  function collect() {
    const field = input.getBoundingClientRect();
    const parent = search.getBoundingClientRect();
    const padding = parseFloat(getComputedStyle(input).paddingLeft);
    Object.assign(copy.style, {
      left:field.left-parent.left-search.clientLeft+padding+'px',
      top:field.top-parent.top-search.clientTop+(field.height-24)/2+'px',
      maxWidth:field.width-2*padding+'px'
    });
    copy.textContent = input.value.trim().slice(0, 100);
    copy.animate([{clipPath:'inset(0 100% 0 0)'},{clipPath:'inset(0)'}], {duration:320});
    later(280, () => shortcut('Ctrl + C'));
    later(790, () => {
      const from = copy.getBoundingClientRect();
      const to = stage.querySelector('.notebook').getBoundingClientRect();
      const x = to.left + to.width/2 - from.left - from.width/2;
      const y = to.top + to.height/2 - from.top - from.height/2;
      copy.classList.add('flying');
      copy.animate([
        {transform:'none'},
        {transform:'translate('+x*.42+'px,'+(y-16)+'px) scale(.68)'},
        {transform:'translate('+x+'px,'+y+'px) scale(.09)',opacity:0}
      ], {duration:650,easing:'ease-in-out',fill:'forwards'});
    });
    later(1260, () => shortcut('Ctrl + V'));
    later(1440, () => stage.classList.add('pasted'));
    later(1990, () => shortcut('Enter ↵'));
    later(2630, () => { reset(); scheduleIdle(7200); });
  }

  function typing(event) {
    finishChange?.();
    reset();
    if (!active()) return;
    if (!input.value.trim()) return scheduleIdle(4800);
    stage.classList.add('sitting');
    if (!event.isComposing) later(430, collect);
  }
  function resume() {
    reset();
    scheduleIdle(scene === 0 ? 2000 : 4200);
  }
  input.addEventListener('input', typing);
  input.addEventListener('compositionend', typing);
  button.addEventListener('pointerenter', () => {
    if (!stage.classList.contains('sitting') || !input.value) resume();
  });
  search.closest('form').addEventListener('submit', reset);
  document.addEventListener('visibilitychange', resume);
  window.addEventListener('pageshow', resume);
  window.addEventListener('resize', resume);
  reduced.addEventListener('change', resume);
  new IntersectionObserver(([entry]) => {
    onScreen = entry.isIntersecting;
    resume();
  }).observe(stage);
})();
