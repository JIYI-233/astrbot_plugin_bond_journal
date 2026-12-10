"""AstrBot v4 plugin entrypoint for Bond Journal (羁绊手账)."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, MessageEventResult, filter
from astrbot.api.star import Context, Star, StarTools, register

from .core.engine import BondEngine
from .core.evaluator import BatchBondEvaluator
from .core.models import ApplyOutcome, EngineConfig
from .core.prompt_injector import build_bond_context
from .core.storage import BondStorage
from .render.card_renderer import (
    PlaywrightCardRenderer,
    render_breakthrough_card_html,
    render_breakthrough_text,
    render_leaderboard_card_html,
    render_leaderboard_card_text,
    render_profile_card_html,
    render_profile_card_text,
)
from .webui.api import BondWebAPI


@register(
    "astrbot_plugin_bond_journal",
    "JIYI-233",
    "新一代多维关系好感度引擎 + 独立异步评审 + 治愈系手账卡片与侧边栏 WebUI",
    "0.1.0",
    "https://github.com/JIYI-233/astrbot_plugin_bond_journal",
)
class BondJournalPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig | None = None) -> None:
        super().__init__(context)
        self.config = config or {}
        data_dir = Path(StarTools.get_data_dir("astrbot_plugin_bond_journal"))
        data_dir.mkdir(parents=True, exist_ok=True)
        self.storage = BondStorage(data_dir / "bond_journal.db")
        self._sync_initial_config()
        self.engine = BondEngine(self.storage)
        self.renderer = PlaywrightCardRenderer()
        self.evaluator = BatchBondEvaluator(
            self.engine,
            llm_call=self._call_evaluator_llm,
            on_breakthrough=self._notify_breakthrough,
        )
        self._pending_user_inputs: dict[str, tuple[str, str, str, str, str]] = {}
        self.web_api = BondWebAPI(self, self.engine)
        self.web_api.register()
        logger.info("[BondJournal] 羁绊手账插件已加载，数据目录=%s", data_dir)

    def _sync_initial_config(self) -> None:
        if not isinstance(self.config, dict):
            return
        cur = self.storage.load_config().to_dict()
        changed = False
        for key in EngineConfig.__dataclass_fields__:
            if key in self.config and self.config[key] not in (None, "") and cur.get(key) in (None, ""):
                cur[key] = self.config[key]
                changed = True
        if changed:
            self.storage.save_config(EngineConfig.from_dict(cur))

    def _resolve_identity(self, event: AstrMessageEvent) -> tuple[str, str, str, str, str]:
        """Return (role_key, user_id, nickname, scope, group_id)."""
        bot_id = str(getattr(event.message_obj, "self_id", "") or "default")
        user_id = str(event.get_sender_id() or "")
        nickname = str(event.get_sender_name() or user_id)
        group_id = str(event.get_group_id() or "")
        scope = "group" if group_id else "private"
        role_key = f"bot:{bot_id}"
        return role_key, user_id, nickname, scope, group_id

    async def _call_evaluator_llm(self, system_prompt: str, user_prompt: str) -> str:
        cfg = self.storage.load_config()
        provider = None
        if cfg.evaluator_provider_id:
            try:
                provider = self.context.get_provider_by_id(cfg.evaluator_provider_id)
            except Exception:
                provider = None
        if provider is None:
            provider = self.context.get_using_provider()
        if provider is None:
            logger.warning("[BondJournal] 未找到可用的评审模型 Provider，跳过本轮评估")
            return ""
        try:
            resp = await provider.text_chat(
                prompt=user_prompt,
                system_prompt=system_prompt,
            )
            text = str(getattr(resp, "completion_text", "") or "")
            if not text:
                logger.warning("[BondJournal] 后台评审模型返回空文本")
            else:
                logger.info("[BondJournal] 后台好感度评估已返回 (%d chars)", len(text))
            return text
        except Exception as exc:
            logger.warning("[BondJournal] 后台好感度评估调用失败: %s", exc)
            return ""

    async def _notify_breakthrough(self, outcome: ApplyOutcome, meta: dict[str, Any]) -> None:
        umo = str(meta.get("umo") or "")
        if not umo:
            return
        cfg = self.storage.load_config()
        html_doc = render_breakthrough_card_html(outcome, theme=cfg.card_theme, accent=cfg.card_accent)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                img_path = await self.renderer.render_html_to_png(html_doc, Path(tmp) / "breakthrough.png", width=560)
                if img_path is not None:
                    result = MessageEventResult().file_image(str(img_path))
                else:
                    text = render_breakthrough_text(outcome)
                    if not text:
                        return
                    result = MessageEventResult().message(text)
                await self.context.send_message(umo, result)
        except Exception as exc:
            logger.warning("[BondJournal] 发送羁绊突破提醒失败: %s", exc)

    # ------------------------------------------------------------------
    # LLM Hooks
    # ------------------------------------------------------------------
    @filter.on_llm_request()
    async def on_llm_request(self, event: AstrMessageEvent, req: Any) -> None:
        if not self.config.get("enabled", True):
            return
        cfg = self.storage.load_config()
        role_key, user_id, nickname, scope, group_id = self._resolve_identity(event)
        if not user_id:
            return
        self._pending_user_inputs[event.unified_msg_origin] = (
            role_key,
            user_id,
            nickname,
            scope,
            group_id,
        )
        if not cfg.inject_prompt_context:
            return
        ctx_block = build_bond_context(
            self.engine,
            role_key=role_key,
            user_id=user_id,
            nickname=nickname,
            user_message=str(event.message_str or ""),
        )
        if not ctx_block:
            return
        if hasattr(req, "system_prompt") and isinstance(req.system_prompt, str):
            req.system_prompt = (req.system_prompt + "\n\n" + ctx_block).strip()

    @filter.on_llm_response()
    async def on_llm_response(self, event: AstrMessageEvent, resp: Any) -> None:
        if not self.config.get("enabled", True):
            return
        umo = event.unified_msg_origin
        ident = self._pending_user_inputs.pop(umo, None) or self._resolve_identity(event)
        role_key, user_id, nickname, scope, group_id = ident
        if not user_id:
            return
        user_text = str(event.message_str or "").strip()
        assistant_text = str(getattr(resp, "completion_text", "") or "").strip()
        if not user_text and not assistant_text:
            return
        asyncio.create_task(
            self.evaluator.enqueue_turn(
                role_key=role_key,
                user_id=user_id,
                nickname=nickname,
                scope=scope,
                group_id=group_id,
                user_text=user_text,
                assistant_text=assistant_text,
                meta={"umo": umo},
            )
        )

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------
    @filter.regex(r"^\s*/?(?:好感|羁绊|好感度)\s*$")
    async def cmd_bond_card(self, event: AstrMessageEvent):
        event.stop_event()
        role_key, user_id, nickname, scope, group_id = self._resolve_identity(event)
        profile = self.engine.storage.get_or_create_profile(
            role_key, user_id, nickname=nickname, scope=scope, group_id=group_id
        )
        stages = self.engine.storage.load_stages()
        cfg = self.engine.storage.load_config()
        holder = self.engine.effective_exclusive_holder(role_key, config=cfg)
        eff_mood = self.engine.current_mood(profile, config=cfg)
        sulking_active = self.engine.is_sulking_active(profile, config=cfg)
        is_exclusive = bool(
            cfg.exclusive_mode
            and profile.stage_level >= cfg.exclusive_min_level
            and (not holder or holder == profile.user_id)
        )
        milestones = self.engine.storage.list_milestones(role_key, user_id, limit=2)
        events = self.engine.storage.list_events(role_key, user_id, limit=5)
        trend = self.engine.storage.get_daily_trend(role_key, user_id, days=14)
        avatar_url = f"https://q1.qlogo.cn/g?b=qq&nk={user_id}&s=640" if user_id.isdigit() else ""

        html_doc = render_profile_card_html(
            profile,
            stages,
            effective_mood=eff_mood,
            milestones=milestones,
            trend=trend,
            role_name="羁绊手账",
            theme=cfg.card_theme,
            accent=cfg.card_accent,
            avatar_url=avatar_url,
            config=cfg,
            exclusive_holder_id=holder,
            is_exclusive=is_exclusive,
            sulking_active=sulking_active,
            events=events,
        )
        with tempfile.TemporaryDirectory() as tmp:
            img_path = await self.renderer.render_html_to_png(html_doc, Path(tmp) / "card.png", width=720)
            if img_path is not None:
                yield event.image_result(str(img_path))
                return
        yield event.plain_result(
            render_profile_card_text(profile, stages, effective_mood=eff_mood, milestones=milestones, events=events)
        )

    @filter.regex(r"^\s*/?(?:好感档案|查看印象|关系档案)\s*$")
    async def cmd_bond_archive_text(self, event: AstrMessageEvent):
        event.stop_event()
        role_key, user_id, nickname, scope, group_id = self._resolve_identity(event)
        profile = self.engine.storage.get_or_create_profile(
            role_key, user_id, nickname=nickname, scope=scope, group_id=group_id
        )
        stages = self.engine.storage.load_stages()
        eff_mood = self.engine.current_mood(profile)
        milestones = self.engine.storage.list_milestones(role_key, user_id, limit=2)
        events = self.engine.storage.list_events(role_key, user_id, limit=5)
        yield event.plain_result(
            render_profile_card_text(profile, stages, effective_mood=eff_mood, milestones=milestones, events=events)
        )

    @filter.regex(r"^\s*/?(?:好感榜|羁绊榜)\s*$")
    async def cmd_leaderboard(self, event: AstrMessageEvent):
        event.stop_event()
        role_key, _uid, _nick, _scope, group_id = self._resolve_identity(event)
        profiles = self.engine.storage.list_profiles(role_key=role_key, group_id=group_id or None, limit=10)
        stages = self.engine.storage.load_stages()
        cfg = self.engine.storage.load_config()
        html_doc = render_leaderboard_card_html(
            profiles,
            stages,
            title="群聊羁绊排行" if group_id else "羁绊总榜",
            theme=cfg.card_theme,
            accent=cfg.card_accent,
        )
        with tempfile.TemporaryDirectory() as tmp:
            img_path = await self.renderer.render_html_to_png(html_doc, Path(tmp) / "board.png", width=640)
            if img_path is not None:
                yield event.image_result(str(img_path))
                return
        yield event.plain_result(render_leaderboard_card_text(profiles, stages))

    async def terminate(self) -> None:
        try:
            await self.evaluator.flush_all()
        except Exception:
            pass
        await self.renderer.close()
