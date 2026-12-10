(() => {
  const PLUGIN_NAME = "astrbot_plugin_bond_journal";
  const state = {
    overview: null,
    scope: "",
    selected: null, // { role_key, user_id }
    detail: null,
    stages: [],
    secrets: [],
    config: {},
    providers: [],
    confirmingDelete: false,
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

  function renderRadarSvg(intimacy, trust, familiarity) {
    const cx = 96, cy = 88, r = 54;
    const angles = [-90, 30, 150];
    const vals = [intimacy, trust, familiarity].map((v) => Math.max(0.12, Math.min(1, (Number(v) || 0) / 100)));
    const pt = (a, rad) => [cx + rad * Math.cos((a * Math.PI) / 180), cy + rad * Math.sin((a * Math.PI) / 180)];
    const rings = [0.33, 0.66, 1].map((f) =>
      `<polygon points="${angles.map((a) => pt(a, r * f).map((n) => n.toFixed(1)).join(",")).join(" ")}" fill="none" stroke="var(--line)" stroke-width="1.2"/>`
    ).join("");
    const axes = angles.map((a) => {
      const [x, y] = pt(a, r);
      return `<line x1="${cx}" y1="${cy}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" stroke="var(--line)" stroke-width="1.2"/>`;
    }).join("");
    const coords = angles.map((a, i) => pt(a, r * vals[i]));
    const poly = coords.map((c) => c.map((n) => n.toFixed(1)).join(",")).join(" ");
    const dots = coords.map(([x, y]) => `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4" fill="#FF759F" stroke="#fff" stroke-width="2"/>`).join("");
    return `<svg viewBox="0 0 192 166" width="186" height="160">
      ${rings}${axes}
      <polygon points="${poly}" fill="#FF759F" fill-opacity="0.22" stroke="#FF759F" stroke-width="2.2" stroke-linejoin="round"/>
      ${dots}
      <text x="96" y="16" text-anchor="middle" font-size="11.5" fill="var(--muted)" font-weight="700">亲密 ${Math.round(intimacy)}</text>
      <text x="158" y="142" text-anchor="middle" font-size="11.5" fill="var(--muted)" font-weight="700">信任 ${Math.round(trust)}</text>
      <text x="34" y="142" text-anchor="middle" font-size="11.5" fill="var(--muted)" font-weight="700">熟悉 ${Math.round(familiarity)}</text>
    </svg>`;
  }

  function renderSmoothTrendSvg(trend) {
    if (!trend || !trend.length) return `<div style="font-size:12.5px;color:var(--muted)">暂无 30 日曲线数据</div>`;
    const vals = trend.map((t) => Number(t.affinity) || 0);
    const min = Math.min(...vals), max = Math.max(...vals);
    const span = Math.max(1, max - min);
    const w = 310, h = 144, padX = 14, padY = 16;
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
    return `<svg viewBox="0 0 ${w} ${h}" width="100%" height="144">
      <defs><linearGradient id="dreamCurve" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="#6EA8FE" stop-opacity="0.32"/>
        <stop offset="100%" stop-color="#FF759F" stop-opacity="0"/>
      </linearGradient></defs>
      <path d="${areaD}" fill="url(#dreamCurve)"/>
      <path d="${d}" fill="none" stroke="#5B8DEF" stroke-width="2.6" stroke-linecap="round"/>
      <circle cx="${last[0].toFixed(1)}" cy="${last[1].toFixed(1)}" r="4.5" fill="#FF759F" stroke="#fff" stroke-width="2"/>
    </svg>`;
  }

  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    const toggle = $("themeToggle");
    if (toggle) toggle.setAttribute("aria-checked", theme === "dark" ? "true" : "false");
    safeStorageSet("bj_theme", theme);
  }

  function switchTab(tab) {
    document.querySelectorAll(".nav-pill").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${tab}`));
  }

  /* ---------------- Data Loading ---------------- */
  async function loadOverview() {
    const params = {};
    if (state.scope) params.scope = state.scope;
    const q = ($("searchInput").value || "").trim();
    if (q) params.search = q;

    const data = await apiGet("overview", params);
    state.overview = data;
    state.stages = data.stages || [];
    state.secrets = data.secrets || [];
    state.config = data.config || {};

    const sum = data.summary || {};
    $("pendingNum").textContent = sum.pending_turns ?? 0;
    $("statTotal").textContent = sum.total_profiles ?? 0;
    $("statPrivate").textContent = sum.private_count ?? 0;
    $("statGroup").textContent = sum.group_count ?? 0;

    renderFriendsList(data.profiles || []);
    renderSecrets();
    renderStages();
    renderConfigForm();

    const list = data.profiles || [];
    if (list.length) {
      const stillExists = state.selected && list.some((p) => p.role_key === state.selected.role_key && p.user_id === state.selected.user_id);
      const target = stillExists ? state.selected : { role_key: list[0].role_key, user_id: list[0].user_id };
      await selectProfile(target.role_key, target.user_id);
    } else {
      state.selected = null;
      $("detailStage").classList.add("hidden");
      $("emptyDetail").classList.remove("hidden");
    }
  }

  function renderFriendsList(profiles) {
    const wrap = $("friendsList");
    if (!profiles.length) {
      wrap.innerHTML = `<div class="candy-box" style="text-align:center;color:var(--muted);font-size:13px">暂无匹配的小伙伴</div>`;
      return;
    }
    wrap.innerHTML = profiles.map((p) => {
      const active = state.selected && state.selected.role_key === p.role_key && state.selected.user_id === p.user_id;
      const display = p.custom_address || p.nickname || p.user_id;
      const moodTag = p.sulking_active ? "🌧 闹别扭" : p.is_exclusive ? "★ 专属" : `Lv.${p.stage_level}`;
      return `<button class="friend-card ${active ? "selected" : ""}" data-role="${esc(p.role_key)}" data-uid="${esc(p.user_id)}">
        ${avatarHtml(p.user_id, display, "mini-avatar")}
        <div class="friend-meta">
          <div class="friend-name">${esc(display)}</div>
          <div class="friend-sub">${esc(moodTag)} · ${esc(p.stage_name || "")}</div>
        </div>
        <div class="friend-score">${Math.round(p.affinity || 0)}</div>
      </button>`;
    }).join("");

    wrap.querySelectorAll(".friend-card").forEach((btn) => {
      btn.addEventListener("click", () => selectProfile(btn.dataset.role, btn.dataset.uid));
    });
  }

  async function selectProfile(roleKey, userId) {
    state.selected = { role_key: roleKey, user_id: userId };
    state.confirmingDelete = false;
    resetDeleteButton();

    document.querySelectorAll(".friend-card").forEach((btn) => {
      btn.classList.toggle("selected", btn.dataset.role === roleKey && btn.dataset.uid === userId);
    });

    try {
      const data = await apiGet("profile", { role_key: roleKey, user_id: userId });
      state.detail = data;
      renderDetail(data);
    } catch (e) {
      toast(e.message || "加载详情失败");
    }
  }

  function renderDetail(data) {
    const p = data.profile;
    const prog = data.progress || {};
    const curStage = prog.current || {};
    const nextStage = prog.next || null;
    const display = p.custom_address || p.nickname || p.user_id;

    $("emptyDetail").classList.add("hidden");
    $("detailStage").classList.remove("hidden");

    $("detailAvatarWrap").innerHTML = avatarHtml(p.user_id, display, "hero-avatar");
    $("detailScopeBadge").textContent = p.last_scope === "group" ? "群聊互动" : "私聊羁绊";
    $("detailMoodBadge").textContent = `${p.sulking_active ? "🌧" : "☀"} ${p.mood_label || "平静"} (${Math.round(p.effective_mood || 0)})`;

    const special = $("detailSpecialBadge");
    if (p.is_exclusive) {
      special.textContent = "✦ 专属羁绊";
      special.classList.remove("hidden");
    } else if (p.sulking_active) {
      special.textContent = "哄一哄触发和好";
      special.classList.remove("hidden");
    } else {
      special.classList.add("hidden");
    }

    $("detailName").textContent = display;
    $("detailSub").textContent = `ID: ${p.user_id} · 角色: ${p.role_key} · Lv.${curStage.level || p.stage_level} ${curStage.name || ""}`;

    const pct = Math.max(4, Math.min(100, Math.round((prog.progress || 0) * 100)));
    $("detailProgressFill").style.width = `${pct}%`;
    $("detailProgressText").textContent = nextStage ? `距 Lv.${nextStage.level} ${nextStage.name} · ${pct}%` : "已达最高羁绊阶段 ✦";

    // Heart Orb
    $("detailAffinity").textContent = Math.round(p.affinity || 0);
    $("detailStageName").textContent = curStage.name || "羁绊能量";
    const fillH = Math.max(18, Math.min(96, Math.round(((p.affinity || 0) / 1000) * 100)));
    $("heartOrbWave").style.height = `${fillH}%`;

    // Impression & Hint
    $("detailImpression").textContent = p.stable_impression || "还没有沉淀出稳定印象，多和角色聊聊吧～";
    $("detailHint").textContent = p.interaction_hint ? `💌 互动小贴士：${p.interaction_hint}` : "";
    $("detailLastReason").textContent = p.last_reason ? `✦ 最近变动：${p.last_reason}` : "";

    // 3 Dimensions
    const intr = Math.round(p.intimacy || 0), tr = Math.round(p.trust || 0), fam = Math.round(p.familiarity || 0);
    $("dimIntimacy").textContent = intr;
    $("dimTrust").textContent = tr;
    $("dimFamiliarity").textContent = fam;
    $("barIntimacy").style.width = `${Math.min(100, intr)}%`;
    $("barTrust").style.width = `${Math.min(100, tr)}%`;
    $("barFamiliarity").style.width = `${Math.min(100, fam)}%`;

    // Tags
    const tags = Array.isArray(p.tags) ? p.tags : [];
    $("detailTags").innerHTML = tags.length
      ? tags.map((t) => `<span class="tag-pill"># ${esc(t)}</span>`).join("")
      : `<span style="font-size:12.5px;color:var(--muted)">暂无关系标签</span>`;

    // Charts
    $("radarChart").innerHTML = renderRadarSvg(intr, tr, fam);
    $("trendChart").innerHTML = renderSmoothTrendSvg(data.trend || []);

    // Edit form prefill
    $("editAlias").value = p.custom_address || "";
    $("editAffinity").value = Math.round(p.affinity || 0);
    $("editIntimacy").value = intr;
    $("editTrust").value = tr;
    $("editFamiliarity").value = fam;
    $("editMood").value = Math.round(p.mood_temp || 0);
    $("editImpression").value = p.stable_impression || "";
    $("editHint").value = p.interaction_hint || "";
    $("editTags").value = tags.join(", ");

    // Milestones
    const ms = data.milestones || [];
    $("milestonesList").innerHTML = ms.length
      ? ms.map((m) => `<div class="tl-item">
          <div>
            <strong>✦ ${esc(m.title)}</strong>
            ${m.summary ? `<div style="margin-top:3px;color:var(--muted)">${esc(m.summary)}</div>` : ""}
            ${m.character_note ? `<div style="margin-top:3px;color:var(--pink)">「${esc(m.character_note)}」</div>` : ""}
            <div class="tl-time">${esc(m.created_at || "")}</div>
          </div>
          <button class="tl-del" data-msid="${m.id}" title="删除">✕</button>
        </div>`).join("")
      : `<div style="font-size:12.5px;color:var(--muted);padding:10px 0">暂无里程碑记录</div>`;

    $("milestonesList").querySelectorAll(".tl-del").forEach((b) => {
      b.addEventListener("click", async () => {
        try {
          await apiPost("milestone/delete", { id: Number(b.dataset.msid) });
          toast("已删除里程碑");
          await selectProfile(p.role_key, p.user_id);
        } catch (e) { toast(e.message); }
      });
    });

    // Events
    const evs = data.events || [];
    $("eventsList").innerHTML = evs.length
      ? evs.map((e) => {
          const d = Number(e.affinity_delta || 0);
          const sign = d >= 0 ? `+${d.toFixed(1)}` : d.toFixed(1);
          return `<div class="tl-item">
            <div>
              <div>${esc(e.reason || "日常互动")}</div>
              <div class="tl-time">${esc(e.created_at || "")} · 调整后 ${Math.round(e.affinity_after || 0)}</div>
            </div>
            <span class="tl-delta ${d >= 0 ? "pos" : "neg"}">${sign}</span>
          </div>`;
        }).join("")
      : `<div style="font-size:12.5px;color:var(--muted);padding:10px 0">暂无变动流水</div>`;
  }

  /* ---------------- Secrets View ---------------- */
  function renderSecrets() {
    const wrap = $("secretsList");
    if (!state.secrets.length) {
      wrap.innerHTML = `<div class="sub-candy" style="text-align:center;color:var(--muted)">还没有配置角色心事，点击右上角「＋ 新增心事」添加。</div>`;
      return;
    }
    wrap.innerHTML = state.secrets.map((s, idx) => `
      <div class="secret-card" data-idx="${idx}">
        <div class="secret-top">
          <input class="candy-input sec-title" value="${esc(s.title || "")}" placeholder="心事标题（如：儿时的故乡记忆）" />
          <input class="candy-input sec-lv" type="number" min="1" max="8" value="${s.min_stage ?? 4}" title="解锁最低等级" />
          <input class="candy-input sec-kw" value="${esc((s.triggers || []).join(", "))}" placeholder="触发词（逗号分隔）" />
          <button class="btn-danger btn-sm sec-del">删除</button>
        </div>
        <textarea class="candy-input sec-content" rows="2" placeholder="达到等级后允许袒露的心事内容...">${esc(s.content || "")}</textarea>
        <input class="candy-input sec-avoid" value="${esc(s.avoid_hint || "")}" placeholder="未达标时的回避指引（如：轻轻转移话题）" />
      </div>
    `).join("");

    wrap.querySelectorAll(".sec-del").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.closest(".secret-card").dataset.idx);
        state.secrets.splice(idx, 1);
        renderSecrets();
      });
    });
  }

  function collectSecrets() {
    return Array.from(document.querySelectorAll("#secretsList .secret-card")).map((card, idx) => ({
      id: (state.secrets[idx] && state.secrets[idx].id) || undefined,
      title: card.querySelector(".sec-title").value.trim(),
      min_stage: Number(card.querySelector(".sec-lv").value) || 4,
      triggers: card.querySelector(".sec-kw").value.split(/[,，]/).map((x) => x.trim()).filter(Boolean),
      content: card.querySelector(".sec-content").value.trim(),
      avoid_hint: card.querySelector(".sec-avoid").value.trim(),
    })).filter((x) => x.title);
  }

  /* ---------------- Stages View ---------------- */
  function renderStages() {
    const wrap = $("stagesList");
    wrap.innerHTML = state.stages.map((st) => `
      <div class="stage-row-card" data-lv="${st.level}">
        <div class="stage-top">
          <div class="lv-pill">Lv.${st.level}</div>
          <input class="candy-input st-name" value="${esc(st.name || "")}" placeholder="阶段名称" />
          <input class="candy-input st-aff" type="number" value="${st.min_affinity ?? 0}" title="最低好感" placeholder="好感≥" />
          <input class="candy-input st-trust" type="number" value="${st.min_trust ?? 0}" title="最低信任" placeholder="信任≥" />
          <input class="candy-input st-days" type="number" value="${st.min_active_days ?? 0}" title="最少相识天数" placeholder="天数≥" />
        </div>
        <textarea class="candy-input st-prompt" rows="2" placeholder="该阶段注入给主模型的相处氛围指引...">${esc(st.behavior_prompt || "")}</textarea>
      </div>
    `).join("");
  }

  function collectStages() {
    return Array.from(document.querySelectorAll("#stagesList .stage-row-card")).map((card) => {
      const lv = Number(card.dataset.lv);
      const orig = state.stages.find((s) => s.level === lv) || {};
      return {
        ...orig,
        level: lv,
        name: card.querySelector(".st-name").value.trim() || orig.name || `Lv.${lv}`,
        min_affinity: Number(card.querySelector(".st-aff").value) || 0,
        min_trust: Number(card.querySelector(".st-trust").value) || 0,
        min_active_days: Number(card.querySelector(".st-days").value) || 0,
        behavior_prompt: card.querySelector(".st-prompt").value.trim(),
      };
    });
  }

  /* ---------------- Config & Providers ---------------- */
  async function loadProviders() {
    try {
      const data = await apiGet("providers");
      state.providers = data.providers || [];
      renderProviderOptions();
    } catch (_) {}
  }

  function renderProviderOptions() {
    const sel = $("cfgProvider");
    const cur = state.config.evaluator_provider_id || "";
    const opts = [{ id: "", label: "跟随 AstrBot 当前默认模型" }, ...state.providers];
    if (cur && !opts.some((o) => o.id === cur)) opts.push({ id: cur, label: `${cur}（当前配置）` });
    sel.innerHTML = opts.map((o) => `<option value="${esc(o.id)}" ${o.id === cur ? "selected" : ""}>${esc(o.label || o.id)}</option>`).join("");
  }

  function renderConfigForm() {
    const c = state.config || {};
    renderProviderOptions();
    $("cfgBatchTurns").value = c.batch_turns ?? 4;
    $("cfgIdleSeconds").value = c.idle_seconds ?? 300;
    $("cfgPrivateWeight").value = c.private_weight ?? 1.2;
    $("cfgGroupWeight").value = c.group_weight ?? 0.6;
    $("cfgDailyCap").value = c.daily_affinity_cap ?? 35;
    $("cfgMoodHalfLife").value = c.mood_half_life_hours ?? 12;
    $("cfgPrivateMinLv").value = c.private_only_min_level ?? 6;
    $("cfgExclusiveMinLv").value = c.exclusive_min_level ?? 7;
    $("cfgSulkThreshold").value = c.sulking_threshold ?? -40;
    $("cfgReconcileBonus").value = c.reconcile_trust_bonus ?? 3;
    $("cfgExclusiveUid").value = c.exclusive_user_id || "";
    $("cfgNotifyBreakthrough").checked = c.notify_on_breakthrough !== false;
    $("cfgInjectPrompt").checked = c.inject_prompt_context !== false;
    $("cfgExclusiveMode").checked = c.exclusive_mode !== false;
  }

  function resetDeleteButton() {
    $("deleteConfirmBox").innerHTML = `<button id="deleteProfileBtn" class="btn-danger btn-sm">删除档案</button>`;
    $("deleteProfileBtn").addEventListener("click", handleDeleteClick);
  }

  function handleDeleteClick() {
    if (!state.selected) return;
    $("deleteConfirmBox").innerHTML = `
      <span style="font-size:12px;color:#D93860;font-weight:700">确认永久删除？</span>
      <button id="confirmDelBtn" class="btn-danger btn-sm">确认删除</button>
      <button id="cancelDelBtn" class="btn-soft btn-sm">取消</button>
    `;
    $("cancelDelBtn").addEventListener("click", resetDeleteButton);
    $("confirmDelBtn").addEventListener("click", async () => {
      try {
        await apiPost("profile/delete", state.selected);
        toast("已删除该档案");
        state.selected = null;
        $("editModal").classList.add("hidden");
        await loadOverview();
      } catch (e) { toast(e.message); }
    });
  }

  /* ---------------- Event Bindings ---------------- */
  function bindEvents() {
    document.querySelectorAll(".nav-pill").forEach((b) => {
      b.addEventListener("click", () => switchTab(b.dataset.tab));
    });

    $("themeToggle").addEventListener("click", () => {
      applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
    });

    $("flushBtn").addEventListener("click", async () => {
      try {
        toast("正在结算待评估对话...");
        const res = await apiPost("flush", {});
        toast(`结算完成，本次评估 ${res.flushed ?? 0} 个会话`);
        await loadOverview();
      } catch (e) { toast(e.message || "结算失败"); }
    });

    document.querySelectorAll(".filter-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        state.scope = chip.dataset.scope;
        document.querySelectorAll(".filter-chip").forEach((c) => c.classList.toggle("active", c === chip));
        loadOverview();
      });
    });

    let searchTimer;
    $("searchInput").addEventListener("input", () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(loadOverview, 260);
    });

    // Inline Create Profile
    $("toggleCreateBtn").addEventListener("click", () => $("createDrawer").classList.toggle("hidden"));
    $("cancelCreateBtn").addEventListener("click", () => $("createDrawer").classList.add("hidden"));
    $("confirmCreateBtn").addEventListener("click", async () => {
      const uid = $("newUserId").value.trim();
      if (!uid) return toast("请填写用户 ID");
      const roleKey = $("newRoleKey").value.trim() || "default";
      const nick = $("newNickname").value.trim();
      const aff = Number($("newAffinity").value) || 0;
      try {
        await apiPost("profile/update", {
          role_key: roleKey, user_id: uid,
          patch: { nickname: nick || uid, custom_address: nick, affinity: aff },
          reason: "WebUI 手动建档",
        });
        $("newUserId").value = "";
        $("newNickname").value = "";
        $("createDrawer").classList.add("hidden");
        state.selected = { role_key: roleKey, user_id: uid };
        toast("建档成功");
        await loadOverview();
      } catch (e) { toast(e.message); }
    });

    // Edit Modal
    $("toggleEditBtn").addEventListener("click", () => $("editModal").classList.remove("hidden"));
    $("closeEditBtn").addEventListener("click", () => $("editModal").classList.add("hidden"));
    $("editModal").addEventListener("click", (e) => {
      if (e.target === $("editModal")) $("editModal").classList.add("hidden");
    });
    $("saveProfileBtn").addEventListener("click", async () => {
      if (!state.selected) return;
      const patch = {
        custom_address: $("editAlias").value.trim(),
        affinity: Number($("editAffinity").value),
        intimacy: Number($("editIntimacy").value),
        trust: Number($("editTrust").value),
        familiarity: Number($("editFamiliarity").value),
        mood_temp: Number($("editMood").value),
        stable_impression: $("editImpression").value.trim(),
        interaction_hint: $("editHint").value.trim(),
        tags: $("editTags").value.split(/[,，]/).map((x) => x.trim()).filter(Boolean),
      };
      try {
        await apiPost("profile/update", { ...state.selected, patch, reason: "WebUI 手动微调" });
        toast("已保存档案修改");
        $("editModal").classList.add("hidden");
        await loadOverview();
      } catch (e) { toast(e.message); }
    });

    // Preview Card Modal
    $("previewCardBtn").addEventListener("click", async () => {
      if (!state.selected) return;
      try {
        const res = await apiGet("preview_card", state.selected);
        $("previewFrame").srcdoc = res.html || "";
        $("previewModal").classList.remove("hidden");
      } catch (e) { toast(e.message || "预览失败"); }
    });
    $("closePreviewBtn").addEventListener("click", () => $("previewModal").classList.add("hidden"));
    $("previewModal").addEventListener("click", (e) => {
      if (e.target === $("previewModal")) $("previewModal").classList.add("hidden");
    });

    // Milestones
    $("toggleMsBtn").addEventListener("click", () => $("msDrawer").classList.toggle("hidden"));
    $("cancelMsBtn").addEventListener("click", () => $("msDrawer").classList.add("hidden"));
    $("saveMsBtn").addEventListener("click", async () => {
      if (!state.selected) return;
      const title = $("msTitle").value.trim();
      if (!title) return toast("请填写里程碑标题");
      try {
        await apiPost("milestone/add", {
          ...state.selected,
          title,
          summary: $("msSummary").value.trim(),
          character_note: $("msNote").value.trim(),
        });
        $("msTitle").value = ""; $("msSummary").value = ""; $("msNote").value = "";
        $("msDrawer").classList.add("hidden");
        toast("已添加里程碑");
        await selectProfile(state.selected.role_key, state.selected.user_id);
      } catch (e) { toast(e.message); }
    });

    // Secrets
    $("addSecretBtn").addEventListener("click", () => {
      state.secrets = collectSecrets();
      state.secrets.push({ title: "", min_stage: 4, triggers: [], content: "", avoid_hint: "" });
      renderSecrets();
    });
    $("saveSecretsBtn").addEventListener("click", async () => {
      try {
        const res = await apiPost("secrets/save", { secrets: collectSecrets() });
        state.secrets = res.secrets || [];
        renderSecrets();
        toast("已保存心事配置");
      } catch (e) { toast(e.message); }
    });

    // Stages
    $("saveStagesBtn").addEventListener("click", async () => {
      try {
        const res = await apiPost("stages/save", { stages: collectStages() });
        state.stages = res.stages || [];
        renderStages();
        toast("已保存 8 级阶段配置");
      } catch (e) { toast(e.message); }
    });

    // Config
    $("saveConfigBtn").addEventListener("click", async () => {
      const payload = {
        evaluator_provider_id: $("cfgProvider").value,
        batch_turns: Number($("cfgBatchTurns").value) || 4,
        idle_seconds: Number($("cfgIdleSeconds").value) || 300,
        private_weight: Number($("cfgPrivateWeight").value) || 1.2,
        group_weight: Number($("cfgGroupWeight").value) || 0.6,
        daily_affinity_cap: Number($("cfgDailyCap").value) || 35,
        mood_half_life_hours: Number($("cfgMoodHalfLife").value) || 12,
        private_only_min_level: Number($("cfgPrivateMinLv").value) || 6,
        exclusive_min_level: Number($("cfgExclusiveMinLv").value) || 7,
        sulking_threshold: Number($("cfgSulkThreshold").value) || -40,
        reconcile_trust_bonus: Number($("cfgReconcileBonus").value) || 3,
        exclusive_user_id: $("cfgExclusiveUid").value.trim(),
        notify_on_breakthrough: $("cfgNotifyBreakthrough").checked,
        inject_prompt_context: $("cfgInjectPrompt").checked,
        exclusive_mode: $("cfgExclusiveMode").checked,
      };
      try {
        const res = await apiPost("config/save", payload);
        state.config = res.config || payload;
        toast("已保存引擎设置");
      } catch (e) { toast(e.message); }
    });

    // Export & Import
    async function doExport(kind) {
      try {
        const bundle = await apiGet("export", { kind });
        const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = `bond_journal_${kind}_${Date.now()}.json`;
        a.click();
        URL.revokeObjectURL(a.href);
        toast(`已导出 ${kind === "seed" ? "种子包" : "生长包"}`);
      } catch (e) { toast(e.message); }
    }
    $("exportSeedBtn").addEventListener("click", () => doExport("seed"));
    $("exportGrowthBtn").addEventListener("click", () => doExport("growth"));

    $("importBtn").addEventListener("click", async () => {
      const raw = $("importJson").value.trim();
      if (!raw) return toast("请先粘贴 JSON 内容");
      try {
        const bundle = JSON.parse(raw);
        await apiPost("import", { bundle, replace: $("importReplace").checked });
        $("importJson").value = "";
        toast("导入成功");
        await loadOverview();
      } catch (e) { toast(e.message || "JSON 解析或导入失败"); }
    });
  }

  async function init() {
    applyTheme(safeStorageGet("bj_theme", "light"));
    bindEvents();
    await waitForBridge();
    await Promise.all([loadProviders(), loadOverview()]);
  }

  init();
})();
