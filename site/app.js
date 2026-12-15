(() => {
  const $ = (s) => document.querySelector(s);
  let cfg = null, progress = {}, current = null, scenario = null;

  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const md = (s) => esc(s).replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>');
  const get = (u) => fetch(u, {cache: 'no-store'}).then((r) => r.json());

  // Dashboard deep link: last 10 years + diagnostic.id filter PINNED (globalState) for this cluster's diagnostic.
  function dashUrl(dash, nn) {
    const base = (/-8080-/.test(location.host)
      ? location.protocol + '//' + location.host.replace('-8080-', '-443-')
      : (cfg.kibana_url || '')).replace(/\/+$/, '');
    if (!base) return '';
    const did = (cfg.diag_ids || {})[nn];
    let g = 'time:(from:now-10y,to:now)';
    if (did) {
      g = `filters:!((meta:(alias:!n,disabled:!f,key:diagnostic.id,negate:!f,params:(query:'${did}'),type:phrase),` +
          `query:(match_phrase:(diagnostic.id:'${did}')),$state:(store:globalState))),` + g;
    }
    return `${base}/s/${cfg.space}/app/dashboards#/view/${dash}?_g=(${g})`;
  }

  // Discover in ES|QL mode with the step's query preloaded (rison string: ! and ' are escaped with !).
  function discoverUrl(query, nn) {
    const base = kibanaBase();
    if (!base || !query) return '';
    const q = query.replace(/\{\{diagnostic_id\}\}/g, (cfg.diag_ids || {})[nn] || '').replace(/!/g, '!!').replace(/'/g, "!'");
    return `${base}/s/${cfg.space}/app/discover#/?_g=(time:(from:now-10y,to:now))` +
      `&_a=(dataSource:(type:esql),query:(esql:'${encodeURIComponent(q)}'))`;
  }

  function kibanaBase() {
    return (/-8080-/.test(location.host)
      ? location.protocol + '//' + location.host.replace('-8080-', '-443-')
      : (cfg.kibana_url || '')).replace(/\/+$/, '');
  }

  // Show the dashboard in the Kibana pane. The URL is a Kibana short link created
  // server-side (dashboard + pinned diagnostic.id filter + 10 years), the same mechanism as the tab links.
  // Collapsible scenario menu (collapsed by default on small screens, choice remembered).
  const SK = 'esdiag-side-collapsed';
  const setSide = (c) => { document.body.classList.toggle('side-collapsed', c); $('#sidetoggle').textContent = c ? '»' : '«'; localStorage.setItem(SK, c ? '1' : '0'); };
  setSide(localStorage.getItem(SK) === null ? window.innerWidth < 1500 : localStorage.getItem(SK) === '1');
  $('#sidetoggle').addEventListener('click', () => setSide(!document.body.classList.contains('side-collapsed')));

  $('#kclose').addEventListener('click', () => $('#kpane').classList.remove('on'));

  // Splitter: drag to resize the steps column against the Kibana pane (width kept in localStorage),
  // double-click to go back to the default layout.
  (() => {
    const sp = $('#ksplit'), main = $('#main'), KEY = 'esdiag-main-width';
    const apply = (w) => { main.style.flex = `0 0 ${w}px`; main.style.maxWidth = 'none'; };
    const clamp = (w) => {
      const side = $('#side').getBoundingClientRect().width;
      return Math.max(320, Math.min(w, window.innerWidth - side - 360));
    };
    const saved = Number(localStorage.getItem(KEY));
    if (saved) apply(clamp(saved));
    let x0 = 0, w0 = 0;
    sp.addEventListener('pointerdown', (e) => {
      x0 = e.clientX; w0 = main.getBoundingClientRect().width;
      sp.setPointerCapture(e.pointerId); document.body.classList.add('dragging'); e.preventDefault();
    });
    sp.addEventListener('pointermove', (e) => {
      if (document.body.classList.contains('dragging')) apply(clamp(w0 + e.clientX - x0));
    });
    const stop = () => {
      if (!document.body.classList.contains('dragging')) return;
      document.body.classList.remove('dragging');
      localStorage.setItem(KEY, Math.round(main.getBoundingClientRect().width));
    };
    sp.addEventListener('pointerup', stop);
    sp.addEventListener('pointercancel', stop);
    sp.addEventListener('dblclick', () => { main.style.flex = ''; main.style.maxWidth = ''; localStorage.removeItem(KEY); });
  })();
  let kLoaded = null; // scenario whose short link is currently loaded in the pane
  document.addEventListener('click', async (e) => {
    const a = e.target.closest('a[data-kibana]');
    if (!a) return;
    e.preventDefault();
    const nn = (location.hash.match(/#\/(\d\d)/) || [])[1];
    let url = a.dataset.kibana;
    if (a.dataset.discover) {
      // Discover is another Kibana app: load the full URL (the query already filters on diagnostic.id).
      // That full load drops the pinned filter, so the next dashboard click must recreate it via a short link.
      kLoaded = null;
    } else if (kLoaded === nn) {
      // Same diagnostic already loaded: change only the hash so Kibana navigates in-app (like clicking
      // "Ingest Nodes") and keeps its pinned filter + time range, instead of reloading the whole page.
      // Always set the query (empty if none) so a filter typed earlier on this dashboard does not stick.
      const kq = `&_a=(query:(language:kuery,query:'${encodeURIComponent((a.dataset.q || '').replace(/!/g, '!!').replace(/'/g, "!'"))}'))`;
      // _g must carry BOTH the time (ESDiag dashboards restore their own saved time otherwise) and the
      // pinned diagnostic.id filter (a _g without filters clears the pinned ones).
      const did = (cfg.diag_ids || {})[nn];
      const pin = did ? `filters:!((meta:(alias:!n,disabled:!f,key:diagnostic.id,negate:!f,params:(query:'${did}'),type:phrase),` +
        `query:(match_phrase:(diagnostic.id:'${did}')),$state:(store:globalState))),` : '';
      url = `${kibanaBase()}/s/${cfg.space}/app/dashboards#/view/${a.dataset.dash}` +
        `?_g=(${encodeURIComponent(pin)}refreshInterval:(pause:!t,value:60000),time:(from:now-10y,to:now))${kq}`;
    } else try {
      const r = await fetch('/api/shortlink', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({scenario: nn, dashboard: a.dataset.dash, query: a.dataset.q || ''})});
      if (r.ok) { url = `${kibanaBase()}/s/${cfg.space}/app/r/s/${(await r.json()).slug}`; kLoaded = nn; }
    } catch (_) {}
    localStorage.setItem('esdiag-kibana-target', url);
    // Shown in the pane to the right of the steps; the Kibana tab (kibana.html, same origin) picks the URL up too.
    $('#kframe').src = url;
    $('#kext').href = url;
    $('#kpane').classList.add('on');
    $('#kframe').hidden = false;
    $('#kph').hidden = true;
  });

  async function loadConfig() {
    cfg = await get('/api/config');
    document.documentElement.lang = cfg.lang;
    document.title = cfg.ui.title;
    $('#brand').textContent = cfg.ui.title;
    $('#kph').textContent = cfg.ui.kibanaPlaceholder;
    const b = $('#banner');
    if (current === null) b.hidden = true; // the home page shows the status itself
    else if (cfg.failed) { b.hidden = false; b.className = 'err'; b.textContent = cfg.ui.failed; }
    else if (!cfg.ready) { b.hidden = false; b.className = ''; b.textContent = cfg.ui.preparing; }
    else b.hidden = true;
  }

  async function loadProgress() { progress = await get('/api/progress'); renderNav(); }

  function renderNav() {
    $('#nav').innerHTML = `<a href="#/home" title="${esc(cfg.ui.home)}" class="${current === null ? 'active' : ''}"><span class="n">⌂</span><span class="t">${esc(cfg.ui.home)}</span></a>` + cfg.scenarios.map((s) => {
      const p = progress[s.id] || {solved: [], total: s.steps, done: false};
      return `<a href="#/${s.id}" title="${esc(s.title)}" class="${current === s.id ? 'active' : ''} ${p.done ? 'done' : ''}">` +
        `<span class="n">${p.done ? '✓' : Number(s.id)}</span><span class="t">${esc(s.title)}<br><span class="p">${p.solved.length}/${p.total}</span></span></a>`;
    }).join('');
  }

  async function show(nn) {
    current = nn;
    {
      const b = $('#banner');
      if (cfg.failed) { b.hidden = false; b.className = 'err'; b.textContent = cfg.ui.failed; }
      else if (!cfg.ready) { b.hidden = false; b.className = ''; b.textContent = cfg.ui.preparing; }
      else b.hidden = true;
    }
    scenario = await get('/api/scenario/' + nn);
    renderNav(); render();
  }

  function render() {
    const ui = cfg.ui, sc = scenario, nn = sc.id;
    const firstOpen = sc.steps.findIndex((s) => !s.solved);
    let html = `<h2>${esc(ui.scenarios)} ${nn} · ${esc(sc.title)}</h2>` +
      `<div class="meta">${esc((ui.level || {})[sc.level] || sc.level || '')} · <code>${esc(sc.cluster)}</code></div>` +
      `<div class="ctx"><b>${esc(ui.context)}.</b> ${md(sc.context)}</div>`;
    sc.steps.forEach((s, i) => {
      const locked = firstOpen !== -1 && i > firstOpen;
      html += `<section class="step ${s.solved ? 'solved' : ''} ${locked ? 'locked' : ''}" data-step="${s.id}">` +
        `<h3><span class="badge">${esc(ui.step)} ${i + 1}/${sc.steps.length}</span>${esc(s.title)}</h3>`;
      if (locked) { html += '</section>'; return; }
      html += `<div>${md(s.text || '')}</div>`;
      if (s.query) html += `<pre class="esql">${esc(s.query.replace(/\{\{diagnostic_id\}\}/g, (cfg.diag_ids || {})[nn] || '<diagnostic.id>'))}</pre>`;
      if (s.open && s.open.length) {
        html += '<div class="links">' + s.open.map((o) => {
          if (o.discover) {
            const u = discoverUrl(s.query, nn);
            return `<a class="btn pri ${u ? '' : 'dis'}" href="${u}" data-kibana="${u}" data-discover="1" target="_blank" rel="noopener">${esc(ui.open)} → ${esc(o.label)}</a>`;
          }
          const u = dashUrl(o.dashboard, nn);
          return `<a class="btn pri ${u ? '' : 'dis'}" href="${u}" data-kibana="${u}" data-dash="${o.dashboard}" data-q="${esc(o.query || '')}" target="_blank" rel="noopener">${esc(ui.open)} → ${esc(o.label)}</a>`;
        }).join('') + '</div>';
      }
      html += `<div class="q">${md(s.question)}</div><div class="note">${esc(s.multi ? ui.pickMany : ui.pickOne)}</div><div class="opts">`;
      s.options.forEach((o, k) => {
        const sel = s.solved && (s.correct || []).includes(k);
        html += `<label class="opt ${sel ? 'good' : ''}"><input type="${s.multi ? 'checkbox' : 'radio'}" name="o-${s.id}" value="${k}" ${s.solved ? 'disabled' : ''} ${sel ? 'checked' : ''}><span>${md(o)}</span></label>`;
      });
      html += '</div>';
      if (s.solved) {
        html += `<div class="fb ok"><b>${esc(ui.correct)}</b> ${md(s.explanation || '')}</div>`;
      } else {
        html += `<div class="row"><button class="btn pri" data-act="check" data-step="${s.id}">${esc(ui.check)}</button></div><div id="fb-${s.id}"></div>`;
      }
      html += '</section>';
    });
    const p = progress[nn];
    if (p && p.done) {
      const idx = cfg.scenarios.findIndex((s) => s.id === nn), nxt = cfg.scenarios[idx + 1];
      html += `<div class="final"><b>✓ ${esc(ui.done)}.</b> ${md(ui.doneCheck)}` +
        (nxt ? ` <a class="btn" href="#/${nxt.id}">${esc(ui.next)} → ${esc(nxt.title)}</a>` : ` ${esc(ui.allDone)}`) + '</div>';
    }
    $('#view').innerHTML = html;
  }

  async function check(stepId) {
    const sec = document.querySelector(`[data-step="${stepId}"]`);
    const boxes = [...sec.querySelectorAll('input:checked')].map((i) => Number(i.value));
    const fb = $('#fb-' + stepId);
    if (!boxes.length) { fb.innerHTML = `<div class="fb ko">${esc(cfg.ui.pickOne)}</div>`; return; }
    const r = await fetch('/api/answer', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({scenario: current, step: stepId, choice: boxes})}).then((x) => x.json());
    if (r.correct) { await loadProgress(); await show(current); return; }
    let h = `<div class="fb ko">${esc(cfg.ui.wrong)}</div>`;
    if (r.hint) h += `<div class="fb hint">💡 ${md(r.hint)}</div>`;
    fb.innerHTML = h;
  }

  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-act="check"]');
    if (b) check(b.dataset.step);
  });

  function showHome() {
    current = null; renderNav(); $('#banner').hidden = true;
    const ui = cfg.ui;
    $('#view').innerHTML = `<h2>${esc(ui.homeTitle)}</h2><p>${esc(ui.homeIntro)}</p>` +
      (cfg.failed ? `<div class="fb ko">${esc(ui.failed)}</div>` : cfg.ready ? `<div class="fb ok"><b>${esc(ui.homeReady)}</b> ${md(ui.homeCheck)}</div>` +
        `<p><img class="shot" src="img/check.png" alt="${esc(ui.homeAlt)}"></p>`
        : `<div class="fb hint">⏳ ${esc(ui.homeWait)}</div>`);
  }

  async function route() {
    const nn = (location.hash.match(/#\/(\d\d)/) || [])[1];
    if (nn && cfg.scenarios.some((s) => s.id === nn)) await show(nn); else showHome();
  }
  window.addEventListener('hashchange', route);

  (async () => {
    await loadConfig(); await loadProgress(); await route();
    setInterval(async () => { const was = cfg.ready; await loadConfig(); if (!was && cfg.ready) { if (current) await show(current); else showHome(); } }, 5000);
  })();
})();
