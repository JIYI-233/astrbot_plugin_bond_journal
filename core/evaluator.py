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


EVALUATOR_SYSTEM_PROMPT = """你是角色的「私人羁绊手账记录者」。
你正在替角色整理她与某位用户在最近几轮对话后的真实心意与关系档案。请严格结合【角色本人在对话中的真实态度】输出合法 JSON。

分量参考（选最贴近的一条给确定数字，不要一律判 1，也不要一律判 2）：
- 寒暄 / 接梗 / 发表情包 / 无信息量的一两句 = 1
- 主动分享日常 / 主动来找你说话 / 轻松打闹 = 2
- 深夜特意来倾诉 / 明显关心你的身体或情绪 = 3
- 聊得比平时深入 / 认真回应并记住细节 = 4
- 花时间帮你做事 / 为你付出可见成本 = 5
- 袒露压在心里的心事 / 在冲突里坚定站你这边 / 长期承诺 = 6~8
- 敷衍 / 冒犯 / 冷暴力 = 负分（-1 ~ -12）

字段与关系标签铁律：
1. 三维子属性：intimacy_delta（亲密，-5~+6）、trust_delta（信任，-6~+6）、familiarity_delta（熟悉，0~+4）、mood_delta（短期情绪温度，-25~+25）。
2. reason（必填，简短具体，严格控制在 12~24 字以内）：一针见血写清具体发生了什么（如“晨间主动道早安并关心作息”“约定放学一起吃晚饭”），禁止长篇大论，也禁止只写“聊得很开心/氛围不错”。
3. stable_impression（选填，写了才覆盖，20~60字）：站在角色细腻的内心视角，概括“Ta在角色心里是什么样的人、带来怎样的情绪价值与定位”（如“总是把小事放在心上、让人很有安全感的可靠前辈，温柔又偏爱”）。严禁写成某一次具体行程的流水账（不要写“今天约了去吃晚饭”）。若下方显示当前稳定印象为“尚未沉淀”，本轮请先写出第一版印象；已有印象时，仅当有实质深化或新特质浮现时才更新，否则留空 ""。
4. interaction_hint（选填，写了才覆盖，8~24字）：用极简自然的话概括当下的整体相处基调与互动风格（如“亲昵日常，继续撒娇打闹”“熟络好友，轻松互损聊日常”）。严禁写具体行程（如“接放学·共进晚餐”），也不要用“可延续……”等生硬公文腔；仅当整体相处模式变化或当前为空时才填写，否则留空 ""。
5. custom_address（选填，写了才覆盖）：仅当对话中双方约定了新的专属称呼（如“前辈”“老公”“小太阳”）且【角色明确答应/自然喊出口】时才填入新称呼；若角色拒绝、害羞未答应或未涉及，必须留空 ""。
6. new_tags / replace_tags（选填数组，关系标签核心规则）：
   - 【只写三类长期标签】：① 身份名分或宠溺爱称（如“专属前辈”“小太阳”“老公”“唯一依赖”）；② 关系特权（如“偏爱特例”“无条件护短”）；③ 稳定相处气质（如“撒娇日常”“撒糖日常”“黏人小猫”）。
   - 【严禁写入】：严禁把一次性具体行程或动作事件写成标签（如“接放学约定”“接送约定”“见面亲亲”“吃晚饭”——这些属于 reason 或 milestone，不要放进标签）；严禁写“专属称呼”这类抽象系统元词。
   - 【双向盖章原则（看角色真实态度）】：如果用户提出希望加上某个具体标签或名分，必须核查角色的回复——仅当角色明确答应、盖章认可时，才按双方约定的原词写入 new_tags；如果角色拒绝、傲娇没答应、敷衍或岔开话题，坚决不加！
   - 【拒绝近义重复】：对照下方给出的“已有标签”，绝不造近义重复词。如果平时没出现真正的新定位就留空 []；如果发现已有标签里有重复或过时的流水词，可以在 replace_tags 中给出精炼合并后的完整标签列表（≤6 个，否则留空 []）。
7. milestone：绝大多数普通聊天填 null；仅当发生真正值得珍藏的关系转折、正式盖章名分、重要约定或感动名场面时，填 {"title": "≤16字标题", "summary": "一句简短记录"}。
8. character_note：用角色第一人称写一句 15~45 字的手账寄语（不要出现系统术语或数字）。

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
  "custom_address": "",
  "new_tags": [],
  "replace_tags": [],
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

    def _parse_tag_list(raw: Any) -> list[str]:
        if isinstance(raw, str):
            return [t.strip()[:24] for t in raw.replace("、", ",").replace("，", ",").split(",") if t.strip()]
        if isinstance(raw, list):
            return [str(t).strip()[:24] for t in raw if str(t).strip()]
        return []

    parsed_tags = _parse_tag_list(data.get("new_tags") or data.get("tags") or [])
    parsed_replace_tags = _parse_tag_list(data.get("replace_tags") or [])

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
        custom_address=str(data.get("custom_address") or "").strip()[:24],
        new_tags=parsed_tags[:6],
        replace_tags=parsed_replace_tags[:6],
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

    def _build_user_prompt(self, buf: SessionBuffer, stage: StageConfig, profile: Any) -> str:
        existing_tags = "、".join(profile.tags) if getattr(profile, "tags", None) else "暂无"
        cur_addr = getattr(profile, "custom_address", "") or "未设定"
        cur_imp = getattr(profile, "stable_impression", "") or "尚未沉淀"
        cur_hint = getattr(profile, "interaction_hint", "") or "尚未设定"
        lines = [
            f"场景：{'私聊' if buf.scope == 'private' else '群聊'}",
            f"对象：{buf.nickname or buf.user_id}（当前阶段：{stage.name}，主好感：{profile.affinity:.1f}，当前称呼：{cur_addr}）",
            f"已有关系标签：{existing_tags}",
            f"当前稳定印象：{cur_imp}",
            f"当前互动提示：{cur_hint}",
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
            user_prompt = self._build_user_prompt(buf, stage, profile)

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
