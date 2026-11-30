"""Deterministic KPI math, so the monitor agent reasons over real rates rather than guessing."""


def _rate(num, den):
    return round(100 * num / den, 2) if den else None


def compute_kpis(rows):
    """rows: list of dicts with platform, followers, new_followers, posts, reach, engagements, link_clicks."""
    out = []
    for r in rows:
        out.append({
            **r,
            "engagement_rate": _rate(r.get("engagements", 0), r.get("reach", 0)),
            "click_through_rate": _rate(r.get("link_clicks", 0), r.get("reach", 0)),
            "follower_growth": _rate(r.get("new_followers", 0), max(r.get("followers", 0) - r.get("new_followers", 0), 0)),
            "reach_per_post": round(r["reach"] / r["posts"]) if r.get("posts") else None,
        })
    total_reach = sum(r.get("reach", 0) for r in rows)
    total_clicks = sum(r.get("link_clicks", 0) for r in rows)
    totals = {
        "reach": total_reach,
        "engagements": sum(r.get("engagements", 0) for r in rows),
        "link_clicks": total_clicks,
        "new_followers": sum(r.get("new_followers", 0) for r in rows),
        "click_through_rate": _rate(total_clicks, total_reach),
    }
    return out, totals


def kpi_table(kpis) -> str:
    def fmt(v, pct=False):
        return "n/a" if v is None else (f"{v}%" if pct else str(v))
    lines = []
    for k in kpis:
        lines.append(
            f"- {k['platform']}: followers {k.get('followers', 0)} (+{k.get('new_followers', 0)}, "
            f"growth {fmt(k['follower_growth'], True)}), posts {k.get('posts', 0)}, reach {k.get('reach', 0)} "
            f"({fmt(k['reach_per_post'])}/post), engagement rate {fmt(k['engagement_rate'], True)}, "
            f"link clicks {k.get('link_clicks', 0)} (CTR {fmt(k['click_through_rate'], True)})"
        )
    return "\n".join(lines)
