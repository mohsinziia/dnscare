/* DNSCARE — progressive enhancement only. Every page works without this file. */
(function () {
  'use strict';

  // ── Tabs (result page) ─────────────────────────────────────────────
  var tablist = document.querySelector('[data-tabs]');
  if (tablist) {
    var tabs = Array.prototype.slice.call(tablist.querySelectorAll('[role="tab"]'));
    var select = function (tab, focus) {
      tabs.forEach(function (t) {
        var on = t === tab;
        t.setAttribute('aria-selected', on ? 'true' : 'false');
        t.tabIndex = on ? 0 : -1;
        var panel = document.getElementById(t.getAttribute('aria-controls'));
        if (panel) panel.hidden = !on;
      });
      if (focus) tab.focus();
    };
    tablist.classList.add('is-live');
    tabs.forEach(function (t, i) {
      t.addEventListener('click', function () { select(t); history.replaceState(null, '', '#' + t.id.replace('tab-', '')); });
      t.addEventListener('keydown', function (e) {
        var next = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : null;
        if (next === null) return;
        e.preventDefault();
        select(tabs[(next + tabs.length) % tabs.length], true);
      });
    });
    var start = tabs.filter(function (t) { return '#' + t.id.replace('tab-', '') === location.hash; })[0] || tabs[0];
    select(start);
  }

  // ── Copy buttons ───────────────────────────────────────────────────
  document.addEventListener('click', function (e) {
    var btn = e.target.closest('[data-copy]');
    if (!btn) return;
    var text = btn.getAttribute('data-copy');
    var notice = document.getElementById('copy-notice');
    function announce(message) {
      clearTimeout(notice.timer);
      notice.textContent = message;
      notice.timer = setTimeout(function () { notice.textContent = ''; }, 3000);
    }
    function failed() { announce('Copy failed. Select the text and copy it manually.'); }
    var done = function () {
      announce('Copied to clipboard');
      btn.setAttribute('data-done', 'true');
      btn.setAttribute('aria-label', 'Copied');
      setTimeout(function () { btn.removeAttribute('data-done'); btn.setAttribute('aria-label', 'Copy to clipboard'); }, 1500);
    };
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done, failed);
    } else {
      var ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy') ? done() : failed(); } catch (err) { failed(); }
      btn.focus();
      document.body.removeChild(ta);
    }
  });

  // ── Loading overlay while a check runs ─────────────────────────────
  var overlay = document.getElementById('loading');
  var label = overlay && overlay.querySelector('[data-loading-text]');
  function showLoading(text) {
    if (!overlay) return;
    if (label && text) label.textContent = text;
    overlay.hidden = false;
  }
  document.addEventListener('submit', function (e) {
    var form = e.target;
    var tpl = form.getAttribute && form.getAttribute('data-loading');
    if (!tpl || !form.checkValidity()) return;
    var input = form.querySelector('input[name="domain"]');
    var name = input && input.value.trim() ? input.value.trim() : 'the domain';
    showLoading(tpl.replace('{domain}', name));
  });
  document.addEventListener('click', function (e) {
    var link = e.target.closest('[data-loading-link]');
    if (link && !e.metaKey && !e.ctrlKey && !e.shiftKey) {
      var name = link.getAttribute('data-loading-link');
      var kind = link.getAttribute('data-loading-kind');
      showLoading(kind === 'trace' ? 'Tracing ' + name + ' from the root servers…'
        : kind === 'servers' ? 'Asking the name servers for ' + name + ' directly…'
        : 'Checking ' + name + ' on 4 resolvers…');
    }
  });
  window.addEventListener('pageshow', function (e) { if (e.persisted && overlay) overlay.hidden = true; });

  // ── Confirm destructive actions ────────────────────────────────────
  document.addEventListener('click', function (e) {
    var btn = e.target.closest('[data-confirm]');
    if (btn && !window.confirm(btn.getAttribute('data-confirm'))) e.preventDefault();
  });


  // ── Listbox: enhances every <select class="select"> ────────────────
  function svgIcon(name) {
    var ns = 'http://www.w3.org/2000/svg';
    var svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('class', 'icon'); svg.setAttribute('aria-hidden', 'true');
    var use = document.createElementNS(ns, 'use');
    use.setAttribute('href', '#i-' + name); svg.appendChild(use);
    return svg;
  }
  function enhance(select) {
    var wrap = document.createElement('div'); wrap.className = 'listbox';
    var trigger = document.createElement('button');
    trigger.type = 'button'; trigger.className = 'listbox-trigger';
    trigger.setAttribute('role', 'combobox');
    if (select.labels.length) {
      var label = select.labels[0];
      label.id = label.id || select.id + '-label';
      trigger.setAttribute('aria-labelledby', label.id);
    }
    trigger.setAttribute('aria-haspopup', 'listbox'); trigger.setAttribute('aria-expanded', 'false');
    var value = document.createElement('span'); value.className = 'listbox-value';
    trigger.appendChild(value); trigger.appendChild(svgIcon('updown'));
    var menu = document.createElement('ul'); menu.className = 'listbox-menu';
    menu.setAttribute('role', 'listbox'); menu.hidden = true; menu.tabIndex = -1;
    var uid = select.id || ('lb' + Math.random().toString(36).slice(2, 7));
    menu.id = uid + '-menu'; trigger.setAttribute('aria-controls', menu.id);
    if (select.id) trigger.id = select.id + '-trigger';

    var options = Array.prototype.map.call(select.options, function (o, i) {
      var li = document.createElement('li'); li.className = 'listbox-option'; li.setAttribute('role', 'option');
      li.id = uid + '-opt' + i; li.dataset.value = o.value;
      var label = document.createElement('span'); label.textContent = o.textContent;
      li.appendChild(label); li.appendChild(svgIcon('check')); menu.appendChild(li); return li;
    });
    var active = Math.max(0, select.selectedIndex);

    function paint() {
      value.textContent = select.options[select.selectedIndex].textContent;
      options.forEach(function (li, i) {
        li.setAttribute('aria-selected', i === select.selectedIndex ? 'true' : 'false');
        li.dataset.active = i === active ? 'true' : 'false';
      });
      if (menu.hidden) trigger.removeAttribute('aria-activedescendant');
      else trigger.setAttribute('aria-activedescendant', options[active].id);
    }
    function open() {
      active = Math.max(0, select.selectedIndex); menu.hidden = false;
      var below = window.innerHeight - trigger.getBoundingClientRect().bottom;
      menu.classList.toggle('is-up', below < menu.offsetHeight + 16);
      trigger.setAttribute('aria-expanded', 'true'); paint();
    }
    function close(focus) {
      menu.hidden = true; trigger.setAttribute('aria-expanded', 'false'); paint();
      if (focus) trigger.focus();
    }
    function choose(i) {
      select.selectedIndex = i;
      select.dispatchEvent(new Event('change', { bubbles: true }));
      close(true);
    }
    function move(delta) {
      active = (active + delta + options.length) % options.length; paint();
      options[active].scrollIntoView({ block: 'nearest' });
    }
    trigger.addEventListener('click', function () { menu.hidden ? open() : close(); });
    trigger.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault(); if (menu.hidden) open(); else move(e.key === 'ArrowDown' ? 1 : -1);
      } else if ((e.key === 'Enter' || e.key === ' ') && !menu.hidden) {
        e.preventDefault(); choose(active);
      } else if (e.key === 'Escape' && !menu.hidden) {
        e.preventDefault(); close(true);
      } else if (e.key === 'Home' || e.key === 'End') {
        if (!menu.hidden) { e.preventDefault(); active = e.key === 'Home' ? 0 : options.length - 1; paint(); }
      } else if (e.key === 'Tab' && !menu.hidden) { close(); }
      else if (e.key.length === 1 && /\S/.test(e.key)) {                 // type-ahead
        var hit = options.findIndex(function (li) { return li.textContent.trim().toLowerCase().indexOf(e.key.toLowerCase()) === 0; });
        if (hit >= 0) { if (menu.hidden) { select.selectedIndex = hit; paint(); } else { active = hit; paint(); } }
      }
    });
    menu.addEventListener('mousedown', function (e) { e.preventDefault(); });      // keep focus on trigger
    menu.addEventListener('click', function (e) {
      var li = e.target.closest('.listbox-option'); if (li) choose(options.indexOf(li));
    });
    menu.addEventListener('mousemove', function (e) {
      var li = e.target.closest('.listbox-option');
      if (li && options.indexOf(li) !== active) { active = options.indexOf(li); paint(); }
    });
    document.addEventListener('click', function (e) { if (!wrap.contains(e.target) && !menu.hidden) close(); });
    if (select.id) {
      var lab = document.querySelector('label[for="' + select.id + '"]');
      if (lab) lab.addEventListener('click', function (e) { e.preventDefault(); trigger.focus(); });
    }
    select.parentNode.insertBefore(wrap, select);
    wrap.appendChild(trigger); wrap.appendChild(menu); wrap.appendChild(select);
    select.hidden = true; select.tabIndex = -1; select.setAttribute('aria-hidden', 'true');
    paint();
  }
  Array.prototype.forEach.call(document.querySelectorAll('select.select'), enhance);

  // ── Trace page: expand/collapse all, path nodes open their stage ───
  document.addEventListener('click', function (e) {
    var all = e.target.closest('[data-expand]');
    if (all) {
      var openAll = all.getAttribute('data-expand') === 'all';
      Array.prototype.forEach.call(document.querySelectorAll('details.stage'), function (d) { d.open = openAll; });
      return;
    }
    var node = e.target.closest('[data-open]');
    if (node) {
      var target = document.getElementById(node.getAttribute('data-open'));
      if (target) { e.preventDefault(); target.open = true; target.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block: 'start' }); }
    }
  });


  // ── Theme toggle (dark default, light opt-in) ──────────────────────
  var themeBtn = document.querySelector('[data-theme-toggle]');
  var root = document.documentElement;
  function paintTheme() {
    var light = root.getAttribute('data-theme') === 'light';
    if (themeBtn) {
      themeBtn.setAttribute('aria-label', light ? 'Switch to dark theme' : 'Switch to light theme');
      var use = themeBtn.querySelector('use'); if (use) use.setAttribute('href', light ? '#i-moon' : '#i-sun');
    }
    var meta = document.getElementById('theme-color');
    if (meta) meta.setAttribute('content', light ? '#fcfcfc' : '#0f0f0a');
  }
  function switchTheme() {
    var next = root.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
    root.setAttribute('data-theme', next);
    try { localStorage.setItem('dnscare-theme', next); } catch (e) { /* ignore */ }
    paintTheme();
  }
  if (themeBtn) {
    themeBtn.addEventListener('click', function () {
      if (window.dnsBuddy) window.dnsBuddy.changeTheme(themeBtn, switchTheme);
      else switchTheme();
    });
  }
  paintTheme();

  // ── Mobile nav ─────────────────────────────────────────────────────
  var toggle = document.querySelector('[data-nav-toggle]');
  var nav = document.getElementById('nav');
  if (toggle && nav) {
    toggle.addEventListener('click', function () {
      var open = nav.classList.toggle('is-open');
      toggle.setAttribute('aria-expanded', String(open));
      if (open) nav.querySelector('.nav-link').focus();
    });
    function closeNav() {
      nav.classList.remove('is-open');
      toggle.setAttribute('aria-expanded', 'false');
    }
    nav.addEventListener('click', function (e) {
      if (e.target.closest('.nav-link')) closeNav();
    });
    nav.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && nav.classList.contains('is-open')) {
        closeNav();
        toggle.focus();
      }
    });
  }

  // ── "/" focuses the domain box ─────────────────────────────────────
  document.addEventListener('keydown', function (e) {
    var tag = (document.activeElement && document.activeElement.tagName) || '';
    if (e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test(tag)) {
      var box = document.getElementById('domain') || document.getElementById('add-domain');
      if (box) { e.preventDefault(); box.focus(); }
    }
  });
})();
