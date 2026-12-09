"""Async buffered batch evaluator using a dedicated lightweight LLM slot."""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from .engine import BondEngine, clamp, resolve_stage
from .models import ApplyOutcome, EvaluationDraft, StageConfig

LLMCallback = Callable[[str, str], Awaitable[str]]
BreakthroughCallback = Callable[[ApplyOutcome, dict[str, Any]], Awaitable[None]]


EVALUATOR_SYSTEM_PROMPT = """你是一个细腻、克制、客观的「角色关系与好感度评估器」。
你会阅读角色与某位用户在最近几轮中的真实互动，严格按 JSON 输出本批次的关系变化。

分量参考（选最贴近的一条给确定数字，不要一律判 1，也不要一律判 2）：
- 寒暄 / 接梗 / 发表情包 / 无信息量的一两句 = 1
- 主动分享日常 / 主动来找你说话 / 轻松打闹 = 2
- 深夜特意来倾诉 / 明显关心你的身体或情绪 = 3
- 聊得比平时深入 / 认真回应并记住细节 = 4
- 花时间帮你做事 / 为你付出可见成本 = 5
- 袒露压在心里的心事 / 在冲突里坚定站你这边 / 长期承诺 = 6~8
- 敷衍 / 冒犯 / 冷暴力 = 负分（-1 ~ -12）

其他字段规则：
1. 三维子属性：intimacy_delta（亲密，-5~+6）、trust_delta（信任，-6~+6）、familiarity_delta（熟悉，0~+4）、mood_delta（短期情绪温度，-25~+25）。
2. reason（必填，具体不空泛）：写清具体发生了什么（如“晨间主动道早安并关心作息”），禁止只写“聊得很开心/氛围不错”。
3. stable_impression（选填，写了才覆盖）：仅当长期稳定印象有实质推进时才写一句概括（≤120字），否则留空 ""。
4. interaction_hint（选填，写了才覆盖）：仅当当下相处模式/互动方向有变化时才写一句短提示（如“亲昵日常，继续撒娇打闹”），否则留空 ""。
5. new_tags（选填数组）：仅当出现值得保留的新关系标签（如“专属称呼”“撒糖日常”“夜聊搭子”）时才填入 1~2 个短词，否则留 []。
6. milestone：绝大多数普通聊天填 null；仅当发生真正值得珍藏的关系转折、重要约定或感动名场面时，填 {"title": "≤16字标题", "summary": "一句简短记录"}。
7. character_note：用角色第一人称写一句 15~45 字的手账寄语（不要出现系统术语或数字）。

只输出合法 JSON，不要输出任何额外说明或 Markdown 解释：
{
  "affinity_delta": 0,
  "intimacy_delta": 0,
  "trust_delta": 0,
  "familiarity_delta": 0,
  "mood_delta": 0,
  "reason": "具体变动原因",
  "stable_impression": "",
  "interaction_hint": "",
  "new_tags": [],
  "milestone": null,
  "character_note": "角色第一人称寄语"
}"""


def parse_evaluation_json(raw_text: str) -> EvaluationDraft | None:
    """Defensively extract and clamp an EvaluationDraft from raw LLM text."""
    if not raw_text or not isinstance(raw_text, str):
        return None
    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start : end + 1]
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None

    def _num(key: str, low: float, high: float) -> float:
        val = data.get(key, 0.0)
        try:
            f = float(val)
        except (TypeError, ValueError):
            return 0.0
        if f != f:  # NaN
            return 0.0
        return round(clamp(f, low, high), 2)

    ms = data.get("milestone")
    ms_title = ""
    ms_summary = ""
    if isinstance(ms, dict):
        ms_title = str(ms.get("title") or "").strip()[:60]
        ms_summary = str(ms.get("summary") or "").strip()[:200]

    raw_tags = data.get("new_tags") or data.get("tags") or []
    if isinstance(raw_tags, str):
        parsed_tags = [t.strip()[:24] for t in raw_tags.replace("、", ",").replace("，", ",").split(",") if t.strip()]
    elif isinstance(raw_tags, list):
        parsed_tags = [str(t).strip()[:24] for t in raw_tags if str(t).strip()]
    else:
        parsed_tags = []

    return EvaluationDraft(
        affinity_delta=_num("affinity_delta", -15.0, 15.0),
        intimacy_delta=_num("intimacy_delta", -6.0, 6.0),
        trust_delta=_num("trust_delta", -8.0, 6.0),
        familiarity_delta=_num("familiarity_delta", -2.0, 5.0),
        mood_delta=_num("mood_delta", -30.0, 30.0),
        reason=str(data.get("reason") or "").strip()[:200],
        milestone_title=ms_title,
        milestone_summary=ms_summary,
        character_note=str(data.get("character_note") or "").strip()[:160],
        stable_impression=str(data.get("stable_impression") or "").strip()[:240],
        interaction_hint=str(data.get("interaction_hint") or "").strip()[:200],
        new_tags=parsed_tags[:6],
    )


@dataclass
class BufferedTurn:
    user_text: str
    assistant_text: str
    timestamp: str


@dataclass
class SessionBuffer:
    role_key: str
    user_id: str
    nickname: str
    scope: str
    group_id: str
    meta: dict[str, Any] = field(default_factory=dict)
    turns: list[BufferedTurn] = field(default_factory=list)
    idle_task: asyncio.Task[None] | None = None


class BatchBondEvaluator:
    """Collects dialogue turns and evaluates them asynchronously in batches."""

    def __init__(
        self,
        engine: BondEngine,
        llm_call: LLMCallback,
        on_breakthrough: BreakthroughCallback | None = None,
    ) -> None:
        self.engine = engine
        self.llm_call = llm_call
        self.on_breakthrough = on_breakthrough
        self._buffers: dict[tuple[str, str, str], SessionBuffer] = {}
        self._locks: dict[tuple[str, str, str], asyncio.Lock] = {}

    def _key(self, role_key: str, scope: str, user_id: str) -> tuple[str, str, str]:
        return (role_key, scope, user_id)

    def _lock_for(self, key: tuple[str, str, str]) -> asyncio.Lock:
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    async def enqueue_turn(
        self,
        *,
        role_key: str,
        user_id: str,
        nickname: str,
        scope: str,
        group_id: str,
        user_text: str,
        assistant_text: str,
        meta: dict[str, Any] | None = None,
    ) -> ApplyOutcome | None:
        """Record one completed turn; flushes immediately if batch_turns is reached."""
        u_txt = (user_text or "").strip()
        a_txt = (assistant_text or "").strip()
        if not u_txt and not a_txt:
            return None

        key = self._key(role_key, scope, user_id)
        cfg = self.engine.storage.load_config()
        buf = self._buffers.get(key)
        if buf is None:
            buf = SessionBuffer(
                role_key=role_key,
                user_id=user_id,
                nickname=nickname,
                scope=scope,
                group_id=group_id,
                meta=dict(meta or {}),
            )
            self._buffers[key] = buf
        else:
            if nickname:
                buf.nickname = nickname
            if group_id:
                buf.group_id = group_id
            if meta:
                buf.meta.update(meta)

        buf.turns.append(
            BufferedTurn(
                user_text=u_txt[:500],
                assistant_text=a_txt[:500],
                timestamp=datetime.now(timezone.utc).strftime("%H:%M"),
            )
        )

        # Cancel previous idle timer
        if buf.idle_task and not buf.idle_task.done():
            buf.idle_task.cancel()
            buf.idle_task = None

        batch_turns = max(1, int(cfg.batch_turns))
        if len(buf.turns) >= batch_turns:
            return await self.flush_key(key)

        idle_sec = max(5, int(cfg.idle_seconds))
        buf.idle_task = asyncio.create_task(self._idle_wait_and_flush(key, idle_sec))
        return None

    async def _idle_wait_and_flush(self, key: tuple[str, str, str], delay: int) -> None:
        try:
            await asyncio.sleep(delay)
            await self.flush_key(key)
        except asyncio.CancelledError:
            return

    def _build_user_prompt(self, buf: SessionBuffer, stage: StageConfig, affinity: float) -> str:
        lines = [
            f"场景：{'私聊' if buf.scope == 'private' else '群聊'}",
            f"对象：{buf.nickname or buf.user_id}（当前阶段：{stage.name}，主好感：{affinity:.1f}）",
            "本批次对话记录：",
        ]
        for idx, t in enumerate(buf.turns, 1):
            lines.append(f"[{idx}] 用户：{t.user_text}")
            lines.append(f"[{idx}] 角色：{t.assistant_text}")
        return "\n".join(lines)

    async def flush_key(self, key: tuple[str, str, str]) -> ApplyOutcome | None:
        async with self._lock_for(key):
            buf = self._buffers.pop(key, None)
            if buf is None or not buf.turns:
                return None
            current_task = asyncio.current_task()
            if buf.idle_task and buf.idle_task is not current_task and not buf.idle_task.done():
                buf.idle_task.cancel()
            buf.idle_task = None

            profile = self.engine.storage.get_or_create_profile(
                buf.role_key,
                buf.user_id,
                nickname=buf.nickname,
                scope=buf.scope,
                group_id=buf.group_id,
            )
            stages = self.engine.storage.load_stages()
            stage = resolve_stage(profile, stages)
            user_prompt = self._build_user_prompt(buf, stage, profile.affinity)

            raw = await self.llm_call(EVALUATOR_SYSTEM_PROMPT, user_prompt)
            draft = parse_evaluation_json(raw)
            if draft is None:
                return None

            outcome = self.engine.apply_evaluation(
                buf.role_key,
                buf.user_id,
                draft,
                nickname=buf.nickname,
                scope=buf.scope,
                group_id=buf.group_id,
                user_texts=[t.user_text for t in buf.turns],
            )

            cfg = self.engine.storage.load_config()
            if (
                cfg.notify_on_breakthrough
                and self.on_breakthrough is not None
                and (outcome.leveled_up or outcome.milestones_created)
            ):
                await self.on_breakthrough(outcome, buf.meta)
            return outcome

    async def flush_all(self) -> list[ApplyOutcome]:
        outcomes: list[ApplyOutcome] = []
        for key in list(self._buffers.keys()):
            res = await self.flush_key(key)
            if res is not None:
                outcomes.append(res)
        return outcomes

    def pending_count(self) -> int:
        return sum(len(b.turns) for b in self._buffers.values())
