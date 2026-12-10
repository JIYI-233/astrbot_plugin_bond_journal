"""Domain models and default 8-stage progression configuration for Bond Journal."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


@dataclass
class StageConfig:
    level: int
    name: str
    min_affinity: float
    min_intimacy: float = 0.0
    min_trust: float = 0.0
    min_familiarity: float = 0.0
    min_active_days: int = 0
    badge_color: str = "#6B9080"
    default_address: str = ""
    behavior_prompt: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StageConfig":
        return cls(
            level=int(data["level"]),
            name=str(data["name"]),
            min_affinity=float(data.get("min_affinity", 0.0)),
            min_intimacy=float(data.get("min_intimacy", 0.0)),
            min_trust=float(data.get("min_trust", 0.0)),
            min_familiarity=float(data.get("min_familiarity", 0.0)),
            min_active_days=int(data.get("min_active_days", 0)),
            badge_color=str(data.get("badge_color", "#6B9080")),
            default_address=str(data.get("default_address", "")),
            behavior_prompt=str(data.get("behavior_prompt", "")),
        )


DEFAULT_STAGES: tuple[StageConfig, ...] = (
    StageConfig(
        level=1,
        name="初遇陌生",
        min_affinity=0.0,
        badge_color="#94A3B8",
        behavior_prompt="保持礼貌分寸与轻微好奇，不主动越界亲近。",
    ),
    StageConfig(
        level=2,
        name="渐生初识",
        min_affinity=50.0,
        badge_color="#7FB069",
        behavior_prompt="态度自然放松，愿意接话闲聊并记住对方的基本喜好。",
    ),
    StageConfig(
        level=3,
        name="日渐熟悉",
        min_affinity=150.0,
        min_familiarity=20.0,
        badge_color="#5FA8D3",
        behavior_prompt="会主动分享琐碎日常、开轻松的小玩笑，氛围熟络。",
    ),
    StageConfig(
        level=4,
        name="心生亲近",
        min_affinity=300.0,
        min_intimacy=35.0,
        badge_color="#E09F7D",
        behavior_prompt="语气更亲昵柔和，会自然关心对方的作息、心情与小习惯。",
    ),
    StageConfig(
        level=5,
        name="彼此信赖",
        min_affinity=500.0,
        min_trust=50.0,
        badge_color="#8E7DBE",
        behavior_prompt="愿意吐露真实的脆弱与心事，珍视彼此的约定与信任。",
    ),
    StageConfig(
        level=6,
        name="悄悄心动",
        min_affinity=700.0,
        min_intimacy=65.0,
        min_trust=60.0,
        badge_color="#E57A96",
        behavior_prompt="偶尔会害羞、轻度吃醋或撒娇，会不经意流露偏爱。",
    ),
    StageConfig(
        level=7,
        name="双向眷恋",
        min_affinity=880.0,
        min_trust=75.0,
        min_active_days=14,
        badge_color="#D96B84",
        behavior_prompt="有明显的偏爱与护短，习惯把对方放进自己的生活计划里。",
    ),
    StageConfig(
        level=8,
        name="永恒羁绊",
        min_affinity=1000.0,
        min_intimacy=85.0,
        min_trust=85.0,
        min_familiarity=85.0,
        min_active_days=30,
        badge_color="#C88D55",
        behavior_prompt="深度默契与安心感，把对方视为独一无二的重要存在。",
    ),
)


@dataclass
class SecretItem:
    id: str
    title: str
    triggers: list[str] = field(default_factory=list)
    content: str = ""
    avoid_hint: str = "轻轻岔开话题或一带而过，不深入吐露"
    min_stage: int = 4
    min_trust: float = 0.0
    enabled: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SecretItem":
        raw_triggers = data.get("triggers") or []
        if isinstance(raw_triggers, str):
            triggers = [t.strip() for t in raw_triggers.replace("，", ",").split(",") if t.strip()]
        else:
            triggers = [str(t).strip() for t in raw_triggers if str(t).strip()]
        return cls(
            id=str(data.get("id") or f"sec_{abs(hash(str(data.get('title', '')))) % 100000}"),
            title=str(data.get("title") or "").strip()[:60],
            triggers=triggers,
            content=str(data.get("content") or "").strip()[:400],
            avoid_hint=str(data.get("avoid_hint") or "轻轻岔开话题或一带而过，不深入吐露").strip()[:120],
            min_stage=max(1, int(data.get("min_stage", 4))),
            min_trust=max(0.0, min(100.0, float(data.get("min_trust", 0.0)))),
            enabled=bool(data.get("enabled", True)),
        )


@dataclass
class EngineConfig:
    evaluator_provider_id: str = ""
    batch_turns: int = 4
    idle_seconds: int = 300
    private_weight: float = 1.0
    group_weight: float = 0.35
    daily_affinity_cap: float = 35.0
    mood_half_life_hours: float = 12.0
    notify_on_breakthrough: bool = True
    inject_prompt_context: bool = True
    card_theme: str = "light"
    card_accent: str = "sage"
    timezone_name: str = "Asia/Shanghai"
    # Feature 1: Exclusive relationship & private-only stage lock
    private_only_min_level: int = 6
    exclusive_mode: bool = True
    exclusive_min_level: int = 7
    exclusive_user_id: str = ""
    # Feature 2: Sulking & reconciliation emotional loop
    sulking_threshold: float = -40.0
    reconcile_threshold: float = 10.0
    reconcile_trust_bonus: float = 3.0
    # Feature 3: Anti-farming guardrails (vague reason & begging interception)
    block_vague_reason: bool = True
    block_begging_affinity: bool = True
    max_tags: int = 6

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EngineConfig":
        valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**valid)


@dataclass
class BondProfile:
    role_key: str
    user_id: str
    nickname: str = ""
    custom_address: str = ""
    affinity: float = 0.0
    intimacy: float = 0.0
    trust: float = 0.0
    familiarity: float = 0.0
    mood_temp: float = 0.0
    stage_level: int = 1
    active_days: int = 0
    streak_days: int = 0
    last_active_day: str = ""
    last_group_id: str = ""
    last_scope: str = "private"
    has_private_interaction: bool = False
    sulking: bool = False
    sulking_since: str = ""
    reconcile_count: int = 0
    stable_impression: str = ""
    interaction_hint: str = ""
    tags: list[str] = field(default_factory=list)
    last_reason: str = ""
    latest_note: str = ""
    mood_updated_at: str = field(default_factory=utc_now_iso)
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BondEvent:
    id: int | None
    role_key: str
    user_id: str
    scope: str
    group_id: str
    affinity_delta: float
    intimacy_delta: float
    trust_delta: float
    familiarity_delta: float
    mood_delta: float
    affinity_after: float
    reason: str
    character_note: str
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Milestone:
    id: int | None
    role_key: str
    user_id: str
    kind: str  # "stage_up" | "milestone" | "manual"
    title: str
    summary: str
    character_note: str
    stage_level: int
    affinity_snapshot: float
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EvaluationDraft:
    affinity_delta: float = 0.0
    intimacy_delta: float = 0.0
    trust_delta: float = 0.0
    familiarity_delta: float = 0.0
    mood_delta: float = 0.0
    reason: str = ""
    milestone_title: str = ""
    milestone_summary: str = ""
    character_note: str = ""
    stable_impression: str = ""
    interaction_hint: str = ""
    custom_address: str = ""
    new_tags: list[str] = field(default_factory=list)
    replace_tags: list[str] = field(default_factory=list)


@dataclass
class ApplyOutcome:
    profile: BondProfile
    event: BondEvent
    old_stage: StageConfig
    new_stage: StageConfig
    leveled_up: bool
    milestones_created: list[Milestone] = field(default_factory=list)
    effective_mood: float = 0.0
    entered_sulking: bool = False
    reconciled: bool = False
    is_exclusive_holder: bool = False
    guardrail_blocked: str = ""
