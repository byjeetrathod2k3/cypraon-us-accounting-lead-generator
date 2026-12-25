(() => {
  const root = document.getElementById("view-root");
  const breadcrumbsEl = document.getElementById("breadcrumbs");
  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("sidebar-backdrop");
  let pollTimer = null;

  // ---------- Theme ----------
  function applyTheme(dark) {
    document.documentElement.classList.toggle("dark", dark);
    const label = document.getElementById("theme-label");
    const icon = document.getElementById("theme-icon");
    if (label) label.textContent = dark ? "Light Mode" : "Dark Mode";
    if (icon) icon.setAttribute("data-lucide", dark ? "sun" : "moon");
    if (window.lucide) window.lucide.createIcons();
  }

  const savedTheme = localStorage.getItem("leadgen_theme") === "dark";
  applyTheme(savedTheme);

  document.getElementById("theme-toggle").addEventListener("click", () => {
    const next = !document.documentElement.classList.contains("dark");
    localStorage.setItem("leadgen_theme", next ? "dark" : "light");
    applyTheme(next);
  });

  document.getElementById("reload-btn").addEventListener("click", () => route());

  // ---------- Mobile Sidebar ----------
  function setSidebar(open) {
    sidebar.classList.toggle("-translate-x-full", !open);
    sidebar.classList.toggle("translate-x-0", open);
    backdrop.classList.toggle("hidden", !open);
  }
  document.getElementById("sidebar-open").addEventListener("click", () => setSidebar(true));
  document.getElementById("sidebar-close").addEventListener("click", () => setSidebar(false));
  backdrop.addEventListener("click", () => setSidebar(false));

  // ---------- Helpers ----------
  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function badgeTone(val) {
    const v = String(val || "").trim().toLowerCase();
    if (["complete", "completed", "ok", "healthy", "yes"].includes(v)) {
      return "border-emerald-200 dark:border-emerald-800/80 bg-emerald-50 dark:bg-emerald-950/50 text-emerald-800 dark:text-emerald-300";
    }
    if (["partial", "running", "pending"].includes(v)) {
      return "border-amber-200 dark:border-amber-800/80 bg-amber-50 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300";
    }
    if (["failed", "website unreachable", "profile failed", "error"].includes(v)) {
      return "border-red-200 dark:border-red-800/80 bg-red-50 dark:bg-red-950/50 text-red-800 dark:text-red-300";
    }
    return "border-slate-200 dark:border-slate-700 bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300";
  }

  function badge(val) {
    const text = String(val || "Unknown");
    return `<span class="inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap ${badgeTone(text)}">${esc(text)}</span>`;
  }

  function metricCard(label, value, hint, href, tone = "default") {
    const tones = {
      default: "text-slate-900 dark:text-slate-50",
      teal: "text-[#0F766E] dark:text-teal-400",
      amber: "text-amber-700 dark:text-amber-400",
      red: "text-red-700 dark:text-red-400",
    };
    const inner = `
      <div class="vx-card p-3.5 hover:border-slate-300 dark:hover:border-slate-700 transition-colors">
        <div class="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">${esc(label)}</div>
        <div class="text-[24px] font-semibold tracking-tight leading-tight mt-1 tabular-nums ${tones[tone]}">${esc(value)}</div>
        ${hint ? `<div class="text-[11px] text-slate-500 dark:text-slate-400 mt-1 truncate">${esc(hint)}</div>` : ""}
      </div>`;
    return href ? `<a href="${esc(href)}" data-link class="block focus:outline-none">${inner}</a>` : inner;
  }

  function pageHeader(title, subtitle, actionsHtml = "") {
    return `
      <div class="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[#E2E8F0] dark:border-slate-800 mb-5">
        <div class="min-w-0">
          <h1 class="vx-page-title text-slate-900 dark:text-slate-50">${esc(title)}</h1>
          ${subtitle ? `<p class="vx-page-subtitle text-slate-500 dark:text-slate-400">${esc(subtitle)}</p>` : ""}
        </div>
        ${actionsHtml ? `<div class="flex flex-wrap items-center gap-2">${actionsHtml}</div>` : ""}
      </div>`;
  }

  function formatBytes(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function scoreBar(score) {
    const pct = Math.max(0, Math.min(100, Number(score) || 0));
    const fill = pct >= 80 ? "bg-[#0F766E]" : pct >= 50 ? "bg-[#102B3F] dark:bg-sky-500" : "bg-amber-500";
    return `
      <div class="flex items-center gap-2">
        <div class="w-16 h-1.5 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100" aria-label="Completeness ${pct}%">
          <div class="h-full rounded-full ${fill}" style="width:${pct}%"></div>
        </div>
        <span class="tabular-nums font-medium text-xs">${pct}%</span>
      </div>`;
  }

  function coverageRow(label, count, total, colorClass = "bg-[#102B3F] dark:bg-[#0F766E]") {
    const pct = total > 0 ? Math.round((count / total) * 100) : 0;
    return `
      <div class="space-y-1">
        <div class="flex items-center justify-between text-xs">
          <span class="font-medium text-slate-700 dark:text-slate-300">${esc(label)}</span>
          <span class="tabular-nums text-slate-500 dark:text-slate-400">${esc(count)} / ${esc(total)} (${pct}%)</span>
        </div>
        <div class="h-1.5 w-full rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100">
          <div class="h-full rounded-full ${colorClass} transition-all duration-300" style="width:${pct}%"></div>
        </div>
      </div>`;
  }

  function emptyGraphic(kind, message) {
    const icons = {
      leads: `<svg aria-hidden="true" viewBox="0 0 64 64" class="h-12 w-12 mx-auto mb-2.5 text-slate-300 dark:text-slate-700" fill="none">
        <rect x="10" y="10" width="32" height="42" rx="4" stroke="currentColor" stroke-width="2"/>
        <path d="M18 22h16M18 30h12M18 38h8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
        <circle cx="44" cy="42" r="10" fill="var(--bg)" stroke="#0F766E" stroke-width="2"/>
        <path d="M51 49l6 6" stroke="#102B3F" class="dark:stroke-teal-400" stroke-width="2.5" stroke-linecap="round"/>
      </svg>`,
      exports: `<svg aria-hidden="true" viewBox="0 0 64 64" class="h-12 w-12 mx-auto mb-2.5 text-slate-300 dark:text-slate-700" fill="none">
        <rect x="12" y="10" width="40" height="44" rx="4" stroke="currentColor" stroke-width="2"/>
        <path d="M20 22h24M20 30h24M20 38h14" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
        <circle cx="46" cy="44" r="9" fill="var(--bg)" stroke="#0F766E" stroke-width="2"/>
        <path d="M46 40v8m0 0l-3-3m3 3l3-3" stroke="#0F766E" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
      </svg>`,
      errors: `<svg aria-hidden="true" viewBox="0 0 64 64" class="h-12 w-12 mx-auto mb-2.5 text-slate-300 dark:text-slate-700" fill="none">
        <circle cx="32" cy="32" r="20" stroke="#0F766E" stroke-width="2"/>
        <path d="M23 32l6 6 12-12" stroke="#0F766E" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>
      </svg>`,
    };
    return `<div class="py-6 text-center">${icons[kind] || icons.leads}<p class="text-xs text-slate-500 dark:text-slate-400">${esc(message)}</p></div>`;
  }

  async function api(url, opts) {
    const res = await fetch(url, opts);
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      try { const j = await res.json(); msg = j.detail || msg; } catch {}
      throw new Error(msg);
    }
    return res.json();
  }

  // ---------- Navigation ----------
  function navigate(path) {
    if (window.location.pathname + window.location.search !== path) {
      history.pushState({}, "", path);
    }
    setSidebar(false);
    route();
  }

  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[data-link]");
    if (!a) return;
    const href = a.getAttribute("href");
    if (!href || href.startsWith("http")) return;
    e.preventDefault();
    navigate(href);
  });

  document.getElementById("global-search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const q = document.getElementById("global-search-input").value.trim();
    navigate(q ? `/leads?q=${encodeURIComponent(q)}` : "/leads");
  });

  window.addEventListener("popstate", () => route());

  function updateNavAndBreadcrumbs(path) {
    document.querySelectorAll(".nav-item").forEach((el) => {
      const target = el.getAttribute("data-nav");
      const active = target === "/" ? path === "/" : path.startsWith(target);
      el.className = `nav-item flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] font-medium transition-colors ${
        active
          ? "bg-[#102B3F] text-white dark:bg-[#0F766E]"
          : "text-slate-600 dark:text-slate-300 hover:bg-[#F1F5F9] dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-white"
      }`;
      if (active) el.setAttribute("aria-current", "page");
      else el.removeAttribute("aria-current");
    });

    const labels = { runs: "Scraper Runs", leads: "Leads", exports: "Exports", errors: "Errors & Retry" };
    const segs = path === "/" ? [] : path.split("/").filter(Boolean);
    const crumbs = [`<a href="/" data-link class="font-semibold text-[#102B3F] dark:text-slate-100 hover:text-[#0F766E] transition-colors shrink-0">Cypraon LeadGen</a>`];
    if (segs.length === 0) {
      crumbs.push(`<i data-lucide="chevron-right" class="h-3.5 w-3.5 shrink-0 text-slate-400"></i><span class="font-medium text-slate-900 dark:text-slate-100">Dashboard</span>`);
    } else {
      segs.forEach((s, i) => {
        const last = i === segs.length - 1;
        const lbl = labels[s] || s;
        const href = "/" + segs.slice(0, i + 1).join("/");
        crumbs.push(`<i data-lucide="chevron-right" class="h-3.5 w-3.5 shrink-0 text-slate-400"></i>`);
        crumbs.push(last
          ? `<span class="font-medium text-slate-900 dark:text-slate-100 truncate">${esc(lbl)}</span>`
          : `<a href="${esc(href)}" data-link class="hover:text-slate-900 dark:hover:text-white transition-colors truncate">${esc(lbl)}</a>`);
      });
    }
    breadcrumbsEl.innerHTML = crumbs.join("");
  }

  // ---------- Views ----------
  async function renderDashboard() {
    const data = await api("/api/overview");
    const k = data.kpis;
    const recentRows = data.recent_leads.length
      ? data.recent_leads.map((l) => `
          <tr class="vx-tr cursor-pointer" data-lead-row="${esc(l.lead_id)}">
            <td class="px-3.5 py-2.5 font-medium text-slate-900 dark:text-slate-100">${esc(l.company_name)}</td>
            <td class="px-3.5 py-2.5 text-slate-600 dark:text-slate-300">${esc([l.city, l.state].filter(Boolean).join(", ") || l.directory_location || "-")}</td>
            <td class="px-3.5 py-2.5 text-slate-600 dark:text-slate-300 truncate max-w-[180px]">${esc(l.emails || "-")}</td>
            <td class="px-3.5 py-2.5">${scoreBar(l.completeness)}</td>
            <td class="px-3.5 py-2.5">${badge(l.collection_status)}</td>
          </tr>`).join("")
      : `<tr><td colspan="5" class="px-4 py-4">${emptyGraphic("leads", "No leads collected yet. Start a scraper run to populate your directory.")}</td></tr>`;

    const maxStateCount = data.state_breakdown.length ? Math.max(...data.state_breakdown.map((s) => s.count), 1) : 1;
    const stateRows = data.state_breakdown.length
      ? data.state_breakdown.map((s) => {
          const w = Math.round((s.count / maxStateCount) * 100);
          return `
          <div class="py-1.5 text-[13px] space-y-1">
            <div class="flex items-center justify-between">
              <span class="font-medium text-slate-700 dark:text-slate-300">${esc(s.state)}</span>
              <span class="tabular-nums font-semibold text-slate-900 dark:text-slate-100">${esc(s.count)}</span>
            </div>
            <div class="h-1 w-full rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
              <div class="h-full rounded-full bg-[#102B3F] dark:bg-[#0F766E]" style="width:${w}%"></div>
            </div>
          </div>`;
        }).join("")
      : `<div class="text-xs text-slate-500 py-4 text-center">No state data yet.</div>`;

    root.innerHTML = `
      ${pageHeader(
        "Dashboard",
        "US accounting & CPA firm lead generation overview",
        `<a href="/exports" data-link class="vx-btn-secondary">Exports</a>
         <a href="/runs" data-link class="vx-btn-primary">Run Scraper</a>`
      )}
      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5 mb-5">
        ${metricCard("Total Leads", k.total_leads, `${k.with_phone} with phone`, "/leads")}
        ${metricCard("Complete Leads", k.complete_leads, "Score >= 80%", "/leads?status=Complete", "teal")}
        ${metricCard("Emails Found", k.with_email, `${k.with_linkedin} with LinkedIn`, "/leads")}
        ${metricCard("Avg Completeness", `${k.avg_completeness}%`, `${k.error_count} logged errors`, "/errors", k.error_count > 0 ? "amber" : "default")}
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div class="lg:col-span-2 vx-table-wrap">
          <div class="px-4 py-3 border-b border-[#E2E8F0] dark:border-slate-800 flex items-center justify-between">
            <h2 class="vx-section-title">Recent Leads</h2>
            <a href="/leads" data-link class="text-xs font-medium text-[#102B3F] dark:text-teal-400 hover:underline">View all</a>
          </div>
          <table class="w-full text-left border-collapse text-[13px]">
            <thead class="vx-thead">
              <tr>
                <th class="px-3.5 py-2.5">Company</th>
                <th class="px-3.5 py-2.5">Location</th>
                <th class="px-3.5 py-2.5">Email</th>
                <th class="px-3.5 py-2.5">Score</th>
                <th class="px-3.5 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody>${recentRows}</tbody>
          </table>
        </div>

        <div class="space-y-4">
          <div class="vx-card p-4">
            <div class="flex items-center justify-between mb-3">
              <h2 class="vx-section-title">Latest Run Status</h2>
              ${badge(data.run.status)}
            </div>
            <div class="text-xs text-slate-600 dark:text-slate-400 space-y-1.5">
              <div>Started: <span class="font-medium text-slate-900 dark:text-slate-200">${esc(data.run.started_at || "-")}</span></div>
              <div>Finished: <span class="font-medium text-slate-900 dark:text-slate-200">${esc(data.run.finished_at || "-")}</span></div>
              <div>Checkpoint Leads: <span class="font-medium tabular-nums text-slate-900 dark:text-slate-200">${esc(data.run.leads_in_checkpoint)}</span></div>
            </div>
          </div>

          <div class="vx-card p-4 space-y-3">
            <h2 class="vx-section-title">Data Coverage</h2>
            ${coverageRow("Complete (>=80%)", k.complete_leads, k.total_leads, "bg-[#0F766E]")}
            ${coverageRow("Email Coverage", k.with_email, k.total_leads)}
            ${coverageRow("Phone Coverage", k.with_phone, k.total_leads)}
            ${coverageRow("LinkedIn Coverage", k.with_linkedin, k.total_leads)}
          </div>

          <div class="vx-card p-4">
            <h2 class="vx-section-title mb-2">Top States</h2>
            ${stateRows}
          </div>
        </div>
      </div>
    `;

    root.querySelectorAll("[data-lead-row]").forEach((row) => {
      row.addEventListener("click", () => navigate(`/leads/${encodeURIComponent(row.dataset.leadRow)}`));
    });
  }

  async function renderRuns() {
    const statusData = await api("/api/runs/status");
    root.innerHTML = `
      ${pageHeader("Scraper Runs", "Configure and run AccountingNearYou discovery and official website enrichment")}
      <div class="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <form id="run-form" class="lg:col-span-1 vx-card p-4 space-y-3.5">
          <h2 class="vx-section-title">Run Configuration</h2>
          <div class="grid grid-cols-2 gap-3">
            <div>
              <label class="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1" for="f-state">State (2-letter)</label>
              <input id="f-state" name="state" value="CA" maxlength="2" class="vx-input uppercase" required />
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1" for="f-max-firms">Max Firms</label>
              <input id="f-max-firms" name="max_firms" type="number" min="0" value="10" class="vx-input" />
            </div>
          </div>
          <div class="grid grid-cols-2 gap-3">
            <div>
              <label class="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1" for="f-max-pages">Max Pages</label>
              <input id="f-max-pages" name="max_pages" type="number" min="0" value="2" class="vx-input" />
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1" for="f-site-pages">Site Pages / Firm</label>
              <input id="f-site-pages" name="max_site_pages" type="number" min="1" max="20" value="6" class="vx-input" />
            </div>
          </div>
          <div>
            <label class="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1" for="f-keyword">Keyword</label>
            <input id="f-keyword" name="keyword" placeholder="e.g. tax, audit, bookkeeping" class="vx-input" />
          </div>
          <div class="grid grid-cols-2 gap-3">
            <div>
              <label class="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1" for="f-service">Service</label>
              <input id="f-service" name="service" placeholder="Optional" class="vx-input" />
            </div>
            <div>
              <label class="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1" for="f-industry">Industry</label>
              <input id="f-industry" name="industry" placeholder="Optional" class="vx-input" />
            </div>
          </div>
          <div class="flex items-center gap-4 pt-1">
            <label class="inline-flex items-center gap-2 text-xs text-slate-700 dark:text-slate-300 cursor-pointer">
              <input type="checkbox" name="cpa_only" checked class="rounded border-slate-300" />
              CPA Only
            </label>
            <label class="inline-flex items-center gap-2 text-xs text-slate-700 dark:text-slate-300 cursor-pointer">
              <input type="checkbox" name="fresh" class="rounded border-slate-300" />
              Fresh Run
            </label>
          </div>
          <div id="run-error-msg" class="hidden text-xs text-red-600 dark:text-red-400"></div>
          <div class="flex items-center gap-2 pt-2">
            <button type="submit" id="start-run-btn" class="vx-btn-primary flex-1">Start Run</button>
            <button type="button" id="quick-test-btn" class="vx-btn-secondary">Test (5)</button>
          </div>
        </form>

        <div class="lg:col-span-2 vx-card p-4 flex flex-col">
          <div class="flex items-center justify-between mb-3">
            <h2 class="vx-section-title">Live Execution &amp; Logs</h2>
            <span id="run-status-badge">${badge(statusData.status)}</span>
          </div>
          <div id="run-pipeline" class="grid grid-cols-4 gap-2 mb-3 text-[11px]"></div>
          <div id="run-counters" class="grid grid-cols-2 sm:grid-cols-4 gap-2.5 mb-3 text-xs"></div>
          <pre id="run-logs" class="flex-1 min-h-[280px] max-h-[420px] overflow-auto rounded-md bg-slate-950 text-slate-200 p-3 font-mono text-[11px] leading-relaxed"></pre>
        </div>
      </div>
    `;

    function updateRunPanel(s) {
      document.getElementById("run-status-badge").innerHTML = badge(s.status);
      const c = s.counters || {};
      const stages = [
        { label: "1. Directory", active: (c.listings_discovered || 0) > 0 || s.status === "running" },
        { label: "2. Profiles", active: (c.profiles_opened || 0) > 0 },
        { label: "3. Websites", active: (c.websites_crawled || 0) > 0 },
        { label: "4. Export", active: s.status === "completed" || (s.leads_in_checkpoint || 0) > 0 },
      ];
      document.getElementById("run-pipeline").innerHTML = stages.map((st) => `
        <div class="flex items-center gap-1.5 rounded-md border px-2 py-1.5 ${
          st.active
            ? "border-[#0F766E]/40 bg-[#0F766E]/10 text-[#0F766E] dark:text-teal-300 font-medium"
            : "border-slate-200 dark:border-slate-800 text-slate-400"
        }">
          <span class="h-1.5 w-1.5 rounded-full ${st.active ? "bg-[#0F766E]" : "bg-slate-300 dark:bg-slate-700"}"></span>
          <span class="truncate">${st.label}</span>
        </div>`).join("");
      document.getElementById("run-counters").innerHTML = `
        <div class="rounded border border-slate-200 dark:border-slate-800 p-2"><div class="text-slate-500">Discovered</div><div class="font-semibold tabular-nums mt-0.5">${c.listings_discovered || 0}</div></div>
        <div class="rounded border border-slate-200 dark:border-slate-800 p-2"><div class="text-slate-500">Profiles</div><div class="font-semibold tabular-nums mt-0.5">${c.profiles_opened || 0}</div></div>
        <div class="rounded border border-slate-200 dark:border-slate-800 p-2"><div class="text-slate-500">Sites Crawled</div><div class="font-semibold tabular-nums mt-0.5">${c.websites_crawled || 0}</div></div>
        <div class="rounded border border-slate-200 dark:border-slate-800 p-2"><div class="text-slate-500">Saved Leads</div><div class="font-semibold tabular-nums mt-0.5">${s.leads_in_checkpoint || 0}</div></div>
      `;
      const logEl = document.getElementById("run-logs");
      logEl.textContent = s.logs && s.logs.length ? s.logs.join("\n") : "No logs for current session yet. Start a run to stream live logs.";
      logEl.scrollTop = logEl.scrollHeight;
      document.getElementById("start-run-btn").disabled = s.status === "running";
      document.getElementById("quick-test-btn").disabled = s.status === "running";
    }

    updateRunPanel(statusData);
    if (statusData.status === "running") {
      pollTimer = setInterval(async () => {
        try {
          const s = await api("/api/runs/status");
          updateRunPanel(s);
          if (s.status !== "running") clearInterval(pollTimer);
        } catch {}
      }, 2000);
    }

    async function launch(testMode) {
      const form = document.getElementById("run-form");
      const errEl = document.getElementById("run-error-msg");
      errEl.classList.add("hidden");
      const fd = new FormData(form);
      const payload = {
        state: String(fd.get("state") || "CA").toUpperCase(),
        max_firms: Number(fd.get("max_firms") || 10),
        max_pages: Number(fd.get("max_pages") || 2),
        max_site_pages: Number(fd.get("max_site_pages") || 6),
        keyword: String(fd.get("keyword") || ""),
        service: String(fd.get("service") || ""),
        industry: String(fd.get("industry") || ""),
        cpa_only: form.elements.cpa_only.checked,
        fresh: form.elements.fresh.checked,
        test_mode: testMode,
      };
      try {
        const s = await api("/api/runs", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        updateRunPanel(s);
        if (pollTimer) clearInterval(pollTimer);
        pollTimer = setInterval(async () => {
          const next = await api("/api/runs/status");
          updateRunPanel(next);
          if (next.status !== "running") clearInterval(pollTimer);
        }, 2000);
      } catch (err) {
        errEl.textContent = err.message;
        errEl.classList.remove("hidden");
      }
    }

    document.getElementById("run-form").addEventListener("submit", (e) => {
      e.preventDefault();
      launch(false);
    });
    document.getElementById("quick-test-btn").addEventListener("click", () => launch(true));
  }

  async function renderLeads() {
    const params = new URLSearchParams(window.location.search);
    const q = params.get("q") || "";
    const state = params.get("state") || "";
    const status = params.get("status") || "";
    const page = Number(params.get("page") || 1);

    const data = await api(`/api/leads?q=${encodeURIComponent(q)}&state=${encodeURIComponent(state)}&status=${encodeURIComponent(status)}&page=${page}`);
    const stateOpts = [`<option value="">All States</option>`]
      .concat(data.states.map((s) => `<option value="${esc(s)}" ${s === state ? "selected" : ""}>${esc(s)}</option>`))
      .join("");

    const rows = data.items.length
      ? data.items.map((l) => `
          <tr class="vx-tr cursor-pointer" data-lead-row="${esc(l.lead_id)}">
            <td class="px-3.5 py-2.5 font-medium text-slate-900 dark:text-slate-100">${esc(l.company_name)}</td>
            <td class="px-3.5 py-2.5 text-slate-600 dark:text-slate-300">${esc([l.city, l.state].filter(Boolean).join(", ") || l.directory_location || "-")}</td>
            <td class="px-3.5 py-2.5 text-slate-600 dark:text-slate-300 truncate max-w-[160px]">${esc(l.phones || "-")}</td>
            <td class="px-3.5 py-2.5 text-slate-600 dark:text-slate-300 truncate max-w-[180px]">${esc(l.emails || "-")}</td>
            <td class="px-3.5 py-2.5">${scoreBar(l.completeness)}</td>
            <td class="px-3.5 py-2.5">${badge(l.collection_status)}</td>
          </tr>`).join("")
      : `<tr><td colspan="6" class="px-4 py-4">${emptyGraphic("leads", "No leads match the current filters.")}</td></tr>`;

    root.innerHTML = `
      ${pageHeader("Leads", `${data.total} firm records in directory`, `<a href="/exports" data-link class="vx-btn-secondary">Export Excel</a>`)}
      <form id="leads-filter-form" class="vx-card p-3 mb-4 grid grid-cols-1 sm:grid-cols-4 gap-2.5">
        <input name="q" value="${esc(q)}" placeholder="Search company, email, phone..." class="vx-input sm:col-span-2" />
        <select name="state" class="vx-input">${stateOpts}</select>
        <select name="status" class="vx-input">
          <option value="">All Statuses</option>
          <option value="Complete" ${status === "Complete" ? "selected" : ""}>Complete</option>
          <option value="Partial" ${status === "Partial" ? "selected" : ""}>Partial</option>
          <option value="Website unreachable" ${status === "Website unreachable" ? "selected" : ""}>Website unreachable</option>
          <option value="Website not crawled" ${status === "Website not crawled" ? "selected" : ""}>Website not crawled</option>
        </select>
      </form>
      <div class="vx-table-wrap">
        <table class="w-full text-left border-collapse text-[13px]">
          <thead class="vx-thead">
            <tr>
              <th class="px-3.5 py-2.5">Company</th>
              <th class="px-3.5 py-2.5">Location</th>
              <th class="px-3.5 py-2.5">Phones</th>
              <th class="px-3.5 py-2.5">Emails</th>
              <th class="px-3.5 py-2.5">Score</th>
              <th class="px-3.5 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
      <div class="flex items-center justify-between mt-3 text-xs text-slate-500">
        <span>Page ${data.page} of ${data.total_pages}</span>
        <div class="flex gap-2">
          <button type="button" id="prev-page" class="vx-btn-secondary" ${data.page <= 1 ? "disabled" : ""}>Previous</button>
          <button type="button" id="next-page" class="vx-btn-secondary" ${data.page >= data.total_pages ? "disabled" : ""}>Next</button>
        </div>
      </div>
    `;

    const form = document.getElementById("leads-filter-form");
    const applyFilters = (nextPage = 1) => {
      const fd = new FormData(form);
      const p = new URLSearchParams();
      if (fd.get("q")) p.set("q", fd.get("q"));
      if (fd.get("state")) p.set("state", fd.get("state"));
      if (fd.get("status")) p.set("status", fd.get("status"));
      if (nextPage > 1) p.set("page", String(nextPage));
      const qs = p.toString();
      navigate(qs ? `/leads?${qs}` : "/leads");
    };
    form.addEventListener("submit", (e) => { e.preventDefault(); applyFilters(1); });
    form.querySelectorAll("select").forEach((s) => s.addEventListener("change", () => applyFilters(1)));
    document.getElementById("prev-page").addEventListener("click", () => applyFilters(page - 1));
    document.getElementById("next-page").addEventListener("click", () => applyFilters(page + 1));
    root.querySelectorAll("[data-lead-row]").forEach((row) => {
      row.addEventListener("click", () => navigate(`/leads/${encodeURIComponent(row.dataset.leadRow)}`));
    });
  }

  async function renderLeadDetail(leadId) {
    const l = await api(`/api/leads/${encodeURIComponent(leadId)}`);
    const field = (label, val, isLink = false) => `
      <div>
        <div class="text-[11px] font-semibold uppercase tracking-wider text-slate-400">${esc(label)}</div>
        <div class="text-[13px] mt-0.5 text-slate-800 dark:text-slate-200 break-words">
          ${val && isLink ? `<a href="${esc(val)}" target="_blank" rel="noopener" class="text-[#102B3F] dark:text-teal-400 hover:underline">${esc(val)}</a>` : esc(val || "-")}
        </div>
      </div>`;

    root.innerHTML = `
      ${pageHeader(l.company_name, `${l.lead_id} • Completeness ${l.completeness}%`, `<a href="/leads" data-link class="vx-btn-secondary">Back to Leads</a>`)}
      <div class="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div class="lg:col-span-2 vx-card p-4 space-y-4">
          <div class="flex items-center justify-between">
            <h2 class="vx-section-title">Contact &amp; Firm Profile</h2>
            ${badge(l.collection_status)}
          </div>
          <p class="text-[13px] text-slate-600 dark:text-slate-300">${esc(l.description || "No description available.")}</p>
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2 border-t border-slate-100 dark:border-slate-800">
            ${field("Official Website", l.website, true)}
            ${field("Email Addresses", l.emails)}
            ${field("Business Phones", l.business_phones || l.phones)}
            ${field("Mobile Numbers", l.mobiles)}
            ${field("Full Address", l.full_address)}
            ${field("Service Area", l.service_area)}
            ${field("Credentials", l.credentials)}
            ${field("Services", l.services)}
          </div>
        </div>
        <div class="vx-card p-4 space-y-3">
          <h2 class="vx-section-title">Sources &amp; Audit</h2>
          ${field("LinkedIn Company", l.linkedin_company, true)}
          ${field("Directory Profile", l.directory_profile_url, true)}
          ${field("Missing Fields", l.missing_fields)}
          ${field("Error Notes", l.error_notes)}
          ${field("Date Checked", l.date_checked)}
        </div>
      </div>
    `;
  }

  async function renderExports() {
    const data = await api("/api/exports");
    const rows = data.items.length
      ? data.items.map((f) => `
          <tr class="vx-tr">
            <td class="px-3.5 py-2.5 font-medium text-slate-900 dark:text-slate-100">${esc(f.name)}</td>
            <td class="px-3.5 py-2.5 uppercase text-xs text-slate-500">${esc(f.ext)}</td>
            <td class="px-3.5 py-2.5 tabular-nums text-slate-600 dark:text-slate-300">${esc(formatBytes(f.size_bytes))}</td>
            <td class="px-3.5 py-2.5 text-slate-600 dark:text-slate-300">${esc(f.modified_at)}</td>
            <td class="px-3.5 py-2.5 text-right">
              <a href="/api/exports/download/${encodeURIComponent(f.name)}" class="vx-btn-accent-outline">Download</a>
            </td>
          </tr>`).join("")
      : `<tr><td colspan="5" class="px-4 py-4">${emptyGraphic("exports", "No export files found yet. Run the scraper to generate .xlsx and .csv files.")}</td></tr>`;

    root.innerHTML = `
      ${pageHeader("Exports", "Download generated Excel workbooks and CSV lead files")}
      <div class="vx-table-wrap">
        <table class="w-full text-left border-collapse text-[13px]">
          <thead class="vx-thead">
            <tr>
              <th class="px-3.5 py-2.5">File</th>
              <th class="px-3.5 py-2.5">Format</th>
              <th class="px-3.5 py-2.5">Size</th>
              <th class="px-3.5 py-2.5">Modified</th>
              <th class="px-3.5 py-2.5 text-right">Action</th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    `;
  }

  async function renderErrors() {
    const data = await api("/api/errors");
    const rows = data.items.length
      ? data.items.map((e) => `
          <tr class="vx-tr">
            <td class="px-3.5 py-2.5 font-medium text-slate-900 dark:text-slate-100">${esc(e.Company || "-")}</td>
            <td class="px-3.5 py-2.5 text-slate-600 dark:text-slate-300 truncate max-w-[260px]">${esc(e.URL || "-")}</td>
            <td class="px-3.5 py-2.5">${badge(e["Error Category"] || "error")}</td>
            <td class="px-3.5 py-2.5 tabular-nums">${esc(e["HTTP Status"] || "-")}</td>
            <td class="px-3.5 py-2.5">${badge(e["Retry Eligible"] || "No")}</td>
            <td class="px-3.5 py-2.5 text-xs text-slate-500">${esc(e.Timestamp || "-")}</td>
          </tr>`).join("")
      : `<tr><td colspan="6" class="px-4 py-4">${emptyGraphic("errors", "No errors recorded.")}</td></tr>`;

    root.innerHTML = `
      ${pageHeader("Errors & Retry", `${data.total} recorded fetch or crawl errors`)}
      <div class="vx-table-wrap">
        <table class="w-full text-left border-collapse text-[13px]">
          <thead class="vx-thead">
            <tr>
              <th class="px-3.5 py-2.5">Company</th>
              <th class="px-3.5 py-2.5">URL</th>
              <th class="px-3.5 py-2.5">Category</th>
              <th class="px-3.5 py-2.5">Status</th>
              <th class="px-3.5 py-2.5">Retry Eligible</th>
              <th class="px-3.5 py-2.5">Timestamp</th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    `;
  }

  // ---------- Router ----------
  async function route() {
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
    const path = window.location.pathname;
    updateNavAndBreadcrumbs(path);

    try {
      if (path === "/") await renderDashboard();
      else if (path === "/runs") await renderRuns();
      else if (path === "/leads") await renderLeads();
      else if (path.startsWith("/leads/")) await renderLeadDetail(decodeURIComponent(path.slice(7)));
      else if (path === "/exports") await renderExports();
      else if (path === "/errors") await renderErrors();
      else {
        root.innerHTML = `<div class="vx-card p-8 text-center"><h2 class="vx-section-title mb-2">Page Not Found</h2><a href="/" data-link class="vx-btn-primary">Return to Dashboard</a></div>`;
      }
    } catch (err) {
      root.innerHTML = `<div class="vx-card p-6 text-sm text-red-600 dark:text-red-400">Error loading view: ${esc(err.message)}</div>`;
    }
    if (window.lucide) window.lucide.createIcons();
  }

  route();
})();
