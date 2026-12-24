from __future__ import annotations

WEB_UI_HTML = """<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>JobMonitor — Configuración por Fuente</title>
  <style>
    :root {
      --bg: #0f172a;
      --panel: #1e293b;
      --panel-2: #0b1220;
      --border: #334155;
      --text: #e2e8f0;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-hover: #0ea5e9;
      --ok: #22c55e;
      --warn: #f59e0b;
      --danger: #ef4444;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
    }
    header {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 16px 24px;
      background: var(--panel-2);
      border-bottom: 1px solid var(--border);
    }
    .brand { display: flex; align-items: center; gap: 12px; }
    .brand h1 { margin: 0; font-size: 1.15rem; font-weight: 700; }
    .badge {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 0.75rem;
      font-weight: 600;
      background: #1e293b;
      border: 1px solid var(--border);
      color: var(--muted);
    }
    .badge.ok { color: #86efac; border-color: #166534; background: #052e16; }
    .badge.warn { color: #fde68a; border-color: #854d0e; background: #422006; }
    .actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
    button {
      cursor: pointer;
      border: 1px solid var(--border);
      background: var(--panel);
      color: var(--text);
      padding: 8px 14px;
      border-radius: 8px;
      font-size: 0.875rem;
      font-weight: 500;
      transition: background 0.15s, border-color 0.15s;
    }
    button:hover { border-color: var(--accent); }
    button.primary {
      background: var(--accent);
      border-color: var(--accent);
      color: #082f49;
      font-weight: 700;
    }
    button.primary:hover { background: var(--accent-hover); }
    button.danger { color: #fca5a5; border-color: #7f1d1d; }
    button.danger:hover { background: #450a0a; border-color: var(--danger); }
    button:disabled { opacity: 0.55; cursor: not-allowed; }
    .layout {
      display: grid;
      grid-template-columns: 260px 1fr;
      min-height: calc(100vh - 68px);
    }
    @media (max-width: 860px) {
      .layout { grid-template-columns: 1fr; }
    }
    aside {
      background: var(--panel-2);
      border-right: 1px solid var(--border);
      padding: 16px;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .nav-section {
      font-size: 0.72rem;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: var(--muted);
      margin: 10px 8px 4px;
    }
    .nav-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 10px 12px;
      border-radius: 8px;
      border: 1px solid transparent;
      background: transparent;
      color: var(--text);
      text-align: left;
      width: 100%;
    }
    .nav-item:hover { background: rgba(56, 189, 248, 0.08); }
    .nav-item.active {
      background: rgba(56, 189, 248, 0.15);
      border-color: rgba(56, 189, 248, 0.45);
      color: #fff;
    }
    .nav-meta { font-size: 0.75rem; color: var(--muted); }
    main { padding: 24px; max-width: 1040px; width: 100%; }
    .card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 18px 20px;
      margin-bottom: 18px;
    }
    .card h2 { margin: 0 0 6px; font-size: 1.05rem; }
    .card p.hint { margin: 0 0 14px; font-size: 0.85rem; color: var(--muted); }
    .grid-2 {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 14px;
    }
    .field { display: flex; flex-direction: column; gap: 5px; margin-bottom: 12px; }
    .field label { font-size: 0.82rem; font-weight: 600; color: #cbd5e1; }
    .field small { font-size: 0.75rem; color: var(--muted); }
    input[type="text"], input[type="number"], input[type="url"], select, textarea {
      width: 100%;
      padding: 8px 10px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--panel-2);
      color: var(--text);
      font-size: 0.875rem;
      font-family: inherit;
    }
    textarea { min-height: 64px; resize: vertical; }
    input:focus, select:focus, textarea:focus {
      outline: none;
      border-color: var(--accent);
    }
    .checks {
      display: flex;
      flex-wrap: wrap;
      gap: 16px;
      margin: 8px 0 14px;
    }
    .check-label {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      font-size: 0.875rem;
      cursor: pointer;
    }
    .search-row {
      border: 1px solid var(--border);
      background: var(--panel-2);
      border-radius: 10px;
      padding: 12px;
      margin-bottom: 10px;
      display: grid;
      gap: 10px;
    }
    .search-row-top {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 10px;
    }
    .search-row-top input[type="text"] { flex: 1; min-width: 200px; }
    .builder-box {
      border: 1px dashed var(--accent);
      background: rgba(56, 189, 248, 0.06);
      border-radius: 10px;
      padding: 14px;
      margin-bottom: 14px;
    }
    .builder-box h3 { margin: 0 0 10px; font-size: 0.92rem; color: var(--accent); }
    .toast {
      position: fixed;
      bottom: 20px;
      right: 20px;
      padding: 10px 16px;
      border-radius: 10px;
      background: #0f172a;
      border: 1px solid var(--accent);
      color: #fff;
      font-size: 0.875rem;
      box-shadow: 0 10px 25px rgba(0,0,0,0.45);
      display: none;
      z-index: 50;
    }
    table { width: 100%; border-collapse: collapse; font-size: 0.85rem; }
    th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--border); }
    th { color: var(--muted); font-weight: 600; }
    a { color: var(--accent); text-decoration: none; }
    a:hover { text-decoration: underline; }
    .poll-inline { display: inline-flex; align-items: center; gap: 6px; font-size: 0.82rem; color: var(--muted); }
    .poll-inline input { width: 78px; padding: 5px 8px; }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <h1>JobMonitor</h1>
      <span id="overrideBadge" class="badge">Cargando...</span>
    </div>
    <div class="actions">
      <label class="poll-inline">
        Intervalo (seg):
        <input id="pollInterval" type="number" min="30" step="10" value="300" />
      </label>
      <button id="btnRunNow" title="Ejecuta un ciclo de búsqueda inmediatamente">Ejecutar ahora</button>
      <button id="btnReset" class="danger" title="Descarta cambios web y vuelve a config.yaml">Restaurar YAML</button>
      <button id="btnSave" class="primary">Guardar cambios</button>
    </div>
  </header>

  <div class="layout">
    <aside>
      <div class="nav-section">Fuentes</div>
      <div id="sourceNav"></div>
      <div class="nav-section">Monitoreo</div>
      <button id="navActivity" class="nav-item">
        <span>Actividad reciente</span>
        <span id="totalJobsBadge" class="nav-meta">0</span>
      </button>
    </aside>
    <main id="mainContent">
      <div class="card">Cargando configuración...</div>
    </main>
  </div>

  <div id="toast" class="toast"></div>

  <script>
    const state = {
      sources: [],
      config: null,
      stats: {},
      hasOverride: false,
      activeTab: 'linkedin',
      jobs: [],
      jobsFilterSource: '',
      jobsFilterStatus: '',
    };

    function showToast(msg, isError = false) {
      const el = document.getElementById('toast');
      el.textContent = msg;
      el.style.borderColor = isError ? 'var(--danger)' : 'var(--ok)';
      el.style.display = 'block';
      clearTimeout(showToast._t);
      showToast._t = setTimeout(() => { el.style.display = 'none'; }, 3500);
    }

    function parseList(str) {
      return (str || '').split(/[,\\n]+/).map(s => s.trim()).filter(Boolean);
    }

    function formatList(arr) {
      return (arr || []).join(', ');
    }

    function escapeHtml(s) {
      return String(s ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
    }

    async function loadConfig() {
      const res = await fetch('/api/config');
      if (!res.ok) throw new Error('Error al cargar configuración');
      const data = await res.json();
      state.sources = data.sources || [];
      state.config = data.config;
      state.stats = data.stats || {};
      state.hasOverride = !!data.has_override;
      if (!state.sources.some(s => s.id === state.activeTab) && state.activeTab !== '__activity__') {
        state.activeTab = state.sources[0]?.id || '__activity__';
      }
      document.getElementById('pollInterval').value = state.config.poll_interval_seconds || 300;
      const badge = document.getElementById('overrideBadge');
      badge.textContent = state.hasOverride ? 'Config web activa (SQLite)' : 'Usando config.yaml';
      badge.className = 'badge ' + (state.hasOverride ? 'ok' : 'warn');
      renderNav();
      renderMain();
    }

    async function loadJobs() {
      const params = new URLSearchParams({ limit: '80' });
      if (state.jobsFilterSource) params.set('source', state.jobsFilterSource);
      if (state.jobsFilterStatus) params.set('status', state.jobsFilterStatus);
      const res = await fetch('/api/jobs?' + params.toString());
      if (!res.ok) return;
      const data = await res.json();
      state.jobs = data.jobs || [];
      state.stats = data.stats || state.stats;
      renderNav();
      if (state.activeTab === '__activity__') renderActivity();
    }

    function renderNav() {
      const nav = document.getElementById('sourceNav');
      nav.innerHTML = '';
      let totalJobs = 0;
      Object.values(state.stats).forEach(st => { totalJobs += (st.total || 0); });
      document.getElementById('totalJobsBadge').textContent = String(totalJobs);
      document.getElementById('navActivity').className =
        'nav-item' + (state.activeTab === '__activity__' ? ' active' : '');

      state.sources.forEach(src => {
        const count = (state.config?.searches || []).filter(s => s.source === src.id && s.enabled).length;
        const notified = state.stats[src.id]?.notified || 0;
        const btn = document.createElement('button');
        btn.className = 'nav-item' + (state.activeTab === src.id ? ' active' : '');
        btn.innerHTML = `<span>${escapeHtml(src.display_name)}</span><span class="nav-meta">${count} act · ${notified} notif</span>`;
        btn.onclick = () => {
          state.activeTab = src.id;
          renderNav();
          renderMain();
        };
        nav.appendChild(btn);
      });
    }

    function ensureSourceFilter(srcId) {
      if (!state.config.source_filters[srcId]) {
        state.config.source_filters[srcId] = structuredClone(state.config.global_filters);
      }
      return state.config.source_filters[srcId];
    }

    function renderMain() {
      if (state.activeTab === '__activity__') {
        loadJobs().then(renderActivity);
        return;
      }
      const src = state.sources.find(s => s.id === state.activeTab);
      if (!src) return;
      const fc = ensureSourceFilter(src.id);
      const searches = state.config.searches
        .map((s, idx) => ({ ...s, _idx: idx }))
        .filter(s => s.source === src.id);
      const st = state.stats[src.id] || { total: 0, notified: 0, filtered_out: 0, seeded: 0 };

      const workanaExtra = src.id === 'workana' ? `
        <div class="grid-2">
          <div class="field">
            <label>Máximo de propuestas (max_bids)</label>
            <input id="f_max_bids" type="number" min="0" value="${fc.max_bids ?? ''}" placeholder="Sin límite" />
          </div>
          <div class="field">
            <label>Presupuesto mínimo USD</label>
            <input id="f_min_budget" type="number" min="0" value="${fc.min_budget_usd ?? ''}" placeholder="Sin mínimo" />
          </div>
          <div class="field">
            <label>Rating mínimo cliente (0 a 5)</label>
            <input id="f_min_rating" type="number" min="0" max="5" step="0.1" value="${fc.min_client_rating ?? ''}" placeholder="Sin mínimo" />
          </div>
        </div>
        <div class="checks">
          <label class="check-label">
            <input id="f_verified_pay" type="checkbox" ${fc.require_verified_payment ? 'checked' : ''} />
            Solo clientes con pago verificado
          </label>
        </div>
      ` : '';

      const linkedinBuilder = src.id === 'linkedin' ? `
        <div class="builder-box">
          <h3>Constructor rápido de búsqueda LinkedIn (endpoint público guest)</h3>
          <div class="grid-2">
            <div class="field">
              <label>Keywords de búsqueda</label>
              <input id="li_keywords" type="text" placeholder="Ej: .net, C# backend, kafka" />
            </div>
            <div class="field">
              <label>Ubicación</label>
              <input id="li_location" type="text" value="Argentina" placeholder="Ej: Argentina, Latin America, Worldwide" />
            </div>
            <div class="field">
              <label>Modalidad (f_WT)</label>
              <select id="li_modality">
                <option value="remote" selected>Remoto</option>
                <option value="remote_hybrid">Remoto o Híbrido</option>
                <option value="hybrid">Híbrido</option>
                <option value="onsite">Presencial</option>
                <option value="any">Cualquiera</option>
              </select>
            </div>
            <div class="field">
              <label>Antigüedad (f_TPR)</label>
              <select id="li_time">
                <option value="r86400" selected>Últimas 24 horas</option>
                <option value="r604800">Última semana</option>
                <option value="r2592000">Último mes</option>
                <option value="">Sin filtro de fecha</option>
              </select>
            </div>
          </div>
          <button id="btnAddLinkedIn" class="primary">+ Agregar búsqueda LinkedIn</button>
        </div>
      ` : '';

      const searchRowsHtml = searches.length === 0
        ? `<p class="hint">No hay búsquedas configuradas para ${escapeHtml(src.display_name)}.</p>`
        : searches.map(s => `
          <div class="search-row" data-idx="${s._idx}">
            <div class="search-row-top">
              <label class="check-label">
                <input type="checkbox" class="s-enabled" ${s.enabled ? 'checked' : ''} />
                Activa
              </label>
              <input type="text" class="s-name" value="${escapeHtml(s.name)}" placeholder="Nombre de búsqueda" />
              <button class="danger s-del">Eliminar</button>
            </div>
            <input type="url" class="s-url" value="${escapeHtml(s.url)}" placeholder="URL de búsqueda" />
          </div>
        `).join('');

      document.getElementById('mainContent').innerHTML = `
        <div class="card">
          <h2>${escapeHtml(src.display_name)} — Filtros de la fuente</h2>
          <p class="hint">
            Estos filtros aplican a las búsquedas de <strong>${escapeHtml(src.display_name)}</strong>.
            Estadísticas: ${st.total} vistos · ${st.notified} notificados · ${st.filtered_out} filtrados · ${st.seeded} seed.
          </p>
          <div class="grid-2">
            <div class="field">
              <label>Keywords a incluir (separadas por coma)</label>
              <textarea id="f_include">${escapeHtml(formatList(fc.include_keywords))}</textarea>
              <small>Coincidencias destacadas en Telegram y usadas si exigís match.</small>
            </div>
            <div class="field">
              <label>Keywords a excluir (separadas por coma)</label>
              <textarea id="f_exclude">${escapeHtml(formatList(fc.exclude_keywords))}</textarea>
              <small>Descarta ofertas que contengan cualquiera de estos términos.</small>
            </div>
            <div class="field">
              <label>Ubicaciones permitidas</label>
              <input id="f_allowed_loc" type="text" value="${escapeHtml(formatList(fc.allowed_locations))}" placeholder="worldwide, remote, latam, argentina" />
              <small>Vacío = permitir cualquier ubicación.</small>
            </div>
            <div class="field">
              <label>Ubicaciones excluidas</label>
              <input id="f_exclude_loc" type="text" value="${escapeHtml(formatList(fc.exclude_locations))}" placeholder="us only, europe only" />
              <small>Solo aplica si Ubicaciones permitidas está vacío.</small>
            </div>
          </div>
          <div class="checks">
            <label class="check-label">
              <input id="f_require_remote" type="checkbox" ${fc.require_remote ? 'checked' : ''} />
              Solo modalidad remota (require_remote)
            </label>
            <label class="check-label">
              <input id="f_require_include" type="checkbox" ${fc.require_include_match ? 'checked' : ''} />
              Exigir al menos una keyword de inclusión
            </label>
          </div>
          ${workanaExtra}
        </div>

        <div class="card">
          <h2>Búsquedas de ${escapeHtml(src.display_name)}</h2>
          <p class="hint">Activá, editá o agregá URLs de búsqueda para esta fuente. Recordá pulsar <strong>Guardar cambios</strong> arriba.</p>
          ${linkedinBuilder}
          <div id="searchList">${searchRowsHtml}</div>
          <div class="grid-2" style="margin-top: 12px;">
            <input id="newSearchName" type="text" placeholder="Nombre de nueva búsqueda" />
            <input id="newSearchUrl" type="url" placeholder="https://..." />
          </div>
          <div style="margin-top: 8px;">
            <button id="btnAddSearch">+ Agregar búsqueda manual</button>
          </div>
        </div>
      `;

      bindSourceFormEvents(src.id);
    }

    function bindSourceFormEvents(srcId) {
      const fc = ensureSourceFilter(srcId);
      const syncFilters = () => {
        fc.include_keywords = parseList(document.getElementById('f_include').value);
        fc.exclude_keywords = parseList(document.getElementById('f_exclude').value);
        fc.allowed_locations = parseList(document.getElementById('f_allowed_loc').value);
        fc.exclude_locations = parseList(document.getElementById('f_exclude_loc').value);
        fc.require_remote = document.getElementById('f_require_remote').checked;
        fc.require_include_match = document.getElementById('f_require_include').checked;
        if (srcId === 'workana') {
          const mb = document.getElementById('f_max_bids').value;
          const minB = document.getElementById('f_min_budget').value;
          const minR = document.getElementById('f_min_rating').value;
          fc.max_bids = mb === '' ? null : Number(mb);
          fc.min_budget_usd = minB === '' ? null : Number(minB);
          fc.min_client_rating = minR === '' ? null : Number(minR);
          fc.require_verified_payment = document.getElementById('f_verified_pay').checked;
        }
      };

      ['f_include', 'f_exclude', 'f_allowed_loc', 'f_exclude_loc', 'f_require_remote', 'f_require_include',
       'f_max_bids', 'f_min_budget', 'f_min_rating', 'f_verified_pay'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.addEventListener('change', syncFilters);
        if (el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA')) {
          el.addEventListener('input', syncFilters);
        }
      });

      document.querySelectorAll('.search-row').forEach(row => {
        const idx = Number(row.dataset.idx);
        row.querySelector('.s-enabled').addEventListener('change', e => {
          state.config.searches[idx].enabled = e.target.checked;
          renderNav();
        });
        row.querySelector('.s-name').addEventListener('input', e => {
          state.config.searches[idx].name = e.target.value;
        });
        row.querySelector('.s-url').addEventListener('input', e => {
          state.config.searches[idx].url = e.target.value;
        });
        row.querySelector('.s-del').addEventListener('click', () => {
          state.config.searches.splice(idx, 1);
          renderNav();
          renderMain();
        });
      });

      document.getElementById('btnAddSearch').addEventListener('click', () => {
        const name = document.getElementById('newSearchName').value.trim();
        const url = document.getElementById('newSearchUrl').value.trim();
        if (!url) { showToast('Ingresá una URL válida', true); return; }
        state.config.searches.push({
          name: name || `${srcId} búsqueda`,
          source: srcId,
          url,
          enabled: true,
          filters: null,
        });
        renderNav();
        renderMain();
      });

      const btnLi = document.getElementById('btnAddLinkedIn');
      if (btnLi) {
        btnLi.addEventListener('click', async () => {
          const keywords = document.getElementById('li_keywords').value.trim();
          const location = document.getElementById('li_location').value.trim();
          const modality = document.getElementById('li_modality').value;
          const time_range = document.getElementById('li_time').value;
          const res = await fetch('/api/linkedin-url', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ keywords, location, modality, time_range }),
          });
          if (!res.ok) { showToast('Error generando URL de LinkedIn', true); return; }
          const { url } = await res.json();
          const modLabels = { remote: 'Remoto', hybrid: 'Híbrido', onsite: 'Presencial', remote_hybrid: 'Remoto/Híbrido', any: 'Todos' };
          const label = `LinkedIn: ${keywords || 'General'} (${modLabels[modality] || modality}${location ? ' · ' + location : ''})`;
          state.config.searches.push({
            name: label,
            source: 'linkedin',
            url,
            enabled: true,
            filters: null,
          });
          renderNav();
          renderMain();
          showToast('Búsqueda agregada. Pulsá Guardar cambios para aplicar.');
        });
      }
    }

    function renderActivity() {
      const srcOptions = ['<option value="">Todas las fuentes</option>']
        .concat(state.sources.map(s => `<option value="${s.id}" ${state.jobsFilterSource === s.id ? 'selected' : ''}>${escapeHtml(s.display_name)}</option>`))
        .join('');
      const statuses = ['', 'notified', 'filtered_out', 'seeded', 'pending'];
      const statusOptions = statuses.map(st => `<option value="${st}" ${state.jobsFilterStatus === st ? 'selected' : ''}>${st || 'Todos los estados'}</option>`).join('');

      const rows = state.jobs.map(j => `
        <tr>
          <td><span class="badge">${escapeHtml(j.source)}</span></td>
          <td><a href="${escapeHtml(j.url)}" target="_blank" rel="noopener">${escapeHtml(j.title)}</a><br><small style="color:var(--muted)">${escapeHtml(j.search_name)}</small></td>
          <td><span class="badge ${j.filter_status === 'notified' ? 'ok' : ''}">${escapeHtml(j.filter_status)}</span></td>
          <td style="white-space:nowrap;color:var(--muted)">${escapeHtml((j.first_seen_at || '').slice(0, 19).replace('T', ' '))}</td>
        </tr>
      `).join('') || '<tr><td colspan="4" style="color:var(--muted)">Sin registros aún.</td></tr>';

      document.getElementById('mainContent').innerHTML = `
        <div class="card">
          <h2>Actividad reciente</h2>
          <div class="grid-2" style="margin-bottom:12px;">
            <select id="actSrc">${srcOptions}</select>
            <select id="actStatus">${statusOptions}</select>
          </div>
          <div style="overflow-x:auto;">
            <table>
              <thead><tr><th>Fuente</th><th>Oferta</th><th>Estado</th><th>Visto (UTC)</th></tr></thead>
              <tbody>${rows}</tbody>
            </table>
          </div>
        </div>
      `;
      document.getElementById('actSrc').onchange = e => { state.jobsFilterSource = e.target.value; loadJobs(); };
      document.getElementById('actStatus').onchange = e => { state.jobsFilterStatus = e.target.value; loadJobs(); };
    }

    document.getElementById('navActivity').onclick = () => {
      state.activeTab = '__activity__';
      renderNav();
      renderMain();
    };

    document.getElementById('btnSave').onclick = async () => {
      state.config.poll_interval_seconds = Number(document.getElementById('pollInterval').value) || 300;
      const res = await fetch('/api/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(state.config),
      });
      const data = await res.json();
      if (!res.ok) {
        showToast(data.error || 'Error guardando configuración', true);
        return;
      }
      showToast('Configuración guardada y aplicada al monitor.');
      await loadConfig();
    };

    document.getElementById('btnReset').onclick = async () => {
      if (!confirm('¿Restaurar toda la configuración desde config.yaml?')) return;
      const res = await fetch('/api/config/reset', { method: 'POST' });
      if (!res.ok) { showToast('Error restaurando configuración', true); return; }
      showToast('Configuración restaurada desde config.yaml.');
      await loadConfig();
    };

    document.getElementById('btnRunNow').onclick = async () => {
      const res = await fetch('/api/run-now', { method: 'POST' });
      if (!res.ok) { showToast('No se pudo disparar el ciclo', true); return; }
      showToast('Ciclo de búsqueda solicitado.');
    };

    loadConfig().catch(err => showToast(err.message, true));
  </script>
</body>
</html>
"""
