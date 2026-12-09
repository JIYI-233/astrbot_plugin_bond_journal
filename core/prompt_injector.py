"""Compact <bond_context> builder injected into main chat LLM requests."""

from __future__ import annotations

from datetime import datetime, timezone

from .engine import BondEngine, mood_label, resolve_stage


def build_bond_context(
    engine: BondEngine,
    *,
    role_key: str,
    user_id: str,
    nickname: str = "",
    user_message: str = "",
    now: datetime | None = None,
) -> str:
    """Build a concise natural-language relationship & secret-gating hint for the main LLM.

    Never exposes raw score numbers or system scoring rules so the role stays in-character.
    """
    profile = engine.storage.get_profile(role_key, user_id)
    if profile is None:
        return ""

    now = now or datetime.now(timezone.utc)
    cfg = engine.storage.load_config()
    stages = engine.storage.load_stages()
    holder = engine.effective_exclusive_holder(role_key, config=cfg)
    stage = resolve_stage(profile, stages, config=cfg, exclusive_holder_id=holder)
    eff_mood = engine.current_mood(profile, now=now, config=cfg)
    sulking = engine.is_sulking_active(profile, now=now, config=cfg)
    is_exclusive = bool(cfg.exclusive_mode and stage.level >= cfg.exclusive_min_level and (not holder or holder == profile.user_id))
    address = profile.custom_address or stage.default_address or nickname or user_id
    milestones = engine.storage.list_milestones(role_key, user_id, limit=2)

    stage_tag = f"{stage.name}（专属羁绊）" if is_exclusive else stage.name
    hint_line = profile.interaction_hint or stage.behavior_prompt
    parts = [
        f"当前对话对象：{nickname or user_id}（建议称呼：{address}）",
        f"关系阶段：{stage_tag}（已陪伴 {profile.active_days} 天）",
        f"此刻对Ta的情绪温度：{mood_label(eff_mood)}",
    ]
    if profile.stable_impression:
        parts.append(f"稳定印象：{profile.stable_impression}")
    if hint_line:
        parts.append(f"互动提示：{hint_line}")
    if profile.tags:
        parts.append(f"关系标签：{'、'.join(profile.tags)}")
    if sulking:
        parts.append("情绪提醒：此刻心里正有点小委屈或生闷气，语气可以稍微别扭、收着一点，但内心其实在等对方认真哄自己；如果对方真诚安抚，会慢慢软下来。")
    if milestones:
        recent = "；".join(m.title for m in milestones)
        parts.append(f"近期共同羁绊：{recent}")

    # Disclosure-gated secrets & avoidance block
    secrets = engine.storage.load_secrets()
    if secrets:
        msg_lower = (user_message or "").lower()
        unlocked_lines: list[str] = []
        avoid_lines: list[str] = []
        for sec in secrets:
            if not sec.enabled or not sec.title:
                continue
            matched = (not sec.triggers) or any(t.lower() in msg_lower for t in sec.triggers)
            if not matched:
                continue
            if stage.level >= sec.min_stage and profile.trust >= sec.min_trust:
                if sec.content:
                    unlocked_lines.append(f"- {sec.title}：{sec.content}")
            else:
                avoid_lines.append(f"- {sec.title}（{sec.avoid_hint}）")
        if unlocked_lines:
            parts.append("此刻愿意对Ta敞开心扉提及的心事：\n" + "\n".join(unlocked_lines[:3]))
        if avoid_lines:
            parts.append("关系尚未到火候、暂时不想细说的事（若对方问起请自然避开，不要编造也不要全盘托出）：\n" + "\n".join(avoid_lines[:3]))

    parts.append("提示：自然融入语气即可，不要在回复中提及好感度数值或系统标签。")
    return "<bond_context>\n" + "\n".join(parts) + "\n</bond_context>"
