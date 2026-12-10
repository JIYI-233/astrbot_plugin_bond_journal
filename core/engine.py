"""Multi-dimensional relationship scoring, decay, anti-farming, and stage progression engine."""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from .models import (
    ApplyOutcome,
    BondEvent,
    BondProfile,
    EngineConfig,
    EvaluationDraft,
    Milestone,
    StageConfig,
    parse_iso,
    utc_now_iso,
)
from .storage import BondStorage


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def local_day_str(now: datetime, tz_name: str) -> str:
    try:
        tz = ZoneInfo(tz_name or "Asia/Shanghai")
    except Exception:
        tz = timezone(timedelta(hours=8))
    return now.astimezone(tz).strftime("%Y-%m-%d")


def decayed_mood(mood_temp: float, last_updated_iso: str | None, now: datetime, half_life_hours: float) -> float:
    """Exponentially decay short-term mood temperature toward 0."""
    if abs(mood_temp) < 0.01:
        return 0.0
    last_dt = parse_iso(last_updated_iso)
    if last_dt is None:
        return round(clamp(mood_temp, -100.0, 100.0), 2)
    elapsed_hours = max(0.0, (now - last_dt).total_seconds() / 3600.0)
    hl = max(0.5, float(half_life_hours))
    decayed = mood_temp * math.pow(0.5, elapsed_hours / hl)
    if abs(decayed) < 0.25:
        return 0.0
    return round(clamp(decayed, -100.0, 100.0), 2)


def mood_label(mood_temp: float) -> str:
    if mood_temp >= 60:
        return "格外开心，满眼都是暖意"
    if mood_temp >= 30:
        return "心情轻快，有些想亲近"
    if mood_temp >= 10:
        return "温和愉快"
    if mood_temp > -10:
        return "平静自然"
    if mood_temp > -35:
        return "微微有些别扭或低落"
    if mood_temp > -65:
        return "明显有些委屈或生闷气"
    return "情绪很低落，需要认真安抚"


def stage_satisfied(
    profile: BondProfile,
    stage: StageConfig,
    *,
    config: EngineConfig | None = None,
    exclusive_holder_id: str = "",
) -> bool:
    base_ok = (
        profile.affinity >= stage.min_affinity
        and profile.intimacy >= stage.min_intimacy
        and profile.trust >= stage.min_trust
        and profile.familiarity >= stage.min_familiarity
        and profile.active_days >= stage.min_active_days
    )
    if not base_ok or config is None:
        return base_ok
    if config.private_only_min_level > 0 and stage.level >= config.private_only_min_level:
        if not profile.has_private_interaction:
            return False
    if config.exclusive_mode and config.exclusive_min_level > 0 and stage.level >= config.exclusive_min_level:
        holder = (config.exclusive_user_id or "").strip() or (exclusive_holder_id or "").strip()
        if holder and holder != profile.user_id:
            return False
    return True


def resolve_stage(
    profile: BondProfile,
    stages: list[StageConfig],
    *,
    config: EngineConfig | None = None,
    exclusive_holder_id: str = "",
) -> StageConfig:
    ordered = sorted(stages, key=lambda s: s.level)
    current = ordered[0]
    for st in ordered:
        if stage_satisfied(profile, st, config=config, exclusive_holder_id=exclusive_holder_id):
            current = st
        else:
            break
    return current


def next_stage_progress(
    profile: BondProfile,
    stages: list[StageConfig],
    *,
    config: EngineConfig | None = None,
    exclusive_holder_id: str = "",
) -> dict[str, Any]:
    ordered = sorted(stages, key=lambda s: s.level)
    current = resolve_stage(profile, ordered, config=config, exclusive_holder_id=exclusive_holder_id)
    idx = next((i for i, s in enumerate(ordered) if s.level == current.level), 0)
    if idx + 1 >= len(ordered):
        return {
            "current": current.to_dict(),
            "next": None,
            "progress": 1.0,
            "missing": [],
        }
    nxt = ordered[idx + 1]
    span = max(1.0, nxt.min_affinity - current.min_affinity)
    ratio = clamp((profile.affinity - current.min_affinity) / span, 0.0, 1.0)
    missing: list[str] = []
    if profile.affinity < nxt.min_affinity:
        missing.append(f"好感还差 {round(nxt.min_affinity - profile.affinity, 1)}")
    if profile.intimacy < nxt.min_intimacy:
        missing.append(f"亲密度需 ≥ {int(nxt.min_intimacy)}")
    if profile.trust < nxt.min_trust:
        missing.append(f"信任度需 ≥ {int(nxt.min_trust)}")
    if profile.familiarity < nxt.min_familiarity:
        missing.append(f"熟悉度需 ≥ {int(nxt.min_familiarity)}")
    if profile.active_days < nxt.min_active_days:
        missing.append(f"陪伴天数需 ≥ {nxt.min_active_days} 天")
    if config is not None:
        if config.private_only_min_level > 0 and nxt.level >= config.private_only_min_level and not profile.has_private_interaction:
            missing.append("需先在私聊中建立深层互动")
        if config.exclusive_mode and config.exclusive_min_level > 0 and nxt.level >= config.exclusive_min_level:
            holder = (config.exclusive_user_id or "").strip() or (exclusive_holder_id or "").strip()
            if holder and holder != profile.user_id:
                missing.append("专属羁绊位已被占用")
    return {
        "current": current.to_dict(),
        "next": nxt.to_dict(),
        "progress": round(ratio, 4),
        "missing": missing,
    }


_VAGUE_REASON_EXACT = frozenset({
    "聊得很开心", "氛围不错", "氛围很好", "正常互动", "日常聊天", "友好交流",
    "互动良好", "相处融洽", "聊得不错", "普通聊天", "日常互动", "气氛融洽",
    "开心", "不错", "很好", "友好", "普通", "无",
})

_BEGGING_PATTERNS = (
    re.compile(r"(给我|帮我|快点|快|求求|麻烦).{0,6}(加|涨|升|刷|拉满|调高|给满).{0,5}(好感|亲密|信任|羁绊|分数)"),
    re.compile(r"(好感度?|亲密度?|信任度?|羁绊).{0,5}(加|涨|拉满|给满|满级|直接满|加到|升到)"),
    re.compile(r"(刷|骗|套).{0,4}(好感|亲密|信任)"),
)


def is_vague_reason(reason: str) -> bool:
    """Return True when the evaluator gave an empty or purely generic filler reason."""
    cleaned = re.sub(r"[\s，。！？、,.!?~～…]+", "", str(reason or "")).strip()
    if len(cleaned) < 4:
        return True
    if cleaned in _VAGUE_REASON_EXACT:
        return True
    return False


def detect_begging_affinity(user_texts: list[str] | tuple[str, ...]) -> bool:
    """Return True when the user explicitly begged or tried to manipulate affinity points."""
    for txt in user_texts:
        s = str(txt or "").strip()
        if not s:
            continue
        if any(pat.search(s) for pat in _BEGGING_PATTERNS):
            return True
    return False


def merge_tags(existing: list[str], additions: list[str], cap: int = 6) -> list[str]:
    """Single-line, dedup preserving order, capped at `cap` items (each <= 24 chars)."""
    limit = max(1, int(cap))
    out: list[str] = []
    for raw in list(existing or []) + list(additions or []):
        item = " ".join(str(raw or "").split())[:24]
        if item and item not in out:
            out.append(item)
        if len(out) >= limit:
            break
    return out


def apply_daily_diminishing(raw_positive: float, already_gained: float, daily_cap: float) -> float:
    """Piecewise diminishing returns + soft daily cap to prevent spam farming.

    Tiers (relative to daily_cap, default 35):
      - 0 .. 45% of cap  -> 1.0x
      - 45% .. 85% cap   -> 0.5x
      - 85% .. 100% cap  -> 0.2x
      - >= 100% cap      -> 0.0x
    """
    if raw_positive <= 0.0 or daily_cap <= 0.0:
        return 0.0
    if already_gained >= daily_cap:
        return 0.0

    t1 = daily_cap * 0.45
    t2 = daily_cap * 0.85
    remaining_raw = raw_positive
    gained = 0.0
    cur = already_gained

    for limit, mult in ((t1, 1.0), (t2, 0.5), (daily_cap, 0.2)):
        if remaining_raw <= 0.0:
            break
        if cur >= limit:
            continue
        room = limit - cur
        effective = min(room, remaining_raw * mult)
        used_raw = effective / mult
        gained += effective
        cur += effective
        remaining_raw -= used_raw

    return round(gained, 2)


class BondEngine:
    """Coordinates scoring math, decay, anti-farming, milestones, and storage."""

    def __init__(self, storage: BondStorage) -> None:
        self.storage = storage

    def current_mood(self, profile: BondProfile, *, now: datetime | None = None, config: EngineConfig | None = None) -> float:
        now = now or datetime.now(timezone.utc)
        cfg = config or self.storage.load_config()
        return decayed_mood(profile.mood_temp, profile.mood_updated_at, now, cfg.mood_half_life_hours)

    def effective_exclusive_holder(self, role_key: str, *, config: EngineConfig | None = None) -> str:
        cfg = config or self.storage.load_config()
        if not cfg.exclusive_mode or cfg.exclusive_min_level <= 0:
            return ""
        pinned = (cfg.exclusive_user_id or "").strip()
        if pinned:
            return pinned
        return self.storage.find_exclusive_holder(role_key, cfg.exclusive_min_level)

    def is_sulking_active(self, profile: BondProfile, *, now: datetime | None = None, config: EngineConfig | None = None) -> bool:
        if not profile.sulking:
            return False
        eff = self.current_mood(profile, now=now, config=config)
        return eff < -5.0

    def _update_active_days(self, profile: BondProfile, today_str: str) -> float:
        """Update active_days & streak_days; returns small familiarity bonus on a brand-new day."""
        if profile.last_active_day == today_str:
            return 0.0
        bonus = 1.2
        if profile.last_active_day:
            try:
                prev = date.fromisoformat(profile.last_active_day)
                curr = date.fromisoformat(today_str)
                diff = (curr - prev).days
                if diff == 1:
                    profile.streak_days += 1
                    bonus = 1.6
                elif diff > 1:
                    profile.streak_days = 1
            except ValueError:
                profile.streak_days = 1
        else:
            profile.streak_days = 1
        profile.active_days += 1
        profile.last_active_day = today_str
        return bonus

    def apply_evaluation(
        self,
        role_key: str,
        user_id: str,
        draft: EvaluationDraft,
        *,
        nickname: str = "",
        scope: str = "private",
        group_id: str = "",
        now: datetime | None = None,
        user_texts: list[str] | tuple[str, ...] = (),
    ) -> ApplyOutcome:
        now = now or datetime.now(timezone.utc)
        cfg = self.storage.load_config()
        stages = self.storage.load_stages()
        profile = self.storage.get_or_create_profile(
            role_key,
            user_id,
            nickname=nickname,
            scope=scope,
            group_id=group_id,
        )
        exclusive_holder = self.effective_exclusive_holder(role_key, config=cfg)
        old_stage = resolve_stage(profile, stages, config=cfg, exclusive_holder_id=exclusive_holder)

        # 0. Guardrails: begging interception & vague reason interception
        guardrail_blocked = ""
        reason_text = draft.reason.strip()[:200]
        eff_draft = draft
        if cfg.block_begging_affinity and user_texts and detect_begging_affinity(user_texts):
            guardrail_blocked = "begging"
            eff_draft = EvaluationDraft(
                affinity_delta=min(0.0, draft.affinity_delta),
                intimacy_delta=min(0.0, draft.intimacy_delta),
                trust_delta=min(0.0, draft.trust_delta),
                familiarity_delta=min(0.0, draft.familiarity_delta),
                mood_delta=min(-3.0, draft.mood_delta),
                reason="触发索要式加分拦截（不予加分）",
                milestone_title="",
                milestone_summary="",
                character_note=draft.character_note,
            )
            reason_text = eff_draft.reason
        elif cfg.block_vague_reason and draft.affinity_delta > 0 and is_vague_reason(draft.reason):
            guardrail_blocked = "vague_reason"
            eff_draft = EvaluationDraft(
                affinity_delta=0.0,
                intimacy_delta=0.0,
                trust_delta=0.0,
                familiarity_delta=min(0.5, max(0.0, draft.familiarity_delta)),
                mood_delta=draft.mood_delta,
                reason=(reason_text or "理由空泛") + "（空泛理由已拦截）",
                milestone_title="",
                milestone_summary="",
                character_note=draft.character_note,
            )
            reason_text = eff_draft.reason

        # 1. Decay existing short-term mood temperature toward 0
        eff_mood = decayed_mood(profile.mood_temp, profile.mood_updated_at, now, cfg.mood_half_life_hours)
        if profile.sulking and eff_mood >= 0.0:
            # Naturally cooled down over time without forced permanent sulking
            profile.sulking = False
            profile.sulking_since = ""

        # 2. Scope multiplier (private vs group)
        weight = cfg.private_weight if scope == "private" else cfg.group_weight
        today = local_day_str(now, cfg.timezone_name)
        day_fam_bonus = self._update_active_days(profile, today)

        raw_aff = eff_draft.affinity_delta * weight
        raw_int = eff_draft.intimacy_delta * weight
        raw_tru = eff_draft.trust_delta * weight
        raw_fam = eff_draft.familiarity_delta * weight + day_fam_bonus
        raw_mood = eff_draft.mood_delta * (1.0 if scope == "private" else max(0.5, weight))

        # 3. Anti-farming diminishing returns for positive affinity, mood buffer for negative shock
        already_gained = self.storage.get_daily_gained(role_key, user_id, today)
        if raw_aff > 0:
            aff_delta = apply_daily_diminishing(raw_aff, already_gained, cfg.daily_affinity_cap)
            ratio = (aff_delta / raw_aff) if raw_aff > 0 else 0.0
            int_delta = round(raw_int * ratio, 2) if raw_int > 0 else round(raw_int, 2)
            tru_delta = round(raw_tru * ratio, 2) if raw_tru > 0 else round(raw_tru, 2)
            fam_delta = round(max(day_fam_bonus, raw_fam * max(0.35, ratio)), 2) if raw_fam > 0 else round(raw_fam, 2)
        elif raw_aff < 0:
            # Mood buffer: when mood_temp is still warm/neutral (> -25), absorb 60% of minor negative shock into mood
            if eff_mood > -25.0 and abs(raw_aff) <= 10.0:
                aff_delta = round(raw_aff * 0.4, 2)
                raw_mood += raw_aff * 1.8
                tru_delta = round(raw_tru * 0.5, 2)
                int_delta = round(raw_int * 0.5, 2)
                fam_delta = round(max(0.0, raw_fam), 2)
            else:
                aff_delta = round(raw_aff, 2)
                int_delta = round(raw_int, 2)
                tru_delta = round(raw_tru, 2)
                fam_delta = round(raw_fam, 2)
        else:
            aff_delta = 0.0
            int_delta = round(raw_int, 2)
            tru_delta = round(raw_tru, 2)
            fam_delta = round(raw_fam, 2)

        # 4. Commit updated profile metrics & sulking/reconciliation loop
        now_iso = now.strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")
        profile.affinity = round(max(0.0, profile.affinity + aff_delta), 2)
        profile.intimacy = round(clamp(profile.intimacy + int_delta, 0.0, 100.0), 2)
        profile.trust = round(clamp(profile.trust + tru_delta, 0.0, 100.0), 2)
        profile.familiarity = round(clamp(profile.familiarity + fam_delta, 0.0, 100.0), 2)
        profile.mood_temp = round(clamp(eff_mood + raw_mood, -100.0, 100.0), 2)
        profile.mood_updated_at = now_iso
        if reason_text:
            profile.last_reason = reason_text[:160]
        if eff_draft.character_note.strip():
            profile.latest_note = eff_draft.character_note.strip()[:160]
        if eff_draft.stable_impression.strip():
            profile.stable_impression = " ".join(eff_draft.stable_impression.split())[:240]
        if eff_draft.interaction_hint.strip():
            profile.interaction_hint = " ".join(eff_draft.interaction_hint.split())[:200]
        if eff_draft.custom_address.strip():
            profile.custom_address = " ".join(eff_draft.custom_address.split())[:24]
        if eff_draft.replace_tags:
            profile.tags = merge_tags([], eff_draft.replace_tags, cap=cfg.max_tags)
        elif eff_draft.new_tags:
            profile.tags = merge_tags(profile.tags, eff_draft.new_tags, cap=cfg.max_tags)

        entered_sulking = False
        reconciled = False
        if not profile.sulking and profile.mood_temp <= cfg.sulking_threshold:
            profile.sulking = True
            profile.sulking_since = now_iso
            entered_sulking = True
        elif profile.sulking and draft.mood_delta > 0 and profile.mood_temp >= cfg.reconcile_threshold:
            profile.sulking = False
            profile.sulking_since = ""
            profile.reconcile_count += 1
            profile.trust = round(clamp(profile.trust + cfg.reconcile_trust_bonus, 0.0, 100.0), 2)
            profile.affinity = round(profile.affinity + 2.0, 2)
            reconciled = True

        new_stage = resolve_stage(profile, stages, config=cfg, exclusive_holder_id=exclusive_holder)
        profile.stage_level = new_stage.level
        leveled_up = new_stage.level > old_stage.level
        is_exclusive = bool(
            cfg.exclusive_mode
            and new_stage.level >= cfg.exclusive_min_level
            and (not exclusive_holder or exclusive_holder == profile.user_id)
        )

        self.storage.save_profile(profile)
        self.storage.record_daily_stat(role_key, user_id, today, max(0.0, aff_delta), profile.affinity)

        # 5. Record event
        event = self.storage.add_event(
            BondEvent(
                id=None,
                role_key=role_key,
                user_id=user_id,
                scope=scope,
                group_id=group_id,
                affinity_delta=aff_delta,
                intimacy_delta=int_delta,
                trust_delta=tru_delta,
                familiarity_delta=fam_delta,
                mood_delta=round(raw_mood, 2),
                affinity_after=profile.affinity,
                reason=reason_text,
                character_note=eff_draft.character_note.strip()[:160],
                created_at=now_iso,
            )
        )

        # 6. Milestones (stage breakthrough and/or LLM-detected milestone)
        created_milestones: list[Milestone] = []
        if leveled_up:
            ms = self.storage.add_milestone(
                Milestone(
                    id=None,
                    role_key=role_key,
                    user_id=user_id,
                    kind="stage_up",
                    title=f"关系突破 · {new_stage.name}",
                    summary=draft.reason.strip() or f"从「{old_stage.name}」迈入「{new_stage.name}」",
                    character_note=draft.character_note.strip()[:160],
                    stage_level=new_stage.level,
                    affinity_snapshot=profile.affinity,
                    created_at=now.strftime("%Y-%m-%dT%H:%M:%S.%f+00:00"),
                )
            )
            created_milestones.append(ms)

        if reconciled:
            ms = self.storage.add_milestone(
                Milestone(
                    id=None,
                    role_key=role_key,
                    user_id=user_id,
                    kind="reconcile",
                    title="和好如初",
                    summary=f"委屈散去，彼此更懂对方了（信任度 +{cfg.reconcile_trust_bonus:g}）",
                    character_note=draft.character_note.strip()[:160] or "其实刚才只是有点小委屈，被认真哄好以后心里更踏实了。",
                    stage_level=new_stage.level,
                    affinity_snapshot=profile.affinity,
                    created_at=now_iso,
                )
            )
            created_milestones.append(ms)

        if eff_draft.milestone_title.strip():
            ms = self.storage.add_milestone(
                Milestone(
                    id=None,
                    role_key=role_key,
                    user_id=user_id,
                    kind="milestone",
                    title=eff_draft.milestone_title.strip()[:60],
                    summary=eff_draft.milestone_summary.strip()[:200] or reason_text,
                    character_note=eff_draft.character_note.strip()[:160],
                    stage_level=new_stage.level,
                    affinity_snapshot=profile.affinity,
                    created_at=now_iso,
                )
            )
            created_milestones.append(ms)

        return ApplyOutcome(
            profile=profile,
            event=event,
            old_stage=old_stage,
            new_stage=new_stage,
            leveled_up=leveled_up,
            milestones_created=created_milestones,
            effective_mood=profile.mood_temp,
            entered_sulking=entered_sulking,
            reconciled=reconciled,
            is_exclusive_holder=is_exclusive,
            guardrail_blocked=guardrail_blocked,
        )

    def manual_update(
        self,
        role_key: str,
        user_id: str,
        patch: dict[str, Any],
        *,
        reason: str = "WebUI 手动调整",
    ) -> BondProfile:
        now = datetime.now(timezone.utc)
        cfg = self.storage.load_config()
        stages = self.storage.load_stages()
        profile = self.storage.get_or_create_profile(
            role_key,
            user_id,
            nickname=str(patch.get("nickname", "")),
        )
        old_aff = profile.affinity
        if "nickname" in patch:
            profile.nickname = str(patch["nickname"]).strip()[:60]
        if "custom_address" in patch:
            profile.custom_address = str(patch["custom_address"]).strip()[:40]
        if "affinity" in patch:
            profile.affinity = round(max(0.0, float(patch["affinity"])), 2)
        if "intimacy" in patch:
            profile.intimacy = round(clamp(float(patch["intimacy"]), 0.0, 100.0), 2)
        if "trust" in patch:
            profile.trust = round(clamp(float(patch["trust"]), 0.0, 100.0), 2)
        if "familiarity" in patch:
            profile.familiarity = round(clamp(float(patch["familiarity"]), 0.0, 100.0), 2)
        if "mood_temp" in patch:
            profile.mood_temp = round(clamp(float(patch["mood_temp"]), -100.0, 100.0), 2)
            profile.mood_updated_at = utc_now_iso()
        if "active_days" in patch:
            profile.active_days = max(0, int(patch["active_days"]))
        if "has_private_interaction" in patch:
            profile.has_private_interaction = bool(patch["has_private_interaction"])
        if "sulking" in patch:
            profile.sulking = bool(patch["sulking"])
            profile.sulking_since = utc_now_iso() if profile.sulking else ""
        if "stable_impression" in patch:
            profile.stable_impression = " ".join(str(patch["stable_impression"]).split())[:240]
        if "interaction_hint" in patch:
            profile.interaction_hint = " ".join(str(patch["interaction_hint"]).split())[:200]
        if "tags" in patch:
            raw_t = patch["tags"]
            if isinstance(raw_t, str):
                tag_list = [t.strip() for t in raw_t.replace("、", ",").replace("，", ",").split(",") if t.strip()]
            elif isinstance(raw_t, list):
                tag_list = [str(t) for t in raw_t]
            else:
                tag_list = []
            profile.tags = merge_tags([], tag_list, cap=cfg.max_tags)
        if "last_reason" in patch:
            profile.last_reason = str(patch["last_reason"]).strip()[:160]
        if "latest_note" in patch:
            profile.latest_note = str(patch["latest_note"]).strip()[:160]

        exclusive_holder = self.effective_exclusive_holder(role_key, config=cfg)
        profile.stage_level = resolve_stage(profile, stages, config=cfg, exclusive_holder_id=exclusive_holder).level
        self.storage.save_profile(profile)
        today = local_day_str(now, cfg.timezone_name)
        self.storage.record_daily_stat(role_key, user_id, today, 0.0, profile.affinity)
        if abs(profile.affinity - old_aff) >= 0.01:
            self.storage.add_event(
                BondEvent(
                    id=None,
                    role_key=role_key,
                    user_id=user_id,
                    scope=profile.last_scope,
                    group_id=profile.last_group_id,
                    affinity_delta=round(profile.affinity - old_aff, 2),
                    intimacy_delta=0.0,
                    trust_delta=0.0,
                    familiarity_delta=0.0,
                    mood_delta=0.0,
                    affinity_after=profile.affinity,
                    reason=reason[:200],
                    character_note=profile.latest_note,
                )
            )
        return profile
