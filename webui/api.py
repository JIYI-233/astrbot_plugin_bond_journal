"""Authenticated Web API routes for the Bond Journal sidebar WebUI."""

from __future__ import annotations

from typing import Any

from ..core.engine import BondEngine, mood_label, next_stage_progress, resolve_stage
from ..core.models import EngineConfig, Milestone, SecretItem, StageConfig
from ..render.card_renderer import render_profile_card_html

PREFIX = "/astrbot_plugin_bond_journal"


def _json_ok(data: Any) -> dict[str, Any]:
    return {"ok": True, "data": data}


def _json_err(message: str, code: int = 400) -> tuple[dict[str, Any], int]:
    return {"ok": False, "error": message}, code


class BondWebAPI:
    """Binds BondEngine & BondStorage to AstrBot's register_web_api."""

    def __init__(self, plugin: Any, engine: BondEngine) -> None:
        self.plugin = plugin
        self.engine = engine

    def register(self) -> None:
        ctx = getattr(self.plugin, "context", None)
        reg = getattr(ctx, "register_web_api", None)
        if not callable(reg):
            return
        routes = [
            (f"{PREFIX}/overview", self.overview, ["GET"], "羁绊手账总览"),
            (f"{PREFIX}/profile", self.profile_detail, ["GET"], "个人羁绊详情"),
            (f"{PREFIX}/profile/update", self.profile_update, ["POST"], "手动微调个人羁绊"),
            (f"{PREFIX}/profile/delete", self.profile_delete, ["POST"], "删除个人羁绊"),
            (f"{PREFIX}/milestone/add", self.milestone_add, ["POST"], "新增里程碑"),
            (f"{PREFIX}/milestone/delete", self.milestone_delete, ["POST"], "删除里程碑"),
            (f"{PREFIX}/config/save", self.config_save, ["POST"], "保存引擎配置"),
            (f"{PREFIX}/stages/save", self.stages_save, ["POST"], "保存阶段配置"),
            (f"{PREFIX}/secrets", self.secrets_list, ["GET"], "获取角色心事门控列表"),
            (f"{PREFIX}/secrets/save", self.secrets_save, ["POST"], "保存角色心事门控列表"),
            (f"{PREFIX}/export", self.export_bundle, ["GET"], "导出种子包或生长包"),
            (f"{PREFIX}/import", self.import_bundle, ["POST"], "导入种子包或生长包"),
            (f"{PREFIX}/flush", self.flush_pending, ["POST"], "立即结算待评估对话"),
            (f"{PREFIX}/providers", self.list_providers, ["GET"], "可用模型列表"),
            (f"{PREFIX}/preview_card", self.preview_card, ["GET"], "实时预览羁绊卡片"),
        ]
        for route, handler, methods, desc in routes:
            reg(route, handler, methods, desc)

    async def _get_json(self) -> dict[str, Any]:
        from quart import request
        data = await request.get_json(silent=True)
        return data if isinstance(data, dict) else {}

    def _query_arg(self, name: str, default: str = "") -> str:
        from quart import request
        return str(request.args.get(name, default) or default)

    async def overview(self):
        role_key = self._query_arg("role_key") or None
        scope = self._query_arg("scope") or None
        search = self._query_arg("search")
        profiles = self.engine.storage.list_profiles(role_key=role_key, scope=scope, search=search)
        stages = self.engine.storage.load_stages()
        cfg = self.engine.storage.load_config()
        roles = self.engine.storage.list_roles()

        items = []
        holder_cache: dict[str, str] = {}
        for p in profiles:
            if p.role_key not in holder_cache:
                holder_cache[p.role_key] = self.engine.effective_exclusive_holder(p.role_key, config=cfg)
            holder = holder_cache[p.role_key]
            st = resolve_stage(p, stages, config=cfg, exclusive_holder_id=holder)
            eff_mood = self.engine.current_mood(p, config=cfg)
            sulking_active = self.engine.is_sulking_active(p, config=cfg)
            is_exclusive = bool(cfg.exclusive_mode and st.level >= cfg.exclusive_min_level and (not holder or holder == p.user_id))
            d = p.to_dict()
            d["stage_name"] = st.name
            d["badge_color"] = st.badge_color
            d["effective_mood"] = eff_mood
            d["mood_label"] = mood_label(eff_mood)
            d["sulking_active"] = sulking_active
            d["is_exclusive"] = is_exclusive
            items.append(d)

        return _json_ok(
            {
                "profiles": items,
                "roles": roles,
                "config": cfg.to_dict(),
                "stages": [s.to_dict() for s in stages],
                "secrets": [s.to_dict() for s in self.engine.storage.load_secrets()],
                "summary": {
                    "total_profiles": len(items),
                    "private_count": sum(1 for p in profiles if p.last_scope == "private"),
                    "group_count": sum(1 for p in profiles if p.last_scope == "group"),
                    "pending_turns": self.plugin.evaluator.pending_count() if getattr(self.plugin, "evaluator", None) else 0,
                },
            }
        )

    async def profile_detail(self):
        role_key = self._query_arg("role_key")
        user_id = self._query_arg("user_id")
        if not role_key or not user_id:
            return _json_err("缺少 role_key 或 user_id")
        profile = self.engine.storage.get_profile(role_key, user_id)
        if profile is None:
            return _json_err("未找到该用户的羁绊档案", 404)
        cfg = self.engine.storage.load_config()
        stages = self.engine.storage.load_stages()
        holder = self.engine.effective_exclusive_holder(role_key, config=cfg)
        eff_mood = self.engine.current_mood(profile, config=cfg)
        sulking_active = self.engine.is_sulking_active(profile, config=cfg)
        prog = next_stage_progress(profile, stages, config=cfg, exclusive_holder_id=holder)
        is_exclusive = bool(cfg.exclusive_mode and prog["current"]["level"] >= cfg.exclusive_min_level and (not holder or holder == profile.user_id))
        trend = self.engine.storage.get_daily_trend(role_key, user_id, days=30)
        events = [e.to_dict() for e in self.engine.storage.list_events(role_key, user_id, limit=40)]
        milestones = [m.to_dict() for m in self.engine.storage.list_milestones(role_key, user_id, limit=40)]
        d = profile.to_dict()
        d["effective_mood"] = eff_mood
        d["mood_label"] = mood_label(eff_mood)
        d["sulking_active"] = sulking_active
        d["is_exclusive"] = is_exclusive
        return _json_ok(
            {
                "profile": d,
                "progress": prog,
                "trend": trend,
                "events": events,
                "milestones": milestones,
            }
        )

    async def profile_update(self):
        body = await self._get_json()
        role_key = str(body.get("role_key") or "").strip()
        user_id = str(body.get("user_id") or "").strip()
        patch = body.get("patch")
        if not role_key or not user_id or not isinstance(patch, dict):
            return _json_err("参数不完整")
        profile = self.engine.manual_update(role_key, user_id, patch, reason=str(body.get("reason") or "WebUI 手动调整"))
        return _json_ok({"profile": profile.to_dict()})

    async def profile_delete(self):
        body = await self._get_json()
        role_key = str(body.get("role_key") or "").strip()
        user_id = str(body.get("user_id") or "").strip()
        if not role_key or not user_id:
            return _json_err("缺少 role_key 或 user_id")
        deleted = self.engine.storage.delete_profile(role_key, user_id)
        return _json_ok({"deleted": deleted})

    async def milestone_add(self):
        body = await self._get_json()
        role_key = str(body.get("role_key") or "").strip()
        user_id = str(body.get("user_id") or "").strip()
        title = str(body.get("title") or "").strip()
        if not role_key or not user_id or not title:
            return _json_err("请填写标题")
        profile = self.engine.storage.get_or_create_profile(role_key, user_id)
        ms = self.engine.storage.add_milestone(
            Milestone(
                id=None,
                role_key=role_key,
                user_id=user_id,
                kind="manual",
                title=title[:60],
                summary=str(body.get("summary") or "").strip()[:200],
                character_note=str(body.get("character_note") or "").strip()[:160],
                stage_level=profile.stage_level,
                affinity_snapshot=profile.affinity,
            )
        )
        return _json_ok({"milestone": ms.to_dict()})

    async def milestone_delete(self):
        body = await self._get_json()
        mid = body.get("id")
        if mid is None:
            return _json_err("缺少里程碑 id")
        return _json_ok({"deleted": self.engine.storage.delete_milestone(int(mid))})

    async def config_save(self):
        body = await self._get_json()
        cur = self.engine.storage.load_config().to_dict()
        cur.update(body)
        cfg = EngineConfig.from_dict(cur)
        self.engine.storage.save_config(cfg)
        return _json_ok({"config": cfg.to_dict()})

    async def stages_save(self):
        body = await self._get_json()
        raw = body.get("stages")
        if not isinstance(raw, list) or not raw:
            return _json_err("阶段列表不能为空")
        stages = [StageConfig.from_dict(item) for item in raw if isinstance(item, dict)]
        self.engine.storage.save_stages(stages)
        return _json_ok({"stages": [s.to_dict() for s in self.engine.storage.load_stages()]})

    async def secrets_list(self):
        return _json_ok({"secrets": [s.to_dict() for s in self.engine.storage.load_secrets()]})

    async def secrets_save(self):
        body = await self._get_json()
        raw = body.get("secrets")
        if not isinstance(raw, list):
            return _json_err("心事列表格式错误")
        items = [SecretItem.from_dict(item) for item in raw if isinstance(item, dict) and str(item.get("title") or "").strip()]
        self.engine.storage.save_secrets(items)
        return _json_ok({"secrets": [s.to_dict() for s in self.engine.storage.load_secrets()]})

    async def export_bundle(self):
        kind = self._query_arg("kind", "seed")
        if kind == "growth":
            return _json_ok(self.engine.storage.export_growth_bundle())
        return _json_ok(self.engine.storage.export_seed_bundle())

    async def import_bundle(self):
        body = await self._get_json()
        bundle = body.get("bundle") if isinstance(body.get("bundle"), dict) else body
        replace = bool(body.get("replace", False))
        kind = bundle.get("kind") if isinstance(bundle, dict) else ""
        try:
            if kind == "bond_journal_seed":
                res = self.engine.storage.import_seed_bundle(bundle)
                return _json_ok({"kind": kind, "imported": res})
            if kind == "bond_journal_growth":
                res = self.engine.storage.import_growth_bundle(bundle, replace=replace)
                return _json_ok({"kind": kind, "imported": res})
            return _json_err("无法识别的导入包类型（需为 bond_journal_seed 或 bond_journal_growth）")
        except ValueError as exc:
            return _json_err(str(exc))

    async def flush_pending(self):
        ev = getattr(self.plugin, "evaluator", None)
        if ev is None:
            return _json_ok({"flushed": 0})
        outcomes = await ev.flush_all()
        return _json_ok({"flushed": len(outcomes)})

    async def list_providers(self):
        ctx = getattr(self.plugin, "context", None)
        providers: list[dict[str, str]] = []
        pm = getattr(ctx, "provider_manager", None)
        if pm is not None:
            for p in getattr(pm, "provider_insts", []) or []:
                pid = getattr(p, "provider_config", {}).get("id") or getattr(p, "id", "")
                if pid:
                    providers.append({"id": str(pid), "model": str(getattr(p, "model_name", "") or "")})
        return _json_ok({"providers": providers})

    async def preview_card(self):
        role_key = self._query_arg("role_key")
        user_id = self._query_arg("user_id")
        cfg = self.engine.storage.load_config()
        theme = self._query_arg("theme") or cfg.card_theme
        accent = self._query_arg("accent") or cfg.card_accent
        stages = self.engine.storage.load_stages()

        profile = self.engine.storage.get_profile(role_key, user_id) if (role_key and user_id) else None
        if profile is None:
            from ..core.models import BondProfile
            profile = BondProfile(
                role_key="demo",
                user_id="839423784",
                nickname="星落汐",
                custom_address="前辈",
                affinity=568.5,
                intimacy=72.0,
                trust=68.0,
                familiarity=64.0,
                mood_temp=42.0,
                stage_level=5,
                active_days=23,
                streak_days=9,
                stable_impression="总是认真记住小习惯与约定的可靠前辈，每次一起聊天都会让心里变得很踏实。",
                tags=["前辈", "深夜烤肉搭子", "撒糖日常"],
                latest_note="今天和前辈一起吃烤肉，心里暖呼呼的～",
            )
            milestones = [
                Milestone(1, "demo", "839423784", "stage_up", "关系突破 · 彼此信赖", "迈入彼此信赖", "", 5, 502.0, "2026-12-05T12:00:00+00:00"),
                Milestone(2, "demo", "839423784", "milestone", "深夜烤肉之约", "约好下课一起去吃烤肉", "", 5, 540.0, "2026-12-07T18:00:00+00:00"),
            ]
            trend = [{"day": f"12-{i:02d}", "affinity": 480 + i * 9} for i in range(1, 11)]
            eff_mood = 42.0
            is_exclusive = True
            sulking_active = False
            holder = "839423784"
            events = []
        else:
            holder = self.engine.effective_exclusive_holder(role_key, config=cfg)
            eff_mood = self.engine.current_mood(profile, config=cfg)
            sulking_active = self.engine.is_sulking_active(profile, config=cfg)
            is_exclusive = bool(cfg.exclusive_mode and profile.stage_level >= cfg.exclusive_min_level and (not holder or holder == profile.user_id))
            milestones = self.engine.storage.list_milestones(role_key, user_id, limit=2)
            trend = self.engine.storage.get_daily_trend(role_key, user_id, days=14)
            events = self.engine.storage.list_events(role_key, user_id, limit=5)

        avatar_url = f"https://q1.qlogo.cn/g?b=qq&nk={profile.user_id}&s=640" if str(profile.user_id).isdigit() else ""
        doc = render_profile_card_html(
            profile,
            stages,
            effective_mood=eff_mood,
            milestones=milestones,
            trend=trend,
            role_name=role_key or "西格莉卡",
            theme=theme,
            accent=accent,
            avatar_url=avatar_url,
            config=cfg,
            exclusive_holder_id=holder,
            is_exclusive=is_exclusive,
            sulking_active=sulking_active,
            events=events,
        )
        return _json_ok({"html": doc})
