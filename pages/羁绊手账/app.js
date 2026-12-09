(() => {
  const PLUGIN_NAME = "astrbot_plugin_bond_journal";
  const PAGE_META = {
    overview: { eyebrow: "OVERVIEW", title: "总览", desc: "关系规模、互动分布与后台评估状态的整体快照" },
    archives: { eyebrow: "BOND ARCHIVES", title: "羁绊档案", desc: "查看与微调每位人物的三维关系、稳定印象、趋势曲线与时间轴" },
    secrets: { eyebrow: "DISCLOSURE GATE", title: "角色心事", desc: "按好感阶段与信任度控制角色心事解锁与回避块" },
    stages: { eyebrow: "PROGRESSION", title: "关系阶段", desc: "自定义 8 级关系名称、门槛与主对话相处氛围指引" },
    backup: { eyebrow: "IMPORT & EXPORT", title: "导入导出", desc: "公开种子包与私密生长备份包分离管理" },
    settings: { eyebrow: "SETTINGS", title: "设置", desc: "独立评审模型、防刷分护栏、专属关系锁与情绪闭环参数" },
  };

  const state = {
    overview: null,
    selected: null,
    stages: [],
    secrets: [],
    config: {},
  };

  const $ = (id) => document.getElementById(id);

  function safeStorageGet(key, fallback) {
    try { return window.localStorage ? window.localStorage.getItem(key) || fallback : fallback; }
    catch (_) { return fallback; }
  }
  function safeStorageSet(key, val) {
    try { if (window.localStorage) window.localStorage.setItem(key, val); } catch (_) {}
  }

  function getBridge() { return window.AstrBotPluginPage || null; }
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
    toast._t = setTimeout(() => el.classList.add("hidden"), 2500);
  }

  function unwrap(json) {
    if (json && typeof json === "object" && "ok" in json) {
      if (!json.ok) throw new Error(json.error || "请求失败");
      return json.data;
    }
    return json;
  }

  async function apiGet(endpoint, params = {}) {
    const clean = endpoint.replace(/^\/+/, "");
    const b = getBridge();
    if (b && typeof b.apiGet === "function") return unwrap(await b.apiGet(clean, params));
    const qs = new URLSearchParams(params).toString();
    const res = await fetch(`/api/${PLUGIN_NAME}/${clean}${qs ? "?" + qs : ""}`, { credentials: "same-origin" });
    return unwrap(await res.json());
  }

  async function apiPost(endpoint, body = {}) {
    const clean = endpoint.replace(/^\/+/, "");
    const b = getBridge();
    if (b && typeof b.apiPost === "function") return unwrap(await b.apiPost(clean, body));
    const res = await fetch(`/api/${PLUGIN_NAME}/${clean}`, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    return unwrap(await res.json());
  }

  function esc(s) {
    return String(s ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
  }

  function avatarHtml(uid, name, cls) {
    const initial = esc((name || uid || "友")[0].toUpperCase());
    if (/^\d{5,13}$/.test(String(uid || ""))) {
      const src = `https://q1.qlogo.cn/g?b=qq&nk=${encodeURIComponent(uid)}&s=160`;
      return `<img class="${cls}" src="${src}" alt="${initial}" onerror="this.outerHTML='<div class=${cls}>${initial}</div>'" />`;
    }
    return `<div class="${cls}">${initial}</div>`;
  }

  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    $("themeLabel").textContent = theme === "dark" ? "深色" : "浅色";
    safeStorageSet("bj_theme", theme);
  }

  function switchTab(name) {
    const meta = PAGE_META[name] || PAGE_META.overview;
    $("pageEyebrow").textContent = meta.eyebrow;
    $("pageTitle").textContent = meta.title;
    $("pageDesc").textContent = meta.desc;
    document.querySelectorAll(".sb-item").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${name}`));
    if (name === "archives" && !state.selected && state.overview?.profiles?.length) {
      const first = state.overview.profiles[0];
      openProfile(first.role_key, first.user_id);
    }
  }

  function renderRadarSvg(intimacy, trust, familiarity) {
    const cx = 95, cy = 88, r = 54;
    const angles = [-90, 30, 150];
    const vals = [intimacy, trust, familiarity].map((v) => Math.max(0.12, Math.min(1, (Number(v) || 0) / 100)));
    const pt = (a, rad) => [cx + rad * Math.cos((a * Math.PI) / 180), cy + rad * Math.sin((a * Math.PI) / 180)];
    const rings = [0.33, 0.66, 1].map((f) =>
      `<polygon points="${angles.map((a) => pt(a, r * f).map((n) => n.toFixed(1)).join(",")).join(" ")}" fill="none" stroke="var(--line)" stroke-width="1"/>`
    ).join("");
    const axes = angles.map((a) => {
      const [x, y] = pt(a, r);
      return `<line x1="${cx}" y1="${cy}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" stroke="var(--line)" stroke-width="1"/>`;
    }).join("");
    const coords = angles.map((a, i) => pt(a, r * vals[i]));
    const poly = coords.map((c) => c.map((n) => n.toFixed(1)).join(",")).join(" ");
    const dots = coords.map(([x, y]) => `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3.2" fill="var(--accent)" stroke="var(--glass-strong)" stroke-width="1.5"/>`).join("");
    return `<svg viewBox="0 0 190 165" width="180" height="154">
      ${rings}${axes}
      <polygon points="${poly}" fill="var(--accent)" fill-opacity="0.16" stroke="var(--accent)" stroke-width="1.8" stroke-linejoin="round"/>
      ${dots}
      <text x="95" y="16" text-anchor="middle" font-size="11" fill="var(--muted)" font-weight="500">亲密 ${Math.round(intimacy)}</text>
      <text x="156" y="140" text-anchor="middle" font-size="11" fill="var(--muted)" font-weight="500">信任 ${Math.round(trust)}</text>
      <text x="34" y="140" text-anchor="middle" font-size="11" fill="var(--muted)" font-weight="500">熟悉 ${Math.round(familiarity)}</text>
    </svg>`;
  }

  function renderSmoothTrendSvg(trend) {
    if (!trend || !trend.length) return `<div class="muted sm">暂无趋势数据</div>`;
    const vals = trend.map((t) => Number(t.affinity) || 0);
    const min = Math.min(...vals), max = Math.max(...vals);
    const span = Math.max(1, max - min);
    const w = 300, h = 134, padX = 12, padY = 14;
    const pts = vals.map((v, i) => [
      vals.length > 1 ? padX + ((w - 2 * padX) * i) / (vals.length - 1) : w / 2,
      h - padY - ((v - min) / span) * (h - 2 * padY),
    ]);
    let d = `M ${pts[0][0].toFixed(1)} ${pts[0][1].toFixed(1)}`;
    for (let i = 1; i < pts.length; i++) {
      const prev = pts[i - 1], curr = pts[i];
      const mx = ((prev[0] + curr[0]) / 2).toFixed(1);
      d += ` C ${mx} ${prev[1].toFixed(1)}, ${mx} ${curr[1].toFixed(1)}, ${curr[0].toFixed(1)} ${curr[1].toFixed(1)}`;
    }
    const last = pts[pts.length - 1];
    const areaD = `${d} L ${last[0].toFixed(1)} ${h - padY} L ${pts[0][0].toFixed(1)} ${h - padY} Z`;
    return `<svg viewBox="0 0 ${w} ${h}" width="100%" height="134">
      <defs><linearGradient id="tg" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="var(--accent)" stop-opacity="0.22"/><stop offset="100%" stop-color="var(--accent)" stop-opacity="0"/></linearGradient></defs>
      <path d="${areaD}" fill="url(#tg)"/>
      <path d="${d}" fill="none" stroke="var(--accent)" stroke-width="2.2" stroke-linecap="round"/>
      <circle cx="${last[0].toFixed(1)}" cy="${last[1].toFixed(1)}" r="4" fill="var(--accent)" stroke="var(--glass-strong)" stroke-width="2"/>
    </svg>`;
  }

  async function loadOverview() {
    const params = {};
    if ($("scopeFilter").value) params.scope = $("scopeFilter").value;
    if ($("globalSearch").value.trim()) params.search = $("globalSearch").value.trim();
    const data = await apiGet("overview", params);
    state.overview = data;
    state.stages = data.stages || [];
    state.secrets = data.secrets || [];
    state.config = data.config || {};

    $("statTotal").textContent = data.summary.total_profiles;
    $("statPrivate").textContent = data.summary.private_count;
    $("statGroup").textContent = data.summary.group_count;
    $("statSecrets").textContent = state.secrets.length;
    $("statPending").textContent = data.summary.pending_turns;
    $("sbPending").textContent = data.summary.pending_turns;
    $("pendingDot").classList.toggle("hot", Number(data.summary.pending_turns) > 0);

    // Overview right-side status & recent active people
    $("ovActiveCount").textContent = `${data.profiles.length} 位活跃对象`;
    $("ovEvalModel").textContent = state.config.evaluator_provider_id || "跟随默认模型";
    $("ovExclusiveState").textContent = state.config.exclusive_mode
      ? `Lv.${state.config.exclusive_min_level}+ 单人专属`
      : "未开启";
    $("ovGuardState").textContent =
      (state.config.block_vague_reason ? "空泛拦截" : "") +
      (state.config.block_vague_reason && state.config.block_begging_affinity ? " · " : "") +
      (state.config.block_begging_affinity ? "索要拦截" : "") || "已关闭";

    const rec = $("ovRecentList");
    if (!data.profiles.length) {
      rec.innerHTML = `<div class="muted sm" style="padding:12px 4px;">暂无互动记录，聊几句或点击「＋ 建档」开始</div>`;
    } else {
      rec.innerHTML = data.profiles.slice(0, 5).map((p) => `
        <div class="recent-row" data-role="${esc(p.role_key)}" data-uid="${esc(p.user_id)}">
          <div class="recent-left">
            ${avatarHtml(p.user_id, p.nickname, "avatar-sm")}
            <div style="min-width:0;">
              <div class="person-name">${esc(p.nickname || p.user_id)}</div>
              <div class="muted sm">${p.last_scope === "group" ? "群聊" : "私聊"} · ${esc(p.stage_name)}</div>
            </div>
          </div>
          <span class="soft-pill">${Number(p.affinity).toFixed(1)}</span>
        </div>
      `).join("");
      rec.querySelectorAll(".recent-row").forEach((el) => {
        el.addEventListener("click", () => {
          switchTab("archives");
          openProfile(el.dataset.role, el.dataset.uid);
        });
      });
    }

    // Archives left people rail
    const list = $("peopleList");
    if (!data.profiles.length) {
      list.innerHTML = `<div class="muted sm" style="padding:18px 8px;text-align:center;">暂无人物档案</div>`;
    } else {
      list.innerHTML = data.profiles.map((p) => {
        const active = state.selected && state.selected.role_key === p.role_key && state.selected.user_id === p.user_id;
        return `
          <div class="person-item ${active ? "active" : ""}" data-role="${esc(p.role_key)}" data-uid="${esc(p.user_id)}">
            ${avatarHtml(p.user_id, p.nickname, "avatar-sm")}
            <div class="person-info">
              <div class="person-name">${esc(p.nickname || p.user_id)}</div>
              <div class="person-sub"><i class="mini-dot" style="background:${esc(p.badge_color)}"></i><span>${esc(p.stage_name)}</span></div>
            </div>
            <div class="person-score">${Number(p.affinity).toFixed(0)}</div>
          </div>
        `;
      }).join("");
      list.querySelectorAll(".person-item").forEach((el) => {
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
    document.querySelectorAll(".person-item").forEach((el) => {
      el.classList.toggle("active", el.dataset.role === roleKey && el.dataset.uid === userId);
    });

    $("detailEmpty").classList.add("hidden");
    const body = $("detailBody");
    body.classList.add("hidden");
    void body.offsetWidth;
    body.classList.remove("hidden");
    $("editDrawer").classList.add("hidden");

    $("dAvatarWrap").innerHTML = avatarHtml(p.user_id, p.nickname, "avatar-lg");
    $("dName").textContent = `${p.nickname || p.user_id}${p.custom_address ? ` · ${p.custom_address}` : ""}`;
    $("dMeta").textContent = `UID ${p.user_id} · 已陪伴 ${p.active_days} 天 · 连续互动 ${p.streak_days} 天`;
    $("dStageText").textContent = `Lv.${data.progress.current.level} ${data.progress.current.name}`;
    $("dStagePill").style.color = data.progress.current.badge_color;
    $("dExclusiveBadge").classList.toggle("hidden", !p.is_exclusive);
    $("dSulkBadge").classList.toggle("hidden", !p.sulking_active);

    $("dScoreVal").textContent = Number(p.affinity).toFixed(1);
    $("dMoodVal").textContent = `${p.mood_label} (${p.effective_mood >= 0 ? "+" : ""}${Math.round(p.effective_mood)})`;
    $("dIntVal").textContent = Math.round(p.intimacy);
    $("dTruVal").textContent = Math.round(p.trust);
    $("dFamVal").textContent = Math.round(p.familiarity);
    requestAnimationFrame(() => { $("dProgFill").style.width = `${Math.round(data.progress.progress * 100)}%`; });
    $("dProgHint").textContent = data.progress.next
      ? `距下一阶段「${data.progress.next.name}」：${data.progress.missing.join(" · ") || "即将突破"}`
      : "已达成最高羁绊阶段";

    $("dImpression").textContent = p.stable_impression || p.latest_note || "尚未沉淀稳定印象，多聊几轮后会自动生成。";
    $("dHint").textContent = p.interaction_hint || data.progress.current.behavior_prompt || "自然相处";
    $("dTags").innerHTML = (p.tags && p.tags.length)
      ? p.tags.map((t) => `<span class="tag-chip">${esc(t)}</span>`).join("")
      : `<span class="muted sm">暂无关系标签</span>`;

    $("dRadar").innerHTML = renderRadarSvg(p.intimacy, p.trust, p.familiarity);
    $("dTrend").innerHTML = renderSmoothTrendSvg(data.trend);
    $("dTrendSummary").textContent = data.trend.length ? `近 ${data.trend.length} 个活跃日` : "";

    const form = $("editForm");
    ["nickname", "custom_address", "affinity", "intimacy", "trust", "familiarity", "mood_temp", "active_days", "stable_impression", "interaction_hint", "latest_note"].forEach((k) => {
      if (form.elements[k]) form.elements[k].value = p[k] ?? "";
    });
    if (form.elements.tags) form.elements.tags.value = (p.tags || []).join("、");

    $("dMilestones").innerHTML = data.milestones.length
      ? data.milestones.map((m) => `
          <div class="tl-item">
            <span class="tl-node"></span>
            <div class="tl-head"><span>${esc(m.title)}</span><button class="pill-btn sm" data-del-ms="${m.id}">删除</button></div>
            <div class="tl-desc">${esc(m.created_at.slice(0, 10))} · ${esc(m.summary)}</div>
          </div>
        `).join("")
      : `<div class="muted sm">还没有里程碑贴纸</div>`;

    $("dMilestones").querySelectorAll("[data-del-ms]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await apiPost("milestone/delete", { id: Number(btn.dataset.delMs) });
        toast("已删除里程碑");
        openProfile(p.role_key, p.user_id);
      });
    });

    $("dEvents").innerHTML = data.events.length
      ? data.events.map((e) => `
          <div class="tl-item">
            <span class="tl-node"></span>
            <div class="tl-head"><span>${e.affinity_delta >= 0 ? "+" : ""}${e.affinity_delta} · 调整后 ${e.affinity_after}</span><span class="muted sm">${esc(e.created_at.slice(5, 16).replace("T", " "))}</span></div>
            <div class="tl-desc">${esc(e.reason || "日常互动")}</div>
          </div>
        `).join("")
      : `<div class="muted sm">暂无变动记录</div>`;
  }

  function renderStagesEditor() {
    $("stagesEditor").innerHTML = state.stages.map((s, idx) => `
      <details class="acc-item stage-acc" data-idx="${idx}">
        <summary>
          <span>Lv.${s.level} · ${esc(s.name)}</span>
          <span class="muted sm">好感 ≥ ${s.min_affinity}${s.min_trust ? ` · 信任 ≥ ${s.min_trust}` : ""}${s.min_active_days ? ` · ${s.min_active_days}天` : ""}</span>
        </summary>
        <div class="acc-body form-grid">
          <label>阶段名称<input data-k="name" value="${esc(s.name)}" /></label>
          <label>主好感门槛<input data-k="min_affinity" type="number" value="${s.min_affinity}" /></label>
          <label>亲密度门槛<input data-k="min_intimacy" type="number" value="${s.min_intimacy}" /></label>
          <label>信任度门槛<input data-k="min_trust" type="number" value="${s.min_trust}" /></label>
          <label>熟悉度门槛<input data-k="min_familiarity" type="number" value="${s.min_familiarity}" /></label>
          <label>陪伴天数门槛<input data-k="min_active_days" type="number" value="${s.min_active_days}" /></label>
          <label class="full">主对话相处氛围指引<input data-k="behavior_prompt" value="${esc(s.behavior_prompt)}" /></label>
        </div>
      </details>
    `).join("");
  }

  function renderSecretsEditor() {
    const box = $("secretsEditor");
    if (!state.secrets.length) {
      box.innerHTML = `<div class="muted sm" style="padding:10px 0;">暂无心事条目，点击右上角「＋ 新增」添加随关系解锁的角色秘密。</div>`;
      return;
    }
    box.innerHTML = state.secrets.map((s, idx) => `
      <details class="acc-item secret-acc" data-sidx="${idx}" ${!s.title ? "open" : ""}>
        <summary>
          <span>${esc(s.title || "未命名心事")}</span>
          <span class="muted sm">Lv.${s.min_stage ?? 4}+${s.min_trust ? ` · 信任 ≥ ${s.min_trust}` : ""}</span>
        </summary>
        <div class="acc-body form-grid">
          <label>心事标题<input data-sk="title" value="${esc(s.title)}" placeholder="如：拉海洛冰原的旧事" /></label>
          <label>触发关键词（逗号分隔）<input data-sk="triggers" value="${esc((s.triggers || []).join(","))}" placeholder="冰原,家乡" /></label>
          <label>最低阶段<input data-sk="min_stage" type="number" min="1" max="8" value="${s.min_stage ?? 4}" /></label>
          <label>最低信任度<input data-sk="min_trust" type="number" min="0" max="100" value="${s.min_trust ?? 0}" /></label>
          <label class="full">解锁后吐露的心事正文<textarea data-sk="content" rows="2">${esc(s.content)}</textarea></label>
          <label class="full">未解锁时的回避提示<input data-sk="avoid_hint" value="${esc(s.avoid_hint)}" /></label>
          <div class="form-foot full"><button type="button" class="pill-btn danger sm" data-del-sec="${idx}">删除此条</button></div>
        </div>
      </details>
    `).join("");
    box.querySelectorAll("[data-del-sec]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.secrets.splice(Number(btn.dataset.delSec), 1);
        renderSecretsEditor();
      });
    });
  }

  function renderSettingsForm() {
    const f = $("configForm");
    const c = state.config;
    [
      "batch_turns", "idle_seconds", "private_weight", "group_weight",
      "daily_affinity_cap", "mood_half_life_hours",
      "private_only_min_level", "exclusive_min_level", "exclusive_user_id",
      "sulking_threshold", "reconcile_trust_bonus",
    ].forEach((k) => { if (f.elements[k]) f.elements[k].value = c[k] ?? ""; });
    ["exclusive_mode", "block_vague_reason", "block_begging_affinity", "notify_on_breakthrough", "inject_prompt_context"]
      .forEach((k) => { if (f.elements[k]) f.elements[k].checked = Boolean(c[k]); });
    if (f.elements.evaluator_provider_id) f.elements.evaluator_provider_id.value = c.evaluator_provider_id || "";
  }

  async function openPreviewModal() {
    const theme = document.documentElement.dataset.theme || "light";
    const params = { theme, accent: "sage" };
    if (state.selected) { params.role_key = state.selected.role_key; params.user_id = state.selected.user_id; }
    const data = await apiGet("preview_card", params);
    if (data && data.html) $("cardPreviewFrame").srcdoc = data.html;
    $("previewModal").classList.remove("hidden");
  }

  function downloadJson(filename, data) {
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = filename; a.click();
    URL.revokeObjectURL(url);
  }

  async function loadProviders() {
    try {
      const data = await apiGet("providers");
      const sel = $("providerSelect");
      sel.innerHTML = `<option value="">跟随 AstrBot 默认模型</option>` +
        (data.providers || []).map((p) => `<option value="${esc(p.id)}">${esc(p.id)}</option>`).join("");
      if (state.config.evaluator_provider_id) sel.value = state.config.evaluator_provider_id;
    } catch (_) {}
  }

  function bindEvents() {
    document.querySelectorAll(".sb-item").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
    document.querySelectorAll("[data-jump]").forEach((el) => el.addEventListener("click", () => switchTab(el.dataset.jump)));
    $("btnQuickArchive").addEventListener("click", () => switchTab("archives"));
    $("btnOvNew").addEventListener("click", () => { switchTab("archives"); $("newProfileBox").classList.remove("hidden"); });
    $("themeToggle").addEventListener("click", () => applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));
    $("btnRefresh").addEventListener("click", async () => { await loadOverview(); toast("已刷新"); });
    $("globalSearch").addEventListener("input", () => loadOverview());
    $("scopeFilter").addEventListener("change", () => loadOverview());

    $("btnFlushNow").addEventListener("click", async () => {
      try {
        const res = await apiPost("flush", {});
        toast(res.flushed > 0 ? `已立即结算 ${res.flushed} 组对话` : "当前没有待结算对话");
        await loadOverview();
        if (state.selected) await openProfile(state.selected.role_key, state.selected.user_id);
      } catch (err) { toast(err.message || "结算失败"); }
    });

    $("btnNewProfile").addEventListener("click", () => $("newProfileBox").classList.toggle("hidden"));
    $("btnCancelNewProfile").addEventListener("click", () => $("newProfileBox").classList.add("hidden"));
    $("btnCreateProfileConfirm").addEventListener("click", async () => {
      const uid = $("npUserId").value.trim();
      if (!uid) return toast("请填写 QQ 号");
      const roleKey = (state.overview?.roles?.[0]) || "bot:default";
      await apiPost("profile/update", {
        role_key: roleKey, user_id: uid,
        patch: { nickname: $("npNickname").value.trim(), custom_address: $("npAddress").value.trim(), affinity: Number($("npAffinity").value || 0), has_private_interaction: true },
        reason: "手动建档",
      });
      $("npUserId").value = $("npNickname").value = $("npAddress").value = "";
      $("npAffinity").value = "0";
      $("newProfileBox").classList.add("hidden");
      toast("建档成功");
      await loadOverview();
      await openProfile(roleKey, uid);
    });

    $("btnToggleEdit").addEventListener("click", () => $("editDrawer").classList.toggle("hidden"));
    $("btnCloseEdit").addEventListener("click", () => $("editDrawer").classList.add("hidden"));
    $("btnPreviewUserCard").addEventListener("click", () => openPreviewModal());
    $("btnClosePreview").addEventListener("click", () => $("previewModal").classList.add("hidden"));
    $("previewBackdrop").addEventListener("click", () => $("previewModal").classList.add("hidden"));

    $("editForm").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (!state.selected) return;
      const f = ev.target;
      await apiPost("profile/update", {
        role_key: state.selected.role_key, user_id: state.selected.user_id,
        patch: {
          nickname: f.elements.nickname.value, custom_address: f.elements.custom_address.value,
          affinity: Number(f.elements.affinity.value), intimacy: Number(f.elements.intimacy.value),
          trust: Number(f.elements.trust.value), familiarity: Number(f.elements.familiarity.value),
          mood_temp: Number(f.elements.mood_temp.value), active_days: Number(f.elements.active_days.value),
          stable_impression: f.elements.stable_impression.value, interaction_hint: f.elements.interaction_hint.value,
          tags: f.elements.tags.value, latest_note: f.elements.latest_note.value,
        },
      });
      toast("档案已保存");
      await loadOverview();
      await openProfile(state.selected.role_key, state.selected.user_id);
    });

    $("btnDeleteProfile").addEventListener("click", async () => {
      if (!state.selected) return;
      await apiPost("profile/delete", { role_key: state.selected.role_key, user_id: state.selected.user_id });
      state.selected = null;
      $("detailBody").classList.add("hidden");
      $("detailEmpty").classList.remove("hidden");
      toast("已删除档案");
      await loadOverview();
    });

    $("btnAddMilestone").addEventListener("click", () => $("milestoneFormWrap").classList.toggle("hidden"));
    $("btnSaveMilestone").addEventListener("click", async () => {
      if (!state.selected) return;
      await apiPost("milestone/add", {
        role_key: state.selected.role_key, user_id: state.selected.user_id,
        title: $("msTitle").value, summary: $("msSummary").value, character_note: $("msNote").value,
      });
      $("msTitle").value = $("msSummary").value = $("msNote").value = "";
      $("milestoneFormWrap").classList.add("hidden");
      toast("已添加里程碑");
      await openProfile(state.selected.role_key, state.selected.user_id);
    });

    $("btnAddSecret").addEventListener("click", () => {
      state.secrets.push({ id: `sec_${Date.now()}`, title: "", triggers: [], content: "", avoid_hint: "轻轻岔开话题或一带而过，不深入吐露", min_stage: 5, min_trust: 50, enabled: true });
      renderSecretsEditor();
    });
    $("btnSaveSecrets").addEventListener("click", async () => {
      const next = Array.from(document.querySelectorAll(".secret-acc")).map((el, idx) => {
        const base = { ...state.secrets[idx] };
        el.querySelectorAll("[data-sk]").forEach((inp) => {
          const k = inp.dataset.sk;
          if (k === "triggers") base.triggers = inp.value.replaceAll("，", ",").split(",").map((x) => x.trim()).filter(Boolean);
          else if (inp.type === "number") base[k] = Number(inp.value);
          else base[k] = inp.value;
        });
        return base;
      }).filter((x) => x.title.trim());
      await apiPost("secrets/save", { secrets: next });
      toast("角色心事已保存");
      await loadOverview();
    });

    $("btnSaveStages").addEventListener("click", async () => {
      const next = Array.from(document.querySelectorAll(".stage-acc")).map((el, idx) => {
        const base = { ...state.stages[idx] };
        el.querySelectorAll("[data-k]").forEach((inp) => { base[inp.dataset.k] = inp.type === "number" ? Number(inp.value) : inp.value; });
        return base;
      });
      await apiPost("stages/save", { stages: next });
      toast("8 级关系阶段已保存");
      await loadOverview();
    });

    $("configForm").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const f = ev.target;
      await apiPost("config/save", {
        evaluator_provider_id: f.elements.evaluator_provider_id.value,
        batch_turns: Number(f.elements.batch_turns.value), idle_seconds: Number(f.elements.idle_seconds.value),
        private_weight: Number(f.elements.private_weight.value), group_weight: Number(f.elements.group_weight.value),
        daily_affinity_cap: Number(f.elements.daily_affinity_cap.value), mood_half_life_hours: Number(f.elements.mood_half_life_hours.value),
        private_only_min_level: Number(f.elements.private_only_min_level.value), exclusive_mode: f.elements.exclusive_mode.checked,
        exclusive_min_level: Number(f.elements.exclusive_min_level.value), exclusive_user_id: f.elements.exclusive_user_id.value.trim(),
        sulking_threshold: Number(f.elements.sulking_threshold.value), reconcile_trust_bonus: Number(f.elements.reconcile_trust_bonus.value),
        block_vague_reason: f.elements.block_vague_reason.checked, block_begging_affinity: f.elements.block_begging_affinity.checked,
        notify_on_breakthrough: f.elements.notify_on_breakthrough.checked, inject_prompt_context: f.elements.inject_prompt_context.checked,
        card_theme: document.documentElement.dataset.theme || "light", card_accent: "sage",
      });
      toast("设置已保存");
      await loadOverview();
    });

    $("btnExportSeed").addEventListener("click", async () => {
      downloadJson(`bond-journal-seed-${new Date().toISOString().slice(0, 10)}.json`, await apiGet("export", { kind: "seed" }));
      toast("已导出种子包");
    });
    $("btnExportGrowth").addEventListener("click", async () => {
      downloadJson(`bond-journal-growth-${new Date().toISOString().slice(0, 10)}.json`, await apiGet("export", { kind: "growth" }));
      toast("已导出生长备份包");
    });
    $("importBundleFile").addEventListener("change", async (ev) => {
      const file = ev.target.files?.[0];
      if (!file) return;
      try {
        const res = await apiPost("import", { bundle: JSON.parse(await file.text()), replace: false });
        toast(`导入成功（${res.kind}）`);
        await loadOverview();
      } catch (err) { toast(err.message || "导入失败"); }
      finally { ev.target.value = ""; }
    });
  }

  async function init() {
    await waitForBridge();
    applyTheme(safeStorageGet("bj_theme", "light"));
    bindEvents();
    await loadProviders();
    await loadOverview();
  }

  init().catch((err) => toast(err.message || "初始化失败"));
})();
