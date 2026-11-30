"""Weekly management report: KPIs (week vs previous week), best/worst posts, competitor developments,
experiments, next week's plan, strategy recommendations. Also validates pending instruction candidates."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from celsium_agent import settings as cfg
from celsium_agent.agents import AgentContext, ContentStrategist, PerformanceAnalyst
from celsium_agent.agents.evaluation import make_evaluator
from celsium_agent.db.models import AgentInstruction, Approval, CompetitorEvent, Experiment, Report, Trend
from celsium_agent.learning import experiments, instructions, mistakes, performance, predictions
from celsium_agent.llm import LLMClient
from celsium_agent.settings import Settings
from celsium_agent.workflows.common import build_integrations, jsonable, latest_status, notify, slack_markdown
from celsium_agent.workflows.runner import WorkflowRecorder

MAX_VALIDATIONS_PER_WEEK = 2


def _dt(d: date) -> datetime:
    return datetime.combine(d, datetime.min.time(), tzinfo=timezone.utc)


def kpis(session: Session, start: date, end: date) -> dict[str, Any]:
    posts = performance.load_posts(session, since=_dt(start), until=_dt(end + timedelta(days=1)))
    return {"accounts": performance.account_summary(session, start, end),
            "engagement": performance.engagement_summary(posts),
            "traffic_and_leads": performance.traffic_and_leads(session, start, end),
            "best_and_worst": performance.best_and_worst(posts), "n_posts": len(posts)}


def run_weekly(session: Session, settings: Settings, llm: LLMClient | None = None,
               integrations: dict[str, Any] | None = None, send_slack: bool = True, end: date | None = None) -> Report:
    integrations = integrations or build_integrations(settings)
    llm = llm or LLMClient(settings, session)
    instructions.seed(session)
    rec = WorkflowRecorder(session, "weekly")
    ctx = AgentContext(session, llm, rec.run.id)
    end = end or date.today() - timedelta(days=1)
    start = end - timedelta(days=6)
    prev_start, prev_end = start - timedelta(days=7), start - timedelta(days=1)
    st: dict[str, Any] = {"period": [start.isoformat(), end.isoformat()]}

    st["this_week"] = rec.step("kpis_this_week", lambda: kpis(session, start, end), lambda r: f"posts={r['n_posts']}")
    st["prev_week"] = rec.step("kpis_previous_week", lambda: kpis(session, prev_start, prev_end), lambda r: f"posts={r['n_posts']}")
    st["prediction_accuracy"] = rec.step("predicted_vs_actual", lambda: predictions.predicted_vs_actual(session),
                                         lambda r: f"n={r['n']}")

    def exps() -> dict[str, Any]:
        for e in experiments.running(session):
            experiments.evaluate(session, e)
        rows = list(session.scalars(select(Experiment).order_by(Experiment.created_at.desc()).limit(15)))
        return {"experiments": [{"id": e.id, "name": e.name, "platform": e.platform, "variable": e.variable,
                                 "status": e.status, "result": e.result} for e in rows]}
    st["experiments"] = rec.step("experiments", exps, lambda r: f"n={len(r['experiments'])}")

    def comp() -> dict[str, Any]:
        evs = session.scalars(select(CompetitorEvent).where(CompetitorEvent.detected_at >= _dt(start))
                              .order_by(CompetitorEvent.detected_at.desc()).limit(25))
        trends = session.scalars(select(Trend).where(Trend.collected_at >= _dt(start)).limit(10))
        return {"events": [{"competitor": e.competitor, "summary": e.summary, "url": e.url} for e in evs],
                "trends": [{"title": t.title, "url": t.source_url} for t in trends]}
    st["competitors"] = rec.step("competitor_developments", comp, lambda r: f"events={len(r['events'])}")

    def narrative() -> dict[str, Any]:
        gaps = [f"{name}: {row.status} ({', '.join(row.missing)})" for name, row in latest_status(session).items()
                if row.status != "ok"]
        payload = {"period": st["period"], "this_week": st["this_week"], "previous_week": st["prev_week"],
                   "prediction_accuracy": st["prediction_accuracy"], "data_gaps": gaps,
                   "approval_stats": mistakes.approval_stats(session, 7)}
        if not llm.available:
            return {"status": "llm_unavailable", "data_gaps": gaps}
        out = PerformanceAnalyst(ctx).run(payload)
        return {"status": out.status, **(out.output.model_dump() if out.output else {"error": out.error})}
    st["narrative"] = rec.step("performance_narrative", narrative, lambda r: r["status"])

    def plan() -> dict[str, Any]:
        if not llm.available:
            return {"status": "llm_unavailable", "ideas": []}
        strat = cfg.strategy()
        n = sum(strat["cadence_per_week"].values())
        out = ContentStrategist(ctx).run({"mode": "weekly_plan", "week_starting": (end + timedelta(days=1)).isoformat(),
                                          "ideas_per_day": max(1, n // 2), "cadence_per_week": strat["cadence_per_week"],
                                          "pillar_weights": {k: v["weight"] for k, v in strat["pillars"].items()},
                                          "kpis": st["this_week"], "competitors": st["competitors"],
                                          "running_experiments": [{"id": e.id, "platform": e.platform, "variable": e.variable}
                                                                  for e in experiments.running(session)]})
        return {"status": out.status, "ideas": [i.model_dump() for i in out.output.ideas] if out.output else [],
                "notes": out.output.notes if out.output else out.error}
    st["next_week_plan"] = rec.step("next_week_plan", plan, lambda r: f"{r['status']} ideas={len(r['ideas'])}")

    def validate_candidates() -> dict[str, Any]:
        done = []
        cands = list(session.scalars(select(AgentInstruction).where(AgentInstruction.status == "candidate")
                                     .order_by(AgentInstruction.created_at).limit(MAX_VALIDATIONS_PER_WEEK)))
        if cands and not llm.available:
            return {"status": "llm_unavailable", "pending": len(cands)}
        for c in cands:
            res = instructions.validate(session, c, make_evaluator(ctx, c.agent))
            done.append({"agent": c.agent, "version": c.version, "passed": res["passed"]})
        return {"status": "ok", "validated": done}
    st["instruction_validation"] = rec.step("validate_instruction_candidates", validate_candidates, lambda r: str(r))

    st["pending_approvals"] = [{"id": a.id, "kind": a.kind, "title": a.title} for a in
                               session.scalars(select(Approval).where(Approval.status == "pending").order_by(Approval.requested_at))]
    md = weekly_markdown(st)
    report = Report(kind="weekly", period_start=start, period_end=end, workflow_run_id=rec.run.id, content_md=md, data=jsonable(st))
    session.add(report)
    session.commit()
    if send_slack:
        rec.note("notify", "ok", notify(integrations, slack_markdown(md) + f"\n\nFull report: {settings.dashboard_base_url}/reports/{report.id}"))
    rec.finish()
    return report


def _fmt(v: Any, pct: bool = False) -> str:
    if v is None:
        return "no data"
    return f"{v:.2%}" if pct else f"{v:,}"


def _delta(a: Any, b: Any) -> str:
    if a is None or b is None or b == 0:
        return ""
    return f" ({(a - b) / b:+.0%} vs prev.)"


def weekly_markdown(st: dict[str, Any]) -> str:
    tw, pw = st.get("this_week") or {}, st.get("prev_week") or {}
    lines = [f"# CELSIUM weekly management report — {st['period'][0]} to {st['period'][1]}", ""]
    nar = st.get("narrative") or {}
    if nar.get("headline"):
        lines += [f"**{nar['headline']}**", ""]
    lines += ["## Followers, reach and impressions", "| Platform | Followers | Growth | Reach | Impressions |", "|---|---|---|---|---|"]
    accts = tw.get("accounts", {})
    for p, a in sorted(accts.items()):
        prev = pw.get("accounts", {}).get(p, {})
        lines.append(f"| {p} | {_fmt(a['followers_end'])} | {_fmt(a['follower_growth'])} | {_fmt(a['reach'])}{_delta(a['reach'], prev.get('reach'))} "
                     f"| {_fmt(a['impressions'])}{_delta(a['impressions'], prev.get('impressions'))} |")
    if not accts:
        lines.append("| — | no account data collected | | | |")
    lines += ["", "## Engagement rate", "| Platform | Posts | Engagements | Engagement rate |", "|---|---|---|---|"]
    for p, e in sorted((tw.get("engagement") or {}).items()):
        prev = (pw.get("engagement") or {}).get(p, {})
        lines.append(f"| {p} | {e['posts']} | {e['engagements']:,} | {_fmt(e['engagement_rate'], True)}"
                     f"{_delta(e['engagement_rate'], prev.get('engagement_rate'))} |")
    if not tw.get("engagement"):
        lines.append("| — | 0 | — | no data |")
    tl = tw.get("traffic_and_leads") or {}
    lines += ["", "## Website traffic and leads",
              f"- Sessions from social: {_fmt(tl.get('website_sessions_social'))} (all channels: {_fmt(tl.get('website_sessions_total'))})",
              f"- Conversions (GA4 key events) from social: {_fmt(tl.get('website_conversions_social'))}",
              f"- Leads: {tl.get('leads_total', 0)} total, {tl.get('leads_qualified', 0)} qualified — by platform {tl.get('leads_by_platform', {})}"]
    bw = tw.get("best_and_worst") or {}
    lines += ["", "## Best-performing publications"]
    lines += [f"- {p['platform']} {p['format']} — ER {p['engagement_rate']:.2%}, reach {_fmt(p['reach'])} — {p['permalink']}" for p in bw.get("best", [])] or ["- Not enough data."]
    lines += ["", "## Worst-performing publications"]
    lines += [f"- {p['platform']} {p['format']} — ER {p['engagement_rate']:.2%}, reach {_fmt(p['reach'])} — {p['permalink']}" for p in bw.get("worst", [])] or ["- Not enough data."]
    pa = st.get("prediction_accuracy") or {}
    lines += ["", "## Predicted vs actual", f"- {pa.get('n', 0)} settled posts; MAE {_fmt(pa.get('mae'), True) if pa.get('mae') is not None else 'n/a'}, "
              f"bias {_fmt(pa.get('bias'), True) if pa.get('bias') is not None else 'n/a'}"]
    comp = st.get("competitors") or {}
    lines += ["", "## Competitor developments"]
    lines += [f"- {e['competitor']}: {e['summary'][:220]}" for e in comp.get("events", [])[:10]] or ["- No changes detected this week."]
    lines += [f"- Trend: [{t['title']}]({t['url']})" for t in comp.get("trends", [])[:5]]
    lines += ["", "## Experiments"]
    lines += [f"- #{e['id']} {e['name']} ({e['platform']}, {e['variable']}) — {e['status']}"
              + (f": {e['result'].get('conclusion')} (p={e['result'].get('p_value')})" if e['result'].get('conclusion') else "")
              for e in (st.get("experiments") or {}).get("experiments", [])] or ["- None yet."]
    lines += ["", "## Next week's content plan"]
    plan = st.get("next_week_plan") or {}
    lines += [f"- {i['platform']} / {i['format']} / {i['pillar']}: {i['topic']} ({i['market']})" for i in plan.get("ideas", [])] \
        or [f"- Not generated ({plan.get('status')})."]
    lines += ["", "## Recommended strategy improvements"]
    lines += [f"- {c}" for c in nar.get("kpi_commentary", [])[:6]]
    lines += [f"- Anomaly: {a}" for a in nar.get("anomalies", [])[:4]]
    lines += [f"- Data gap: {g}" for g in nar.get("data_gaps", [])[:10]]
    iv = st.get("instruction_validation") or {}
    if iv.get("validated"):
        lines.append(f"- Instruction candidates validated: {iv['validated']}")
    pend = st.get("pending_approvals", [])
    lines += ["", f"## Awaiting human approval ({len(pend)})"] + [f"- #{a['id']} [{a['kind']}] {a['title']}" for a in pend[:15]]
    lines += ["", "_All figures come from connected platform APIs or stored history; missing data is reported as 'no data', never estimated._"]
    return "\n".join(lines)
