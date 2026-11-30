"""Management dashboard (FastAPI + Jinja2, server-rendered).

Security: HTTP Basic auth (DASHBOARD_USER/DASHBOARD_PASSWORD) on every page except /healthz;
double-submit CSRF token on every POST; the authenticated user name is recorded as the decider of
approvals. Publishing from the dashboard still goes through the approval gate in code.
"""
from __future__ import annotations

import html
import re
import secrets
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from celsium_agent import settings as cfg
from celsium_agent.db.models import (
    AgentInstruction,
    AgentRun,
    Approval,
    CompetitorEvent,
    CompetitorSnapshot,
    ContentItem,
    Experiment,
    Lead,
    LLMUsage,
    Report,
    WorkflowRun,
)
from celsium_agent.db.session import session_factory
from celsium_agent.governance import approvals as appr
from celsium_agent.governance import protected
from celsium_agent.integrations.base import IntegrationError, NotSupported
from celsium_agent.learning import instructions, mistakes, performance, predictions
from celsium_agent.settings import get_settings, secret
from celsium_agent.workflows.common import build_integrations, latest_status

app = FastAPI(title="CELSIUM Growth Agent", docs_url=None, redoc_url=None)
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
security = HTTPBasic()
REASON_CODES = ["off_brand_tone", "factual_error", "unverified_claim", "weak_hook", "wrong_audience", "wrong_platform_fit",
                "visual_mismatch", "too_long", "too_salesy", "generic_ai_copy", "language_quality", "timing", "other"]


def get_db():
    s = session_factory()()
    try:
        yield s
    finally:
        s.close()


def current_user(creds: HTTPBasicCredentials = Depends(security)) -> str:
    st = get_settings()
    ok_user = secrets.compare_digest(creds.username.encode(), st.dashboard_user.encode())
    ok_pass = secrets.compare_digest(creds.password.encode(), (secret(st.dashboard_password) or "").encode())
    if not (ok_user and ok_pass):
        raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate": "Basic"})
    return creds.username


def csrf_token(request: Request) -> str:
    return request.cookies.get("csrf") or secrets.token_urlsafe(24)


def verify_csrf(request: Request, token: str) -> None:
    cookie = request.cookies.get("csrf")
    if not cookie or not secrets.compare_digest(cookie, token):
        raise HTTPException(403, "CSRF token mismatch — reload the page and try again")


def render(request: Request, name: str, **ctx: Any) -> HTMLResponse:
    token = csrf_token(request)
    resp = templates.TemplateResponse(request, name, {"csrf": token, "now": datetime.now(timezone.utc), **ctx})
    resp.set_cookie("csrf", token, httponly=True, samesite="strict")
    return resp


def md_to_html(md: str) -> Markup:
    """Minimal, escaping markdown renderer for our own reports (headings, lists, tables, bold, italics, links)."""
    out, in_list, table = [], False, []

    def inline(t: str) -> str:
        t = html.escape(t)
        t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" rel="noopener" target="_blank">\1</a>', t)
        t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
        t = re.sub(r"(?<![\w*])_(.+?)_(?!\w)", r"<em>\1</em>", t)
        return t

    def flush_table() -> None:
        if table:
            rows = [r for r in table if not re.match(r"^\|[\s|:-]+\|$", r)]
            cells = [[inline(c.strip()) for c in r.strip("|").split("|")] for r in rows]
            head = "".join(f"<th>{c}</th>" for c in cells[0])
            body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in cells[1:])
            out.append(f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')
            table.clear()

    for line in md.splitlines():
        if line.startswith("|"):
            table.append(line)
            continue
        flush_table()
        if line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{inline(line[2:])}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        m = re.match(r"^(#{1,3})\s+(.*)", line)
        if m:
            lvl = len(m.group(1)) + 1
            out.append(f"<h{lvl}>{inline(m.group(2))}</h{lvl}>")
        elif line.strip():
            out.append(f"<p>{inline(line)}</p>")
    flush_table()
    if in_list:
        out.append("</ul>")
    return Markup("\n".join(out))


templates.env.filters["md"] = md_to_html
templates.env.filters["pct"] = lambda v: "—" if v is None else f"{v:.2%}"
templates.env.filters["dt"] = lambda v: "—" if not v else (v.strftime("%Y-%m-%d %H:%M") if hasattr(v, "strftime") else str(v))


# ------------------------------------------------------------------------------------------ pages
@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def overview(request: Request, user: str = Depends(current_user), db: Session = Depends(get_db)):
    month = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    since30 = datetime.now(timezone.utc) - timedelta(days=30)
    posts = performance.load_posts(db, since=since30)
    status = latest_status(db)
    tiles = {
        "Awaiting approval": db.scalar(select(func.count()).select_from(Approval).where(Approval.status == "pending")),
        "Drafts (7 days)": db.scalar(select(func.count()).select_from(ContentItem)
                                     .where(ContentItem.created_at >= datetime.now(timezone.utc) - timedelta(days=7))),
        "Posts with metrics (30 days)": len(posts),
        "Integrations OK": f"{sum(1 for r in status.values() if r.status == 'ok')} / {len(status)}" if status else "not checked",
        "Qualified leads (30 days)": db.scalar(select(func.count()).select_from(Lead).where(Lead.qualified, Lead.received_at >= since30)),
        "Claude spend this month": f"${db.scalar(select(func.coalesce(func.sum(LLMUsage.cost_usd), 0.0)).where(LLMUsage.created_at >= month)):.2f}",
    }
    return render(request, "overview.html", user=user, tiles=tiles, status=status,
                  engagement=performance.engagement_summary(posts), warnings=protected.check(db),
                  daily=db.scalar(select(Report).where(Report.kind == "daily").order_by(Report.created_at.desc())),
                  weekly=db.scalar(select(Report).where(Report.kind == "weekly").order_by(Report.created_at.desc())),
                  runs=list(db.scalars(select(WorkflowRun).order_by(WorkflowRun.started_at.desc()).limit(8))))


@app.get("/approvals", response_class=HTMLResponse)
def approvals_page(request: Request, user: str = Depends(current_user), db: Session = Depends(get_db)):
    pending = appr.pending(db)
    items = {a.subject_id: db.get(ContentItem, a.subject_id) for a in pending if a.subject_type == "content_item"}
    decided = list(db.scalars(select(Approval).where(Approval.status != "pending").order_by(Approval.decided_at.desc()).limit(25)))
    return render(request, "approvals.html", user=user, pending=pending, items=items, decided=decided, reasons=REASON_CODES)


@app.post("/approvals/{approval_id}")
def decide(request: Request, approval_id: int, action: str = Form(...), csrf: str = Form(...), note: str = Form(""),
           reasons: list[str] = Form(default=[]), edited_caption: str | None = Form(None),
           user: str = Depends(current_user), db: Session = Depends(get_db)):
    verify_csrf(request, csrf)
    try:
        appr.decide(db, approval_id, action == "approve", user, note=note, reason_codes=reasons,
                    edited_caption=edited_caption if action == "approve" else None)
        db.commit()
    except (ValueError, LookupError, PermissionError) as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    return RedirectResponse("/approvals", status_code=303)


@app.get("/content", response_class=HTMLResponse)
def content_list(request: Request, status: str = "", user: str = Depends(current_user), db: Session = Depends(get_db)):
    q = select(ContentItem).order_by(ContentItem.created_at.desc()).limit(100)
    if status:
        q = q.where(ContentItem.status == status)
    return render(request, "content.html", user=user, items=list(db.scalars(q)), status=status)


@app.get("/content/{item_id}", response_class=HTMLResponse)
def content_detail(request: Request, item_id: int, user: str = Depends(current_user), db: Session = Depends(get_db)):
    item = db.get(ContentItem, item_id)
    if item is None:
        raise HTTPException(404)
    approvals = list(db.scalars(select(Approval).where(Approval.subject_type == "content_item", Approval.subject_id == item_id)))
    return render(request, "content_detail.html", user=user, item=item, approvals=approvals, message=request.query_params.get("msg"))


@app.post("/content/{item_id}/publish")
def publish(request: Request, item_id: int, csrf: str = Form(...), user: str = Depends(current_user),
            db: Session = Depends(get_db)):
    from celsium_agent.agents import publishing_manager as pm
    verify_csrf(request, csrf)
    item = db.get(ContentItem, item_id)
    if item is None:
        raise HTTPException(404)
    try:
        result = pm.publish(db, item, build_integrations(get_settings()))
        db.commit()
        msg = "Published" if not isinstance(result, dict) else f"{result['status']}: copy the hand-off below"
    except PermissionError as exc:
        db.rollback()
        msg = f"Blocked: {exc}"
    except (IntegrationError, NotSupported) as exc:
        db.commit()  # keeps status=failed
        msg = f"Publishing failed: {exc}"
    return RedirectResponse(f"/content/{item_id}?msg={msg[:300]}", status_code=303)


@app.get("/performance", response_class=HTMLResponse)
def performance_page(request: Request, days: int = 30, user: str = Depends(current_user), db: Session = Depends(get_db)):
    posts = performance.load_posts(db, since=datetime.now(timezone.utc) - timedelta(days=days))
    today = datetime.now(timezone.utc).date()
    return render(request, "performance.html", user=user, days=days, engagement=performance.engagement_summary(posts),
                  accounts=performance.account_summary(db, today - timedelta(days=days), today),
                  bw=performance.best_and_worst(posts), dims=performance.dimension_analysis(posts),
                  pva=predictions.predicted_vs_actual(db), traffic=performance.traffic_and_leads(db, today - timedelta(days=days), today),
                  mistakes=mistakes.recurring(db), approvals=mistakes.approval_stats(db))


@app.get("/competitors", response_class=HTMLResponse)
def competitors_page(request: Request, user: str = Depends(current_user), db: Session = Depends(get_db)):
    latest: dict[str, CompetitorSnapshot] = {}
    for s in db.scalars(select(CompetitorSnapshot).order_by(CompetitorSnapshot.captured_at)):
        latest[f"{s.competitor}|{s.url}"] = s
    events = list(db.scalars(select(CompetitorEvent).order_by(CompetitorEvent.detected_at.desc()).limit(50)))
    return render(request, "competitors.html", user=user, snapshots=sorted(latest.values(), key=lambda s: s.competitor),
                  events=events, config=cfg.competitors()["competitors"])


@app.get("/experiments", response_class=HTMLResponse)
def experiments_page(request: Request, user: str = Depends(current_user), db: Session = Depends(get_db)):
    return render(request, "experiments.html", user=user,
                  experiments=list(db.scalars(select(Experiment).order_by(Experiment.created_at.desc()))))


@app.get("/instructions", response_class=HTMLResponse)
def instructions_page(request: Request, agent: str = "", user: str = Depends(current_user), db: Session = Depends(get_db)):
    agents = sorted({a for (a,) in db.execute(select(AgentInstruction.agent).distinct())})
    agent = agent or (agents[0] if agents else "")
    hist = instructions.history(db, agent) if agent else []
    runs = list(db.scalars(select(AgentRun).where(AgentRun.agent == agent).order_by(AgentRun.created_at.desc()).limit(10)))
    return render(request, "instructions.html", user=user, agents=agents, agent=agent, history=hist, runs=runs)


@app.post("/instructions/{agent}/rollback")
def rollback(request: Request, agent: str, version: int = Form(...), reason: str = Form(...), csrf: str = Form(...),
             user: str = Depends(current_user), db: Session = Depends(get_db)):
    verify_csrf(request, csrf)
    try:
        instructions.rollback(db, agent, version, user, reason)
        db.commit()
    except (ValueError, LookupError) as exc:
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    return RedirectResponse(f"/instructions?agent={agent}", status_code=303)


@app.get("/reports", response_class=HTMLResponse)
def reports(request: Request, user: str = Depends(current_user), db: Session = Depends(get_db)):
    return render(request, "reports.html", user=user,
                  reports=list(db.scalars(select(Report).order_by(Report.created_at.desc()).limit(60))))


@app.get("/reports/{report_id}", response_class=HTMLResponse)
def report_detail(request: Request, report_id: int, user: str = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(Report, report_id)
    if r is None:
        raise HTTPException(404)
    run = db.get(WorkflowRun, r.workflow_run_id) if r.workflow_run_id else None
    return render(request, "report_detail.html", user=user, report=r, run=run)


_running: dict[str, bool] = {}


@app.post("/run/{kind}")
def trigger(request: Request, kind: str, csrf: str = Form(...), user: str = Depends(current_user)):
    verify_csrf(request, csrf)
    if kind not in ("daily", "weekly", "integrations", "competitors"):
        raise HTTPException(404)
    if _running.get(kind):
        raise HTTPException(409, f"{kind} is already running")

    def job() -> None:
        from celsium_agent.workflows import common, competitors, daily, weekly
        _running[kind] = True
        s = session_factory()()
        try:
            st = get_settings()
            if kind == "daily":
                daily.run_daily(s, st)
            elif kind == "weekly":
                weekly.run_weekly(s, st)
            elif kind == "integrations":
                common.check_and_store(s, common.build_integrations(st))
            else:
                competitors.monitor(s, common.build_integrations(st))
            s.commit()
        finally:
            s.close()
            _running[kind] = False

    threading.Thread(target=job, daemon=True, name=f"run-{kind}").start()
    return RedirectResponse("/?started=" + kind, status_code=303)
