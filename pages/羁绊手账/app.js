(() => {
  const PLUGIN_NAME = "astrbot_plugin_bond_journal";
  const state = {
    overview: null,
    selected: null,
    stages: [],
    secrets: [],
    config: {},
  };

  const $ = (id) => document.getElementById(id);

  function safeStorageGet(key, fallback) {
    try {
      return window.localStorage ? window.localStorage.getItem(key) || fallback : fallback;
    } catch (_) {
      return fallback;
    }
  }

  function safeStorageSet(key, val) {
    try {
      if (window.localStorage) window.localStorage.setItem(key, val);
    } catch (_) {}
  }

  function getBridge() {
    return window.AstrBotPluginPage || null;
  }

  async function waitForBridge(timeoutMs = 2500) {
    const start = Date.now();
    while (Date.now() - start < timeoutMs) {
      const b = getBridge();
      if (b && typeof b.ready === "function") {
        try { await b.ready(); } catch (_) {}
        return b;
      }
      await new Promise((r) => setTimeout(r, 40));
    }
    return getBridge();
  }

  function toast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add("hidden"), 2600);
  }

  function unwrapResponse(json) {
    if (json && typeof json === "object" && "ok" in json) {
      if (!json.ok) throw new Error(json.error || "请求失败");
      return json.data;
    }
    return json;
  }

  async function apiGet(endpoint, params = {}) {
    const clean = endpoint.replace(/^\/+/, "");
    const bridge = getBridge();
    if (bridge && typeof bridge.apiGet === "function") {
      const res = await bridge.apiGet(clean, params);
      return unwrapResponse(res);
    }
    const qs = new URLSearchParams(params).toString();
    const url = `/api/${PLUGIN_NAME}/${clean}${qs ? "?" + qs : ""}`;
    const res = await fetch(url, { credentials: "same-origin" });
    return unwrapResponse(await res.json());
  }

  async function apiPost(endpoint, body = {}) {
    const clean = endpoint.replace(/^\/+/, "");
    const bridge = getBridge();
    if (bridge && typeof bridge.apiPost === "function") {
      const res = await bridge.apiPost(clean, body);
      return unwrapResponse(res);
    }
    const res = await fetch(`/api/${PLUGIN_NAME}/${clean}`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    return unwrapResponse(await res.json());
  }

  function esc(s) {
    return String(s ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  // Theme & accent controls
  function applyTheme(theme, accent) {
    document.documentElement.dataset.theme = theme;
    document.documentElement.dataset.accent = accent;
    $("themeToggle").textContent = theme === "dark" ? "☀ 日间模式" : "☾ 夜间模式";
    safeStorageSet("bj_theme", theme);
    safeStorageSet("bj_accent", accent);
    refreshPreview();
  }

  async function refreshPreview() {
    const frame = $("cardPreviewFrame");
    if (!frame) return;
    const theme = document.documentElement.dataset.theme || "light";
    const accent = document.documentElement.dataset.accent || "sage";
    const params = { theme, accent };
    if (state.selected) {
      params.role_key = state.selected.role_key;
      params.user_id = state.selected.user_id;
    }
    try {
      const data = await apiGet("preview_card", params);
      if (data && data.html) frame.srcdoc = data.html;
    } catch (_) {}
  }

  function renderRadarSvg(intimacy, trust, familiarity) {
    const cx = 95, cy = 88, r = 56;
    const angles = [-90, 30, 150];
    const vals = [intimacy, trust, familiarity].map((v) => Math.max(0.1, Math.min(1, (Number(v) || 0) / 100)));
    const pt = (a, rad) => [cx + rad * Math.cos((a * Math.PI) / 180), cy + rad * Math.sin((a * Math.PI) / 180)];
    const rings = [0.33, 0.66, 1].map((f) =>
      `<polygon points="${angles.map((a) => pt(a, r * f).map((n) => n.toFixed(1)).join(",")).join(" ")}" fill="none" stroke="var(--border)" stroke-width="1"/>`
    ).join("");
    const poly = angles.map((a, i) => pt(a, r * vals[i]).map((n) => n.toFixed(1)).join(",")).join(" ");
    return `<svg viewBox="0 0 190 170" width="180" height="160">
      ${rings}
      <polygon points="${poly}" fill="var(--accent)" fill-opacity="0.24" stroke="var(--accent)" stroke-width="2"/>
      <text x="95" y="16" text-anchor="middle" font-size="11" fill="var(--muted)">亲密 ${Math.round(intimacy)}</text>
      <text x="155" y="142" text-anchor="middle" font-size="11" fill="var(--muted)">信任 ${Math.round(trust)}</text>
      <text x="35" y="142" text-anchor="middle" font-size="11" fill="var(--muted)">熟悉 ${Math.round(familiarity)}</text>
    </svg>`;
  }

  function renderTrendSvg(trend) {
    if (!trend || !trend.length) return `<div class="muted small" style="padding:48px 0;">暂无趋势数据</div>`;
    const vals = trend.map((t) => Number(t.affinity) || 0);
    const min = Math.min(...vals), max = Math.max(...vals);
    const span = Math.max(1, max - min);
    const w = 260, h = 130, pad = 12;
    const pts = vals.map((v, i) => {
      const x = vals.length > 1 ? pad + ((w - 2 * pad) * i) / (vals.length - 1) : w / 2;
      const y = h - pad - ((v - min) / span) * (h - 2 * pad);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    return `<svg viewBox="0 0 ${w} ${h}" width="100%" height="130">
      <polyline points="${pts.join(" ")}" fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>`;
  }

  async function loadOverview() {
    const params = {};
    if ($("scopeFilter").value) params.scope = $("scopeFilter").value;
    if ($("searchInput").value.trim()) params.search = $("searchInput").value.trim();
    const data = await apiGet("overview", params);
    state.overview = data;
    state.stages = data.stages || [];
    state.secrets = data.secrets || [];
    state.config = data.config || {};

    $("statTotal").textContent = data.summary.total_profiles;
    $("statPrivate").textContent = data.summary.private_count;
    $("statGroup").textContent = data.summary.group_count;
    $("statPending").textContent = data.summary.pending_turns;

    const grid = $("profileGrid");
    if (!data.profiles.length) {
      grid.innerHTML = `<div class="empty-card">还没有羁绊档案，聊几句或点击上方「手动建档」开始吧～</div>`;
    } else {
      grid.innerHTML = data.profiles.map((p) => `
        <div class="p-card" data-role="${esc(p.role_key)}" data-uid="${esc(p.user_id)}">
          <div class="p-top">
            <div>
              <div class="p-name">${esc(p.nickname || p.user_id)}</div>
              <div class="p-sub">${p.last_scope === "group" ? "群聊" : "私聊"} · 陪伴 ${p.active_days} 天 · 情绪 ${p.effective_mood >= 0 ? "+" : ""}${Math.round(p.effective_mood)}</div>
            </div>
            <span class="stage-pill" style="background:${esc(p.badge_color)}">${esc(p.stage_name)}</span>
          </div>
          <div class="p-score">${Number(p.affinity).toFixed(1)}</div>
          <div class="p-dims">
            <span>亲密 ${Math.round(p.intimacy)}</span>
            <span>信任 ${Math.round(p.trust)}</span>
            <span>熟悉 ${Math.round(p.familiarity)}</span>
          </div>
          ${p.latest_note ? `<div class="p-note">“${esc(p.latest_note)}”</div>` : ""}
        </div>
      `).join("");
      grid.querySelectorAll(".p-card").forEach((el) => {
        el.addEventListener("click", () => openProfile(el.dataset.role, el.dataset.uid));
      });
    }

    renderSettingsForm();
    renderStagesEditor();
    renderSecretsEditor();
  }

  async function openProfile(roleKey, userId) {
    const data = await apiGet("profile", { role_key: roleKey, user_id: userId });
    const p = data.profile;
    state.selected = p;
    switchTab("detail");
    $("detailEmpty").classList.add("hidden");
    $("detailBody").classList.remove("hidden");

    $("dName").textContent = `${p.nickname || p.user_id}${p.custom_address ? `（${p.custom_address}）` : ""}`;
    $("dMeta").textContent = `UID ${p.user_id} · 陪伴 ${p.active_days} 天 · 连续 ${p.streak_days} 天 · ${p.mood_label}`;
    $("dStageBadge").textContent = `Lv.${data.progress.current.level} ${data.progress.current.name}`;
    $("dStageBadge").style.background = data.progress.current.badge_color;
    $("dRadar").innerHTML = renderRadarSvg(p.intimacy, p.trust, p.familiarity);
    $("dTrend").innerHTML = renderTrendSvg(data.trend);
    $("dProgFill").style.width = `${Math.round(data.progress.progress * 100)}%`;
    $("dProgHint").textContent = data.progress.next
      ? `距下一阶段「${data.progress.next.name}」：${data.progress.missing.join(" · ") || "即将突破"}`
      : "已达成最高羁绊阶段";

    const form = $("editForm");
    ["nickname", "custom_address", "affinity", "intimacy", "trust", "familiarity", "mood_temp", "active_days", "stable_impression", "interaction_hint", "latest_note"].forEach((k) => {
      if (form.elements[k]) form.elements[k].value = p[k] ?? "";
    });
    if (form.elements.tags) form.elements.tags.value = (p.tags || []).join("、");

    $("dMilestones").innerHTML = data.milestones.length
      ? data.milestones.map((m) => `
          <div class="ms-row">
            <div class="ms-head">
              <span>✦ ${esc(m.title)}</span>
              <button class="btn-ghost small" data-del-ms="${m.id}">删除</button>
            </div>
            <div class="ms-desc">${esc(m.created_at.slice(0, 10))} · ${esc(m.summary)}</div>
            ${m.character_note ? `<div class="ms-desc" style="font-style:italic">“${esc(m.character_note)}”</div>` : ""}
          </div>
        `).join("")
      : `<div class="muted small">暂无里程碑贴纸</div>`;

    $("dMilestones").querySelectorAll("[data-del-ms]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await apiPost("/milestone/delete", { id: Number(btn.dataset.delMs) });
        toast("已删除贴纸");
        openProfile(p.role_key, p.user_id);
      });
    });

    $("dEvents").innerHTML = data.events.length
      ? data.events.map((e) => `
          <div class="ev-row">
            <div class="ev-head">
              <span>${e.affinity_delta >= 0 ? "+" : ""}${e.affinity_delta} 好感（现 ${e.affinity_after}）</span>
              <span class="muted small">${esc(e.created_at.slice(5, 16).replace("T", " "))}</span>
            </div>
            <div class="ev-desc">${esc(e.reason || "日常互动")}</div>
          </div>
        `).join("")
      : `<div class="muted small">暂无流水记录</div>`;

    refreshPreview();
  }

  function renderSettingsForm() {
    const form = $("configForm");
    const c = state.config;
    [
      "batch_turns", "idle_seconds", "private_weight", "group_weight",
      "daily_affinity_cap", "mood_half_life_hours",
      "private_only_min_level", "exclusive_min_level", "exclusive_user_id",
      "sulking_threshold", "reconcile_trust_bonus",
    ].forEach((k) => {
      if (form.elements[k]) form.elements[k].value = c[k] ?? "";
    });
    form.elements.exclusive_mode.checked = Boolean(c.exclusive_mode);
    form.elements.block_vague_reason.checked = Boolean(c.block_vague_reason);
    form.elements.block_begging_affinity.checked = Boolean(c.block_begging_affinity);
    form.elements.notify_on_breakthrough.checked = Boolean(c.notify_on_breakthrough);
    form.elements.inject_prompt_context.checked = Boolean(c.inject_prompt_context);
    if (form.elements.evaluator_provider_id) {
      form.elements.evaluator_provider_id.value = c.evaluator_provider_id || "";
    }
  }

  function renderStagesEditor() {
    $("stagesEditor").innerHTML = state.stages.map((s, idx) => `
      <div class="stage-row" data-idx="${idx}">
        <strong>Lv.${s.level}</strong>
        <input data-k="name" value="${esc(s.name)}" placeholder="阶段名" />
        <input data-k="min_affinity" type="number" value="${s.min_affinity}" title="主好感门槛" />
        <input data-k="min_intimacy" type="number" value="${s.min_intimacy}" title="亲密门槛" />
        <input data-k="min_trust" type="number" value="${s.min_trust}" title="信任门槛" />
        <input data-k="min_familiarity" type="number" value="${s.min_familiarity}" title="熟悉门槛" />
        <input data-k="min_active_days" type="number" value="${s.min_active_days}" title="天数门槛" />
        <input data-k="behavior_prompt" value="${esc(s.behavior_prompt)}" placeholder="该阶段主对话相处氛围指引" />
      </div>
    `).join("");
  }

  function renderSecretsEditor() {
    const box = $("secretsEditor");
    if (!box) return;
    if (!state.secrets.length) {
      box.innerHTML = `<div class="muted small">暂无心事条目，点击「新增一条心事」配置随关系解锁的角色秘密～</div>`;
      return;
    }
    box.innerHTML = state.secrets.map((s, idx) => `
      <div class="stage-row secret-row" data-sidx="${idx}" style="grid-template-columns:130px 150px 72px 72px 1fr 1fr 64px;">
        <input data-sk="title" value="${esc(s.title)}" placeholder="心事标题" />
        <input data-sk="triggers" value="${esc((s.triggers || []).join(","))}" placeholder="触发词(逗号分隔)" />
        <input data-sk="min_stage" type="number" min="1" max="8" value="${s.min_stage ?? 4}" title="最低阶段" />
        <input data-sk="min_trust" type="number" min="0" max="100" value="${s.min_trust ?? 0}" title="最低信任" />
        <input data-sk="content" value="${esc(s.content)}" placeholder="解锁后吐露的心事正文" />
        <input data-sk="avoid_hint" value="${esc(s.avoid_hint)}" placeholder="未解锁时的回避提示" />
        <button type="button" class="btn-danger small" data-del-sec="${idx}">删除</button>
      </div>
    `).join("");
    box.querySelectorAll("[data-del-sec]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.secrets.splice(Number(btn.dataset.delSec), 1);
        renderSecretsEditor();
      });
    });
  }

  function downloadJson(filename, data) {
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  }

  function switchTab(name) {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
    if (name === "settings") refreshPreview();
  }

  async function loadProviders() {
    try {
      const data = await apiGet("/providers");
      const sel = $("providerSelect");
      sel.innerHTML = `<option value="">跟随 AstrBot 默认模型</option>` +
        (data.providers || []).map((p) => `<option value="${esc(p.id)}">${esc(p.id)}</option>`).join("");
      if (state.config.evaluator_provider_id) sel.value = state.config.evaluator_provider_id;
    } catch (_) {}
  }

  function bindEvents() {
    document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
    $("themeToggle").addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      applyTheme(next, document.documentElement.dataset.accent || "sage");
    });
    document.querySelectorAll("[data-accent-pick]").forEach((btn) => {
      btn.addEventListener("click", () => applyTheme(document.documentElement.dataset.theme || "light", btn.dataset.accentPick));
    });
    $("searchInput").addEventListener("input", () => loadOverview());
    $("scopeFilter").addEventListener("change", () => loadOverview());

    $("btnNewProfile").addEventListener("click", () => {
      $("newProfileBox").classList.toggle("hidden");
    });
    $("btnCancelNewProfile").addEventListener("click", () => {
      $("newProfileBox").classList.add("hidden");
    });
    $("btnCreateProfileConfirm").addEventListener("click", async () => {
      const uid = $("npUserId").value.trim();
      if (!uid) {
        toast("请先填写用户 QQ 号");
        return;
      }
      const nick = $("npNickname").value.trim();
      const addr = $("npAddress").value.trim();
      const aff = Number($("npAffinity").value || 0);
      const roleKey = (state.overview?.roles?.[0]) || "bot:default";
      await apiPost("profile/update", {
        role_key: roleKey,
        user_id: uid,
        patch: { nickname: nick, custom_address: addr, affinity: aff, has_private_interaction: true },
        reason: "手动建档",
      });
      $("npUserId").value = $("npNickname").value = $("npAddress").value = "";
      $("npAffinity").value = "0";
      $("newProfileBox").classList.add("hidden");
      toast("建档成功");
      await loadOverview();
      openProfile(roleKey, uid);
    });

    $("editForm").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (!state.selected) return;
      const f = ev.target;
      const patch = {
        nickname: f.elements.nickname.value,
        custom_address: f.elements.custom_address.value,
        affinity: Number(f.elements.affinity.value),
        intimacy: Number(f.elements.intimacy.value),
        trust: Number(f.elements.trust.value),
        familiarity: Number(f.elements.familiarity.value),
        mood_temp: Number(f.elements.mood_temp.value),
        active_days: Number(f.elements.active_days.value),
        stable_impression: f.elements.stable_impression.value,
        interaction_hint: f.elements.interaction_hint.value,
        tags: f.elements.tags.value,
        latest_note: f.elements.latest_note.value,
      };
      await apiPost("/profile/update", { role_key: state.selected.role_key, user_id: state.selected.user_id, patch });
      toast("个人档案已保存");
      await loadOverview();
      openProfile(state.selected.role_key, state.selected.user_id);
    });

    $("btnPreviewUserCard").addEventListener("click", () => switchTab("settings"));
    $("btnDeleteProfile").addEventListener("click", async () => {
      if (!state.selected || !confirm("确定删除该用户的羁绊档案与全部流水吗？")) return;
      await apiPost("/profile/delete", { role_key: state.selected.role_key, user_id: state.selected.user_id });
      state.selected = null;
      toast("已删除档案");
      switchTab("overview");
      loadOverview();
    });

    $("btnAddMilestone").addEventListener("click", () => $("milestoneFormWrap").classList.toggle("hidden"));
    $("btnSaveMilestone").addEventListener("click", async () => {
      if (!state.selected) return;
      await apiPost("/milestone/add", {
        role_key: state.selected.role_key,
        user_id: state.selected.user_id,
        title: $("msTitle").value,
        summary: $("msSummary").value,
        character_note: $("msNote").value,
      });
      $("msTitle").value = $("msSummary").value = $("msNote").value = "";
      $("milestoneFormWrap").classList.add("hidden");
      toast("已贴上新里程碑");
      openProfile(state.selected.role_key, state.selected.user_id);
    });

    $("configForm").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const f = ev.target;
      await apiPost("/config/save", {
        evaluator_provider_id: f.elements.evaluator_provider_id.value,
        batch_turns: Number(f.elements.batch_turns.value),
        idle_seconds: Number(f.elements.idle_seconds.value),
        private_weight: Number(f.elements.private_weight.value),
        group_weight: Number(f.elements.group_weight.value),
        daily_affinity_cap: Number(f.elements.daily_affinity_cap.value),
        mood_half_life_hours: Number(f.elements.mood_half_life_hours.value),
        private_only_min_level: Number(f.elements.private_only_min_level.value),
        exclusive_mode: f.elements.exclusive_mode.checked,
        exclusive_min_level: Number(f.elements.exclusive_min_level.value),
        exclusive_user_id: f.elements.exclusive_user_id.value.trim(),
        sulking_threshold: Number(f.elements.sulking_threshold.value),
        reconcile_trust_bonus: Number(f.elements.reconcile_trust_bonus.value),
        block_vague_reason: f.elements.block_vague_reason.checked,
        block_begging_affinity: f.elements.block_begging_affinity.checked,
        notify_on_breakthrough: f.elements.notify_on_breakthrough.checked,
        inject_prompt_context: f.elements.inject_prompt_context.checked,
        card_theme: document.documentElement.dataset.theme || "light",
        card_accent: document.documentElement.dataset.accent || "sage",
      });
      toast("引擎配置已保存");
      loadOverview();
    });

    $("btnAddSecret").addEventListener("click", () => {
      state.secrets.push({
        id: `sec_${Date.now()}`,
        title: "",
        triggers: [],
        content: "",
        avoid_hint: "轻轻岔开话题或一带而过，不深入吐露",
        min_stage: 5,
        min_trust: 50,
        enabled: true,
      });
      renderSecretsEditor();
    });

    $("btnSaveSecrets").addEventListener("click", async () => {
      const rows = Array.from(document.querySelectorAll(".secret-row"));
      const next = rows.map((row, idx) => {
        const base = { ...state.secrets[idx] };
        row.querySelectorAll("input[data-sk]").forEach((inp) => {
          const k = inp.dataset.sk;
          if (k === "triggers") base.triggers = inp.value.replaceAll("，", ",").split(",").map((x) => x.trim()).filter(Boolean);
          else if (inp.type === "number") base[k] = Number(inp.value);
          else base[k] = inp.value;
        });
        return base;
      }).filter((x) => x.title.trim());
      await apiPost("/secrets/save", { secrets: next });
      toast("角色心事门控已保存");
      loadOverview();
    });

    $("btnExportSeed").addEventListener("click", async () => {
      const data = await apiGet("export", { kind: "seed" });
      downloadJson(`bond-journal-seed-${new Date().toISOString().slice(0, 10)}.json`, data);
      toast("已导出种子包（不含隐私数据）");
    });

    $("btnExportGrowth").addEventListener("click", async () => {
      const data = await apiGet("export", { kind: "growth" });
      downloadJson(`bond-journal-growth-${new Date().toISOString().slice(0, 10)}.json`, data);
      toast("已导出生长备份包");
    });

    $("importBundleFile").addEventListener("change", async (ev) => {
      const file = ev.target.files?.[0];
      if (!file) return;
      try {
        const bundle = JSON.parse(await file.text());
        const res = await apiPost("/import", { bundle, replace: false });
        toast(`导入成功（${res.kind}）`);
        loadOverview();
      } catch (err) {
        toast(err.message || "导入失败");
      } finally {
        ev.target.value = "";
      }
    });

    $("btnSaveStages").addEventListener("click", async () => {
      const rows = Array.from(document.querySelectorAll(".stage-row"));
      const next = rows.map((row, idx) => {
        const base = { ...state.stages[idx] };
        row.querySelectorAll("input[data-k]").forEach((inp) => {
          const k = inp.dataset.k;
          base[k] = inp.type === "number" ? Number(inp.value) : inp.value;
        });
        return base;
      });
      await apiPost("/stages/save", { stages: next });
      toast("8 级关系阶段已保存");
      loadOverview();
    });
  }

  async function init() {
    await waitForBridge();
    applyTheme(safeStorageGet("bj_theme", "light"), safeStorageGet("bj_accent", "sage"));
    bindEvents();
    await loadProviders();
    await loadOverview();
  }

  init().catch((err) => toast(err.message || "初始化失败"));
})();
