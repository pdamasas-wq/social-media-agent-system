"""Daily workflow (spec steps 1-9):
1 metrics -> 2 review publications -> 3 trends -> 4 competitors -> 5 recommendations -> 6 drafts
-> 7 publishing times -> 8 improvement opportunities -> 9 executive summary (dashboard + Slack).
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from celsium_agent import settings as cfg
from celsium_agent.agents import (
    AgentContext,
    BrandQualityController,
    CompetitorIntelligence,
    ContentStrategist,
    Copywriter,
    CreativeDirector,
    GrowthOptimizer,
    SeoHashtagSpecialist,
    SocialMediaAnalyst,
)
from celsium_agent.agents import publishing_manager as pm
from celsium_agent.db.models import ContentItem, Experiment, Feedback, Publication, Report, Trend
from celsium_agent.governance import protected
from celsium_agent.governance.approvals import request_approval
from celsium_agent.governance.brand_rules import check_copy
from celsium_agent.learning import experiments, instructions, mistakes, performance, predictions
from celsium_agent.llm import LLMClient
from celsium_agent.settings import Settings
from celsium_agent.workflows import competitors as comp
from celsium_agent.workflows.common import build_integrations, collect_all, jsonable, notify, slack_markdown
from celsium_agent.workflows.runner import WorkflowRecorder

log = logging.getLogger(__name__)


def run_daily(session: Session, settings: Settings, llm: LLMClient | None = None,
              integrations: dict[str, Any] | None = None, send_slack: bool = True) -> Report:
    integrations = integrations or build_integrations(settings)
    llm = llm or LLMClient(settings, session)
    instructions.seed(session)
    rec = WorkflowRecorder(session, "daily")
    ctx = AgentContext(session, llm, rec.run.id)
    today = date.today()
    state: dict[str, Any] = {"llm_available": llm.available, "llm_reason": llm.unavailable_reason()}
    if not llm.available:
        rec.note("llm", "skipped", f"LLM agents skipped: {llm.unavailable_reason()}")

    # 1. Metrics
    state["collect"] = rec.step("1_collect_metrics", lambda: collect_all(session, integrations),
                                lambda r: f"collected={list(r['collected'])} not_configured={len(r['not_configured'])} errors={len(r['errors'])}")

    # 2. Review previous publications
    def review() -> dict[str, Any]:
        posts = performance.classify(performance.load_posts(session, since=datetime.now(timezone.utc) - timedelta(days=90)))
        payload = {"posts": [p.as_dict() for p in posts][:120],
                   "dimension_analysis": performance.dimension_analysis(posts),
                   "best_and_worst": performance.best_and_worst(posts),
                   "recurring_mistakes": mistakes.recurring(session)}
        out = SocialMediaAnalyst(ctx).run(payload) if posts and llm.available else None
        return {"n_posts": len(posts), "payload": payload, "analysis": out.output.model_dump() if out and out.output else None,
                "analysis_status": out.status if out else ("no_data" if not posts else "llm_unavailable")}
    state["review"] = rec.step("2_review_publications", review, lambda r: f"posts={r['n_posts']} analysis={r['analysis_status']}")

    # 3. Trends
    def trends() -> dict[str, Any]:
        if not llm.available:
            return {"status": "llm_unavailable", "items": []}
        out = CompetitorIntelligence(ctx).research_trends(list(cfg.markets()["markets"].keys()))
        items = out.output.trends if out.output else []
        for t in items:
            session.add(Trend(title=t.title[:300], summary=t.summary, source_url=t.source_url,
                              relevance=t.relevance_for_celsium, markets=t.markets))
        return {"status": out.status, "items": [t.model_dump() for t in items], "error": out.error}
    state["trends"] = rec.step("3_industry_trends", trends, lambda r: f"{r['status']} items={len(r['items'])}")

    # 4. Competitors
    def competitors() -> dict[str, Any]:
        mon = comp.monitor(session, integrations)
        material = comp.recent_material(session)
        brief = None
        if llm.available and (material["events"] or material["snapshots"]):
            out = CompetitorIntelligence(ctx).run(material)
            brief = out.output.model_dump() if out.output else {"error": out.error}
        return {"monitor": mon, "events": material["events"], "brief": brief}
    state["competitors"] = rec.step("4_competitor_monitoring", competitors,
                                    lambda r: f"snapshots={r['monitor']['snapshots']} events={r['monitor']['events']} errors={len(r['monitor']['errors'])}")

    # 5-7. Recommendations, drafts, publishing times
    state["content"] = rec.step("5-7_content_drafts", lambda: _content(session, ctx, state, today),
                                lambda r: r["summary"])

    # 8. Improvement opportunities
    state["growth"] = rec.step("8_improvement_opportunities", lambda: _growth(session, ctx, llm),
                               lambda r: f"{r['status']} opportunities={len(r.get('opportunities', []))}")

    # 9. Executive summary
    md = _summary_markdown(session, state, today)
    data = {k: v for k, v in state.items() if k != "review"} | {"review": _slim_review(state.get("review"))}
    report = Report(kind="daily", period_start=today, period_end=today, workflow_run_id=rec.run.id, content_md=md,
                    data=jsonable(data))
    session.add(report)
    session.commit()
    if send_slack:
        rec.note("9_executive_summary", "ok", notify(integrations, _slack_text(md, settings, report.id)))
    else:
        rec.note("9_executive_summary", "ok", "stored (Slack disabled for this run)")
    rec.finish()
    return report


def _slim_review(review: dict[str, Any] | None) -> dict[str, Any] | None:
    if not review:
        return None
    return {"n_posts": review["n_posts"], "analysis": review["analysis"], "analysis_status": review["analysis_status"],
            "best_and_worst": review["payload"]["best_and_worst"], "dimension_analysis": review["payload"]["dimension_analysis"]}


def _content(session: Session, ctx: AgentContext, state: dict[str, Any], today: date) -> dict[str, Any]:
    if not ctx.llm.available:
        return {"summary": "skipped: LLM unavailable", "items": []}
    strat = cfg.strategy()
    recent_topics = [t for (t,) in session.execute(select(ContentItem.topic).where(
        ContentItem.created_at >= datetime.now(timezone.utc) - timedelta(days=21)))]
    running = [{"id": e.id, "platform": e.platform, "variable": e.variable, "variants": e.variants}
               for e in experiments.running(session)]
    plan_out = ContentStrategist(ctx).run({
        "date": today.isoformat(), "ideas_per_day": strat["ideas_per_day"], "pillar_weights": {k: v["weight"] for k, v in strat["pillars"].items()},
        "cadence_per_week": strat["cadence_per_week"], "platform_audiences": strat["platform_audiences"],
        "analysis": (state.get("review") or {}).get("analysis"), "trends": (state.get("trends") or {}).get("items", []),
        "competitor_brief": (state.get("competitors") or {}).get("brief"), "recent_topics_to_avoid": recent_topics[-40:],
        "running_experiments": running})
    if plan_out.status != "ok" or not plan_out.output.ideas:
        return {"summary": f"strategist {plan_out.status}: {plan_out.error or 'no ideas'}", "items": []}
    ideas = [i.model_dump() for i in plan_out.output.ideas]
    creative = CreativeDirector(ctx).run({"ideas": ideas})
    briefs = {b.idea_index: b.model_dump() for b in (creative.output.briefs if creative.output else [])}
    feedback = [{"kind": f.kind, "reasons": f.reason_codes, "note": f.note} for f in session.scalars(
        select(Feedback).where(Feedback.kind != "approved").order_by(Feedback.created_at.desc()).limit(15))]
    copy = Copywriter(ctx).run({"ideas": ideas, "visual_briefs": list(briefs.values()), "learned_feedback": feedback,
                                "recurring_mistakes": mistakes.recurring(session)})
    if copy.status != "ok":
        return {"summary": f"copywriter {copy.status}: {copy.error}", "items": []}
    seo = SeoHashtagSpecialist(ctx).run({"ideas": ideas, "captions": [d.caption for d in copy.output.drafts]})
    tags = {t.idea_index: t for t in (seo.output.items if seo.output else [])}

    versions = {o.agent: o.instruction_version for o in (plan_out, creative, copy, seo)}
    items: list[ContentItem] = []
    for d in copy.output.drafts:
        if d.idea_index >= len(ideas):
            continue
        idea = ideas[d.idea_index]
        brief = briefs.get(d.idea_index, {})
        tag = tags.get(d.idea_index)
        item = ContentItem(
            workflow_run_id=ctx.workflow_run_id, platform=idea["platform"], format=idea["format"], pillar=idea["pillar"],
            topic=idea["topic"][:200], audience=idea["audience"], market=idea["market"], language=idea["language"],
            hook=d.hook, hook_type=d.hook_type, cta=d.cta, cta_type=d.cta_type, title=d.title[:200], caption=d.caption,
            hashtags=tag.hashtags if tag else [], visual_brief={**brief, "keywords": tag.keywords if tag else []},
            alt_text=brief.get("alt_text", ""), experiment_id=idea.get("experiment_id"), variant=idea.get("variant"),
            link_url=pm.add_utm(strat["website_links"].get(d.link_key, ""), idea["platform"], idea["pillar"], today),
            agent_versions=versions)
        session.add(item)
        items.append(item)
    session.flush()

    duplicates = _duplicate_check(session, ctx, items)

    # Brand quality: deterministic rules first, then the LLM controller.
    checks = {it.id: check_copy(it.caption, it.platform, it.hashtags, it.title) for it in items}
    qc = BrandQualityController(ctx).run({"drafts": [
        {"idea_index": n, "platform": it.platform, "title": it.title, "caption": it.caption, "hashtags": it.hashtags,
         "visual_brief": it.visual_brief, "deterministic_issues": checks[it.id].as_dicts(),
         "deterministic_blocking": not checks[it.id].passed} for n, it in enumerate(items)]})
    reviews = {r.idea_index: r for r in (qc.output.reviews if qc.output else [])}
    submitted = rejected = 0
    for n, it in enumerate(items):
        chk = checks[it.id]
        review = reviews.get(n)
        if review and review.verdict == "revise" and review.suggested_caption:
            alt = check_copy(review.suggested_caption, it.platform, it.hashtags, it.title)
            if alt.passed and alt.score >= chk.score:
                it.caption, chk = review.suggested_caption, alt
                it.agent_versions = {**it.agent_versions, "qc_revised": True}
        issues = chk.as_dicts() + [{"code": "qc_review", "severity": "warn", "message": m, "excerpt": ""}
                                   for m in (review.issues if review else [])]
        if duplicates.get(it.id):
            score, label = duplicates[it.id]
            issues.append({"code": "near_duplicate", "severity": "warn",
                           "message": f"Similar to an earlier post (cosine {score:.2f}) — check it adds something new", "excerpt": label})
        it.brand_issues = issues
        it.brand_score = round((chk.score + review.score) / 2, 1) if review else chk.score
        it.agent_versions = {**it.agent_versions, "brand_quality_controller": qc.instruction_version}
        if not chk.passed or (review and review.verdict == "reject"):
            it.status = "rejected"
            rejected += 1
            continue
        it.predicted_engagement_rate, it.prediction_basis = predictions.predict(session, it.platform, it.format, it.pillar)
        it.recommended_time, it.timing_basis = pm.recommend_time(session, it.platform, it.market)
        pm.submit_for_approval(session, it)
        submitted += 1
    session.flush()
    dup_note = f" near_duplicates={sum(1 for v in duplicates.values() if v)}" if duplicates is not None else ""
    return {"summary": f"ideas={len(ideas)} drafts={len(items)} awaiting_approval={submitted} blocked_by_brand_qc={rejected}{dup_note}",
            "items": [{"id": it.id, "platform": it.platform, "topic": it.topic, "status": it.status,
                       "brand_score": it.brand_score, "recommended_time": it.recommended_time, "timing_basis": it.timing_basis}
                      for it in items],
            "plan_notes": plan_out.output.notes}


def _duplicate_check(session: Session, ctx: AgentContext, items: list[ContentItem]) -> dict[int, Any]:
    """Multilingual near-duplicate check (optional open-source model, see docs/HF_EVALUATION.md)."""
    from celsium_agent.integrations import huggingface as hf
    if not hf.available():
        return {}
    since = datetime.now(timezone.utc) - timedelta(days=180)
    history = [(p.caption, f"{p.platform} {p.published_at:%Y-%m-%d} {p.permalink}") for p in
               session.scalars(select(Publication).where(Publication.published_at >= since)) if p.caption]
    history += [(c.caption, f"draft #{c.id} ({c.status})") for c in session.scalars(
        select(ContentItem).where(ContentItem.created_at >= since, ContentItem.id.not_in([i.id for i in items])))
        if c.caption]
    try:
        embedder = hf.HuggingFace(ctx.llm.settings).embed
        found = hf.near_duplicates(embedder, [i.caption for i in items], history[-500:])
    except Exception as exc:  # model unavailable must not block drafting
        log.warning("duplicate check skipped: %s", exc)
        return {}
    return {it.id: f for it, f in zip(items, found, strict=True)}


def _growth(session: Session, ctx: AgentContext, llm: LLMClient) -> dict[str, Any]:
    posts = performance.load_posts(session, since=datetime.now(timezone.utc) - timedelta(days=90))
    for exp in experiments.running(session):
        experiments.evaluate(session, exp)
    payload = {
        "dimension_analysis": performance.dimension_analysis(posts),
        "predicted_vs_actual": predictions.predicted_vs_actual(session),
        "experiments": [{"id": e.id, "name": e.name, "status": e.status, "result": e.result}
                        for e in session.scalars(select(Experiment).order_by(Experiment.created_at.desc()).limit(20))],
        "recurring_mistakes": mistakes.recurring(session),
        "reviewer_edit_patterns": mistakes.edit_patterns(session),
        "approval_stats": mistakes.approval_stats(session),
        "n_posts_with_metrics": len(posts),
    }
    if not llm.available:
        return {"status": "llm_unavailable", **payload}
    out = GrowthOptimizer(ctx).run(payload)
    if out.status != "ok":
        return {"status": out.status, "error": out.error}
    plan = out.output
    existing = {e.name for e in session.scalars(select(Experiment).where(Experiment.status.in_(["proposed", "approved", "running"])))}
    created_exps = []
    for e in plan.experiments[:3]:
        if e.name in existing:
            continue
        exp = experiments.propose(session, e.name, e.hypothesis, e.platform, e.variable, {"A": e.variant_a, "B": e.variant_b})
        created_exps.append(exp.id)
    candidates = []
    for p in plan.instruction_proposals[:3]:
        current = instructions.active(session, p.agent)
        cand = instructions.propose(session, p.agent, f"{current.content.rstrip()}\n\n## Learned rule\n{p.text_to_add.strip()}\n",
                                    rationale=p.problem, created_by="growth_optimizer")
        candidates.append({"agent": p.agent, "version": cand.version, "status": cand.status})
    for sc in plan.strategy_changes[:2]:
        request_approval(session, "strategy_change", "strategy", None, f"Strategy change: {sc.change[:200]}",
                         {"change": sc.change, "evidence": sc.evidence}, requested_by="growth_optimizer")
    return {"status": "ok", "opportunities": [o.model_dump() for o in plan.opportunities],
            "experiments_proposed": created_exps, "instruction_candidates": candidates,
            "strategy_changes_requested": len(plan.strategy_changes[:2])}


def _summary_markdown(session: Session, state: dict[str, Any], today: date) -> str:
    lines = [f"# CELSIUM daily executive summary — {today.isoformat()}", ""]
    warnings = protected.check(session)
    if warnings:
        lines += ["**Governance warnings**", *[f"- {w}" for w in warnings], ""]
    if not state["llm_available"]:
        lines += [f"**Agents not run:** {state['llm_reason']}. Only data collection and monitoring ran.", ""]
    c = state.get("collect") or {}
    lines += ["## 1. Metrics collected"]
    lines += [f"- {k}: {v}" for k, v in (c.get("collected") or {}).items()] or ["- No platform data collected."]
    lines += [f"- Not configured: {x}" for x in c.get("not_configured", [])]
    lines += [f"- Error: {x}" for x in c.get("errors", [])]
    r = state.get("review") or {}
    lines += ["", "## 2. Previous publications", f"- Posts with metrics (90 days): {r.get('n_posts', 0)}"]
    bw = (r.get("payload") or {}).get("best_and_worst") or {}
    for p in bw.get("best", [])[:3]:
        lines.append(f"- Best: {p['platform']} {p['format']} ER {p['engagement_rate']:.2%} — {p['permalink']}")
    for p in bw.get("worst", [])[:3]:
        lines.append(f"- Weakest: {p['platform']} {p['format']} ER {p['engagement_rate']:.2%} — {p['permalink']}")
    an = r.get("analysis")
    if an:
        lines += [f"- {f['statement']} _(evidence: {f['evidence']}; {f['confidence']})_" for f in an["findings"][:5]]
        lines += [f"- Data gap: {g}" for g in an["data_gaps"][:3]]
    t = state.get("trends") or {}
    lines += ["", "## 3. Industry trends"]
    lines += [f"- [{i['title']}]({i['source_url']}) — {i['relevance_for_celsium']}" for i in t.get("items", [])[:5]] \
        or [f"- None reported ({t.get('status', 'not run')})."]
    cp = state.get("competitors") or {}
    lines += ["", "## 4. Competitors"]
    mon = cp.get("monitor") or {}
    lines.append(f"- Snapshots: {mon.get('snapshots', 0)}, changes detected: {mon.get('events', 0)}")
    lines += [f"- {e['competitor']}: {e['summary'][:200]}" for e in (cp.get("events") or [])[:5]]
    lines += [f"- Skipped: {s}" for s in mon.get("skipped", [])]
    lines += [f"- Fetch error: {s}" for s in mon.get("errors", [])[:5]]
    brief = cp.get("brief") or {}
    lines += [f"- {d['competitor']}: {d['development']} → {d['implication_for_celsium']} ([source]({d['source_url']}))"
              for d in brief.get("developments", [])[:5]]
    ct = state.get("content") or {}
    lines += ["", "## 5–7. Content recommendations, drafts and timing", f"- {ct.get('summary', 'not run')}"]
    for it in ct.get("items", []):
        when = it["recommended_time"].strftime("%a %d %b %H:%M UTC") if it.get("recommended_time") else "—"
        lines.append(f"- #{it['id']} {it['platform']}: {it['topic']} — {it['status']}, brand {it['brand_score']}, {when} ({it['timing_basis']})")
    g = state.get("growth") or {}
    lines += ["", "## 8. Improvement opportunities"]
    lines += [f"- **{o['title']}** — {o['expected_effect']} (evidence: {o['evidence']}; effort {o['effort']})"
              for o in g.get("opportunities", [])[:5]] or [f"- None ({g.get('status', 'not run')})."]
    if g.get("experiments_proposed"):
        lines.append(f"- A/B tests proposed for approval: {g['experiments_proposed']}")
    if g.get("instruction_candidates"):
        lines.append(f"- Instruction candidates (validated weekly, then need approval): {g['instruction_candidates']}")
    lines += ["", "_All figures come from connected platform APIs or stored history; missing data is reported, never estimated._"]
    return "\n".join(lines)


def _slack_text(md: str, settings: Settings, report_id: int) -> str:
    return slack_markdown(md) + f"\n\nFull report: {settings.dashboard_base_url}/reports/{report_id}"
