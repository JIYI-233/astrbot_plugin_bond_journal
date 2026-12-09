"""High-aesthetics Healing Journal HTML/CSS + Playwright card renderer with text fallback."""

from __future__ import annotations

import asyncio
import html
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..core.engine import mood_label, next_stage_progress, resolve_stage
from ..core.models import ApplyOutcome, BondEvent, BondProfile, Milestone, StageConfig, parse_iso

ACCENTS: dict[str, dict[str, str]] = {
    "sage": {"primary": "#5B8A72", "soft": "#E6F0EA", "soft_dark": "#23362C", "ring": "#7FB096"},
    "peach": {"primary": "#D4846A", "soft": "#FCECE6", "soft_dark": "#3A2620", "ring": "#E6A48E"},
    "lavender": {"primary": "#7F74B4", "soft": "#EEEBF8", "soft_dark": "#2A263D", "ring": "#A196D2"},
    "sky": {"primary": "#4D88B5", "soft": "#E6F1FA", "soft_dark": "#1E3040", "ring": "#78B0DA"},
}


def _relative_time(iso_str: str | None, now: datetime | None = None) -> str:
    dt = parse_iso(iso_str)
    if dt is None:
        return "未知"
    now = now or datetime.now(timezone.utc)
    secs = max(0, int((now - dt).total_seconds()))
    if secs < 60:
        return "刚刚"
    if secs < 3600:
        return f"{secs // 60} 分钟前"
    if secs < 86400:
        return f"{secs // 3600} 小时前"
    return f"{secs // 86400} 天前"


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _theme_vars(theme: str, accent: str) -> str:
    acc = ACCENTS.get(accent, {"primary": "#2563EB", "soft": "#EFF6FF", "soft_dark": "#1E293B", "ring": "#60A5FA"})
    if accent == "sage":
        # Clean minimalist default accent: crisp modern slate-blue
        acc = {"primary": "#2563EB", "soft": "#EFF6FF", "soft_dark": "#1E293B", "ring": "#60A5FA"}
    if theme == "dark":
        return f"""
        --bg: #0F1115;
        --paper: #161920;
        --paper-alt: #1D212A;
        --ink: #F3F4F6;
        --muted: #9CA3AF;
        --border: #2A2F3A;
        --accent: {acc['ring']};
        --accent-soft: {acc['soft_dark']};
        --shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
        """
    return f"""
    --bg: #F5F6F8;
    --paper: #FFFFFF;
    --paper-alt: #F9FAFB;
    --ink: #111827;
    --muted: #6B7280;
    --border: #E5E7EB;
    --accent: {acc['primary']};
    --accent-soft: {acc['soft']};
    --shadow: 0 4px 20px rgba(17, 24, 39, 0.06);
    """


def _build_radar_svg(intimacy: float, trust: float, familiarity: float) -> str:
    """Clean 3-axis SVG radar chart (top=亲密, bottom-right=信任, bottom-left=熟悉)."""
    cx, cy, r = 95.0, 92.0, 58.0
    angles = (-90.0, 30.0, 150.0)
    vals = (
        max(0.0, min(100.0, intimacy)) / 100.0,
        max(0.0, min(100.0, trust)) / 100.0,
        max(0.0, min(100.0, familiarity)) / 100.0,
    )

    def pt(angle_deg: float, radius: float) -> tuple[float, float]:
        rad = math.radians(angle_deg)
        return cx + radius * math.cos(rad), cy + radius * math.sin(rad)

    rings = []
    for frac in (0.33, 0.66, 1.0):
        pts = " ".join(f"{pt(a, r * frac)[0]:.1f},{pt(a, r * frac)[1]:.1f}" for a in angles)
        rings.append(f'<polygon points="{pts}" fill="none" stroke="var(--border)" stroke-width="1"/>')

    axes = []
    for a in angles:
        x2, y2 = pt(a, r)
        axes.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="var(--border)" stroke-width="1"/>')

    data_pts = [pt(a, max(0.10, v) * r) for a, v in zip(angles, vals)]
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in data_pts)
    dots = "".join(
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="var(--accent)" stroke="var(--paper)" stroke-width="1.5"/>'
        for x, y in data_pts
    )

    return f"""
    <svg viewBox="0 0 190 176" width="190" height="176" xmlns="http://www.w3.org/2000/svg">
      {''.join(rings)}
      {''.join(axes)}
      <polygon points="{poly}" fill="var(--accent)" fill-opacity="0.24" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round"/>
      {dots}
      <text x="95" y="18" text-anchor="middle" font-size="11.5" fill="var(--muted)" font-weight="600">亲密 {int(round(intimacy))}</text>
      <text x="156" y="144" text-anchor="middle" font-size="11.5" fill="var(--muted)" font-weight="600">信任 {int(round(trust))}</text>
      <text x="34" y="144" text-anchor="middle" font-size="11.5" fill="var(--muted)" font-weight="600">熟悉 {int(round(familiarity))}</text>
    </svg>
    """


def _build_sparkline_svg(trend: list[dict[str, Any]]) -> str:
    """Minimal 14-day affinity trend SVG sparkline."""
    if not trend:
        return '<div class="spark-empty">近期互动记录积累中…</div>'
    pts_data = trend[-14:]
    vals = [float(p.get("affinity", 0.0)) for p in pts_data]
    vmin, vmax = min(vals), max(vals)
    span = max(1.0, vmax - vmin)
    w, h, pad = 210.0, 52.0, 6.0
    n = len(vals)
    coords: list[tuple[float, float]] = []
    for i, v in enumerate(vals):
        x = pad + (w - 2 * pad) * (i / max(1, n - 1)) if n > 1 else w / 2
        y = h - pad - ((v - vmin) / span) * (h - 2 * pad)
        coords.append((x, y))
    line_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    area_pts = f"{coords[0][0]:.1f},{h-pad:.1f} " + line_pts + f" {coords[-1][0]:.1f},{h-pad:.1f}"
    last_x, last_y = coords[-1]
    return f"""
    <svg viewBox="0 0 {int(w)} {int(h)}" width="100%" height="52" xmlns="http://www.w3.org/2000/svg">
      <polygon points="{area_pts}" fill="var(--accent)" fill-opacity="0.14"/>
      <polyline points="{line_pts}" fill="none" stroke="var(--accent)" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="{last_x:.1f}" cy="{last_y:.1f}" r="3.5" fill="var(--accent)" stroke="var(--paper)" stroke-width="1.5"/>
    </svg>
    """


def render_profile_card_html(
    profile: BondProfile,
    stages: list[StageConfig],
    *,
    effective_mood: float,
    milestones: list[Milestone],
    trend: list[dict[str, Any]],
    role_name: str = "羁绊手账",
    theme: str = "light",
    accent: str = "sage",
    avatar_url: str = "",
    config: Any = None,
    exclusive_holder_id: str = "",
    is_exclusive: bool = False,
    sulking_active: bool = False,
) -> str:
    stage = resolve_stage(profile, stages, config=config, exclusive_holder_id=exclusive_holder_id)
    prog = next_stage_progress(profile, stages, config=config, exclusive_holder_id=exclusive_holder_id)
    pct = int(round(prog["progress"] * 100))
    display_name = profile.nickname or profile.user_id
    address = profile.custom_address or stage.default_address or display_name
    initial = _esc((display_name or "友")[0].upper())
    avatar_html = (
        f'<img class="avatar-img" src="{_esc(avatar_url)}" alt="" />'
        if avatar_url
        else f'<div class="avatar-fallback">{initial}</div>'
    )
    next_info = (
        f"下一阶段：{prog['next']['name']}（{' · '.join(prog['missing']) if prog['missing'] else '即将突破'}）"
        if prog["next"]
        else "已达成最高羁绊阶段"
    )
    mood_txt = "有点小委屈 · 等你哄" if sulking_active else mood_label(effective_mood)
    mood_sign = "+" if effective_mood > 0 else ""
    exclusive_badge = '<span class="addr-pill" style="background:#FDF3DC;color:#B57B22;border-color:#F3DFA8;">✦ 专属羁绊</span>' if is_exclusive else ""
    sulk_badge = '<span class="addr-pill" style="background:#FBE8E8;color:#B85454;border-color:#F5C6C6;">☁ 委屈中</span>' if sulking_active else ""
    note_txt = profile.stable_impression or profile.latest_note or "每一次认真的聊天，都会悄悄留在档案里。"
    tags_html = "".join(f'<span class="tag-chip">{_esc(t)}</span>' for t in (profile.tags or [])[:6])
    tags_row = f'<div class="tag-row">{tags_html}</div>' if tags_html else ""

    ms_items = "".join(
        f"""
        <div class="ms-item">
          <span class="ms-date">{_esc(m.created_at[:10])}</span>
          <span class="ms-title">{_esc(m.title)}</span>
        </div>
        """
        for m in milestones[:2]
    ) or '<div class="ms-empty">还没有里程碑贴纸，继续创造共同回忆吧～</div>'

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<style>
  :root {{ {_theme_vars(theme, accent)} }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 720px;
    background: var(--bg);
    color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", "Segoe UI", sans-serif;
    padding: 20px;
  }}
  .card {{
    background: var(--paper);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 26px 28px;
    box-shadow: var(--shadow);
  }}
  .header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding-bottom: 18px;
    border-bottom: 1px solid var(--border);
  }}
  .user-left {{ display: flex; align-items: center; gap: 14px; }}
  .avatar-img, .avatar-fallback {{
    width: 54px; height: 54px; border-radius: 50%;
    border: 1.5px solid var(--border);
    object-fit: cover;
  }}
  .avatar-fallback {{
    display: flex; align-items: center; justify-content: center;
    background: var(--accent-soft); color: var(--accent);
    font-size: 22px; font-weight: 700;
  }}
  .name-row {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .name {{ font-size: 20px; font-weight: 700; letter-spacing: -0.2px; }}
  .addr-pill {{
    font-size: 11.5px; padding: 2px 9px; border-radius: 999px;
    background: var(--paper-alt); color: var(--muted); border: 1px solid var(--border); font-weight: 500;
  }}
  .sub-meta {{ font-size: 12.5px; color: var(--muted); margin-top: 5px; }}
  .stage-badge {{
    padding: 6px 14px; border-radius: 999px;
    background: {stage.badge_color}; color: #fff;
    font-size: 12.5px; font-weight: 600;
  }}
  .grid {{
    display: grid;
    grid-template-columns: 1.25fr 0.95fr;
    gap: 16px;
    margin-top: 18px;
    align-items: stretch;
  }}
  .metric-box {{
    background: var(--paper-alt);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px 18px;
  }}
  .score-top {{ display: flex; align-items: baseline; justify-content: space-between; }}
  .score-label {{ font-size: 12.5px; color: var(--muted); font-weight: 500; }}
  .score-val {{ font-size: 32px; font-weight: 700; color: var(--ink); line-height: 1.1; font-variant-numeric: tabular-nums; }}
  .bar-track {{
    height: 7px; border-radius: 999px;
    background: var(--border); margin: 12px 0 8px; overflow: hidden;
  }}
  .bar-fill {{
    height: 100%; width: {pct}%; border-radius: 999px;
    background: var(--accent);
  }}
  .next-hint {{ font-size: 12px; color: var(--muted); }}
  .mood-row {{
    margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    font-size: 12.5px;
  }}
  .mood-pill {{
    background: var(--accent-soft); color: var(--accent);
    padding: 3px 10px; border-radius: 999px; font-weight: 600; font-size: 12px;
  }}
  .radar-box {{
    background: var(--paper-alt);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 12px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
  }}
  .spark-wrap {{
    margin-top: 12px;
    background: var(--paper-alt);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 10px 14px;
  }}
  .spark-head {{
    display: flex; justify-content: space-between;
    font-size: 11.5px; color: var(--muted); margin-bottom: 4px;
  }}
  .spark-empty {{ font-size: 12px; color: var(--muted); text-align: center; padding: 12px 0; }}
  .note-box {{
    margin-top: 14px;
    padding: 12px 16px;
    border-left: 3px solid var(--accent);
    background: var(--paper-alt);
    border-radius: 0 10px 10px 0;
    font-size: 13.5px;
    color: var(--ink);
    line-height: 1.55;
  }}
  .tag-row {{ margin-top: 10px; display: flex; flex-wrap: wrap; gap: 6px; }}
  .tag-chip {{
    font-size: 11.5px; color: var(--accent); background: var(--accent-soft);
    padding: 3px 10px; border-radius: 999px; font-weight: 500;
  }}
  .ms-wrap {{ margin-top: 12px; display: flex; gap: 10px; flex-wrap: wrap; }}
  .ms-item {{
    flex: 1 1 240px;
    display: flex; align-items: center; gap: 8px;
    background: var(--paper-alt);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 8px 12px;
    font-size: 12.5px;
  }}
  .ms-date {{
    font-size: 11px; color: var(--muted); font-weight: 600;
    background: var(--paper); border: 1px solid var(--border); padding: 2px 7px; border-radius: 6px;
  }}
  .ms-title {{ font-weight: 600; }}
  .ms-empty {{ font-size: 12px; color: var(--muted); }}
  .footer {{
    margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--border);
    display: flex; justify-content: space-between;
    font-size: 11px; color: var(--muted);
  }}
</style>
</head>
<body>
  <div class="card">
    <div class="header">
      <div class="user-left">
        {avatar_html}
        <div>
          <div class="name-row">
            <span class="name">{_esc(display_name)}</span>
            <span class="addr-pill">称呼 · {_esc(address)}</span>
            {exclusive_badge}
            {sulk_badge}
          </div>
          <div class="sub-meta">已陪伴 {profile.active_days} 天 · 连续互动 {profile.streak_days} 天 · Lv.{stage.level}</div>
        </div>
      </div>
      <div class="stage-badge">{_esc(stage.name)}</div>
    </div>

    <div class="grid">
      <div>
        <div class="metric-box">
          <div class="score-top">
            <span class="score-label">主好感度</span>
            <span class="score-val">{profile.affinity:.1f}</span>
          </div>
          <div class="bar-track"><div class="bar-fill"></div></div>
          <div class="next-hint">{_esc(next_info)}</div>
          <div class="mood-row">
            <span style="color:var(--muted)">情绪温度 ({mood_sign}{effective_mood:.0f})</span>
            <span class="mood-pill">{_esc(mood_txt)}</span>
          </div>
        </div>
        <div class="spark-wrap">
          <div class="spark-head">
            <span>近 14 天羁绊曲线</span>
            <span>亲密 {int(round(profile.intimacy))} · 信任 {int(round(profile.trust))} · 熟悉 {int(round(profile.familiarity))}</span>
          </div>
          {_build_sparkline_svg(trend)}
        </div>
      </div>
      <div class="radar-box">
        {_build_radar_svg(profile.intimacy, profile.trust, profile.familiarity)}
      </div>
    </div>

    <div class="note-box">{_esc(note_txt)}</div>
    {tags_row}
    <div class="ms-wrap">{ms_items}</div>
    <div class="footer">
      <span>Bond Journal · {_esc(role_name)}</span>
      <span>UID {_esc(profile.user_id)}</span>
    </div>
  </div>
</body>
</html>"""


def render_leaderboard_card_html(
    profiles: list[BondProfile],
    stages: list[StageConfig],
    *,
    title: str = "群聊羁绊排行",
    theme: str = "light",
    accent: str = "sage",
) -> str:
    top = profiles[:10]
    max_aff = max((p.affinity for p in top), default=100.0) or 100.0
    rows_html = []
    for idx, p in enumerate(top, 1):
        st = resolve_stage(p, stages)
        pct = int(round(min(1.0, p.affinity / max_aff) * 100))
        rank_cls = f"rank-{idx}" if idx <= 3 else "rank-other"
        rows_html.append(
            f"""
            <div class="row">
              <div class="rank {rank_cls}">{idx}</div>
              <div class="info">
                <div class="info-top">
                  <span class="uname">{_esc(p.nickname or p.user_id)}</span>
                  <span class="badge" style="background:{st.badge_color}">{_esc(st.name)}</span>
                </div>
                <div class="bar"><div class="fill" style="width:{pct}%"></div></div>
              </div>
              <div class="score">{p.affinity:.1f}</div>
            </div>
            """
        )
    body = "".join(rows_html) or '<div class="empty">暂时还没有群聊互动记录哦～</div>'
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<style>
  :root {{ {_theme_vars(theme, accent)} }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 640px; background: var(--bg); color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
    padding: 20px;
  }}
  .card {{
    background: var(--paper); border: 1px solid var(--border);
    border-radius: 16px; padding: 22px 24px; box-shadow: var(--shadow);
  }}
  .title {{ font-size: 20px; font-weight: 800; margin-bottom: 16px; display: flex; justify-content: space-between; align-items: center; }}
  .title span.sub {{ font-size: 12px; color: var(--muted); font-weight: 500; }}
  .row {{
    display: flex; align-items: center; gap: 12px;
    padding: 10px 12px; border-radius: 13px; background: var(--paper-alt);
    border: 1px solid var(--border); margin-bottom: 9px;
  }}
  .rank {{
    width: 28px; height: 28px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-weight: 800; font-size: 13px; flex-shrink: 0;
  }}
  .rank-1 {{ background: #E9B949; color: #fff; }}
  .rank-2 {{ background: #9CA3AF; color: #fff; }}
  .rank-3 {{ background: #C88D55; color: #fff; }}
  .rank-other {{ background: var(--accent-soft); color: var(--accent); }}
  .info {{ flex: 1; min-width: 0; }}
  .info-top {{ display: flex; align-items: center; gap: 8px; margin-bottom: 5px; }}
  .uname {{ font-weight: 700; font-size: 14px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .badge {{ font-size: 11px; color: #fff; padding: 2px 8px; border-radius: 999px; font-weight: 600; flex-shrink: 0; }}
  .bar {{ height: 6px; border-radius: 999px; background: var(--border); overflow: hidden; }}
  .fill {{ height: 100%; background: var(--accent); border-radius: 999px; }}
  .score {{ font-size: 16px; font-weight: 800; color: var(--accent); min-width: 54px; text-align: right; }}
  .empty {{ text-align: center; color: var(--muted); padding: 24px 0; }}
</style>
</head>
<body>
  <div class="card">
    <div class="title"><span>{_esc(title)}</span><span class="sub">Bond Journal · TOP {len(top)}</span></div>
    {body}
  </div>
</body>
</html>"""


def render_breakthrough_card_html(
    outcome: ApplyOutcome,
    *,
    theme: str = "light",
    accent: str = "sage",
) -> str:
    ms = outcome.milestones_created[0] if outcome.milestones_created else None
    headline = f"关系突破 · {outcome.new_stage.name}" if outcome.leveled_up else (ms.title if ms else "新的羁绊回忆")
    subtitle = (
        f"从「{outcome.old_stage.name}」迈入「{outcome.new_stage.name}」"
        if outcome.leveled_up
        else (ms.summary if ms else outcome.event.reason)
    )
    note = outcome.profile.latest_note or "这一刻悄悄记进手账里了。"
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<style>
  :root {{ {_theme_vars(theme, accent)} }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 560px; background: var(--bg); color: var(--ink);
    font-family: "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
    padding: 18px;
  }}
  .card {{
    background: var(--paper); border: 1.5px solid var(--accent);
    border-radius: 18px; padding: 22px 24px; box-shadow: var(--shadow);
  }}
  .tag {{
    display: inline-block; font-size: 11.5px; font-weight: 700;
    background: var(--accent-soft); color: var(--accent);
    padding: 4px 11px; border-radius: 999px; margin-bottom: 10px;
  }}
  .title {{ font-size: 21px; font-weight: 800; margin-bottom: 6px; }}
  .sub {{ font-size: 13px; color: var(--muted); margin-bottom: 14px; }}
  .note {{
    padding: 11px 14px; border-left: 3px solid var(--accent);
    background: var(--paper-alt); border-radius: 0 10px 10px 0;
    font-size: 13.5px; font-style: italic; line-height: 1.5;
  }}
</style>
</head>
<body>
  <div class="card">
    <div class="tag">羁绊手账 · 新贴纸解锁</div>
    <div class="title">{_esc(headline)}</div>
    <div class="sub">{_esc(outcome.profile.nickname or outcome.profile.user_id)} · {_esc(subtitle)}</div>
    <div class="note">“{_esc(note)}”</div>
  </div>
</body>
</html>"""


def render_profile_card_text(
    profile: BondProfile,
    stages: list[StageConfig],
    *,
    effective_mood: float,
    milestones: list[Milestone],
    events: list[BondEvent] | tuple[BondEvent, ...] = (),
    now: datetime | None = None,
) -> str:
    now = now or datetime.now(timezone.utc)
    stage = resolve_stage(profile, stages)
    hint = profile.interaction_hint or stage.behavior_prompt or "自然相处"
    tags_str = "、".join(profile.tags) if profile.tags else "暂无"
    lines = [
        f"[好感度档案] {profile.nickname or profile.user_id}",
        f"用户 ID: {profile.user_id}",
        f"当前好感度: {profile.affinity:.1f}（Lv.{stage.level} {stage.name}）",
        f"三维指标: 亲密 {int(round(profile.intimacy))} / 信任 {int(round(profile.trust))} / 熟悉 {int(round(profile.familiarity))} · 情绪 {mood_label(effective_mood)}",
        f"稳定印象: {profile.stable_impression or profile.latest_note or '尚未沉淀'}",
        f"互动提示: {hint}",
        f"关系标签: {tags_str}",
        f"最近变动原因: {profile.last_reason or '暂无'}",
        f"最后更新: {_relative_time(profile.updated_at, now)} · 已陪伴 {profile.active_days} 天",
    ]
    if events:
        lines.append("最近关系变化：")
        for ev in list(events)[:5]:
            sign = "+" if ev.affinity_delta >= 0 else ""
            lines.append(
                f"- {sign}{ev.affinity_delta:g} | {ev.reason or '日常互动'} | 调整后 {ev.affinity_after:g} | {_relative_time(ev.created_at, now)}"
            )
    elif milestones:
        lines.append("近期里程碑：" + " / ".join(m.title for m in milestones[:2]))
    return "\n".join(lines)


def render_leaderboard_card_text(profiles: list[BondProfile], stages: list[StageConfig]) -> str:
    if not profiles:
        return "【群聊羁绊排行】\n暂时还没有互动记录哦～"
    lines = ["【群聊羁绊排行】"]
    for idx, p in enumerate(profiles[:10], 1):
        st = resolve_stage(p, stages)
        lines.append(f"{idx}. {p.nickname or p.user_id} — {st.name}（{p.affinity:.1f}）")
    return "\n".join(lines)


def render_breakthrough_text(outcome: ApplyOutcome) -> str:
    if outcome.leveled_up:
        return (
            f"✨ 羁绊突破！与 {outcome.profile.nickname or outcome.profile.user_id} 的关系迈入"
            f"「{outcome.new_stage.name}」\n「{outcome.profile.latest_note}」"
        )
    ms = outcome.milestones_created[0] if outcome.milestones_created else None
    if ms:
        return f"✨ 解锁新羁绊贴纸：{ms.title}\n{ms.summary}"
    return ""


class PlaywrightCardRenderer:
    """Reusable Playwright Chromium screenshot renderer with graceful fallback."""

    def __init__(self) -> None:
        self._playwright = None
        self._browser = None
        self._lock = asyncio.Lock()

    async def _ensure_browser(self):
        if self._browser is not None:
            return self._browser
        async with self._lock:
            if self._browser is not None:
                return self._browser
            try:
                from playwright.async_api import async_playwright
            except ImportError:
                return None
            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-gpu"],
            )
            return self._browser

    async def render_html_to_png(self, html_content: str, output_path: str | Path, *, width: int = 720) -> Path | None:
        browser = await self._ensure_browser()
        if browser is None:
            return None
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        page = await browser.new_page(viewport={"width": width, "height": 200}, device_scale_factor=2)
        try:
            await page.set_content(html_content, wait_until="networkidle")
            await page.screenshot(path=str(out), full_page=True)
            return out
        finally:
            await page.close()

    async def close(self) -> None:
        async with self._lock:
            if self._browser is not None:
                await self._browser.close()
                self._browser = None
            if self._playwright is not None:
                await self._playwright.stop()
                self._playwright = None
