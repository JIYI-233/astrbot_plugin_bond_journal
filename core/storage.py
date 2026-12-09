"""SQLite WAL storage layer for Bond Journal."""

from __future__ import annotations

from contextlib import contextmanager
import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .models import (
    DEFAULT_STAGES,
    BondEvent,
    BondProfile,
    EngineConfig,
    Milestone,
    SecretItem,
    StageConfig,
    utc_now_iso,
)


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS bond_profiles (
    role_key TEXT NOT NULL,
    user_id TEXT NOT NULL,
    nickname TEXT NOT NULL DEFAULT '',
    custom_address TEXT NOT NULL DEFAULT '',
    affinity REAL NOT NULL DEFAULT 0.0,
    intimacy REAL NOT NULL DEFAULT 0.0,
    trust REAL NOT NULL DEFAULT 0.0,
    familiarity REAL NOT NULL DEFAULT 0.0,
    mood_temp REAL NOT NULL DEFAULT 0.0,
    stage_level INTEGER NOT NULL DEFAULT 1,
    active_days INTEGER NOT NULL DEFAULT 0,
    streak_days INTEGER NOT NULL DEFAULT 0,
    last_active_day TEXT NOT NULL DEFAULT '',
    last_group_id TEXT NOT NULL DEFAULT '',
    last_scope TEXT NOT NULL DEFAULT 'private',
    has_private_interaction INTEGER NOT NULL DEFAULT 0,
    sulking INTEGER NOT NULL DEFAULT 0,
    sulking_since TEXT NOT NULL DEFAULT '',
    reconcile_count INTEGER NOT NULL DEFAULT 0,
    stable_impression TEXT NOT NULL DEFAULT '',
    interaction_hint TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    last_reason TEXT NOT NULL DEFAULT '',
    latest_note TEXT NOT NULL DEFAULT '',
    mood_updated_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (role_key, user_id)
);

CREATE TABLE IF NOT EXISTS bond_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role_key TEXT NOT NULL,
    user_id TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT 'private',
    group_id TEXT NOT NULL DEFAULT '',
    affinity_delta REAL NOT NULL DEFAULT 0.0,
    intimacy_delta REAL NOT NULL DEFAULT 0.0,
    trust_delta REAL NOT NULL DEFAULT 0.0,
    familiarity_delta REAL NOT NULL DEFAULT 0.0,
    mood_delta REAL NOT NULL DEFAULT 0.0,
    affinity_after REAL NOT NULL DEFAULT 0.0,
    reason TEXT NOT NULL DEFAULT '',
    character_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_bond_events_user_time
    ON bond_events (role_key, user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS bond_milestones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role_key TEXT NOT NULL,
    user_id TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'milestone',
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    character_note TEXT NOT NULL DEFAULT '',
    stage_level INTEGER NOT NULL DEFAULT 1,
    affinity_snapshot REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_bond_milestones_user_time
    ON bond_milestones (role_key, user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS bond_daily_stats (
    role_key TEXT NOT NULL,
    user_id TEXT NOT NULL,
    local_day TEXT NOT NULL,
    positive_affinity_gained REAL NOT NULL DEFAULT 0.0,
    interactions INTEGER NOT NULL DEFAULT 0,
    affinity_end REAL NOT NULL DEFAULT 0.0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (role_key, user_id, local_day)
);

CREATE TABLE IF NOT EXISTS bond_settings (
    key TEXT PRIMARY KEY NOT NULL,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class BondStorage:
    """Thread-safe SQLite WAL repository for Bond Journal."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute("PRAGMA foreign_keys = ON")
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(bond_profiles)").fetchall()}
            migrations = (
                ("has_private_interaction", "INTEGER NOT NULL DEFAULT 0"),
                ("sulking", "INTEGER NOT NULL DEFAULT 0"),
                ("sulking_since", "TEXT NOT NULL DEFAULT ''"),
                ("reconcile_count", "INTEGER NOT NULL DEFAULT 0"),
                ("stable_impression", "TEXT NOT NULL DEFAULT ''"),
                ("interaction_hint", "TEXT NOT NULL DEFAULT ''"),
                ("tags_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("last_reason", "TEXT NOT NULL DEFAULT ''"),
            )
            for col, ddl in migrations:
                if col not in cols:
                    conn.execute(f"ALTER TABLE bond_profiles ADD COLUMN {col} {ddl}")

    # ------------------------------------------------------------------
    # Profiles
    # ------------------------------------------------------------------
    def _row_to_profile(self, row: sqlite3.Row) -> BondProfile:
        try:
            tags = json.loads(row["tags_json"] or "[]")
            if not isinstance(tags, list):
                tags = []
        except (ValueError, TypeError):
            tags = []
        return BondProfile(
            role_key=row["role_key"],
            user_id=row["user_id"],
            nickname=row["nickname"],
            custom_address=row["custom_address"],
            affinity=float(row["affinity"]),
            intimacy=float(row["intimacy"]),
            trust=float(row["trust"]),
            familiarity=float(row["familiarity"]),
            mood_temp=float(row["mood_temp"]),
            stage_level=int(row["stage_level"]),
            active_days=int(row["active_days"]),
            streak_days=int(row["streak_days"]),
            last_active_day=row["last_active_day"],
            last_group_id=row["last_group_id"],
            last_scope=row["last_scope"],
            has_private_interaction=bool(row["has_private_interaction"]),
            sulking=bool(row["sulking"]),
            sulking_since=str(row["sulking_since"] or ""),
            reconcile_count=int(row["reconcile_count"] or 0),
            stable_impression=str(row["stable_impression"] or ""),
            interaction_hint=str(row["interaction_hint"] or ""),
            tags=[str(t) for t in tags if str(t).strip()],
            last_reason=str(row["last_reason"] or ""),
            latest_note=row["latest_note"],
            mood_updated_at=row["mood_updated_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def get_profile(self, role_key: str, user_id: str) -> BondProfile | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM bond_profiles WHERE role_key = ? AND user_id = ?",
                (role_key, user_id),
            ).fetchone()
        return self._row_to_profile(row) if row else None

    def get_or_create_profile(
        self,
        role_key: str,
        user_id: str,
        *,
        nickname: str = "",
        scope: str | None = None,
        group_id: str = "",
    ) -> BondProfile:
        existing = self.get_profile(role_key, user_id)
        if existing is not None:
            changed = False
            if nickname and nickname != existing.nickname:
                existing.nickname = nickname
                changed = True
            if scope:
                existing.last_scope = scope
                if scope == "private" and not existing.has_private_interaction:
                    existing.has_private_interaction = True
                    changed = True
            if group_id:
                existing.last_group_id = group_id
                changed = True
            if changed:
                self.save_profile(existing)
            return existing

        now = utc_now_iso()
        eff_scope = scope or "private"
        profile = BondProfile(
            role_key=role_key,
            user_id=user_id,
            nickname=nickname,
            last_scope=eff_scope,
            last_group_id=group_id,
            has_private_interaction=(eff_scope == "private"),
            mood_updated_at=now,
            created_at=now,
            updated_at=now,
        )
        self.save_profile(profile)
        return profile

    def save_profile(self, profile: BondProfile) -> None:
        profile.updated_at = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO bond_profiles (
                    role_key, user_id, nickname, custom_address,
                    affinity, intimacy, trust, familiarity, mood_temp,
                    stage_level, active_days, streak_days, last_active_day,
                    last_group_id, last_scope, has_private_interaction,
                    sulking, sulking_since, reconcile_count,
                    stable_impression, interaction_hint, tags_json, last_reason,
                    latest_note, mood_updated_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(role_key, user_id) DO UPDATE SET
                    nickname=excluded.nickname,
                    custom_address=excluded.custom_address,
                    affinity=excluded.affinity,
                    intimacy=excluded.intimacy,
                    trust=excluded.trust,
                    familiarity=excluded.familiarity,
                    mood_temp=excluded.mood_temp,
                    stage_level=excluded.stage_level,
                    active_days=excluded.active_days,
                    streak_days=excluded.streak_days,
                    last_active_day=excluded.last_active_day,
                    last_group_id=excluded.last_group_id,
                    last_scope=excluded.last_scope,
                    has_private_interaction=excluded.has_private_interaction,
                    sulking=excluded.sulking,
                    sulking_since=excluded.sulking_since,
                    reconcile_count=excluded.reconcile_count,
                    stable_impression=excluded.stable_impression,
                    interaction_hint=excluded.interaction_hint,
                    tags_json=excluded.tags_json,
                    last_reason=excluded.last_reason,
                    latest_note=excluded.latest_note,
                    mood_updated_at=excluded.mood_updated_at,
                    updated_at=excluded.updated_at
                """,
                (
                    profile.role_key,
                    profile.user_id,
                    profile.nickname,
                    profile.custom_address,
                    profile.affinity,
                    profile.intimacy,
                    profile.trust,
                    profile.familiarity,
                    profile.mood_temp,
                    profile.stage_level,
                    profile.active_days,
                    profile.streak_days,
                    profile.last_active_day,
                    profile.last_group_id,
                    profile.last_scope,
                    1 if profile.has_private_interaction else 0,
                    1 if profile.sulking else 0,
                    profile.sulking_since,
                    profile.reconcile_count,
                    profile.stable_impression,
                    profile.interaction_hint,
                    json.dumps(profile.tags, ensure_ascii=False),
                    profile.last_reason,
                    profile.latest_note,
                    profile.mood_updated_at,
                    profile.created_at,
                    profile.updated_at,
                ),
            )

    def list_profiles(
        self,
        *,
        role_key: str | None = None,
        scope: str | None = None,
        group_id: str | None = None,
        search: str = "",
        limit: int = 200,
    ) -> list[BondProfile]:
        clauses: list[str] = []
        params: list[Any] = []
        if role_key:
            clauses.append("role_key = ?")
            params.append(role_key)
        if scope in ("private", "group"):
            clauses.append("last_scope = ?")
            params.append(scope)
        if group_id:
            clauses.append("last_group_id = ?")
            params.append(group_id)
        if search.strip():
            q = f"%{search.strip()}%"
            clauses.append("(user_id LIKE ? OR nickname LIKE ? OR custom_address LIKE ?)")
            params.extend([q, q, q])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM bond_profiles {where} ORDER BY affinity DESC, updated_at DESC LIMIT ?"
        params.append(int(limit))
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_profile(r) for r in rows]

    def list_roles(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT role_key FROM bond_profiles ORDER BY role_key"
            ).fetchall()
        return [str(r["role_key"]) for r in rows]

    def find_exclusive_holder(self, role_key: str, min_level: int) -> str:
        """Return the user_id currently holding an exclusive high-tier bond for this role, if any."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT user_id FROM bond_profiles
                WHERE role_key = ? AND stage_level >= ?
                ORDER BY stage_level DESC, affinity DESC, created_at ASC
                LIMIT 1
                """,
                (role_key, int(min_level)),
            ).fetchone()
        return str(row["user_id"]) if row else ""

    def delete_profile(self, role_key: str, user_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM bond_profiles WHERE role_key = ? AND user_id = ?",
                (role_key, user_id),
            )
            conn.execute(
                "DELETE FROM bond_events WHERE role_key = ? AND user_id = ?",
                (role_key, user_id),
            )
            conn.execute(
                "DELETE FROM bond_milestones WHERE role_key = ? AND user_id = ?",
                (role_key, user_id),
            )
            conn.execute(
                "DELETE FROM bond_daily_stats WHERE role_key = ? AND user_id = ?",
                (role_key, user_id),
            )
        return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Events & Milestones
    # ------------------------------------------------------------------
    def add_event(self, event: BondEvent) -> BondEvent:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO bond_events (
                    role_key, user_id, scope, group_id,
                    affinity_delta, intimacy_delta, trust_delta, familiarity_delta, mood_delta,
                    affinity_after, reason, character_note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.role_key,
                    event.user_id,
                    event.scope,
                    event.group_id,
                    event.affinity_delta,
                    event.intimacy_delta,
                    event.trust_delta,
                    event.familiarity_delta,
                    event.mood_delta,
                    event.affinity_after,
                    event.reason,
                    event.character_note,
                    event.created_at,
                ),
            )
            event.id = int(cur.lastrowid)
        return event

    def list_events(self, role_key: str, user_id: str, limit: int = 30) -> list[BondEvent]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM bond_events
                WHERE role_key = ? AND user_id = ?
                ORDER BY created_at DESC, id DESC LIMIT ?
                """,
                (role_key, user_id, int(limit)),
            ).fetchall()
        return [
            BondEvent(
                id=int(r["id"]),
                role_key=r["role_key"],
                user_id=r["user_id"],
                scope=r["scope"],
                group_id=r["group_id"],
                affinity_delta=float(r["affinity_delta"]),
                intimacy_delta=float(r["intimacy_delta"]),
                trust_delta=float(r["trust_delta"]),
                familiarity_delta=float(r["familiarity_delta"]),
                mood_delta=float(r["mood_delta"]),
                affinity_after=float(r["affinity_after"]),
                reason=r["reason"],
                character_note=r["character_note"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def add_milestone(self, milestone: Milestone) -> Milestone:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO bond_milestones (
                    role_key, user_id, kind, title, summary, character_note,
                    stage_level, affinity_snapshot, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    milestone.role_key,
                    milestone.user_id,
                    milestone.kind,
                    milestone.title,
                    milestone.summary,
                    milestone.character_note,
                    milestone.stage_level,
                    milestone.affinity_snapshot,
                    milestone.created_at,
                ),
            )
            milestone.id = int(cur.lastrowid)
        return milestone

    def list_milestones(self, role_key: str, user_id: str, limit: int = 30) -> list[Milestone]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM bond_milestones
                WHERE role_key = ? AND user_id = ?
                ORDER BY created_at DESC, id DESC LIMIT ?
                """,
                (role_key, user_id, int(limit)),
            ).fetchall()
        return [
            Milestone(
                id=int(r["id"]),
                role_key=r["role_key"],
                user_id=r["user_id"],
                kind=r["kind"],
                title=r["title"],
                summary=r["summary"],
                character_note=r["character_note"],
                stage_level=int(r["stage_level"]),
                affinity_snapshot=float(r["affinity_snapshot"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def delete_milestone(self, milestone_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM bond_milestones WHERE id = ?", (int(milestone_id),))
        return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Daily Stats & Trend
    # ------------------------------------------------------------------
    def get_daily_gained(self, role_key: str, user_id: str, local_day: str) -> float:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT positive_affinity_gained FROM bond_daily_stats
                WHERE role_key = ? AND user_id = ? AND local_day = ?
                """,
                (role_key, user_id, local_day),
            ).fetchone()
        return float(row["positive_affinity_gained"]) if row else 0.0

    def record_daily_stat(
        self,
        role_key: str,
        user_id: str,
        local_day: str,
        positive_delta: float,
        affinity_end: float,
    ) -> None:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO bond_daily_stats (
                    role_key, user_id, local_day, positive_affinity_gained, interactions, affinity_end, updated_at
                ) VALUES (?, ?, ?, ?, 1, ?, ?)
                ON CONFLICT(role_key, user_id, local_day) DO UPDATE SET
                    positive_affinity_gained = positive_affinity_gained + excluded.positive_affinity_gained,
                    interactions = interactions + 1,
                    affinity_end = excluded.affinity_end,
                    updated_at = excluded.updated_at
                """,
                (role_key, user_id, local_day, max(0.0, float(positive_delta)), float(affinity_end), now),
            )

    def get_daily_trend(self, role_key: str, user_id: str, days: int = 30) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT local_day, positive_affinity_gained, interactions, affinity_end
                FROM bond_daily_stats
                WHERE role_key = ? AND user_id = ?
                ORDER BY local_day DESC LIMIT ?
                """,
                (role_key, user_id, int(days)),
            ).fetchall()
        result = [
            {
                "day": r["local_day"],
                "gained": round(float(r["positive_affinity_gained"]), 2),
                "interactions": int(r["interactions"]),
                "affinity": round(float(r["affinity_end"]), 2),
            }
            for r in reversed(rows)
        ]
        return result

    # ------------------------------------------------------------------
    # Settings & Stages
    # ------------------------------------------------------------------
    def _get_json_setting(self, key: str) -> Any:
        with self._connect() as conn:
            row = conn.execute("SELECT value_json FROM bond_settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value_json"]) if row else None

    def _set_json_setting(self, key: str, value: Any) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO bond_settings (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (key, json.dumps(value, ensure_ascii=False), utc_now_iso()),
            )

    def load_config(self, fallback: EngineConfig | None = None) -> EngineConfig:
        raw = self._get_json_setting("engine_config")
        if isinstance(raw, dict):
            base = (fallback or EngineConfig()).to_dict()
            base.update(raw)
            return EngineConfig.from_dict(base)
        return fallback or EngineConfig()

    def save_config(self, config: EngineConfig) -> None:
        self._set_json_setting("engine_config", config.to_dict())

    def load_stages(self) -> list[StageConfig]:
        raw = self._get_json_setting("stages")
        if isinstance(raw, list) and raw:
            stages = [StageConfig.from_dict(item) for item in raw if isinstance(item, dict)]
            stages.sort(key=lambda s: s.level)
            return stages
        return [StageConfig.from_dict(s.to_dict()) for s in DEFAULT_STAGES]

    def save_stages(self, stages: list[StageConfig]) -> None:
        ordered = sorted(stages, key=lambda s: s.level)
        self._set_json_setting("stages", [s.to_dict() for s in ordered])

    # ------------------------------------------------------------------
    # Disclosure-gated Secrets (心事 / 秘密池)
    # ------------------------------------------------------------------
    def load_secrets(self) -> list[SecretItem]:
        raw = self._get_json_setting("secrets")
        if isinstance(raw, list):
            return [SecretItem.from_dict(item) for item in raw if isinstance(item, dict) and str(item.get("title") or "").strip()]
        return []

    def save_secrets(self, secrets: list[SecretItem]) -> None:
        self._set_json_setting("secrets", [s.to_dict() for s in secrets if s.title.strip()])

    # ------------------------------------------------------------------
    # Seed vs Growth Bundle Export / Import
    # ------------------------------------------------------------------
    def export_seed_bundle(self) -> dict[str, Any]:
        """Export shareable static character seed (config + stages + secrets, zero private user data)."""
        cfg = self.load_config().to_dict()
        # Strip personal pinned user ID and private provider ID from shareable seed
        cfg["exclusive_user_id"] = ""
        cfg["evaluator_provider_id"] = ""
        return {
            "kind": "bond_journal_seed",
            "schema_version": 1,
            "exported_at": utc_now_iso(),
            "config": cfg,
            "stages": [s.to_dict() for s in self.load_stages()],
            "secrets": [s.to_dict() for s in self.load_secrets()],
        }

    def import_seed_bundle(self, bundle: dict[str, Any]) -> dict[str, int]:
        if not isinstance(bundle, dict) or bundle.get("kind") != "bond_journal_seed":
            raise ValueError("无效的种子包格式（需要 kind=bond_journal_seed）")
        counts = {"stages": 0, "secrets": 0}
        if isinstance(bundle.get("config"), dict):
            cur = self.load_config().to_dict()
            incoming = dict(bundle["config"])
            # Preserve local provider & exclusive user pin if incoming seed left them blank
            if not incoming.get("evaluator_provider_id"):
                incoming["evaluator_provider_id"] = cur.get("evaluator_provider_id", "")
            if not incoming.get("exclusive_user_id"):
                incoming["exclusive_user_id"] = cur.get("exclusive_user_id", "")
            cur.update(incoming)
            self.save_config(EngineConfig.from_dict(cur))
        if isinstance(bundle.get("stages"), list) and bundle["stages"]:
            stages = [StageConfig.from_dict(item) for item in bundle["stages"] if isinstance(item, dict)]
            self.save_stages(stages)
            counts["stages"] = len(stages)
        if isinstance(bundle.get("secrets"), list):
            secrets = [SecretItem.from_dict(item) for item in bundle["secrets"] if isinstance(item, dict) and str(item.get("title") or "").strip()]
            self.save_secrets(secrets)
            counts["secrets"] = len(secrets)
        return counts

    def export_growth_bundle(self) -> dict[str, Any]:
        """Export full private lived relationship history for backup or cross-server migration."""
        with self._connect() as conn:
            profiles = [dict(r) for r in conn.execute("SELECT * FROM bond_profiles ORDER BY role_key, user_id").fetchall()]
            milestones = [dict(r) for r in conn.execute("SELECT * FROM bond_milestones ORDER BY id ASC").fetchall()]
            daily_stats = [dict(r) for r in conn.execute("SELECT * FROM bond_daily_stats ORDER BY role_key, user_id, local_day").fetchall()]
            events = [dict(r) for r in conn.execute("SELECT * FROM bond_events ORDER BY id DESC LIMIT 1000").fetchall()]
        return {
            "kind": "bond_journal_growth",
            "schema_version": 1,
            "exported_at": utc_now_iso(),
            "profiles": profiles,
            "milestones": milestones,
            "daily_stats": daily_stats,
            "events": list(reversed(events)),
        }

    def import_growth_bundle(self, bundle: dict[str, Any], *, replace: bool = False) -> dict[str, int]:
        if not isinstance(bundle, dict) or bundle.get("kind") != "bond_journal_growth":
            raise ValueError("无效的生长包格式（需要 kind=bond_journal_growth）")
        profiles = bundle.get("profiles") or []
        milestones = bundle.get("milestones") or []
        daily_stats = bundle.get("daily_stats") or []
        events = bundle.get("events") or []

        with self._connect() as conn:
            if replace:
                conn.execute("DELETE FROM bond_profiles")
                conn.execute("DELETE FROM bond_milestones")
                conn.execute("DELETE FROM bond_daily_stats")
                conn.execute("DELETE FROM bond_events")

            for p in profiles:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO bond_profiles (
                        role_key, user_id, nickname, custom_address,
                        affinity, intimacy, trust, familiarity, mood_temp,
                        stage_level, active_days, streak_days, last_active_day,
                        last_group_id, last_scope, has_private_interaction,
                        sulking, sulking_since, reconcile_count,
                        stable_impression, interaction_hint, tags_json, last_reason,
                        latest_note, mood_updated_at, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        p["role_key"], p["user_id"], p.get("nickname", ""), p.get("custom_address", ""),
                        float(p.get("affinity", 0.0)), float(p.get("intimacy", 0.0)),
                        float(p.get("trust", 0.0)), float(p.get("familiarity", 0.0)),
                        float(p.get("mood_temp", 0.0)), int(p.get("stage_level", 1)),
                        int(p.get("active_days", 0)), int(p.get("streak_days", 0)),
                        p.get("last_active_day", ""), p.get("last_group_id", ""),
                        p.get("last_scope", "private"), int(bool(p.get("has_private_interaction", 0))),
                        int(bool(p.get("sulking", 0))), p.get("sulking_since", ""),
                        int(p.get("reconcile_count", 0)),
                        p.get("stable_impression", ""), p.get("interaction_hint", ""),
                        p.get("tags_json") if isinstance(p.get("tags_json"), str) else json.dumps(p.get("tags") or [], ensure_ascii=False),
                        p.get("last_reason", ""),
                        p.get("latest_note", ""),
                        p.get("mood_updated_at") or utc_now_iso(),
                        p.get("created_at") or utc_now_iso(),
                        p.get("updated_at") or utc_now_iso(),
                    ),
                )
            for ds in daily_stats:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO bond_daily_stats (
                        role_key, user_id, local_day, positive_affinity_gained, interactions, affinity_end, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ds["role_key"], ds["user_id"], ds["local_day"],
                        float(ds.get("positive_affinity_gained", 0.0)),
                        int(ds.get("interactions", 1)),
                        float(ds.get("affinity_end", 0.0)),
                        ds.get("updated_at") or utc_now_iso(),
                    ),
                )
            for m in milestones:
                conn.execute(
                    """
                    INSERT INTO bond_milestones (
                        role_key, user_id, kind, title, summary, character_note,
                        stage_level, affinity_snapshot, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        m["role_key"], m["user_id"], m.get("kind", "milestone"),
                        m.get("title", ""), m.get("summary", ""), m.get("character_note", ""),
                        int(m.get("stage_level", 1)), float(m.get("affinity_snapshot", 0.0)),
                        m.get("created_at") or utc_now_iso(),
                    ),
                )
            for e in events:
                conn.execute(
                    """
                    INSERT INTO bond_events (
                        role_key, user_id, scope, group_id,
                        affinity_delta, intimacy_delta, trust_delta, familiarity_delta, mood_delta,
                        affinity_after, reason, character_note, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        e["role_key"], e["user_id"], e.get("scope", "private"), e.get("group_id", ""),
                        float(e.get("affinity_delta", 0.0)), float(e.get("intimacy_delta", 0.0)),
                        float(e.get("trust_delta", 0.0)), float(e.get("familiarity_delta", 0.0)),
                        float(e.get("mood_delta", 0.0)), float(e.get("affinity_after", 0.0)),
                        e.get("reason", ""), e.get("character_note", ""),
                        e.get("created_at") or utc_now_iso(),
                    ),
                )
        return {
            "profiles": len(profiles),
            "milestones": len(milestones),
            "daily_stats": len(daily_stats),
            "events": len(events),
        }
