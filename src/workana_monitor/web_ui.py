from __future__ import annotations

WEB_UI_HTML = """<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>JobMonitor</title>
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
    .badge.info { color: #7dd3fc; border-color: #0369a1; background: #082f49; }
    .badge.danger { color: #fca5a5; border-color: #7f1d1d; background: #450a0a; }
    .kw-tag {
      display: inline-block;
      padding: 1px 7px;
      border-radius: 6px;
      font-size: 0.72rem;
      background: rgba(56, 189, 248, 0.12);
      border: 1px solid rgba(56, 189, 248, 0.3);
      color: #7dd3fc;
    }
    .toolbar {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-bottom: 14px;
      align-items: center;
    }
    .toolbar input[type="text"] { flex: 1; min-width: 200px; }
    .toolbar select { width: auto; min-width: 160px; }
    .chip-row { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
    .chip {
      padding: 4px 10px;
      border-radius: 999px;
      font-size: 0.78rem;
      background: var(--panel-2);
      border: 1px solid var(--border);
      color: var(--text);
      cursor: pointer;
    }
    .chip:hover { border-color: var(--accent); color: #fff; }
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(100px, 1fr));
      gap: 8px;
      margin-bottom: 14px;
    }
    .kpi {
      background: var(--panel-2);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 8px 10px;
      cursor: pointer;
      transition: border-color 0.15s;
    }
    .kpi:hover, .kpi.active { border-color: var(--accent); }
    .kpi .num { font-size: 1.2rem; font-weight: 700; display: block; }
    .kpi .lbl { font-size: 0.72rem; color: var(--muted); }
    button.sm { padding: 4px 9px; font-size: 0.76rem; border-radius: 6px; }
    .quick-actions { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }
    .app-card {
      border: 1px solid var(--border);
      background: var(--panel-2);
      border-radius: 10px;
      padding: 12px 14px;
      margin-bottom: 10px;
    }
    .app-card-head {
      display: flex;
      flex-wrap: wrap;
      align-items: flex-start;
      justify-content: space-between;
      gap: 10px;
    }
    .app-card-title { font-weight: 600; font-size: 0.95rem; margin-bottom: 4px; }
    .app-meta { font-size: 0.78rem; color: var(--muted); display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
    .app-footer {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-top: 10px;
      padding-top: 8px;
      border-top: 1px solid rgba(51, 65, 85, 0.55);
    }
    .empty-state {
      text-align: center;
      padding: 24px 12px;
      color: var(--muted);
      font-size: 0.9rem;
    }
    .import-bar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 10px 12px;
      border-radius: 10px;
      background: rgba(56, 189, 248, 0.08);
      border: 1px solid rgba(56, 189, 248, 0.28);
      margin-bottom: 14px;
      font-size: 0.84rem;
    }
    .hidden { display: none !important; }
    .modal-backdrop {
      position: fixed;
      inset: 0;
      background: rgba(2, 6, 23, 0.72);
      display: none;
      align-items: center;
      justify-content: center;
      padding: 16px;
      z-index: 60;
    }
    .modal-backdrop.open { display: flex; }
    .modal {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 20px;
      width: 100%;
      max-width: 620px;
      max-height: 92vh;
      overflow-y: auto;
    }
    .modal h3 { margin: 0 0 12px; font-size: 1.05rem; }
    .modal-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 12px; }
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
    button:disabled { opacity: 0.55; cursor: not-allowed; }
    .status-bar {
      display: flex;
      flex-direction: column;
      gap: 6px;
      padding: 10px 24px;
      background: var(--panel);
      border-bottom: 1px solid var(--border);
      font-size: 0.83rem;
    }
    .status-bar.hidden { display: none; }
    .status-bar-row {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px 16px;
    }
    .status-main { display: flex; align-items: center; gap: 8px; min-width: 0; }
    .status-dot {
      width: 9px;
      height: 9px;
      border-radius: 50%;
      background: var(--muted);
      flex: 0 0 auto;
    }
    .status-dot.running {
      background: var(--accent);
      box-shadow: 0 0 0 3px rgba(56, 189, 248, 0.25);
      animation: statusPulse 1.3s ease-in-out infinite;
    }
    @keyframes statusPulse {
      0%, 100% { opacity: 1; }
      50% { opacity: 0.35; }
    }
    .status-detail { color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 56vw; }
    .status-metrics { color: var(--muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
    .progress-track {
      width: 100%;
      height: 6px;
      background: var(--panel-2);
      border-radius: 999px;
      overflow: hidden;
      border: 1px solid var(--border);
    }
    .progress-fill {
      height: 100%;
      width: 0%;
      background: linear-gradient(90deg, var(--accent), #22c55e);
      transition: width 0.35s ease;
    }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <h1>JobMonitor</h1>
      <span id="overrideBadge" class="badge">Cargando...</span>
      <span id="emailBadge" class="badge" title="Estado de seguimiento por Gmail">Mail: ...</span>
    </div>
    <div class="actions">
      <button id="btnRunNow" title="Ejecuta un ciclo ahora">Ejecutar</button>
      <span id="configActions" class="actions hidden">
        <label class="poll-inline">
          Intervalo (s):
          <input id="pollInterval" type="number" min="30" step="10" value="300" />
        </label>
        <button id="btnReset" class="danger" title="Vuelve a config.yaml">Restaurar</button>
        <button id="btnSave" class="primary">Guardar</button>
      </span>
    </div>
  </header>
  <div id="runStatusBar" class="status-bar hidden">
    <div class="status-bar-row">
      <div class="status-main">
        <span id="statusDot" class="status-dot"></span>
        <strong id="statusPhase">Inactivo</strong>
        <span id="statusDetail" class="status-detail"></span>
      </div>
      <div id="statusMetrics" class="status-metrics"></div>
    </div>
    <div id="progressTrack" class="progress-track hidden">
      <div id="progressFill" class="progress-fill"></div>
    </div>
  </div>

  <div class="layout">
    <aside>
      <div class="nav-section">Seguimiento</div>
      <button id="navApps" class="nav-item">
        <span>Postulaciones</span>
        <span id="totalAppsBadge" class="nav-meta">0</span>
      </button>
      <button id="navActivity" class="nav-item">
        <span>Actividad</span>
        <span id="totalJobsBadge" class="nav-meta">0</span>
      </button>
      <div class="nav-section">Inteligencia</div>
      <button id="navOllama" class="nav-item">
        <span>IA / Ollama</span>
        <span id="ollamaNavBadge" class="nav-meta">OFF</span>
      </button>
      <div class="nav-section">Fuentes</div>
      <div id="sourceNav"></div>
    </aside>
    <main id="mainContent">
      <div class="card">Cargando configuración...</div>
    </main>
  </div>

  <div id="appModal" class="modal-backdrop">
    <div class="modal">
      <h3 id="appModalTitle">Nueva postulación</h3>
      <input type="hidden" id="m_id" />
      <input type="hidden" id="m_slug" />
      <div class="grid-2">
        <div class="field">
          <label>Puesto *</label>
          <input id="m_title" type="text" placeholder="Senior .NET Backend" />
        </div>
        <div class="field">
          <label>Empresa</label>
          <input id="m_company" type="text" placeholder="Empresa" />
        </div>
        <div class="field">
          <label>Fuente</label>
          <select id="m_source">
            <option value="linkedin">LinkedIn</option>
            <option value="getonboard">Get on Board</option>
            <option value="workana">Workana</option>
            <option value="himalayas">Himalayas</option>
            <option value="remoteok">Remote OK</option>
            <option value="weworkremotely">We Work Remotely</option>
            <option value="manual">Manual</option>
          </select>
        </div>
        <div class="field">
          <label>Estado</label>
          <select id="m_status">
            <option value="to_apply">Por aplicar</option>
            <option value="applied">Aplicado</option>
            <option value="contacted">Contacto</option>
            <option value="interview">Entrevista</option>
            <option value="offer">Oferta</option>
            <option value="skipped">Descartado</option>
            <option value="rejected">Rechazado</option>
          </select>
        </div>
      </div>
      <div class="field">
        <label>URL</label>
        <input id="m_url" type="url" placeholder="https://..." />
      </div>
      <div class="field">
        <label>Motivo</label>
        <input id="m_reason" type="text" placeholder="Ej: presencial, stack no encaja, presupuesto bajo" />
      </div>
      <div class="grid-2">
        <div class="field">
          <label>Aplicación</label>
          <input id="m_applied_at" type="date" />
        </div>
        <div class="field">
          <label>Contacto</label>
          <input id="m_contacted_at" type="date" />
        </div>
        <div class="field">
          <label>Entrevista</label>
          <input id="m_interview_at" type="date" />
        </div>
      </div>
      <div class="grid-2">
        <div class="field">
          <label>Ubicación</label>
          <input id="m_location" type="text" placeholder="Remoto / Argentina" />
        </div>
        <div class="field">
          <label>Presupuesto / Salario</label>
          <input id="m_budget" type="text" placeholder="USD 4,000 - 5,500" />
        </div>
      </div>
      <div class="field">
        <label>Notas</label>
        <textarea id="m_notes" placeholder="Contacto, compensación, próximos pasos..."></textarea>
      </div>
      <div class="modal-actions">
        <button id="m_cancel">Cancelar</button>
        <button id="m_save" class="primary">Guardar</button>
      </div>
    </div>
  </div>

  <div id="reasonModal" class="modal-backdrop">
    <div class="modal" style="max-width:440px;">
      <h3 id="reasonModalTitle">Motivo</h3>
      <div class="chip-row" id="reasonChips">
        <button type="button" class="chip" data-reason="Presencial">Presencial</button>
        <button type="button" class="chip" data-reason="Stack no encaja">Stack</button>
        <button type="button" class="chip" data-reason="Salario bajo">Salario</button>
        <button type="button" class="chip" data-reason="Ubicación">Ubicación</button>
        <button type="button" class="chip" data-reason="Sin respuesta">Sin respuesta</button>
      </div>
      <div class="field">
        <input id="r_text" type="text" placeholder="Escribí un motivo opcional..." />
      </div>
      <div class="modal-actions">
        <button id="r_cancel">Cancelar</button>
        <button id="r_confirm" class="danger">Confirmar</button>
      </div>
    </div>
  </div>

  <div id="toast" class="toast"></div>

  <script>
    const APP_STATUS_META = {
      to_apply: { label: 'Por aplicar', cls: 'warn' },
      applied: { label: 'Aplicado', cls: 'info' },
      contacted: { label: 'Contacto', cls: 'info' },
      interview: { label: 'Entrevista', cls: 'ok' },
      offer: { label: 'Oferta', cls: 'ok' },
      skipped: { label: 'Descartado', cls: '' },
      rejected: { label: 'Rechazado', cls: 'danger' },
    };

    const state = {
      sources: [],
      config: null,
      stats: {},
      hasOverride: false,
      dirtyConfig: false,
      activeTab: '__apps__',
      jobs: [],
      jobsFilterSource: '',
      jobsFilterStatus: '',
      applications: [],
      appCounts: { total: 0, to_apply: 0, applied: 0, contacted: 0, interview: 0, offer: 0, skipped: 0, rejected: 0 },
      untrackedSeeded: 0,
      appsFilterStatus: '',
      appsFilterSource: '',
      appsFilterQuery: '',
      defaultOllamaProfile: '',
      ollamaModels: [],
      pendingReasonAction: null,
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

    function safeUrl(u) {
      const s = String(u || '').trim();
      if (s.startsWith('https://') || s.startsWith('http://')) return escapeHtml(s);
      return '';
    }

    function updateHeaderControls() {
      const isConfigTab = !['__apps__', '__activity__'].includes(state.activeTab);
      document.getElementById('configActions').classList.toggle('hidden', !isConfigTab);
      document.getElementById('btnSave').textContent = state.dirtyConfig ? 'Guardar *' : 'Guardar';
    }

    function markDirty() {
      state.dirtyConfig = true;
      updateHeaderControls();
    }

    async function loadConfig() {
      const res = await fetch('/api/config');
      if (!res.ok) throw new Error('Error al cargar configuración');
      const data = await res.json();
      state.sources = data.sources || [];
      state.config = data.config;
      state.stats = data.stats || {};
      state.hasOverride = !!data.has_override;
      state.defaultOllamaProfile = data.default_ollama_profile || '';
      state.dirtyConfig = false;
      if (!state.sources.some(s => s.id === state.activeTab) && !['__activity__', '__apps__', '__ollama__'].includes(state.activeTab)) {
        state.activeTab = '__apps__';
      }
      document.getElementById('pollInterval').value = state.config.poll_interval_seconds || 300;
      const badge = document.getElementById('overrideBadge');
      badge.textContent = state.hasOverride ? 'Web activa' : 'YAML base';
      badge.className = 'badge ' + (state.hasOverride ? 'ok' : 'warn');
      const eb = document.getElementById('emailBadge');
      const es = data.email_status || {};
      if (!es.enabled) {
        eb.textContent = 'Mail: off';
        eb.className = 'badge';
        eb.title = 'Definí IMAP_USER e IMAP_PASSWORD en .env para activar';
      } else if (es.last_error) {
        eb.textContent = 'Mail: error';
        eb.className = 'badge danger';
        eb.title = es.last_error;
      } else if (es.last_check_at) {
        eb.textContent = 'Mail: OK';
        eb.className = 'badge ok';
        eb.title = `Último chequeo: ${es.last_check_at.slice(0, 19).replace('T', ' ')} UTC · ${es.checked || 0} leídos · ${es.updated || 0} act.`;
      } else {
        eb.textContent = 'Mail: listo';
        eb.className = 'badge info';
        eb.title = `Activo (${es.host || 'imap.gmail.com'}). Esperando próximo ciclo.`;
      }
      updateHeaderControls();
      await loadApplications(false);
      renderNav();
      renderMain();
    }

    async function loadApplications(rerender = true) {
      const params = new URLSearchParams();
      if (state.appsFilterStatus) params.set('status', state.appsFilterStatus);
      if (state.appsFilterSource) params.set('source', state.appsFilterSource);
      if (state.appsFilterQuery) params.set('q', state.appsFilterQuery);
      const res = await fetch('/api/applications?' + params.toString());
      if (!res.ok) return;
      const data = await res.json();
      state.applications = data.applications || [];
      state.appCounts = data.counts || state.appCounts;
      state.untrackedSeeded = Number(data.untracked_seeded || 0);
      renderNav();
      if (rerender && state.activeTab === '__apps__') renderApplications();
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
      document.getElementById('totalAppsBadge').textContent = String(state.appCounts?.to_apply || state.appCounts?.total || 0);
      document.getElementById('navActivity').className =
        'nav-item' + (state.activeTab === '__activity__' ? ' active' : '');
      document.getElementById('navApps').className =
        'nav-item' + (state.activeTab === '__apps__' ? ' active' : '');
      const navOl = document.getElementById('navOllama');
      if (navOl) {
        navOl.className = 'nav-item' + (state.activeTab === '__ollama__' ? ' active' : '');
      }
      const olBadge = document.getElementById('ollamaNavBadge');
      if (olBadge) {
        const olOn = Boolean(state.config?.ollama?.enabled && state.config?.ollama?.url);
        olBadge.textContent = olOn ? 'ON' : 'OFF';
        olBadge.style.color = olOn ? '#86efac' : '';
      }

      state.sources.forEach(src => {
        const count = (state.config?.searches || []).filter(s => s.source === src.id && s.enabled).length;
        const btn = document.createElement('button');
        btn.className = 'nav-item' + (state.activeTab === src.id ? ' active' : '');
        btn.innerHTML = `<span>${escapeHtml(src.display_name)}</span><span class="nav-meta">${count}</span>`;
        btn.onclick = () => {
          state.activeTab = src.id;
          updateHeaderControls();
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

    function ensureOllamaConfig() {
      if (!state.config.ollama) {
        state.config.ollama = {
          enabled: false,
          url: '',
          model: 'qwen3.5:4b',
          timeout_seconds: 90,
          min_score: 50,
          fail_open: true,
          max_description_chars: 3500,
          num_ctx: 4096,
          profile: state.defaultOllamaProfile || '',
        };
      }
      return state.config.ollama;
    }

    function updateProfileCounter() {
      const ta = document.getElementById('ol_profile');
      const el = document.getElementById('ol_profile_stats');
      if (!ta || !el) return;
      const chars = ta.value.length;
      const approxTokens = Math.max(1, Math.round(chars / 4));
      el.textContent = `${chars} chars · ~${approxTokens} tokens`;
    }

    function renderOllamaConfig() {
      const oc = ensureOllamaConfig();
      const modelOptions = Array.from(new Set([oc.model, ...(state.ollamaModels || [])].filter(Boolean)));
      const optsHtml = modelOptions
        .map(m => `<option value="${escapeHtml(m)}" ${m === oc.model ? 'selected' : ''}>${escapeHtml(m)}</option>`)
        .join('');

      document.getElementById('mainContent').innerHTML = `
        <div class="card">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:8px;">
            <h2 style="margin:0;">IA / Ollama (Capa 3)</h2>
            <span id="ol_conn_badge" class="badge">Sin verificar</span>
          </div>
          <p class="hint">
            Evaluación semántica opcional solo para ofertas nuevas que ya pasaron Capas 1 y 2.
            Al pulsar <strong>Guardar</strong>, se aplica en vivo sin reiniciar ni redeployar.
          </p>
          <div class="checks" style="margin-bottom:14px;">
            <label class="check-label">
              <input id="ol_enabled" type="checkbox" ${oc.enabled ? 'checked' : ''} />
              Activar evaluación con IA (Capa 3)
            </label>
            <label class="check-label">
              <input id="ol_fail_open" type="checkbox" ${oc.fail_open !== false ? 'checked' : ''} />
              Dejar pasar si Ollama no responde (fail-open)
            </label>
          </div>
          <div class="grid-2">
            <div class="field">
              <label>URL del servidor Ollama</label>
              <input id="ol_url" type="url" value="${escapeHtml(oc.url || '')}" placeholder="http://192.168.0.109:11434" />
            </div>
            <div class="field">
              <label>Modelo instalado</label>
              <div style="display:flex;gap:8px;">
                <select id="ol_model_select" style="flex:1;">${optsHtml || '<option value="qwen3.5:4b">qwen3.5:4b</option>'}</select>
                <button id="btnCheckOllama" type="button" title="Consulta /api/tags">Probar</button>
              </div>
            </div>
            <div class="field">
              <label>Score mínimo para aceptar (0–100)</label>
              <input id="ol_min_score" type="number" min="0" max="100" value="${oc.min_score ?? 50}" />
            </div>
            <div class="field">
              <label>Timeout (segundos)</label>
              <input id="ol_timeout" type="number" min="10" max="300" value="${oc.timeout_seconds ?? 90}" />
            </div>
          </div>
          <details style="margin-top:8px;">
            <summary style="cursor:pointer;color:var(--muted);font-size:0.84rem;">Opciones avanzadas de contexto</summary>
            <div class="grid-2" style="margin-top:10px;">
              <div class="field">
                <label>Contexto (num_ctx)</label>
                <input id="ol_num_ctx" type="number" min="1024" max="32768" step="512" value="${oc.num_ctx ?? 4096}" />
              </div>
              <div class="field">
                <label>Máx. chars de descripción enviados</label>
                <input id="ol_max_desc" type="number" min="500" max="12000" step="250" value="${oc.max_description_chars ?? 3500}" />
              </div>
            </div>
          </details>
        </div>

        <div class="card">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:6px;">
            <h2 style="margin:0;">Perfil y reglas del candidato</h2>
            <div style="display:flex;align-items:center;gap:10px;">
              <span id="ol_profile_stats" class="badge"></span>
              <button id="btnResetProfile" type="button" class="sm">Cargar perfil base</button>
            </div>
          </div>
          <p class="hint">
            Texto exacto que lee el modelo para decidir si una oferta encaja. Incluí tu experiencia real, stack, idiomas, ubicación y <em>deal-breakers</em>. Mantenelo conciso para respuestas rápidas en CPU.
          </p>
          <div class="field">
            <textarea id="ol_profile" rows="10" style="width:100%;font-size:0.86rem;line-height:1.5;"></textarea>
          </div>
        </div>

        <div class="card">
          <h2>Probador rápido en vivo</h2>
          <p class="hint">
            Prueba los ajustes actuales (incluso antes de guardar) pegando una oferta de ejemplo.
          </p>
          <div class="grid-2">
            <div class="field">
              <label>Título de ejemplo</label>
              <input id="ol_test_title" type="text" placeholder="Senior .NET Backend Engineer" />
            </div>
            <div class="field">
              <label>Ubicación</label>
              <input id="ol_test_loc" type="text" placeholder="Remote / LATAM" />
            </div>
          </div>
          <div class="field">
            <label>Descripción</label>
            <textarea id="ol_test_desc" rows="4" placeholder="Pegá acá el texto de la oferta para probar qué responde Ollama..."></textarea>
          </div>
          <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
            <button id="btnTestOllama" type="button" class="primary">Probar evaluación</button>
            <span id="ol_test_status" class="hint" style="margin:0;"></span>
          </div>
          <div id="ol_test_result" style="margin-top:12px;"></div>
        </div>
      `;

      const profileEl = document.getElementById('ol_profile');
      profileEl.value = oc.profile || state.defaultOllamaProfile || '';
      updateProfileCounter();

      const syncOllama = () => {
        oc.enabled = document.getElementById('ol_enabled').checked;
        oc.fail_open = document.getElementById('ol_fail_open').checked;
        oc.url = document.getElementById('ol_url').value.trim();
        oc.model = document.getElementById('ol_model_select').value.trim() || 'qwen3.5:4b';
        oc.min_score = Number(document.getElementById('ol_min_score').value);
        if (Number.isNaN(oc.min_score)) oc.min_score = 50;
        oc.timeout_seconds = Number(document.getElementById('ol_timeout').value) || 90;
        oc.num_ctx = Number(document.getElementById('ol_num_ctx').value) || 4096;
        oc.max_description_chars = Number(document.getElementById('ol_max_desc').value) || 3500;
        oc.profile = profileEl.value;
        updateProfileCounter();
        markDirty();
        renderNav();
      };

      ['ol_enabled', 'ol_fail_open', 'ol_url', 'ol_model_select', 'ol_min_score',
       'ol_timeout', 'ol_num_ctx', 'ol_max_desc', 'ol_profile'].forEach(id => {
        const el = document.getElementById(id);
        if (!el) return;
        el.addEventListener('change', syncOllama);
        if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') {
          el.addEventListener('input', syncOllama);
        }
      });

      document.getElementById('btnResetProfile').onclick = () => {
        if (!state.defaultOllamaProfile) return;
        profileEl.value = state.defaultOllamaProfile;
        syncOllama();
        showToast('Perfil base cargado. Pulsá Guardar para aplicar.');
      };

      document.getElementById('btnCheckOllama').onclick = async () => {
        const badge = document.getElementById('ol_conn_badge');
        const btn = document.getElementById('btnCheckOllama');
        const url = document.getElementById('ol_url').value.trim();
        if (!url) { showToast('Ingresá la URL de Ollama', true); return; }
        btn.disabled = true;
        badge.textContent = 'Probando…';
        badge.className = 'badge info';
        try {
          const res = await fetch('/api/ollama/models', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || 'Error conectando');
          state.ollamaModels = data.models || [];
          const sel = document.getElementById('ol_model_select');
          const cur = sel.value || oc.model;
          const all = Array.from(new Set([...state.ollamaModels, cur].filter(Boolean)));
          sel.innerHTML = all.map(m => `<option value="${escapeHtml(m)}" ${m === cur ? 'selected' : ''}>${escapeHtml(m)}</option>`).join('');
          badge.textContent = `Conectado · ${state.ollamaModels.length} modelo(s)`;
          badge.className = 'badge ok';
        } catch (err) {
          badge.textContent = 'Sin conexión';
          badge.className = 'badge danger';
          showToast(err.message, true);
        } finally {
          btn.disabled = false;
        }
      };

      document.getElementById('btnTestOllama').onclick = async () => {
        const btn = document.getElementById('btnTestOllama');
        const stEl = document.getElementById('ol_test_status');
        const resEl = document.getElementById('ol_test_result');
        syncOllama();
        const desc = document.getElementById('ol_test_desc').value.trim();
        const title = document.getElementById('ol_test_title').value.trim();
        const location = document.getElementById('ol_test_loc').value.trim();
        if (!oc.url) { showToast('Ingresá la URL de Ollama', true); return; }
        if (!title && !desc) { showToast('Ingresá al menos título o descripción', true); return; }
        btn.disabled = true;
        stEl.textContent = 'Consultando a Ollama…';
        resEl.innerHTML = '';
        try {
          const res = await fetch('/api/ollama/test', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ollama: oc, job: { title, location, description: desc } }),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.error || 'Error en evaluación');
          const v = data.verdict || {};
          const cls = data.passes ? 'ok' : 'danger';
          const label = data.passes ? 'ACEPTADA' : 'DESCARTADA';
          const reasonsHtml = (v.reasons || []).map(r => `<li>${escapeHtml(r)}</li>`).join('');
          stEl.textContent = `Listo en ${data.elapsed_seconds}s`;
          resEl.innerHTML = `
            <div style="border:1px solid var(--border);border-radius:8px;padding:12px;background:var(--panel-2);">
              <div style="display:flex;align-items:center;gap:10px;margin-bottom:6px;">
                <span class="badge ${cls}">${label}</span>
                <strong>${escapeHtml(String(v.score ?? 0))}/100</strong>
                <span style="color:var(--muted);font-size:0.82rem;">(decisión modelo: ${escapeHtml(v.decision || '')}, mínimo: ${oc.min_score})</span>
              </div>
              ${reasonsHtml ? `<ul style="margin:6px 0 0 18px;font-size:0.86rem;">${reasonsHtml}</ul>` : ''}
            </div>
          `;
        } catch (err) {
          stEl.textContent = '';
          resEl.innerHTML = `<div class="badge danger">${escapeHtml(err.message)}</div>`;
        } finally {
          btn.disabled = false;
        }
      };
    }

    function renderMain() {
      if (state.activeTab === '__activity__') {
        loadJobs().then(renderActivity);
        return;
      }
      if (state.activeTab === '__apps__') {
        loadApplications(false).then(renderApplications);
        return;
      }
      if (state.activeTab === '__ollama__') {
        renderOllamaConfig();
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
            <label>Máx. propuestas</label>
            <input id="f_max_bids" type="number" min="0" value="${fc.max_bids ?? ''}" placeholder="Sin límite" />
          </div>
          <div class="field">
            <label>Presupuesto mín. (USD)</label>
            <input id="f_min_budget" type="number" min="0" value="${fc.min_budget_usd ?? ''}" placeholder="Sin mínimo" />
          </div>
          <div class="field">
            <label>Rating mín. (0–5)</label>
            <input id="f_min_rating" type="number" min="0" max="5" step="0.1" value="${fc.min_client_rating ?? ''}" placeholder="Sin mínimo" />
          </div>
        </div>
        <div class="checks">
          <label class="check-label">
            <input id="f_verified_pay" type="checkbox" ${fc.require_verified_payment ? 'checked' : ''} />
            Pago verificado
          </label>
        </div>
      ` : '';

      const linkedinBuilder = src.id === 'linkedin' ? `
        <div class="builder-box">
          <h3>Nueva búsqueda LinkedIn</h3>
          <div class="grid-2">
            <div class="field">
              <label>Keywords</label>
              <input id="li_keywords" type="text" placeholder=".net, C#, kafka" />
            </div>
            <div class="field">
              <label>Ubicación</label>
              <input id="li_location" type="text" value="Argentina" placeholder="Argentina, Latin America" />
            </div>
            <div class="field">
              <label>Modalidad</label>
              <select id="li_modality">
                <option value="remote" selected>Remoto</option>
                <option value="remote_hybrid">Remoto / Híbrido</option>
                <option value="hybrid">Híbrido</option>
                <option value="onsite">Presencial</option>
                <option value="any">Cualquiera</option>
              </select>
            </div>
            <div class="field">
              <label>Antigüedad</label>
              <select id="li_time">
                <option value="r86400" selected>24 horas</option>
                <option value="r604800">7 días</option>
                <option value="r2592000">30 días</option>
                <option value="">Sin filtro</option>
              </select>
            </div>
          </div>
          <button id="btnAddLinkedIn" class="primary">+ Agregar</button>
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
          <h2>${escapeHtml(src.display_name)}</h2>
          <p class="hint">
            ${st.total} vistos · ${st.notified} notificados · ${st.filtered_out} filtrados · ${st.seeded} seed
          </p>
          <div class="grid-2">
            <div class="field">
              <label>Keywords core (obligatorias si hay)</label>
              <textarea id="f_core" placeholder="c#, .net, dotnet, playwright, esp32"></textarea>
            </div>
            <div class="field">
              <label>Keywords secundarias (bonus)</label>
              <textarea id="f_include" placeholder="kafka, redis, sql server, docker"></textarea>
            </div>
            <div class="field">
              <label>Excluir en título</label>
              <input id="f_exclude_title" type="text" value="${escapeHtml(formatList(fc.exclude_title_keywords))}" placeholder="dba, java, php, salesforce, sap" />
            </div>
            <div class="field">
              <label>Excluir keywords (todo el texto)</label>
              <textarea id="f_exclude" placeholder="wordpress, shopify"></textarea>
            </div>
            <div class="field">
              <label>Ubicaciones permitidas</label>
              <input id="f_allowed_loc" type="text" value="${escapeHtml(formatList(fc.allowed_locations))}" placeholder="worldwide, latam, argentina" />
            </div>
            <div class="field">
              <label>Ubicaciones excluidas</label>
              <input id="f_exclude_loc" type="text" value="${escapeHtml(formatList(fc.exclude_locations))}" placeholder="us only, europe only" />
            </div>
            <div class="field">
              <label>Máx. años de experiencia</label>
              <input id="f_max_years" type="number" min="1" max="30" value="${fc.max_years_experience ?? ''}" placeholder="sin límite" />
            </div>
          </div>
          <div class="checks">
            <label class="check-label">
              <input id="f_require_remote" type="checkbox" ${fc.require_remote ? 'checked' : ''} />
              Solo remoto
            </label>
            <label class="check-label">
              <input id="f_check_remote_limits" type="checkbox" ${fc.check_remote_limits !== false ? 'checked' : ''} />
              Detectar límites de remoto
            </label>
            <label class="check-label">
              <input id="f_exclude_on_call" type="checkbox" ${fc.exclude_on_call ? 'checked' : ''} />
              Excluir guardia 24x7 / on-call
            </label>
            <label class="check-label">
              <input id="f_require_include" type="checkbox" ${fc.require_include_match ? 'checked' : ''} />
              Exigir keyword
            </label>
          </div>
          ${workanaExtra}
        </div>

        <div class="card">
          <h2>Búsquedas</h2>
          ${linkedinBuilder}
          <div id="searchList">${searchRowsHtml}</div>
          <div class="grid-2" style="margin-top: 12px;">
            <input id="newSearchName" type="text" placeholder="Nombre" />
            <input id="newSearchUrl" type="url" placeholder="https://..." />
          </div>
          <div style="margin-top: 8px;">
            <button id="btnAddSearch">+ Agregar URL</button>
          </div>
        </div>
      `;

      bindSourceFormEvents(src.id);
    }

    function bindSourceFormEvents(srcId) {
      const fc = ensureSourceFilter(srcId);
      document.getElementById('f_core').value = formatList(fc.core_keywords);
      document.getElementById('f_include').value = formatList(fc.include_keywords);
      document.getElementById('f_exclude').value = formatList(fc.exclude_keywords);
      const syncFilters = () => {
        fc.core_keywords = parseList(document.getElementById('f_core').value);
        fc.include_keywords = parseList(document.getElementById('f_include').value);
        fc.exclude_keywords = parseList(document.getElementById('f_exclude').value);
        fc.exclude_title_keywords = parseList(document.getElementById('f_exclude_title').value);
        fc.allowed_locations = parseList(document.getElementById('f_allowed_loc').value);
        fc.exclude_locations = parseList(document.getElementById('f_exclude_loc').value);
        const my = document.getElementById('f_max_years').value;
        fc.max_years_experience = my === '' ? null : Number(my);
        fc.require_remote = document.getElementById('f_require_remote').checked;
        fc.check_remote_limits = document.getElementById('f_check_remote_limits').checked;
        fc.exclude_on_call = document.getElementById('f_exclude_on_call').checked;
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
        markDirty();
      };

      ['f_core', 'f_include', 'f_exclude', 'f_exclude_title', 'f_allowed_loc', 'f_exclude_loc',
       'f_max_years', 'f_require_remote', 'f_check_remote_limits', 'f_exclude_on_call', 'f_require_include',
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
          markDirty();
          renderNav();
        });
        row.querySelector('.s-name').addEventListener('input', e => {
          state.config.searches[idx].name = e.target.value;
          markDirty();
        });
        row.querySelector('.s-url').addEventListener('input', e => {
          state.config.searches[idx].url = e.target.value;
          markDirty();
        });
        row.querySelector('.s-del').addEventListener('click', () => {
          state.config.searches.splice(idx, 1);
          markDirty();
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
        markDirty();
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
          markDirty();
          renderNav();
          renderMain();
          showToast('Agregada. Pulsá Guardar para aplicar.');
        });
      }
    }

    function renderActivity() {
      const srcOptions = ['<option value="">Todas las fuentes</option>']
        .concat(state.sources.map(s => `<option value="${s.id}" ${state.jobsFilterSource === s.id ? 'selected' : ''}>${escapeHtml(s.display_name)}</option>`))
        .join('');
      const statuses = ['', 'notified', 'filtered_out', 'seeded', 'pending'];
      const statusOptions = statuses.map(st => `<option value="${st}" ${state.jobsFilterStatus === st ? 'selected' : ''}>${st || 'Todos los estados'}</option>`).join('');

      const rows = state.jobs.map((j, idx) => {
        const appMeta = j.app_status ? (APP_STATUS_META[j.app_status] || { label: j.app_status, cls: '' }) : null;
        const href = safeUrl(j.url);
        const titleHtml = href
          ? `<a href="${href}" target="_blank" rel="noopener">${escapeHtml(j.title)}</a>`
          : escapeHtml(j.title);
        const subMeta = [j.company, j.modality, j.location, j.budget && j.budget !== 'No especificado' ? j.budget : '']
          .filter(Boolean).map(escapeHtml).join(' · ');
        const trackCell = appMeta
          ? `<span class="badge ${appMeta.cls}">${escapeHtml(appMeta.label)}</span>`
          : `<div class="quick-actions">
              <button class="sm" data-track-idx="${idx}" data-track-status="to_apply">Por aplicar</button>
              <button class="sm" data-track-idx="${idx}" data-track-status="applied">Aplicado</button>
              <button class="sm danger" data-track-idx="${idx}" data-track-status="skipped">Descartar</button>
            </div>`;
        const reasonHtml = (j.filter_status === 'filtered_out' && j.reject_reason)
          ? `<br><small style="color:var(--muted)" title="${escapeHtml(j.reject_reason)}">${escapeHtml(j.reject_reason)}</small>`
          : '';
        return `
        <tr>
          <td><span class="badge">${escapeHtml(j.source)}</span></td>
          <td>${titleHtml}${subMeta ? `<br><small style="color:var(--muted)">${subMeta}</small>` : ''}</td>
          <td><span class="badge ${j.filter_status === 'notified' ? 'ok' : ''}">${escapeHtml(j.filter_status)}</span>${reasonHtml}</td>
          <td style="white-space:nowrap;color:var(--muted)">${escapeHtml((j.first_seen_at || '').slice(0, 16).replace('T', ' '))}</td>
          <td>${trackCell}</td>
        </tr>
      `;
      }).join('') || '<tr><td colspan="5" style="color:var(--muted)">Sin registros aún.</td></tr>';

      document.getElementById('mainContent').innerHTML = `
        <div class="card">
          <h2>Actividad</h2>
          <div class="toolbar">
            <select id="actSrc">${srcOptions}</select>
            <select id="actStatus">${statusOptions}</select>
          </div>
          <div style="overflow-x:auto;">
            <table>
              <thead><tr><th>Fuente</th><th>Oferta</th><th>Estado</th><th>Visto (UTC)</th><th>Seguimiento</th></tr></thead>
              <tbody>${rows}</tbody>
            </table>
          </div>
        </div>
      `;
      document.getElementById('actSrc').onchange = e => { state.jobsFilterSource = e.target.value; loadJobs(); };
      document.getElementById('actStatus').onchange = e => { state.jobsFilterStatus = e.target.value; loadJobs(); };
      document.querySelectorAll('[data-track-idx]').forEach(btn => {
        btn.onclick = async () => {
          const j = state.jobs[Number(btn.dataset.trackIdx)];
          const status = btn.dataset.trackStatus;
          if (!j) return;
          if (status === 'skipped') {
            openReasonModal('Descartar oferta', async (reason) => {
              await createAppFromJob(j, 'skipped', reason);
            });
            return;
          }
          await createAppFromJob(j, status, '');
        };
      });
    }

    async function createAppFromJob(j, status, reason) {
      const res = await fetch('/api/applications', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          job_slug: j.job_slug,
          title: j.title,
          company: j.company || '',
          source: j.source,
          url: j.url,
          status,
          reason: reason || '',
          applied_at: status === 'applied' ? todayIso() : '',
          budget: j.budget || '',
          location: j.location || '',
          modality: j.modality || '',
          matched_keywords: j.matched_keywords || '',
          posted_date: j.posted_date || '',
        }),
      });
      if (!res.ok) { showToast('Error guardando', true); return; }
      const meta = APP_STATUS_META[status] || { label: status };
      showToast(`Movida a ${meta.label}`);
      await loadApplications(false);
      await loadJobs();
    }

    async function quickUpdateStatus(appId, status, reason = null) {
      const payload = { status };
      if (status === 'applied') payload.applied_at = todayIso();
      if (status === 'contacted') payload.contacted_at = todayIso();
      if (status === 'interview') payload.interview_at = todayIso();
      if (reason !== null) payload.reason = reason;
      const res = await fetch(`/api/applications/${appId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!res.ok) { showToast('Error actualizando estado', true); return; }
      const meta = APP_STATUS_META[status] || { label: status };
      showToast(`Estado: ${meta.label}`);
      await loadApplications(true);
    }

    function openReasonModal(title, onConfirm) {
      document.getElementById('reasonModalTitle').textContent = title;
      document.getElementById('r_text').value = '';
      state.pendingReasonAction = onConfirm;
      document.getElementById('reasonModal').classList.add('open');
      setTimeout(() => document.getElementById('r_text').focus(), 20);
    }

    function closeReasonModal() {
      state.pendingReasonAction = null;
      document.getElementById('reasonModal').classList.remove('open');
    }

    async function importSeededJobs() {
      const res = await fetch('/api/applications/import-jobs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ include_seeded: true }),
      });
      const data = await res.json();
      if (!res.ok) { showToast(data.error || 'Error importando', true); return; }
      showToast(`Importadas ${data.imported || 0} ofertas.`);
      await loadApplications(true);
    }

    function todayIso() {
      return new Date().toISOString().slice(0, 10);
    }

    function openAppModal(app = {}) {
      document.getElementById('appModalTitle').textContent = app.id ? 'Editar postulación' : 'Nueva postulación';
      document.getElementById('m_id').value = app.id || '';
      document.getElementById('m_slug').value = app.job_slug || '';
      document.getElementById('m_title').value = app.title || '';
      document.getElementById('m_company').value = app.company || '';
      document.getElementById('m_source').value = app.source || 'linkedin';
      document.getElementById('m_status').value = app.status || 'to_apply';
      document.getElementById('m_url').value = app.url || '';
      document.getElementById('m_reason').value = app.reason || '';
      document.getElementById('m_applied_at').value = app.applied_at || '';
      document.getElementById('m_contacted_at').value = app.contacted_at || '';
      document.getElementById('m_interview_at').value = app.interview_at || '';
      document.getElementById('m_location').value = app.location || '';
      document.getElementById('m_budget').value = app.budget && app.budget !== 'No especificado' ? app.budget : '';
      document.getElementById('m_notes').value = app.notes || '';
      document.getElementById('appModal').classList.add('open');
    }

    function closeAppModal() {
      document.getElementById('appModal').classList.remove('open');
    }

    function renderApplications() {
      const c = state.appCounts || {};
      const kpis = [
        { key: '', label: 'Todos', val: c.total || 0 },
        { key: 'to_apply', label: 'Por aplicar', val: c.to_apply || 0 },
        { key: 'applied', label: 'Aplicado', val: c.applied || 0 },
        { key: 'contacted', label: 'Contacto', val: c.contacted || 0 },
        { key: 'interview', label: 'Entrevista', val: c.interview || 0 },
        { key: 'offer', label: 'Oferta', val: c.offer || 0 },
        { key: 'skipped', label: 'Descartado', val: c.skipped || 0 },
        { key: 'rejected', label: 'Rechazado', val: c.rejected || 0 },
      ].map(k => `
        <div class="kpi ${state.appsFilterStatus === k.key ? 'active' : ''}" data-kpi="${k.key}">
          <span class="num">${k.val}</span>
          <span class="lbl">${k.label}</span>
        </div>
      `).join('');

      const srcOptions = ['<option value="">Todas las fuentes</option>']
        .concat(state.sources.map(s => `<option value="${s.id}" ${state.appsFilterSource === s.id ? 'selected' : ''}>${escapeHtml(s.display_name)}</option>`))
        .concat([`<option value="manual" ${state.appsFilterSource === 'manual' ? 'selected' : ''}>Manual</option>`])
        .join('');

      const importBar = state.untrackedSeeded > 0 ? `
        <div class="import-bar">
          <span>Hay <strong>${state.untrackedSeeded}</strong> resultados iniciales (<code>seeded</code>) sin revisar en Actividad.</span>
          <button id="btnImportSeeded" class="sm">Traer a Postulaciones</button>
        </div>
      ` : '';

      const cards = state.applications.map(a => {
        const meta = APP_STATUS_META[a.status] || { label: a.status, cls: '' };
        const href = safeUrl(a.url);
        const titleHtml = href
          ? `<a href="${href}" target="_blank" rel="noopener">${escapeHtml(a.title)}</a>`
          : escapeHtml(a.title);
        const metaParts = [
          `<span class="badge">${escapeHtml(a.source)}</span>`,
          a.company ? `<span>${escapeHtml(a.company)}</span>` : '',
          a.modality ? `<span>${escapeHtml(a.modality)}</span>` : '',
          a.location ? `<span>${escapeHtml(a.location)}</span>` : '',
          (a.budget && a.budget !== 'No especificado') ? `<span><strong>${escapeHtml(a.budget)}</strong></span>` : '',
        ].filter(Boolean).join('');

        const kwTags = a.matched_keywords
          ? a.matched_keywords.split(',').map(k => k.trim()).filter(Boolean)
              .map(k => `<span class="kw-tag">${escapeHtml(k)}</span>`).join(' ')
          : '';

        const dates = [
          a.applied_at ? `Aplicado: ${escapeHtml(a.applied_at)}` : '',
          a.contacted_at ? `Contacto: ${escapeHtml(a.contacted_at)}` : '',
          a.interview_at ? `Entrevista: ${escapeHtml(a.interview_at)}` : '',
          (!a.applied_at && !a.contacted_at && !a.interview_at && a.posted_date) ? escapeHtml(a.posted_date) : '',
        ].filter(Boolean).join(' · ');

        let stepBtns = '';
        if (a.status === 'to_apply') {
          stepBtns = `
            <button class="sm primary app-step" data-next="applied">Aplicado</button>
            <button class="sm danger app-reason-btn" data-next="skipped">Descartar</button>`;
        } else if (a.status === 'applied') {
          stepBtns = `
            <button class="sm primary app-step" data-next="contacted">Contacto</button>
            <button class="sm danger app-reason-btn" data-next="rejected">Rechazado</button>`;
        } else if (a.status === 'contacted') {
          stepBtns = `
            <button class="sm primary app-step" data-next="interview">Entrevista</button>
            <button class="sm danger app-reason-btn" data-next="rejected">Rechazado</button>`;
        } else if (a.status === 'interview') {
          stepBtns = `
            <button class="sm primary app-step" data-next="offer">Oferta</button>
            <button class="sm danger app-reason-btn" data-next="rejected">Rechazado</button>`;
        } else if (a.status === 'skipped' || a.status === 'rejected') {
          stepBtns = `<button class="sm app-step" data-next="to_apply">Reabrir</button>`;
        }

        return `
          <div class="app-card" data-app-id="${a.id}">
            <div class="app-card-head">
              <div style="flex:1;min-width:220px;">
                <div class="app-card-title">${titleHtml}</div>
                <div class="app-meta">${metaParts}</div>
                ${kwTags ? `<div style="margin-top:6px;display:flex;flex-wrap:wrap;gap:4px;">${kwTags}</div>` : ''}
              </div>
              <span class="badge ${meta.cls}">${escapeHtml(meta.label)}</span>
            </div>
            ${a.reason ? `<div style="font-size:0.83rem;margin-top:8px;"><strong>Motivo:</strong> ${escapeHtml(a.reason)}</div>` : ''}
            ${a.notes ? `<div style="font-size:0.82rem;color:var(--muted);margin-top:6px;white-space:pre-wrap;">${escapeHtml(a.notes)}</div>` : ''}
            <div class="app-footer">
              <div class="quick-actions">${stepBtns}</div>
              <div class="quick-actions">
                ${dates ? `<span style="font-size:0.75rem;color:var(--muted);margin-right:6px;">${dates}</span>` : ''}
                <button class="sm app-edit">Editar</button>
                <button class="sm danger app-del" title="Eliminar">×</button>
              </div>
            </div>
          </div>
        `;
      }).join('') || `<div class="empty-state">No hay postulaciones para este filtro.</div>`;

      const hadSearchFocus = document.activeElement && document.activeElement.id === 'appsSearch';
      const selStart = hadSearchFocus ? document.activeElement.selectionStart : null;
      const selEnd = hadSearchFocus ? document.activeElement.selectionEnd : null;

      document.getElementById('mainContent').innerHTML = `
        <div class="card">
          <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin-bottom:14px;">
            <h2 style="margin:0;">Postulaciones</h2>
            <div class="actions">
              <button id="btnRefreshApps" class="sm">Actualizar</button>
              <button id="btnNewApp" class="primary sm">+ Nueva</button>
            </div>
          </div>
          ${importBar}
          <div class="kpi-grid">${kpis}</div>
          <div class="toolbar">
            <input id="appsSearch" type="text" value="${escapeHtml(state.appsFilterQuery)}" placeholder="Buscar por puesto, empresa, keyword, ubicación o motivo..." />
            <select id="appsSource">${srcOptions}</select>
          </div>
          <div>${cards}</div>
        </div>
      `;

      const searchEl = document.getElementById('appsSearch');
      if (hadSearchFocus && searchEl) {
        searchEl.focus();
        if (selStart !== null && selEnd !== null) {
          searchEl.setSelectionRange(selStart, selEnd);
        }
      }

      const btnImport = document.getElementById('btnImportSeeded');
      if (btnImport) btnImport.onclick = importSeededJobs;
      document.getElementById('btnRefreshApps').onclick = () => loadApplications(true);
      document.getElementById('btnNewApp').onclick = () => openAppModal({ status: 'to_apply', source: 'linkedin' });
      document.querySelectorAll('[data-kpi]').forEach(el => {
        el.onclick = () => {
          state.appsFilterStatus = el.dataset.kpi;
          loadApplications(true);
        };
      });
      document.getElementById('appsSource').onchange = e => {
        state.appsFilterSource = e.target.value;
        loadApplications(true);
      };
      searchEl.oninput = () => {
        clearTimeout(renderApplications._dt);
        renderApplications._dt = setTimeout(() => {
          state.appsFilterQuery = searchEl.value.trim();
          loadApplications(true);
        }, 250);
      };
      searchEl.onkeydown = e => {
        if (e.key === 'Enter') {
          clearTimeout(renderApplications._dt);
          state.appsFilterQuery = searchEl.value.trim();
          loadApplications(true);
        }
      };

      document.querySelectorAll('.app-card').forEach(card => {
        const id = Number(card.dataset.appId);
        const app = state.applications.find(x => x.id === id);
        if (!app) return;
        card.querySelectorAll('.app-step').forEach(btn => {
          btn.onclick = () => quickUpdateStatus(id, btn.dataset.next);
        });
        card.querySelectorAll('.app-reason-btn').forEach(btn => {
          btn.onclick = () => {
            const nextStatus = btn.dataset.next;
            const label = nextStatus === 'skipped' ? 'Descartar oferta' : 'Marcar como rechazado';
            openReasonModal(label, async (reason) => {
              await quickUpdateStatus(id, nextStatus, reason);
            });
          };
        });
        card.querySelector('.app-edit').onclick = () => openAppModal(app);
        card.querySelector('.app-del').onclick = async () => {
          if (!confirm(`¿Eliminar "${app.title}"?`)) return;
          const res = await fetch(`/api/applications/${id}`, { method: 'DELETE' });
          if (!res.ok) { showToast('Error al eliminar', true); return; }
          showToast('Eliminada.');
          await loadApplications(true);
        };
      });
    }

    document.querySelectorAll('#reasonChips .chip').forEach(chip => {
      chip.onclick = () => {
        document.getElementById('r_text').value = chip.dataset.reason;
      };
    });
    document.getElementById('r_cancel').onclick = closeReasonModal;
    document.getElementById('reasonModal').onclick = e => {
      if (e.target.id === 'reasonModal') closeReasonModal();
    };
    document.getElementById('r_confirm').onclick = async () => {
      const fn = state.pendingReasonAction;
      const reason = document.getElementById('r_text').value.trim();
      closeReasonModal();
      if (fn) await fn(reason);
    };

    document.getElementById('m_status').addEventListener('change', e => {
      const st = e.target.value;
      if (st === 'applied' && !document.getElementById('m_applied_at').value) {
        document.getElementById('m_applied_at').value = todayIso();
      } else if (st === 'contacted' && !document.getElementById('m_contacted_at').value) {
        document.getElementById('m_contacted_at').value = todayIso();
      } else if (st === 'interview' && !document.getElementById('m_interview_at').value) {
        document.getElementById('m_interview_at').value = todayIso();
      }
    });

    document.getElementById('m_cancel').onclick = closeAppModal;
    document.getElementById('appModal').onclick = e => {
      if (e.target.id === 'appModal') closeAppModal();
    };

    document.getElementById('m_save').onclick = async () => {
      const id = document.getElementById('m_id').value;
      const body = {
        job_slug: document.getElementById('m_slug').value || null,
        title: document.getElementById('m_title').value.trim(),
        company: document.getElementById('m_company').value.trim(),
        source: document.getElementById('m_source').value,
        status: document.getElementById('m_status').value,
        url: document.getElementById('m_url').value.trim(),
        reason: document.getElementById('m_reason').value.trim(),
        applied_at: document.getElementById('m_applied_at').value,
        contacted_at: document.getElementById('m_contacted_at').value,
        interview_at: document.getElementById('m_interview_at').value,
        location: document.getElementById('m_location').value.trim(),
        budget: document.getElementById('m_budget').value.trim(),
        notes: document.getElementById('m_notes').value.trim(),
      };
      if (!body.title) { showToast('El título es obligatorio', true); return; }
      const url = id ? `/api/applications/${id}` : '/api/applications';
      const method = id ? 'PUT' : 'POST';
      const res = await fetch(url, {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (!res.ok) { showToast(data.error || 'Error guardando registro', true); return; }
      closeAppModal();
      showToast('Guardado.');
      await loadApplications(false);
      if (state.activeTab === '__apps__') renderApplications();
      if (state.activeTab === '__activity__') await loadJobs();
    };

    document.getElementById('pollInterval').addEventListener('input', markDirty);

    document.getElementById('navApps').onclick = () => {
      state.activeTab = '__apps__';
      updateHeaderControls();
      renderNav();
      renderMain();
    };

    document.getElementById('navActivity').onclick = () => {
      state.activeTab = '__activity__';
      updateHeaderControls();
      renderNav();
      renderMain();
    };

    document.getElementById('navOllama').onclick = () => {
      state.activeTab = '__ollama__';
      updateHeaderControls();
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
      showToast('Configuración guardada.');
      await loadConfig();
    };

    document.getElementById('btnReset').onclick = async () => {
      if (!confirm('¿Restaurar configuración desde config.yaml?')) return;
      const res = await fetch('/api/config/reset', { method: 'POST' });
      if (!res.ok) { showToast('Error restaurando', true); return; }
      showToast('Configuración restaurada.');
      await loadConfig();
    };

    const PHASE_LABELS = {
      idle: 'En espera',
      starting: 'Iniciando ciclo',
      fetching: 'Buscando ofertas',
      filtering: 'Filtrando ofertas',
      linkedin_detail: 'Leyendo detalle en LinkedIn',
      llm: 'Evaluando con IA (Ollama)',
      email: 'Revisando Gmail',
    };
    let statusTimer = null;
    let lastStatusKey = '';
    let wasRunning = false;

    function renderRunStatus(st) {
      const bar = document.getElementById('runStatusBar');
      const dot = document.getElementById('statusDot');
      const phaseEl = document.getElementById('statusPhase');
      const detailEl = document.getElementById('statusDetail');
      const metricsEl = document.getElementById('statusMetrics');
      const track = document.getElementById('progressTrack');
      const fill = document.getElementById('progressFill');
      const btn = document.getElementById('btnRunNow');

      const running = Boolean(st && st.running);
      btn.disabled = running;
      btn.textContent = running ? 'Ejecutando…' : 'Ejecutar';
      btn.title = running ? 'Hay un análisis en ejecución' : 'Ejecuta un ciclo ahora';

      if (running) {
        bar.classList.remove('hidden');
        dot.classList.add('running');
        phaseEl.textContent = PHASE_LABELS[st.phase] || 'Ejecutando';
        const parts = [];
        if (st.current_search) parts.push(st.current_search);
        if (st.current_job) parts.push(st.current_job);
        detailEl.textContent = parts.join(' · ');
        detailEl.title = detailEl.textContent;

        const done = Number(st.searches_done || 0);
        const total = Number(st.searches_total || 0);
        const fetched = Number(st.jobs_fetched || 0);
        const filtered = Number(st.jobs_filtered || 0);
        const notified = Number(st.jobs_notified || 0);
        const seeded = Number(st.jobs_seeded || 0);
        const elapsed = Number(st.elapsed_seconds || 0);
        const mParts = [];
        if (total > 0) mParts.push(`${done}/${total} búsquedas`);
        if (st.jobs_total_in_search > 0 && st.jobs_processed > 0) {
          mParts.push(`oferta ${st.jobs_processed}/${st.jobs_total_in_search}`);
        }
        mParts.push(`${fetched} vistas`);
        mParts.push(`${filtered} filtradas`);
        mParts.push(`${notified} notificadas`);
        if (seeded > 0) mParts.push(`${seeded} seed`);
        mParts.push(`${elapsed}s`);
        metricsEl.textContent = mParts.join(' · ');

        let pct = 0;
        if (total > 0) {
          const inSearchFrac = (st.jobs_total_in_search > 0 && st.jobs_processed > 0)
            ? Math.min(1, st.jobs_processed / st.jobs_total_in_search)
            : 0;
          pct = Math.min(100, Math.round(((done + inSearchFrac) / total) * 100));
        }
        track.classList.remove('hidden');
        fill.style.width = `${Math.max(4, pct)}%`;
      } else if (st && st.last_summary) {
        bar.classList.remove('hidden');
        dot.classList.remove('running');
        phaseEl.textContent = 'Último ciclo';
        detailEl.textContent = st.last_summary;
        detailEl.title = st.last_summary;
        metricsEl.textContent = st.finished_at
          ? st.finished_at.slice(11, 19) + ' UTC'
          : '';
        track.classList.add('hidden');
      } else {
        bar.classList.add('hidden');
      }
    }

    async function pollRunStatus() {
      if (statusTimer) { clearTimeout(statusTimer); statusTimer = null; }
      let nextDelay = 5000;
      if (!document.hidden) {
        try {
          const res = await fetch('/api/status');
          if (res.ok) {
            const data = await res.json();
            const st = data.status || {};
            renderRunStatus(st);
            const running = Boolean(st.running);
            nextDelay = running ? 1500 : 5000;
            const countersKey = `${st.jobs_fetched || 0}|${st.jobs_filtered || 0}|${st.jobs_notified || 0}|${st.jobs_seeded || 0}`;
            const finishedNow = wasRunning && !running;
            const changedWhileRunning = running && countersKey !== lastStatusKey;
            if (finishedNow || changedWhileRunning) {
              if (state.activeTab === '__activity__') loadJobs();
              if (state.activeTab === '__apps__') loadApplications(true);
            }
            if (finishedNow) {
              loadConfig().catch(() => {});
            }
            lastStatusKey = countersKey;
            wasRunning = running;
          }
        } catch (_err) {
          nextDelay = 5000;
        }
      }
      statusTimer = setTimeout(pollRunStatus, nextDelay);
    }

    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) pollRunStatus();
    });

    document.getElementById('btnRunNow').onclick = async () => {
      const btn = document.getElementById('btnRunNow');
      if (btn.disabled) return;
      btn.disabled = true;
      btn.textContent = 'Ejecutando…';
      try {
        const res = await fetch('/api/run-now', { method: 'POST' });
        const data = await res.json().catch(() => ({}));
        if (res.status === 409) {
          showToast(data.error || 'Ya hay una ejecución en curso.', true);
          if (data.status) renderRunStatus(data.status);
          pollRunStatus();
          return;
        }
        if (!res.ok) {
          btn.disabled = false;
          btn.textContent = 'Ejecutar';
          showToast(data.error || 'No se pudo ejecutar', true);
          return;
        }
        showToast('Búsqueda iniciada...');
        setTimeout(pollRunStatus, 400);
      } catch (_err) {
        btn.disabled = false;
        btn.textContent = 'Ejecutar';
        showToast('Error de red al iniciar.', true);
      }
    };

    loadConfig()
      .catch(err => showToast(err.message, true))
      .finally(() => pollRunStatus());
  </script>
</body>
</html>
"""
