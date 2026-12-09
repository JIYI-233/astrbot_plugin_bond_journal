"""Tests for HTML/CSS card rendering and graceful text fallbacks."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))

from astrbot_plugin_bond_journal.core.models import ApplyOutcome, BondEvent, BondProfile, DEFAULT_STAGES, Milestone
from astrbot_plugin_bond_journal.render.card_renderer import (
    render_breakthrough_card_html,
    render_breakthrough_text,
    render_leaderboard_card_html,
    render_leaderboard_card_text,
    render_profile_card_html,
    render_profile_card_text,
)


class TestCardRenderer(unittest.TestCase):
    def setUp(self) -> None:
        self.stages = list(DEFAULT_STAGES)
        self.profile = BondProfile(
            role_key="bot:1704443557",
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
            latest_note="今天和前辈一起吃烤肉，心里暖呼呼的～",
        )
        self.milestones = [
            Milestone(1, "bot:1704443557", "839423784", "stage_up", "关系突破 · 彼此信赖", "迈入彼此信赖", "", 5, 502.0, "2026-12-05T12:00:00+00:00"),
            Milestone(2, "bot:1704443557", "839423784", "milestone", "深夜烤肉之约", "约好下课一起去吃烤肉", "", 5, 540.0, "2026-12-07T18:00:00+00:00"),
        ]
        self.trend = [{"day": f"2026-12-{i:02d}", "affinity": 480 + i * 9} for i in range(1, 11)]

    def test_profile_card_html_light_and_dark(self) -> None:
        html_light = render_profile_card_html(
            self.profile,
            self.stages,
            effective_mood=42.0,
            milestones=self.milestones,
            trend=self.trend,
            role_name="西格莉卡",
            theme="light",
            accent="sage",
        )
        self.assertIn("星落汐", html_light)
        self.assertIn("彼此信赖", html_light)
        self.assertIn("<svg", html_light)
        self.assertIn("深夜烤肉之约", html_light)

        html_dark = render_profile_card_html(
            self.profile,
            self.stages,
            effective_mood=42.0,
            milestones=self.milestones,
            trend=self.trend,
            theme="dark",
            accent="peach",
        )
        self.assertIn("#0F1115", html_dark)

    def test_leaderboard_and_breakthrough_renders(self) -> None:
        board_html = render_leaderboard_card_html([self.profile], self.stages, title="群聊羁绊排行")
        self.assertIn("群聊羁绊排行", board_html)
        self.assertIn("568.5", board_html)

        outcome = ApplyOutcome(
            profile=self.profile,
            event=BondEvent(1, "bot:1", "839423784", "private", "", 8.0, 3.0, 2.0, 1.0, 10.0, 568.5, "暖心互动", self.profile.latest_note),
            old_stage=self.stages[3],
            new_stage=self.stages[4],
            leveled_up=True,
            milestones_created=[self.milestones[0]],
            effective_mood=42.0,
        )
        bt_html = render_breakthrough_card_html(outcome)
        self.assertIn("关系突破 · 彼此信赖", bt_html)
        self.assertIn("彼此信赖", render_breakthrough_text(outcome))

        txt = render_profile_card_text(
            self.profile,
            self.stages,
            effective_mood=42.0,
            milestones=self.milestones,
            events=[outcome.event],
        )
        self.assertIn("[好感度档案] 星落汐", txt)
        self.assertIn("彼此信赖", txt)
        self.assertIn("稳定印象:", txt)
        self.assertIn("互动提示:", txt)
        self.assertIn("关系标签:", txt)
        self.assertIn("最近关系变化：", txt)
        self.assertIn("星落汐", render_leaderboard_card_text([self.profile], self.stages))


if __name__ == "__main__":
    unittest.main(verbosity=2)
