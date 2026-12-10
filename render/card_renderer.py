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
    if theme == "dark":
        return """
        --bg: linear-gradient(150deg, #0F1115 0%, #1E1B34 52%, #172133 100%);
        --paper: rgba(31, 34, 58, 0.92);
        --paper-alt: rgba(255, 255, 255, 0.055);
        --quote-bg: linear-gradient(135deg, rgba(110, 168, 254, 0.14), rgba(255, 117, 159, 0.14));
        --ink: #EEF1FF;
        --muted: #9BA3C9;
        --border: rgba(175, 190, 255, 0.15);
        --accent: #FF89B0;
        --accent-blue: #6EA8FE;
        --accent-violet: #A78BFA;
        --accent-soft: rgba(255, 117, 159, 0.18);
        --amber-bg: rgba(251, 191, 36, 0.16);
        --amber-ink: #FCD34D;
        --shadow: 0 20px 50px rgba(6, 8, 22, 0.52), inset 0 1.5px 0 rgba(255, 255, 255, 0.12);
        --shadow-sm: 0 8px 20px rgba(6, 8, 22, 0.34), inset 0 1px 0 rgba(255, 255, 255, 0.08);
        """
    return """
    --bg: linear-gradient(150deg, #EEF6FF 0%, #FDF2F8 52%, #FFF9EE 100%);
    --paper: rgba(255, 255, 255, 0.92);
    --paper-alt: #F6F9FF;
    --quote-bg: linear-gradient(135deg, #F5FAFF 0%, #FFF4F9 100%);
    --ink: #36395A;
    --muted: #7C82A6;
    --border: rgba(145, 166, 220, 0.2);
    --accent: #FF759F;
    --accent-blue: #5B8DEF;
    --accent-violet: #8B6BF5;
    --accent-soft: #FFF0F5;
    --amber-bg: #FFF5E4;
    --amber-ink: #C27429;
    --shadow: 0 20px 48px rgba(132, 155, 210, 0.22), inset 0 2.5px 0 rgba(255, 255, 255, 0.96), inset 0 -5px 14px rgba(205, 220, 255, 0.24);
    --shadow-sm: 0 8px 18px rgba(132, 155, 210, 0.12), inset 0 1.5px 0 rgba(255, 255, 255, 0.92);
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
    events: list[BondEvent] | tuple[BondEvent, ...] = (),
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

    cloud_svg = (
        '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" style="vertical-align:-2px;margin-right:3px">'
        '<path d="M7.5 18.5h9.2a4.3 4.3 0 0 0 .8-8.5A5.5 5.5 0 0 0 6.8 8.8 3.9 3.9 0 0 0 7.5 18.5Z" fill="#FF89B0"/></svg>'
    )
    sun_svg = (
        '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" style="vertical-align:-2px;margin-right:3px">'
        '<circle cx="12" cy="12" r="5" fill="#F59E0B"/>'
        '<path d="M12 2.5v2.2M12 19.3v2.2M4.8 4.8l1.6 1.6M17.6 17.6l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.8 19.2l1.6-1.6M17.6 6.4l1.6-1.6" stroke="#F59E0B" stroke-width="2.2" stroke-linecap="round"/></svg>'
    )
    mail_svg = (
        '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" style="vertical-align:-2px;margin-right:4px">'
        '<rect x="3" y="5.5" width="18" height="13" rx="3.5" fill="#FFE0EB" stroke="#FF759F" stroke-width="1.8"/>'
        '<path d="M4.5 8l7.5 5 7.5-5" stroke="#FF759F" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )

    ms_items = "".join(
        f"""
        <div class="ms-item">
          <span class="ms-date">{_esc(m.created_at[:10])}</span>
          <span class="ms-title">✦ {_esc(m.title)}</span>
        </div>
        """
        for m in milestones[:2]
    ) or f'<div class="ms-empty">{cloud_svg}还没有里程碑贴纸，继续创造共同回忆吧～</div>'

    ev_rows = []
    for ev in list(events)[:3]:
        sign = "+" if ev.affinity_delta >= 0 else ""
        delta_cls = "ev-pos" if ev.affinity_delta >= 0 else "ev-neg"
        ev_rows.append(
            f"""
            <div class="ev-row">
              <span class="ev-delta {delta_cls}">{sign}{ev.affinity_delta:g}</span>
              <span class="ev-reason">{_esc(ev.reason or "日常互动")}</span>
              <span class="ev-meta">{ev.affinity_after:g} · {_esc(_relative_time(ev.created_at))}</span>
            </div>
            """
        )
    events_section = (
        f"""
        <div class="ev-box">
          <div class="ev-head">最近关系变化</div>
          {''.join(ev_rows)}
        </div>
        """
        if ev_rows
        else ""
    )

    orb_fill = max(20, min(95, int(round((profile.affinity / 1000.0) * 100))))
    hint_html = (
        f'<div class="hint-line">{mail_svg}互动小贴士：{_esc(profile.interaction_hint)}</div>'
        if profile.interaction_hint
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<style>
  :root {{ {_theme_vars(theme, accent)} }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 100%;
    max-width: 740px;
    margin: 0 auto;
    background: var(--bg);
    color: var(--ink);
    font-family: "Noto Sans CJK SC", "Noto Sans SC", "PingFang SC", "Microsoft YaHei", -apple-system, sans-serif;
    padding: 18px;
  }}
  .card {{
    background: var(--paper);
    border-radius: 30px;
    padding: 24px 26px;
    box-shadow: var(--shadow);
  }}
  .header {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding-bottom: 18px;
    border-bottom: 1.5px dashed var(--border);
  }}
  .user-left {{ display: flex; align-items: center; gap: 14px; min-width: 0; flex: 1; }}
  .avatar-img, .avatar-fallback {{
    width: 58px; height: 58px; border-radius: 20px; flex-shrink: 0;
    object-fit: cover;
    box-shadow: 0 8px 18px rgba(255, 117, 159, 0.25), inset 0 2px 4px rgba(255,255,255,0.55);
  }}
  .avatar-fallback {{
    display: flex; align-items: center; justify-content: center;
    background: linear-gradient(145deg, #FF9EBB, #FF6F9C); color: #fff;
    font-size: 23px; font-weight: 800;
  }}
  .name-row {{ display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }}
  .name {{ font-size: 20px; font-weight: 800; letter-spacing: -0.01em; }}
  .addr-pill {{
    font-size: 11px; padding: 3px 10px; border-radius: 999px;
    background: var(--accent-soft); color: var(--accent); font-weight: 700;
  }}
  .sub-meta {{ font-size: 12px; color: var(--muted); margin-top: 5px; font-weight: 600; }}
  .heart-orb {{
    position: relative; width: 82px; height: 82px; border-radius: 50%; overflow: hidden; flex-shrink: 0;
    background: linear-gradient(180deg, #FFD3E4 0%, #FFA6C6 100%);
    box-shadow: 0 12px 24px rgba(255, 117, 159, 0.34), inset 0 4px 10px rgba(255,255,255,0.65);
    display: flex; align-items: center; justify-content: center;
  }}
  .heart-orb-wave {{
    position: absolute; left: 0; right: 0; bottom: 0; height: {orb_fill}%;
    background: linear-gradient(180deg, #FF92B8, #FF679A);
  }}
  .heart-orb-inner {{
    position: relative; z-index: 2; text-align: center; color: #fff;
    text-shadow: 0 2px 8px rgba(196, 52, 102, 0.4);
  }}
  .heart-orb-inner strong {{ display: block; font-size: 22px; font-weight: 800; line-height: 1; }}
  .heart-orb-inner small {{ display: block; font-size: 10px; font-weight: 700; margin-top: 3px; }}
  .grid {{
    display: grid;
    grid-template-columns: 1.25fr 0.95fr;
    gap: 14px;
    margin-top: 16px;
    align-items: stretch;
  }}
  .metric-box {{
    background: var(--paper-alt);
    border-radius: 22px;
    padding: 15px 17px;
    box-shadow: var(--shadow-sm);
  }}
  .score-top {{ display: flex; align-items: center; justify-content: space-between; gap: 8px; }}
  .stage-badge {{
    padding: 4px 12px; border-radius: 999px;
    background: linear-gradient(145deg, #74AEFF, #5687ED); color: #fff;
    font-size: 11.5px; font-weight: 700;
    box-shadow: 0 5px 12px rgba(91, 141, 239, 0.28);
  }}
  .mood-pill {{
    background: var(--amber-bg); color: var(--amber-ink);
    padding: 4px 11px; border-radius: 999px; font-weight: 700; font-size: 11.5px;
  }}
  .bar-track {{
    height: 8px; border-radius: 999px;
    background: var(--border); margin: 12px 0 7px; overflow: hidden;
  }}
  .bar-fill {{
    height: 100%; width: {pct}%; border-radius: 999px;
    background: linear-gradient(90deg, #FF9EBB, #FF6F9C);
  }}
  .next-hint {{ font-size: 11.5px; color: var(--muted); font-weight: 600; }}
  .tri-row {{
    margin-top: 12px; display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px;
  }}
  .tri-cell {{
    background: var(--paper); border-radius: 14px; padding: 8px 6px; text-align: center;
    box-shadow: var(--shadow-sm);
  }}
  .tri-cell small {{ display: block; font-size: 10.5px; color: var(--muted); font-weight: 700; }}
  .tri-cell strong {{ display: block; font-size: 17px; font-weight: 800; margin-top: 2px; }}
  .radar-box {{
    background: var(--paper-alt);
    border-radius: 22px;
    padding: 10px;
    box-shadow: var(--shadow-sm);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
  }}
  .spark-wrap {{
    margin-top: 12px;
    background: var(--paper-alt);
    border-radius: 20px;
    padding: 10px 14px;
    box-shadow: var(--shadow-sm);
  }}
  .spark-head {{
    display: flex; justify-content: space-between;
    font-size: 11px; color: var(--muted); font-weight: 700; margin-bottom: 4px;
  }}
  .spark-empty {{ font-size: 11.5px; color: var(--muted); text-align: center; padding: 10px 0; }}
  .note-box {{
    margin-top: 14px;
    padding: 14px 18px;
    background: var(--quote-bg);
    border-radius: 20px;
    box-shadow: inset 0 2px 8px rgba(140, 160, 210, 0.12);
    font-size: 13px;
    color: var(--ink);
    line-height: 1.7;
    font-weight: 500;
  }}
  .hint-line {{ margin-top: 6px; font-size: 11.5px; color: var(--muted); }}
  .tag-row {{ margin-top: 10px; display: flex; flex-wrap: wrap; gap: 6px; }}
  .tag-chip {{
    font-size: 11.5px; color: var(--accent); background: var(--accent-soft);
    padding: 4px 11px; border-radius: 999px; font-weight: 700;
  }}
  .ev-box {{
    margin-top: 12px; padding: 12px 15px; border-radius: 20px;
    background: var(--paper-alt); box-shadow: var(--shadow-sm);
    display: flex; flex-direction: column; gap: 7px;
  }}
  .ev-head {{ font-size: 11.5px; font-weight: 800; color: var(--muted); }}
  .ev-row {{ display: flex; align-items: flex-start; gap: 8px; font-size: 11.5px; line-height: 1.45; }}
  .ev-delta {{
    font-size: 10.5px; font-weight: 800; padding: 2px 7px; border-radius: 999px; flex-shrink: 0; margin-top: 1px;
  }}
  .ev-pos {{ background: #E6FAF0; color: #159957; }}
  .ev-neg {{ background: #FFE6EC; color: #D93860; }}
  .ev-reason {{
    flex: 1; min-width: 0; color: var(--ink); font-weight: 500;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
  }}
  .ev-meta {{ font-size: 10.5px; color: var(--muted); white-space: nowrap; flex-shrink: 0; margin-top: 1px; }}
  .ms-wrap {{ margin-top: 12px; display: flex; gap: 10px; flex-wrap: wrap; }}
  .ms-item {{
    flex: 1 1 220px;
    display: flex; align-items: center; gap: 8px;
    background: var(--paper-alt);
    border-radius: 14px;
    padding: 8px 12px;
    font-size: 12px;
    box-shadow: var(--shadow-sm);
  }}
  .ms-date {{
    font-size: 10.5px; color: var(--muted); font-weight: 700;
    background: var(--paper); padding: 2px 7px; border-radius: 8px;
  }}
  .ms-title {{ font-weight: 700; }}
  .ms-empty {{ font-size: 12px; color: var(--muted); }}
  .footer {{
    margin-top: 14px; padding-top: 10px; border-top: 1px dashed var(--border);
    display: flex; justify-content: space-between;
    font-size: 11px; color: var(--muted); font-weight: 600;
  }}
</style>
</head>
<body>
  <div class="card">
    <div class="header">
      <div class="user-left">
        {avatar_html}
        <div style="min-width:0">
          <div class="name-row">
            <span class="name">{_esc(display_name)}</span>
            <span class="addr-pill">称呼 · {_esc(address)}</span>
            {exclusive_badge}
            {sulk_badge}
          </div>
          <div class="sub-meta">{cloud_svg}已陪伴 {profile.active_days} 天 · 连续互动 {profile.streak_days} 天 · Lv.{stage.level}</div>
        </div>
      </div>
      <div class="heart-orb">
        <div class="heart-orb-wave"></div>
        <div class="heart-orb-inner">
          <strong>{profile.affinity:.1f}</strong>
          <small>羁绊能量</small>
        </div>
      </div>
    </div>

    <div class="grid">
      <div>
        <div class="metric-box">
          <div class="score-top">
            <span class="stage-badge">Lv.{stage.level} · {_esc(stage.name)}</span>
            <span class="mood-pill">{sun_svg}{_esc(mood_txt)} ({mood_sign}{effective_mood:.0f})</span>
          </div>
          <div class="bar-track"><div class="bar-fill"></div></div>
          <div class="next-hint">{_esc(next_info)}</div>
          <div class="tri-row">
            <div class="tri-cell"><small>亲密</small><strong style="color:var(--accent-blue)">{int(round(profile.intimacy))}</strong></div>
            <div class="tri-cell"><small>信任</small><strong style="color:var(--accent-violet)">{int(round(profile.trust))}</strong></div>
            <div class="tri-cell"><small>熟悉</small><strong style="color:var(--accent)">{int(round(profile.familiarity))}</strong></div>
          </div>
        </div>
        <div class="spark-wrap">
          <div class="spark-head">
            <span>近 14 天羁绊曲线</span>
            <span>进度 {pct}%</span>
          </div>
          {_build_sparkline_svg(trend)}
        </div>
      </div>
      <div class="radar-box">
        {_build_radar_svg(profile.intimacy, profile.trust, profile.familiarity)}
      </div>
    </div>

    <div class="note-box">
      “{_esc(note_txt)}”
      {hint_html}
    </div>
    {tags_row}
    {events_section}
    <div class="ms-wrap">{ms_items}</div>
    <div class="footer">
      <span>{cloud_svg}Bond Journal · {_esc(role_name)}</span>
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
    width: 100%; max-width: 640px; margin: 0 auto; background: var(--bg); color: var(--ink);
    font-family: "Noto Sans CJK SC", "Noto Sans SC", "PingFang SC", "Microsoft YaHei", -apple-system, sans-serif;
    padding: 18px;
  }}
  .card {{
    background: var(--paper);
    border-radius: 28px; padding: 24px 26px; box-shadow: var(--shadow);
  }}
  .title {{ font-size: 20px; font-weight: 800; margin-bottom: 16px; display: flex; justify-content: space-between; align-items: center; }}
  .title span.sub {{ font-size: 12px; color: var(--muted); font-weight: 700; }}
  .row {{
    display: flex; align-items: center; gap: 12px;
    padding: 11px 14px; border-radius: 18px; background: var(--paper-alt);
    box-shadow: var(--shadow-sm); margin-bottom: 10px;
  }}
  .rank {{
    width: 30px; height: 30px; border-radius: 12px;
    display: flex; align-items: center; justify-content: center;
    font-weight: 800; font-size: 13px; flex-shrink: 0;
  }}
  .rank-1 {{ background: linear-gradient(145deg, #FFD166, #F4A261); color: #fff; }}
  .rank-2 {{ background: linear-gradient(145deg, #A5B4FC, #818CF8); color: #fff; }}
  .rank-3 {{ background: linear-gradient(145deg, #F9A8D4, #F472B6); color: #fff; }}
  .rank-other {{ background: var(--accent-soft); color: var(--accent); }}
  .info {{ flex: 1; min-width: 0; }}
  .info-top {{ display: flex; align-items: center; gap: 8px; margin-bottom: 6px; }}
  .uname {{ font-weight: 800; font-size: 14px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .badge {{ font-size: 11px; color: #fff; padding: 2px 9px; border-radius: 999px; font-weight: 700; flex-shrink: 0; }}
  .bar {{ height: 7px; border-radius: 999px; background: var(--border); overflow: hidden; }}
  .fill {{ height: 100%; background: linear-gradient(90deg, #74AEFF, #FF759F); border-radius: 999px; }}
  .score {{ font-size: 17px; font-weight: 800; color: var(--accent); min-width: 54px; text-align: right; }}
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
    width: 100%; max-width: 560px; margin: 0 auto; background: var(--bg); color: var(--ink);
    font-family: "Plus Jakarta Sans", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
    padding: 18px;
  }}
  .card {{
    background: var(--paper);
    border-radius: 28px; padding: 24px 26px; box-shadow: var(--shadow);
  }}
  .tag {{
    display: inline-block; font-size: 11.5px; font-weight: 800;
    background: var(--accent-soft); color: var(--accent);
    padding: 5px 13px; border-radius: 999px; margin-bottom: 10px;
  }}
  .title {{ font-size: 21px; font-weight: 800; margin-bottom: 6px; }}
  .sub {{ font-size: 13px; color: var(--muted); margin-bottom: 14px; font-weight: 600; }}
  .note {{
    padding: 13px 16px;
    background: var(--quote-bg); border-radius: 18px;
    font-size: 13.5px; line-height: 1.65;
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
