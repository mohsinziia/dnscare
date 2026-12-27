(() => {
  'use strict';

  const rad = Math.PI / 180;
  const dot = (a,b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
  const cross = (a,b) => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]];
  function unit(a) {
    const length = Math.hypot(...a) || 1;
    return a.map(x => x/length);
  }
  function vector(lat, lon) {
    const r = Math.cos(lat*rad);
    return [r*Math.cos(lon*rad), Math.sin(lat*rad), r*Math.sin(lon*rad)];
  }
  // Spherical interpolation keeps paths continuous across the date line.
  function between(a,b,t) {
    const angle = Math.acos(Math.max(-1,Math.min(1,dot(a,b))));
    if (angle < .0001) return a;
    const tangent = angle > Math.PI-.0001
      ? unit(cross(a, Math.abs(a[1])>.9 ? [1,0,0] : [0,1,0]))
      : unit(b.map((x,i) => x-a[i]*Math.cos(angle)));
    return a.map((x,i) => x*Math.cos(angle*t)+tangent[i]*Math.sin(angle*t));
  }
  // Group once in geographic space. Even a hidden neighbour keeps its slot,
  // so crossing the horizon cannot reorder or resize the other devices.
  function groupPins(pins) {
    const groups=[];
    for (const pin of pins.filter(Boolean)) {
      let group=groups.find(g=>dot(g[0].pos,pin.pos)>.94);
      if (!group) {group=[];groups.push(group);}
      group.push(pin);
    }
    return groups.map(members=>({
      members,
      anchor:unit([0,1,2].map(i=>members.reduce((sum,p)=>sum+p.pos[i],0)))
    }));
  }

  function layout(groups,project,center,w,h,size) {
    const items=[];
    const clamp=(v,limit)=>Math.max(-limit,Math.min(limit,v));
    for (const {members,anchor} of groups) {
      const [ax,ay]=project(anchor);
      const height=Math.max(0,h-128-size);
      const rows=Math.min(members.length,1+Math.floor(height/(size+51)));
      const cols=Math.ceil(members.length/rows);
      const dx=Math.min(96,(w-64)/Math.max(1,cols-1)), dy=size+51;
      const x0=clamp(ax,Math.max(0,(w-64-dx*(cols-1))/2));
      const offset=(size-54)/2;
      const y0=offset+clamp(ay-offset,(height-dy*(rows-1))/2);
      members.forEach((pin,i)=>{
        if (dot(pin.pos,center)<0) return;
        const [px,py]=project(pin.pos);
        const x=x0+(Math.floor(i/rows)-(cols-1)/2)*dx;
        const y=y0+(i%rows-(rows-1)/2)*dy;
        items.push({pin,x,y,px,py,size});
      });
    }
    return items;
  }

  if (typeof window==='undefined') {
    module.exports={groupPins,layout,vector,dot};
    return;
  }
  if (!window.dnsLand) return;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const land = [];
  window.dnsLand.forEach((spans,i) => {
    const lat = i-89, step = 1.35/Math.cos(lat*rad);
    for (let j=0; j<spans.length; j+=2) {
      for (let lon=Math.ceil(spans[j]/step)*step; lon<spans[j+1]; lon+=step)
        land.push(vector(lat,lon));
    }
  });
  const grid = [];
  for (let lat=-75; lat<=75; lat+=15)
    for (let lon=-180; lon<180; lon+=1.5) grid.push(vector(lat,lon));
  for (let lon=-180; lon<180; lon+=15)
    for (let lat=-90; lat<90; lat+=1.5) grid.push(vector(lat,lon));

  // Each Blender sheet contains 13 square views, 5 degrees apart.
  const rack=new Image(), laptop=new Image(), router=new Image();
  function globe(canvas) {
    const ctx = canvas.getContext('2d');
    let hits=[], groups=[];
    const layers={paths:true,steps:true,devices:true,cities:true,times:true};
    let frame, center=vector(24,35), pins=[], links=[], progress=0;
    function draw() {
      const w=canvas.clientWidth, h=canvas.clientHeight;
      if (!w || !h) return;
      const ratio=Math.min(2,devicePixelRatio || 1);
      if (canvas.width!==Math.round(w*ratio) || canvas.height!==Math.round(h*ratio)) {
        canvas.width=Math.round(w*ratio);
        canvas.height=Math.round(h*ratio);
      }
      ctx.setTransform(ratio,0,0,ratio,w*ratio/2,h*ratio/2);
      ctx.clearRect(-w/2,-h/2,w,h);
      const r=Math.min(w,h,490)*.399;
      const east=unit(cross(center,[0,1,0])), down=cross(center,east);
      const project=(p,k=1) => [dot(p,east)*r*k,dot(p,down)*r*k];
      function disk(x,y,size,color) {
        ctx.beginPath(); ctx.arc(x,y,size,0,2*Math.PI);
        ctx.fillStyle=color; ctx.fill();
      }
      const ocean=ctx.createRadialGradient(-r*.35,-r*.5,0,0,0,r);
      ocean.addColorStop(0,'#254a42'); ocean.addColorStop(.88,'#102825'); ocean.addColorStop(1,'#244c42');
      ctx.shadowColor='#81ed9955'; ctx.shadowBlur=24;
      disk(0,0,r,ocean);
      ctx.shadowBlur=0; ctx.lineWidth=1; ctx.strokeStyle='#7cb9a4'; ctx.stroke();
      function dots(points,size,color) {
        ctx.fillStyle=color;
        for (const p of points) {
          const z=dot(p,center);
          if (z<=0) continue;
          const d=size*(.48+.52*z);
          ctx.fillRect(dot(p,east)*r-d/2,dot(p,down)*r-d/2,d,d);
        }
      }
      dots(grid,1.1,'#94d8bc65');
      dots(land,Math.max(1.55,r*.013),'#94cf9f');
      const size=Math.max(20,Math.min(42,r*.27,Math.sqrt(w*(h-90)/(pins.length+1))*.6));
      const gap=size+19;
      hits=layout(groups,project,center,w,h,size);
      const placed=new Map(hits.map(item=>[item.pin,item]));
      for (const {pin,x,y,px,py} of hits) {
        if (layers.paths && Math.hypot(x-px,y-py)>9) {
          ctx.beginPath();ctx.moveTo(px,py);ctx.lineTo(x,y);
          ctx.strokeStyle=pin.color+'9a';ctx.lineWidth=1;ctx.stroke();
          disk(px,py,2,pin.color);
        }
      }
      if (layers.paths) links.forEach(([a,b,missing],i)=>{
        const start=placed.get(a), end=placed.get(b);
        if (!start && !end) return;
        const same=dot(a.pos,b.pos)>.97;
        const amount=Math.min(1,Math.max(0,progress-i));
        // Interpolate the displacement at both ends. Even identical coordinates
        // get a visible arc between their two distinct display positions.
        function segment(t) {
          const p=between(a.pos,b.pos,t);
          const lift=Math.sin(t*Math.PI);
          const [x,y]=project(p,1+.12*lift);
          if (dot(p,center)<0 && Math.hypot(x,y)<r) return null;
          let dx=0,dy=0;
          if (start) {dx+=(start.x-start.px)*(1-t);dy+=(start.y-start.py)*(1-t);}
          if (end) {dx+=(end.x-end.px)*t;dy+=(end.y-end.py)*t;}
          if (same && start && end) {
            const angle=Math.atan2(end.y-start.y,end.x-start.x);
            dx-=Math.sin(angle)*lift*21;
            dy+=Math.cos(angle)*lift*21;
          }
          return [x+dx,y+dy];
        }
        function stroke(t,color,width) {
          let head;
          ctx.beginPath();
          for (let j=0;j<=60;j++) {
            const xy=segment(t*j/60);
            if (xy) {
              if (head) ctx.lineTo(...xy); else ctx.moveTo(...xy);
            }
            head=xy;
          }
          ctx.lineWidth=width;ctx.strokeStyle=color;ctx.stroke();
          return head;
        }
        // An unconfirmed target is a visual guide only. Never animate it as a reply.
        if (b.unreached) {
          ctx.setLineDash([3,5]);
          stroke(1,'#081a18',4);
          stroke(1,'#ffbe82',2.6);
          ctx.setLineDash([]);
          return;
        }
        ctx.setLineDash(missing?[6,4]:[]);
        stroke(1,'#071916de',4);
        stroke(1,b.color+'80',1.7);
        if (amount>0) {
          const head=stroke(amount,b.color,2.3);
          if (head && amount<1) disk(...head,3.5,'#fff');
        }
        ctx.setLineDash([]);
      });
      const drawn=[];
      ctx.textAlign='center';
      for (const {pin,x,y} of hits) {
        const {color}=pin;
        const model=pin.router?router:pin===pins[0]?laptop:rack;
        const width=model===rack?size:size*1.13;
        ctx.save();ctx.translate(x,y);ctx.shadowColor=color;ctx.shadowBlur=6;
        if (layers.devices && model.naturalWidth) {
          const tile=model.naturalHeight;
          const frame=Math.round(6+6*Math.max(-1,Math.min(1,x/r)));
          ctx.fillStyle=color;
          ctx.beginPath();ctx.ellipse(0,0,size*.32,size*.10,0,0,2*Math.PI);ctx.fill();
          ctx.drawImage(model,frame*tile,0,tile,tile,-width/2,-width+4,width,width);
        } else disk(0,0,4,color);
        ctx.restore();
        drawn.push({x,y:y-size/2,width:gap-4,height:size+10});
        if (layers.steps) {
          const bx=x+(layers.devices?size*.37:0), by=y-(layers.devices?size*.76:0);
          disk(bx,by,10,color);disk(bx,by,8.5,'#091714');
          ctx.font='bold 11px system-ui';ctx.fillStyle=color;
          ctx.fillText(pin.step,bx,by+3.8);
        }
      }
      // Give round trips priority over long place names on crowded routes.
      ctx.font='500 11px system-ui';
      for (const field of ['time','place']) {
        if (field==='time'?!layers.times:!layers.cities) continue;
        for (const {x,y,pin} of hits) {
          const text=pin[field];
          if (!text) continue;
          const width=Math.min(w-16,ctx.measureText(text).width+12);
          const centered=Math.max((width-w)/2+5,Math.min((w-width)/2-5,x));
          // Keep labels on a consistent baseline instead of flipping sides.
          const cx=centered,cy=y+(field==='place' && pin.time && layers.times?36:15);
          if (drawn.some(d=>Math.abs(d.x-cx)<(width+d.width)/2 && Math.abs(d.y-cy)<(d.height+19)/2)) continue;
          drawn.push({x:cx,y:cy,width,height:19});
          ctx.fillStyle='#071714f2';ctx.fillRect(cx-width/2,cy-9,width,18);
          ctx.fillStyle=field==='place'?pin.color:'#f2f9ea';ctx.fillText(text,cx,cy+4,width-8);
        }
      }
    }
    const stop=() => cancelAnimationFrame(frame);
    function animate(ms,update,done) {
      stop();
      const start=performance.now();
      function tick(now) {
        const t=reduced.matches ? 1 : Math.max(0,Math.min(1,(now-start)/ms));
        update(t); draw();
        if (t<1) frame=requestAnimationFrame(tick);
        else if (done) done();
      }
      tick(start);
    }
    if (canvas.closest('.orbit')) {
      let drag=null, moved=false;
      for (const input of canvas.closest('.orbit').querySelectorAll('[data-layer]')) {
        input.onchange=()=>{layers[input.dataset.layer]=input.checked;draw();};
        layers[input.dataset.layer]=input.checked;
      }
      function hit(e) {
        const box=canvas.getBoundingClientRect();
        const x=e.clientX-box.left-box.width/2,y=e.clientY-box.top-box.height/2;
        return hits.find(d=>Math.abs(x-d.x)<d.size*.64 &&
          y>=d.y-(layers.devices?d.size+7:13) && y<=d.y+12);
      }
      canvas.addEventListener('pointerup',e=>{
        if (drag?.pointerId===e.pointerId && !moved) {
          const device=hit(e);
          if (device) device.pin.row.click();
          else info.hidden=true;
        }
      });
      function rotate(dx,dy) {
        stop();
        const lon=Math.atan2(center[2],center[0])/rad;
        const lat=Math.asin(Math.max(-1,Math.min(1,center[1])))/rad;
        center=vector(Math.max(-88,Math.min(88,lat+dy)),lon-dx);
        progress=links.length;
        draw();
        finish();
      }
      canvas.addEventListener('pointerdown',e => {
        if (!e.isPrimary || e.button!==0) return;
        canvas.setPointerCapture(e.pointerId);
        drag=e;
        moved=false;
      });
      canvas.addEventListener('pointermove',e => {
        if (!drag) {canvas.style.cursor=hit(e)?'pointer':'grab';return;}
        if (drag.pointerId!==e.pointerId) return;
        if (!moved && Math.hypot(e.clientX-drag.clientX,e.clientY-drag.clientY)<4) return;
        moved=true; info.hidden=true;
        canvas.style.cursor='grabbing';
        const scale=160/Math.min(canvas.clientWidth,canvas.clientHeight);
        rotate((e.clientX-drag.clientX)*scale,(e.clientY-drag.clientY)*scale);
        drag=e;
      });
      canvas.addEventListener('lostpointercapture',()=>{drag=null;canvas.style.cursor='grab';});
      canvas.addEventListener('keydown',e => {
        const step={ArrowLeft:[-12,0],ArrowRight:[12,0],ArrowUp:[0,-12],ArrowDown:[0,12]}[e.key];
        if (step) {e.preventDefault();rotate(...step);}
      });
      for (const model of [rack,laptop,router]) model.addEventListener('load',draw,{once:true});
    }
    new ResizeObserver(draw).observe(canvas);
    return {
      stop,
      spin(loading=false) {
        pins=[]; groups=[]; links=[]; progress=0;
        animate(loading?18000:4500,t => {center=vector(24,35+ (loading?360:105)*t);});
      },
      focus(pos) {
        const from=center;
        animate(650,t => {center=between(from,pos,t*t*(3-2*t)); progress=links.length;});
      },
      play(locations,parallel,highlight,done) {
        pins=locations; groups=groupPins(pins); links=[];
        let previous=0;
        pins.forEach((pin,i) => {
          if (!pin) return;
          if (i && pins[previous]) links.push([pins[previous],pin,!parallel && i>previous+1]);
          if (!parallel) previous=i;
        });
        const first=pins.find(Boolean);
        if (!links.length) {this.focus(first.pos);done();return;}
        const from=center;
        // Offset the camera from the great-circle plane so the arc remains visible.
        function view([a,b]) {
          const mid=between(a.pos,b.pos,.5);
          const side=unit(cross(a.pos,b.pos));
          return unit(mid.map((x,i) => x+side[i]*.36));
        }
        const overview=view([first,pins.filter(Boolean).at(-1)]);
        const steady=pins.every(pin=>!pin || dot(pin.pos,overview)>.1);
        const measured=links.length-Number(links.at(-1)[1].unreached);
        if (!measured) {this.focus(overview); done();return;}
        const stepMs=Math.min(1500,10500/measured);
        const duration=700+measured*stepMs;
        animate(duration+850,t => {
          progress=Math.max(0,Math.min(measured,(t*(duration+850)-700)/stepMs));
          const i=Math.min(measured-1,Math.floor(progress));
          const [a,b]=links[i];
          const mid=steady?overview:view(links[i]);
          const prev=i ? (steady?overview:view(links[i-1])) : from;
          const u=i ? Math.min(1,(progress-i)*2) : Math.min(1,t*(duration+850)/700);
          center=between(prev,mid,u*u*(3-2*u));
          if (progress>=measured-1e-6) center=between(mid,overview,Math.max(0,(t*(duration+850)-duration)/850));
          if (!b.row.hasAttribute('aria-current')) highlight(b);
        },done);
      }
    };
  }

  const overlay=document.getElementById('loading');
  const loader=overlay.querySelector('canvas');
  const waiting=globe(loader);
  new MutationObserver(() => {
    loader.hidden=overlay.hidden;
    if (overlay.hidden) waiting.stop(); else waiting.spin(true);
  }).observe(overlay,{attributes:true,attributeFilter:['hidden']});

  const panel=document.querySelector('.orbit');
  if (!panel) return;
  panel.hidden=false;
  rack.src=panel.dataset.rack;
  laptop.src=new URL('laptop-views.png',rack.src).href;
  const info=panel.querySelector('.orbit-info');
  info.querySelector('button').onclick=()=>{info.hidden=true;};
  panel.addEventListener('keydown',e=>{if(e.key==='Escape') info.hidden=true;});
  const map=globe(panel.querySelector('canvas'));
  let rows=[...panel.querySelectorAll('li button')];
  const enable=panel.querySelector('.orbit-enable'), replay=panel.querySelector('.orbit-play');
  const status=panel.querySelector('.orbit-status');
  let active=false, pins=[], controller;
  function highlight(pin) {
    for (const row of rows) {
      if (row===pin.row) {
        row.setAttribute('aria-current','step');
        if (panel.hasAttribute('data-network')) {
          const list=row.closest('ol');
          const offset=row.getBoundingClientRect().top-list.getBoundingClientRect().top;
          if (offset<0 || offset+row.offsetHeight>list.clientHeight)
            list.scrollTop+=offset-(list.clientHeight-row.offsetHeight)/2;
        }
      }
      else row.removeAttribute('aria-current');
    }
  }
  function finish() { replay.textContent='↻ Replay'; }
  function play() {
    info.hidden=true;
    replay.hidden=false;
    replay.textContent='Ⅱ Pause';
    map.play(pins,panel.dataset.mode==='servers',highlight,finish);
  }
  replay.onclick=() => {
    if (replay.textContent.includes('Pause')) { map.stop();finish(); }
    else play();
  };
  function display(data) {
    pins=data.map((point,i) => {
      const row=rows[i];
      if (row.disabled && row.parentElement.dataset.role==='Unknown') return null;
      row.querySelector('em').textContent=point?point.place:'Unavailable';
      if (!point) return null;
      const role=row.parentElement.dataset.role;
      const color=i===0?'#c3ff79':role==='Answer'?'#ffac60':'#77ddff';
      const {step,time,ip}=row.parentElement.dataset;
      const pin={step,time:time?time+' ms':'',ip:ip || point.ip,place:point.place,pos:vector(point.lat,point.lon),color,row,
        router:role==='Router',unreached:row.parentElement.hasAttribute('data-unreached')};
      row.disabled=false;
      row.onclick=() => {
        map.focus(pin.pos);highlight(pin);finish();
        const label=pin.unreached?'Target · unconfirmed':network && i?'Hop '+step:step+' · '+role;
        info.querySelector('output').textContent=[label,pin.ip || 'IP unavailable',pin.place,pin.time].filter(Boolean).join('  ·  ');
        info.hidden=false;
      };
      return pin;
    });
    if (!pins.some(Boolean)) {status.textContent='Locations unavailable. The report is still available.';return;}
    status.textContent='Select a device or row to inspect its IP and location.';
    play();
  }
  let network=null;
  async function toggle() {
    active=!active;
    enable.textContent=active?'Hide locations':'Show locations';
    if (!active) {
      info.hidden=true;
      controller?.abort();
      rows.forEach(row => {
        row.disabled=true;
        row.removeAttribute('aria-current');
        row.querySelector('em').textContent='';
      });
      status.textContent='';
      replay.hidden=true;
      // Reset the globe without keeping the previously drawn positions.
      map.spin();
      return;
    }
    if (network) {display(network);return;}
    status.textContent='Locating public IPs…';
    controller=new AbortController();
    try {
      const response=await fetch('/api/map',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({token:panel.dataset.token}), signal:controller.signal
      });
      const data=await response.json();
      if (!response.ok) {status.textContent=data.error;return;}
      display(data);
    } catch (e) {
      if (e.name!=='AbortError') status.textContent='Could not load the map. DNS results are still available below.';
    }
  }
  const tools=panel.querySelector('.route-tools');
  if (tools) {
    const list=panel.querySelector('ol'), title=panel.querySelector('h2');
    const original=list.cloneNode(true), heading=title.textContent;
    const summary=panel.querySelector('.route-summary');
    const entry=panel.querySelector('.route-entry');
    const paste=tools.querySelector('.route-import');
    const manual=tools.querySelector('.route-open-local');
    const start=tools.querySelector('.route-start');
    const submit=entry.querySelector('.route-submit');
    const os=entry.querySelector('select');
    os.selectedIndex=/Windows/i.test(navigator.userAgent)?0:1;
    os.onchange=()=>{
      entry.querySelector('code').textContent=os.value;
      entry.querySelector('.route-copy').dataset.copy=os.value;
    };
    os.onchange();
    const reset=tools.querySelector('.route-reset');
    function showEntry(visible) {
      entry.hidden=!visible;
      if (manual && !visible) manual.hidden=true;
      paste.setAttribute('aria-expanded',String(visible));
      if (visible) os.focus({preventScroll:true});
    }
    paste.onclick=()=>{
      cancelLink();
      summary.textContent='';
      showEntry(entry.hidden);
    };
    function switchMode(route) {
      info.hidden=true;
      controller?.abort();
      showEntry(false);
      map.spin();
      replay.hidden=true;
      status.textContent='';
      enable.textContent='Hide locations';
      active=true;
      panel.toggleAttribute('data-network',route);
      title.textContent=route?'Network hops':heading;
      reset.hidden=!route;
      list.replaceChildren(original.firstElementChild.cloneNode(true));
      list.scrollTop=0;
    }
    reset.onclick=()=>{
      cancelLink();
      switchMode(false);
      list.replaceChildren(...original.cloneNode(true).children);
      rows=[...list.querySelectorAll('button')];
      summary.textContent='';
      network=null;
      active=false;
      toggle();
    };
    function showRoute(data, target=tools.dataset.target) {
      switchMode(true);
      router.src=new URL('router-views.png',rack.src).href;
      const [origin,...points]=data.locations;
      network=[origin];
      function add(role,step,detail,place,unreached=false,latency='') {
        const li=document.createElement('li'), btn=document.createElement('button');
        li.dataset.role=role;
        li.dataset.step=step;
        li.dataset.ip=role==='Unknown'?'':detail;
        li.dataset.time=latency || '';
        if (unreached) li.dataset.unreached='';
        btn.type='button';btn.disabled=true;
        const badge=document.createElement('span'), name=document.createElement('strong');
        const number=document.createElement('b');
        number.textContent=step;
        badge.append(number,unreached?'Target':'Hop');
        name.textContent=detail+(latency?' · '+latency+' ms':'');
        btn.append(badge,name,document.createElement('em'));
        li.append(btn);list.append(li);
        network.push(place);
      }
      for (const hop of data.hops) {
        const role=hop.state==='destination'?'Answer':hop.ip?'Router':'Unknown';
        const address=hop.ip || (hop.state==='timeout'?'No reply':'Private network');
        add(role,hop.ttl,address,hop.ip?points.shift():null,false,hop.latency);
      }
      if (!data.reached) add('Answer','?',target,points.shift(),true);
      rows=[...list.querySelectorAll('button')];
      summary.textContent=(data.reached?'Destination reached':'Partial route · dotted guide to unconfirmed target')+
        ' · '+data.hops.length+' hops. Dashed arcs skip unmapped hops. Times are round trips.';
      display(network);
    }
    const connect=tools.querySelector('.route-connect');
    const {site,domain,local:localOrigin,target}=tools.dataset;
    let returnResult=null, child=null, timer, confirmedTarget, retryPopup=false;
    function cancelLink() {
      clearTimeout(timer);
      child=null;
      confirmedTarget=null;
    }
    function fallback(message) {
      cancelLink();
      summary.textContent=message;
      showEntry(true);
    }
    function openReport() {
      const url=new URL('/check',localOrigin);
      url.searchParams.set('domain',domain);
      url.searchParams.set('preferred',target);
      url.hash='return-route';
      child=window.open(url.href,'_blank','popup,width=950,height=820');
      retryPopup=!child;
      if (!child) {
        fallback('Allow pop-ups, then click Trace from this device again. You can also import the output below.');
        return;
      }
      summary.textContent='Waiting for the local DNS report…';
      timer=setTimeout(()=>fallback('No reply from the local report. Check the local window or import a route.'),16000);
    }
    if (connect) {
      if (manual) manual.onclick=()=>{
        cancelLink();
        showEntry(false);
        openReport();
      };
      connect.onclick=async()=>{
        cancelLink();
        showEntry(false);
        if (retryPopup) { openReport(); return; }
        connect.disabled=paste.disabled=true;
        summary.textContent='Checking for DNSCare on this device…';
        const check=new AbortController();
        const timeout=setTimeout(()=>check.abort(),6000);
        try {
          const response=await fetch(localOrigin+'/api/route-support',{
            signal:check.signal, credentials:'omit',cache:'no-store',redirect:'error'
          });
          const support=await response.json();
          if (!response.ok || !support.dnscare) throw new Error();
          if (!support.available) {
            fallback('DNSCare is running, but the system traceroute tool is missing. Install it and restart DNSCare, or import a route.');
          } else openReport();
        } catch {
          if (manual) manual.hidden=false;
          fallback('Could not verify DNSCare on port '+new URL(localOrigin).port+'. Start it with python app.py, then choose Open local report. You can also import a route below.');
        } finally {
          clearTimeout(timeout);
          connect.disabled=paste.disabled=false;
        }
      };
      window.addEventListener('message',event=>{
        if (!child || event.source!==child || event.origin!==localOrigin) return;
        const msg=event.data;
        if (msg?.domain!==domain || typeof msg.target!=='string') return;
        if (msg.type==='dns-ready') {
          confirmedTarget=msg.target;
          child.postMessage({type:'dns-confirm',domain,target},localOrigin);
          summary.textContent=(confirmedTarget!==target?'Local DNS chose '+confirmedTarget+'. ':'')+
            'Review the address and click Trace and share in the local window.';
          clearTimeout(timer);
          timer=setTimeout(()=>fallback('Local link expired. Reconnect or import a trace.'),120000);
        } else if (msg.type==='dns-route' && msg.target===confirmedTarget &&
                   Array.isArray(msg.result?.hops) && Array.isArray(msg.result.locations) &&
                   msg.result.locations.length===1+msg.result.hops.filter(h=>h.ip).length+(msg.result.reached?0:1)) {
          cancelLink();
          showRoute(msg.result,msg.target);
          summary.textContent+=' Measured on this device to '+msg.target+
            (msg.target===target?'.':' (local DNS returned a different address).');
        }
      });
    } else if (start && location.hash==='#return-route' && window.opener) {
      const parentWindow=window.opener;
      const report={domain,target};
      function confirm(event) {
        if (event.source!==parentWindow || event.origin!==site ||
            event.data?.type!=='dns-confirm' || event.data.domain!==domain) return;
        window.removeEventListener('message',confirm);
        start.textContent='Trace and share';
        summary.textContent=(event.data.target!==target?'Local DNS returned a different address. ':'')+
          'Trace to '+target+' and share public addresses, timings and approximate locations with '+site+'? Private addresses are excluded.';
        paste.hidden=true;
        start.scrollIntoView({block:'center'});
        returnResult=result=>{
          parentWindow.postMessage({...report,type:'dns-route',result},site);
          summary.textContent+=' Sent to the DNSCare tab.';
          returnResult=null;
          start.textContent='Run traceroute';
          paste.hidden=false;
        };
      }
      window.addEventListener('message',confirm);
      parentWindow.postMessage({...report,type:'dns-ready'},site);
    }
    async function trace(importing) {
      cancelLink();
      const share=returnResult;
      const body=importing?{output:entry.querySelector('textarea').value,target:tools.dataset.target}
                          :{token:tools.dataset.action};
      if (importing && !body.output.trim()) {summary.textContent='Paste a trace first.';return;}
      const controls=[connect,manual,start,paste,submit,reset,enable].filter(Boolean);
      controls.forEach(btn=>btn.disabled=true);
      summary.textContent=importing?'Reading hops…':'Tracing from this device… Allow up to 40 seconds, plus location lookup.';
      try {
        const response=await fetch('/api/traceroute',{method:'POST',
          headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
        const data=await response.json();
        if (response.ok) {
          showRoute(data);
          if (!importing && share) share(data);
        }
        else if (!importing) fallback(data.error);
        else summary.textContent=data.error;
      } catch {
        fallback('Could not load the route. Check the connection or import a trace.');
      } finally {controls.forEach(btn=>btn.disabled=false);}
    }
    if (start) start.onclick=()=>trace(false);
    submit.onclick=()=>trace(true);
  }
  enable.onclick=toggle;
  map.spin();
  toggle();
})();
