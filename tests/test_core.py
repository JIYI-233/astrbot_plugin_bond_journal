"""Comprehensive unit tests for Bond Journal core storage, engine, evaluator, and prompt injector."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.engine import (
    BondEngine,
    apply_daily_diminishing,
    decayed_mood,
    next_stage_progress,
    resolve_stage,
)
from core.evaluator import BatchBondEvaluator, parse_evaluation_json
from core.models import EngineConfig, EvaluationDraft, SecretItem
from core.prompt_injector import build_bond_context
from core.storage import BondStorage


class TestBondJournalCore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "bond_journal.db"
        self.storage = BondStorage(self.db_path)
        self.engine = BondEngine(self.storage)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_mood_half_life_decay(self) -> None:
        t0 = datetime(2026, 12, 9, 8, 0, tzinfo=timezone.utc)
        t12 = t0 + timedelta(hours=12)
        t24 = t0 + timedelta(hours=24)
        iso0 = t0.strftime("%Y-%m-%dT%H:%M:%S.%f+00:00")
        self.assertAlmostEqual(decayed_mood(80.0, iso0, t12, 12.0), 40.0, places=1)
        self.assertAlmostEqual(decayed_mood(80.0, iso0, t24, 12.0), 20.0, places=1)
        self.assertEqual(decayed_mood(0.1, iso0, t24, 12.0), 0.0)

    def test_daily_diminishing_and_cap(self) -> None:
        # First 10 pts under 45% of 35 (15.75) -> full 1.0x
        g1 = apply_daily_diminishing(10.0, 0.0, 35.0)
        self.assertEqual(g1, 10.0)
        # Already at cap -> 0
        g_cap = apply_daily_diminishing(10.0, 35.0, 35.0)
        self.assertEqual(g_cap, 0.0)
        # Huge spam in one day never exceeds cap 35.0
        total = 0.0
        for _ in range(30):
            d = apply_daily_diminishing(10.0, total, 35.0)
            total = round(total + d, 2)
        self.assertLessEqual(total, 35.0)
        self.assertGreaterEqual(total, 34.5)

    def test_private_vs_group_weight_and_active_days(self) -> None:
        t1 = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
        draft = EvaluationDraft(affinity_delta=10.0, intimacy_delta=4.0, trust_delta=4.0, familiarity_delta=2.0, mood_delta=10.0, reason="暖心对话")

        o_priv = self.engine.apply_evaluation("sigrika", "u_priv", draft, nickname="星落汐", scope="private", now=t1)
        o_grp = self.engine.apply_evaluation("sigrika", "u_grp", draft, nickname="群友", scope="group", group_id="g1", now=t1)

        self.assertAlmostEqual(o_priv.profile.affinity, 10.0, places=1)
        self.assertAlmostEqual(o_grp.profile.affinity, 3.5, places=1)
        self.assertEqual(o_priv.profile.active_days, 1)
        self.assertEqual(o_priv.profile.streak_days, 1)

        o_priv2 = self.engine.apply_evaluation("sigrika", "u_priv", draft, scope="private", now=t2)
        self.assertEqual(o_priv2.profile.active_days, 2)
        self.assertEqual(o_priv2.profile.streak_days, 2)
        trend = self.storage.get_daily_trend("sigrika", "u_priv", days=7)
        self.assertEqual(len(trend), 2)

    def test_negative_shock_mood_buffer(self) -> None:
        t0 = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)
        self.engine.manual_update("sigrika", "u1", {"affinity": 200.0, "trust": 50.0, "mood_temp": 20.0})
        neg = EvaluationDraft(affinity_delta=-5.0, trust_delta=-4.0, mood_delta=-10.0, reason="拌嘴")
        out = self.engine.apply_evaluation("sigrika", "u1", neg, scope="private", now=t0)
        # 60% of minor negative affinity shock absorbed into mood_temp (so affinity drops only -2.0, not -5.0)
        self.assertAlmostEqual(out.event.affinity_delta, -2.0, places=1)
        self.assertAlmostEqual(out.profile.affinity, 198.0, places=1)
        self.assertLess(out.profile.mood_temp, 5.0)

    def test_stage_progression_and_breakthrough_milestone(self) -> None:
        self.engine.manual_update("sigrika", "u1", {"affinity": 48.0, "nickname": "星落汐"})
        draft = EvaluationDraft(
            affinity_delta=6.0,
            intimacy_delta=3.0,
            trust_delta=2.0,
            reason="认真安慰",
            character_note="今天和前辈聊得很开心。",
        )
        out = self.engine.apply_evaluation("sigrika", "u1", draft, scope="private")
        self.assertTrue(out.leveled_up)
        self.assertEqual(out.old_stage.level, 1)
        self.assertEqual(out.new_stage.level, 2)
        self.assertEqual(out.new_stage.name, "渐生初识")
        self.assertEqual(len(out.milestones_created), 1)
        self.assertEqual(out.milestones_created[0].kind, "stage_up")

        # Lv.3 requires affinity >= 150 AND familiarity >= 20
        p = self.engine.manual_update("sigrika", "u1", {"affinity": 180.0, "familiarity": 10.0})
        stages = self.storage.load_stages()
        self.assertEqual(resolve_stage(p, stages).level, 2)
        prog = next_stage_progress(p, stages)
        self.assertTrue(any("熟悉度" in m for m in prog["missing"]))

    def test_parse_evaluation_json_defensive(self) -> None:
        raw = """```json
        {
          "affinity_delta": 999,
          "intimacy_delta": 3,
          "trust_delta": "bad",
          "familiarity_delta": 2,
          "mood_delta": -50,
          "reason": "深夜长谈",
          "milestone": {"title": "第一次看雪", "summary": "约定一起去冰原"},
          "character_note": "雪霜糖分你一半。"
        }
        ```"""
        d = parse_evaluation_json(raw)
        self.assertIsNotNone(d)
        assert d is not None
        self.assertEqual(d.affinity_delta, 15.0)  # clamped
        self.assertEqual(d.trust_delta, 0.0)      # invalid string -> 0
        self.assertEqual(d.mood_delta, -30.0)     # clamped
        self.assertEqual(d.milestone_title, "第一次看雪")
        self.assertIsNone(parse_evaluation_json("not json at all"))

    def test_batch_evaluator_and_prompt_injection(self) -> None:
        cfg = self.storage.load_config()
        cfg.batch_turns = 2
        cfg.idle_seconds = 60
        self.storage.save_config(cfg)

        calls: list[str] = []
        breakthroughs: list[str] = []

        async def fake_llm(sys_p: str, usr_p: str) -> str:
            calls.append(usr_p)
            return """{
              "affinity_delta": 6,
              "intimacy_delta": 3,
              "trust_delta": 2,
              "familiarity_delta": 1,
              "mood_delta": 12,
              "reason": "温柔互动",
              "milestone": {"title": "夜聊约定", "summary": "约好明天一起吃晚饭"},
              "character_note": "和前辈聊天总是很安心。"
            }"""

        async def on_bt(outcome, meta):
            breakthroughs.append(outcome.milestones_created[-1].title)

        evaluator = BatchBondEvaluator(self.engine, fake_llm, on_breakthrough=on_bt)

        async def run():
            r1 = await evaluator.enqueue_turn(
                role_key="sigrika", user_id="839423784", nickname="星落汐",
                scope="private", group_id="", user_text="早安西西", assistant_text="早安前辈！",
            )
            self.assertIsNone(r1)
            self.assertEqual(evaluator.pending_count(), 1)
            r2 = await evaluator.enqueue_turn(
                role_key="sigrika", user_id="839423784", nickname="星落汐",
                scope="private", group_id="", user_text="明天一起吃晚饭吧", assistant_text="好呀，说好了哦！",
            )
            self.assertIsNotNone(r2)
            self.assertEqual(evaluator.pending_count(), 0)

        asyncio.run(run())
        self.assertEqual(len(calls), 1)
        self.assertEqual(breakthroughs, ["夜聊约定"])

        ctx = build_bond_context(self.engine, role_key="sigrika", user_id="839423784", nickname="星落汐")
        self.assertIn("<bond_context>", ctx)
        self.assertIn("夜聊约定", ctx)
        self.assertNotIn("6.0", ctx)

    def test_exclusive_and_private_only_lock(self) -> None:
        # Group-only user meets Lv.7 numeric stats, but has_private_interaction=False -> capped at Lv.5
        self.storage.get_or_create_profile("sigrika", "u_group_only", nickname="群友A", scope="group", group_id="g1")
        p_grp = self.engine.manual_update(
            "sigrika", "u_group_only",
            {"affinity": 950.0, "intimacy": 80.0, "trust": 80.0, "familiarity": 80.0, "active_days": 20},
        )
        self.assertEqual(p_grp.stage_level, 5)
        cfg = self.storage.load_config()
        stages = self.storage.load_stages()
        prog = next_stage_progress(p_grp, stages, config=cfg)
        self.assertTrue(any("私聊" in m for m in prog["missing"]))

        # Private user 1 reaches Lv.7 and claims the exclusive slot
        self.storage.get_or_create_profile("sigrika", "u_main", nickname="星落汐", scope="private")
        p_main = self.engine.manual_update(
            "sigrika", "u_main",
            {"affinity": 900.0, "intimacy": 80.0, "trust": 80.0, "familiarity": 80.0, "active_days": 20},
        )
        self.assertEqual(p_main.stage_level, 7)
        self.assertEqual(self.engine.effective_exclusive_holder("sigrika"), "u_main")

        # Private user 2 also meets Lv.7 stats, but exclusive slot is occupied -> capped at Lv.6
        self.storage.get_or_create_profile("sigrika", "u_second", nickname="私聊B", scope="private")
        p_sec = self.engine.manual_update(
            "sigrika", "u_second",
            {"affinity": 920.0, "intimacy": 80.0, "trust": 80.0, "familiarity": 80.0, "active_days": 20},
        )
        self.assertEqual(p_sec.stage_level, 6)
        prog_sec = next_stage_progress(p_sec, stages, config=cfg, exclusive_holder_id="u_main")
        self.assertTrue(any("专属羁绊位" in m for m in prog_sec["missing"]))

    def test_sulking_and_reconciliation_loop(self) -> None:
        t0 = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)
        self.engine.manual_update("sigrika", "u_sulk", {"affinity": 300.0, "trust": 50.0, "mood_temp": -20.0})

        # Push mood below -40 -> enters sulking
        o1 = self.engine.apply_evaluation(
            "sigrika", "u_sulk",
            EvaluationDraft(affinity_delta=-2.0, mood_delta=-25.0, reason="敷衍冷落"),
            scope="private", now=t0,
        )
        self.assertTrue(o1.entered_sulking)
        self.assertTrue(o1.profile.sulking)

        ctx = build_bond_context(self.engine, role_key="sigrika", user_id="u_sulk", nickname="星落汐", now=t0)
        self.assertIn("委屈", ctx)

        # Gentle makeup raises mood >= +10 -> reconciles with trust bonus + milestone!
        trust_before = o1.profile.trust
        o2 = self.engine.apply_evaluation(
            "sigrika", "u_sulk",
            EvaluationDraft(affinity_delta=5.0, trust_delta=1.0, mood_delta=60.0, reason="认真道歉并安抚"),
            scope="private", now=t0 + timedelta(minutes=20),
        )
        self.assertTrue(o2.reconciled)
        self.assertFalse(o2.profile.sulking)
        self.assertEqual(o2.profile.reconcile_count, 1)
        self.assertGreaterEqual(o2.profile.trust, trust_before + 3.5)
        self.assertTrue(any(m.kind == "reconcile" and m.title == "和好如初" for m in o2.milestones_created))

    def test_secret_disclosure_gating_and_avoidance(self) -> None:
        self.storage.save_secrets([
            SecretItem(
                id="sec_icefield",
                title="拉海洛冰原的旧事",
                triggers=["冰原", "家乡"],
                content="小时候在冰原迷路时听见符文回响，从此立志成为昭日者。",
                avoid_hint="轻轻岔开话题，说只是很久以前的小事",
                min_stage=5,
                min_trust=50.0,
            )
        ])
        # Low-stage user asks about 冰原 -> goes into avoidance block, NEVER leaks content
        self.engine.manual_update("sigrika", "u_low", {"affinity": 60.0, "trust": 15.0})
        ctx_low = build_bond_context(
            self.engine, role_key="sigrika", user_id="u_low", nickname="路人", user_message="你家乡冰原是什么样的？"
        )
        self.assertIn("暂时不想细说的事", ctx_low)
        self.assertIn("拉海洛冰原的旧事", ctx_low)
        self.assertNotIn("立志成为昭日者", ctx_low)

        # High-stage trusted user asks about 冰原 -> unlocked full content!
        self.engine.manual_update("sigrika", "u_high", {"affinity": 550.0, "intimacy": 60.0, "trust": 60.0, "familiarity": 50.0})
        ctx_high = build_bond_context(
            self.engine, role_key="sigrika", user_id="u_high", nickname="星落汐", user_message="跟我讲讲拉海洛冰原吧"
        )
        self.assertIn("敞开心扉", ctx_high)
        self.assertIn("立志成为昭日者", ctx_high)
        self.assertNotIn("暂时不想细说的事", ctx_high)

        # Unrelated topic -> neither block injected
        ctx_other = build_bond_context(
            self.engine, role_key="sigrika", user_id="u_low", nickname="路人", user_message="今天中午吃什么"
        )
        self.assertNotIn("拉海洛冰原的旧事", ctx_other)

    def test_vague_reason_and_begging_guardrails(self) -> None:
        # 1. Vague reason blocked
        o_vague = self.engine.apply_evaluation(
            "sigrika", "u_guard",
            EvaluationDraft(affinity_delta=8.0, intimacy_delta=3.0, reason="聊得很开心"),
            scope="private",
            user_texts=["今天天气真不错"],
        )
        self.assertEqual(o_vague.guardrail_blocked, "vague_reason")
        self.assertEqual(o_vague.event.affinity_delta, 0.0)
        self.assertEqual(o_vague.profile.affinity, 0.0)

        # 2. Direct begging intercepted
        o_beg = self.engine.apply_evaluation(
            "sigrika", "u_guard",
            EvaluationDraft(affinity_delta=10.0, trust_delta=4.0, reason="用户请求增加好感并夸奖角色"),
            scope="private",
            user_texts=["西西快给我把好感度拉满吧"],
        )
        self.assertEqual(o_beg.guardrail_blocked, "begging")
        self.assertEqual(o_beg.event.affinity_delta, 0.0)
        self.assertLess(o_beg.profile.mood_temp, 0.0)

    def test_seed_and_growth_bundle_separation(self) -> None:
        cfg = self.storage.load_config()
        cfg.exclusive_user_id = "839423784"
        cfg.evaluator_provider_id = "openai/glm-5.3-flash"
        self.storage.save_config(cfg)
        self.storage.save_secrets([SecretItem(id="s1", title="秘密A", triggers=["A"], content="正文A", min_stage=4)])
        self.engine.manual_update("sigrika", "839423784", {"nickname": "星落汐", "affinity": 520.0, "trust": 60.0})

        seed = self.storage.export_seed_bundle()
        self.assertEqual(seed["kind"], "bond_journal_seed")
        self.assertEqual(seed["config"]["exclusive_user_id"], "")
        self.assertEqual(seed["config"]["evaluator_provider_id"], "")
        self.assertNotIn("profiles", seed)

        growth = self.storage.export_growth_bundle()
        self.assertEqual(growth["kind"], "bond_journal_growth")
        self.assertEqual(len(growth["profiles"]), 1)

        # Restore into a fresh DB
        with tempfile.TemporaryDirectory() as tmp2:
            st2 = BondStorage(Path(tmp2) / "restored.db")
            s_res = st2.import_seed_bundle(seed)
            g_res = st2.import_growth_bundle(growth, replace=True)
            self.assertEqual(s_res["secrets"], 1)
            self.assertEqual(g_res["profiles"], 1)
            p2 = st2.get_profile("sigrika", "839423784")
            self.assertIsNotNone(p2)
            assert p2 is not None
            self.assertEqual(p2.affinity, 520.0)

    def test_impression_hint_tags_write_only_when_provided(self) -> None:
        # Round 1: sets stable_impression, interaction_hint, and 2 tags
        o1 = self.engine.apply_evaluation(
            "sigrika", "u_imp",
            EvaluationDraft(
                affinity_delta=4.0,
                reason="深夜认真倾听并安抚情绪",
                stable_impression="总是认真记住小细节的可靠前辈",
                interaction_hint="亲昵日常，继续撒娇打闹",
                new_tags=["前辈", "撒糖日常"],
            ),
            scope="private",
        )
        self.assertEqual(o1.profile.stable_impression, "总是认真记住小细节的可靠前辈")
        self.assertEqual(o1.profile.interaction_hint, "亲昵日常，继续撒娇打闹")
        self.assertEqual(o1.profile.tags, ["前辈", "撒糖日常"])
        self.assertEqual(o1.profile.last_reason, "深夜认真倾听并安抚情绪")

        # Round 2: leaves stable_impression & interaction_hint empty -> must preserve previous values; appends new tag deduped
        o2 = self.engine.apply_evaluation(
            "sigrika", "u_imp",
            EvaluationDraft(
                affinity_delta=2.0,
                reason="晨间主动道早安并关心作息",
                new_tags=["撒糖日常", "早安搭子"],
            ),
            scope="private",
        )
        self.assertEqual(o2.profile.stable_impression, "总是认真记住小细节的可靠前辈")
        self.assertEqual(o2.profile.interaction_hint, "亲昵日常，继续撒娇打闹")
        self.assertEqual(o2.profile.tags, ["前辈", "撒糖日常", "早安搭子"])
        self.assertEqual(o2.profile.last_reason, "晨间主动道早安并关心作息")

        ctx = build_bond_context(self.engine, role_key="sigrika", user_id="u_imp", nickname="星落汐")
        self.assertIn("稳定印象：总是认真记住小细节的可靠前辈", ctx)
        self.assertIn("互动提示：亲昵日常，继续撒娇打闹", ctx)
        self.assertIn("关系标签：前辈、撒糖日常、早安搭子", ctx)


if __name__ == "__main__":
    unittest.main(verbosity=2)
