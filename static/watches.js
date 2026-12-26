'use strict';
(() => {
  const key = 'dnscare.watches.v1';
  const form = document.querySelector('#watch-form');
  const list = document.querySelector('#watches');
  const notice = document.querySelector('#notice');
  const read = () => JSON.parse(localStorage.getItem(key) || '[]');
  const save = items => localStorage.setItem(key, JSON.stringify(items));
  const time = stamp => new Date(stamp).toLocaleString();
  const element = (tag, text, cls = '') => {
    const el = document.createElement(tag);
    el.textContent = text;
    el.className = cls;
    return el;
  };
  let busy = false;
  function render() {
    const items = read();
    list.replaceChildren();
    if (!items.length) list.append(element('p', 'Add a domain to record its first DNS check.', 'muted'));
    for (const item of items) {
      const latest = item.history[0];
      const card = element('article', '', 'card stack');
      const title = element('a', item.domain, 'mono-heading');
      title.href = '/check?domain=' + encodeURIComponent(item.domain);
      const actions = element('div', '', 'row');
      actions.style.flexWrap = 'wrap';
      const check = element('button', 'Check now', 'btn btn-secondary btn-sm');
      check.onclick = () => run(item.domain, item.interval, item.id);
      const remove = element('button', 'Remove', 'btn btn-ghost btn-sm');
      remove.onclick = () => {
        if (confirm('Remove ' + item.domain + ' and its history?')) {
          save(read().filter(x => x.id !== item.id));
          render();
        }
      };
      actions.append(check, remove);
      const details = element('details', '', 'disclosure');
      details.append(element('summary', 'History (' + item.history.length + ')'));
      for (const entry of item.history) {
        details.append(element('p', [time(entry.at), entry.status, entry.change, entry.findings].filter(Boolean).join(' · ')));
      }
      card.append(title, element('strong', latest.status + ' · ' + latest.change),
        element('p', 'Last checked ' + time(latest.at) + ' · Every ' + item.interval + ' minutes', 'muted'),
        actions, details);
      list.append(card);
    }
  }
  async function run(domain, interval, id) {
    if (busy) return;
    busy = true;
    form.querySelector('[type=submit]').disabled = true;
    notice.textContent = 'Checking ' + domain + '…';
    try {
      const response = await fetch('/api/check?fresh=1&domain=' + encodeURIComponent(domain), {cache:'no-store'});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Check failed.');
      const items = read();
      let item = items.find(x => x.domain === result.domain);
      if (id && item?.id !== id) return;
      if (!item) {
        if (items.length >= 8) throw new Error('Remove a watch before adding another. Limit 8.');
        item = {id:crypto.randomUUID(), domain:result.domain, history:[]};
        items.push(item);
      }
      const prior = item.history[0];
      const changes = [];
      if (prior && prior.status !== result.status) changes.push(prior.status + ' → ' + result.status);
      const records = {};
      for (const [type, answers] of Object.entries(result.records)) {
        const values = Object.values(answers).filter(x => ['OK','NXDOMAIN','NO_ANSWER'].includes(x.status));
        if (!values.length) {
          records[type] = item.records?.[type];
          continue;
        }
        records[type] = JSON.stringify([...new Set(values.flatMap(x => x.values))].sort());
        if (item.records?.[type] && item.records[type] !== records[type]) changes.push(type + ' changed');
      }
      const findings = result.findings.filter(f => f.severity !== 'ok').map(f => f.title).join(', ');
      if (prior && findings !== prior.findings) changes.push('Findings changed');
      const change = prior ? changes.join(', ') || 'No changes detected' : 'First check';
      item.history.unshift({at:Date.now(), status:result.status, findings, change});
      item.history = item.history.slice(0, 50);
      Object.assign(item, {records, interval});
      save(items);
      render();
      if (!id) form.reset();
      notice.textContent = result.domain + ' · ' + result.status + ' · ' + change;
    } catch (error) {
      notice.textContent = error.message || 'Unable to save this check.';
    } finally {
      busy = false;
      form.querySelector('[type=submit]').disabled = false;
    }
  }
  form.onsubmit = e => {
    e.preventDefault();
    run(form.elements.domain.value, Number(form.elements.interval.value));
  };
  async function tick() {
    for (const item of read()) {
      if (Date.now() - item.history[0].at >= item.interval * 60000)
        await run(item.domain, item.interval, item.id);
    }
  }
  try {
    render();
    addEventListener('storage', render);
    tick();
    setInterval(tick, 60000);
  } catch {
    notice.textContent = 'Allow browser storage to use monitoring.';
  }
})();
