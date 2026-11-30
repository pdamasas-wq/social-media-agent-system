"""`celsium` command-line interface."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from celsium_agent.logging_setup import setup_logging
from celsium_agent.settings import ROOT, get_settings


def _session():
    from celsium_agent.db.session import session_factory
    return session_factory()()


def cmd_init_db(args) -> int:
    from alembic import command
    from alembic.config import Config

    from celsium_agent.learning import instructions
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    with _session() as s:
        created = instructions.seed(s)
        s.commit()
    print(f"Database migrated. Seeded instructions for: {created or 'none (already present)'}")
    return 0


def cmd_integrations(args) -> int:
    from celsium_agent.workflows.common import build_integrations, check_and_store
    settings = get_settings()
    with _session() as s:
        rows = check_and_store(s, build_integrations(settings))
        s.commit()
    width = max(len(r.integration) for r in rows)
    for r in rows:
        miss = f"  missing: {', '.join(r.missing)}" if r.missing else ""
        print(f"{r.integration:<{width}}  {r.status:<20} {r.detail}{miss}")
    return 0


def cmd_collect(args) -> int:
    from celsium_agent.workflows.common import build_integrations, collect_all
    with _session() as s:
        out = collect_all(s, build_integrations(get_settings()), days=args.days)
        s.commit()
    print(json.dumps(out, indent=1, default=str))
    return 0


def cmd_competitors(args) -> int:
    from celsium_agent.workflows import competitors
    from celsium_agent.workflows.common import build_integrations
    with _session() as s:
        out = competitors.monitor(s, build_integrations(get_settings()))
        s.commit()
    print(json.dumps(out, indent=1, default=str))
    return 0


def cmd_daily(args) -> int:
    from celsium_agent.workflows.daily import run_daily
    with _session() as s:
        report = run_daily(s, get_settings(), send_slack=not args.no_slack)
        print(report.content_md)
    return 0


def cmd_weekly(args) -> int:
    from celsium_agent.workflows.weekly import run_weekly
    with _session() as s:
        report = run_weekly(s, get_settings(), send_slack=not args.no_slack)
        print(report.content_md)
    return 0


def cmd_approvals(args) -> int:
    from celsium_agent.governance import approvals
    with _session() as s:
        if args.action == "list":
            for a in approvals.pending(s):
                print(f"#{a.id:<5} {a.kind:<18} {a.title}")
            return 0
        a = approvals.decide(s, args.id, args.action == "approve", args.by, note=args.note or "",
                             reason_codes=args.reason or [])
        s.commit()
        print(f"Approval #{a.id} -> {a.status} by {a.decided_by}")
    return 0


def cmd_publish(args) -> int:
    from celsium_agent.agents import publishing_manager as pm
    from celsium_agent.db.models import ContentItem
    from celsium_agent.workflows.common import build_integrations
    with _session() as s:
        item = s.get(ContentItem, args.item_id)
        if item is None:
            print("No such content item", file=sys.stderr)
            return 1
        result = pm.publish(s, item, build_integrations(get_settings()))
        s.commit()
        print(json.dumps(result if isinstance(result, dict) else {"published": result.external_id}, indent=1, default=str))
    return 0


def cmd_instructions(args) -> int:
    from celsium_agent.learning import instructions
    with _session() as s:
        if args.action == "history":
            for i in instructions.history(s, args.agent):
                print(f"v{i.version:<3} {i.status:<10} by {i.created_by:<18} {i.created_at:%Y-%m-%d}  {i.rationale[:70]}")
        elif args.action == "show":
            print(instructions.active(s, args.agent).content)
        elif args.action == "rollback":
            inst = instructions.rollback(s, args.agent, args.version, args.by, args.reason or "")
            s.commit()
            print(f"{args.agent} now at v{inst.version}")
    return 0


def cmd_leads(args) -> int:
    from celsium_agent.ingest import import_leads_csv
    with _session() as s:
        n = import_leads_csv(s, Path(args.file))
        s.commit()
    print(f"Imported {n} leads")
    return 0


def cmd_governance(args) -> int:
    from celsium_agent.governance import protected
    with _session() as s:
        if args.action == "baseline":
            print(protected.record_baseline(s, args.by))
            s.commit()
        else:
            print("\n".join(protected.check(s)) or "Protected config matches the approved baseline.")
    return 0


def cmd_export_subagents(args) -> int:
    from celsium_agent.subagents import export
    for path in export(ROOT / ".claude" / "agents"):
        print(path)
    return 0


def cmd_dashboard(args) -> int:
    import uvicorn
    uvicorn.run("celsium_agent.dashboard.app:app", host=args.host, port=args.port, log_level="info")
    return 0


def cmd_scheduler(args) -> int:
    from celsium_agent.scheduler import run
    run()
    return 0


def cmd_mcp(args) -> int:
    from celsium_agent.mcp_server import mcp
    mcp.run()
    return 0


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_json)
    p = argparse.ArgumentParser(prog="celsium", description="CELSIUM social media growth agent")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db", help="Run migrations and seed agent instructions").set_defaults(fn=cmd_init_db)
    sub.add_parser("integrations", help="Validate every integration individually").set_defaults(fn=cmd_integrations)
    c = sub.add_parser("collect", help="Collect metrics from connected platforms")
    c.add_argument("--days", type=int, default=7)
    c.set_defaults(fn=cmd_collect)
    sub.add_parser("competitors", help="Snapshot competitor public pages / official-API stats").set_defaults(fn=cmd_competitors)
    for name, fn in (("daily", cmd_daily), ("weekly", cmd_weekly)):
        x = sub.add_parser(name, help=f"Run the {name} workflow now")
        x.add_argument("--no-slack", action="store_true")
        x.set_defaults(fn=fn)
    a = sub.add_parser("approvals", help="List or decide approvals")
    a.add_argument("action", choices=["list", "approve", "reject"])
    a.add_argument("id", type=int, nargs="?")
    a.add_argument("--by", help="Your name (required to decide)")
    a.add_argument("--note")
    a.add_argument("--reason", action="append", help="Reason code (repeatable), e.g. off_brand, factual_error, weak_hook")
    a.set_defaults(fn=cmd_approvals)
    pub = sub.add_parser("publish", help="Publish an approved content item")
    pub.add_argument("item_id", type=int)
    pub.set_defaults(fn=cmd_publish)
    i = sub.add_parser("instructions", help="Agent instruction versions")
    i.add_argument("action", choices=["history", "show", "rollback"])
    i.add_argument("agent")
    i.add_argument("--version", type=int)
    i.add_argument("--by")
    i.add_argument("--reason")
    i.set_defaults(fn=cmd_instructions)
    lead = sub.add_parser("leads", help="Import leads CSV")
    lead.add_argument("file")
    lead.set_defaults(fn=cmd_leads)
    g = sub.add_parser("governance", help="Protected-config baseline")
    g.add_argument("action", choices=["baseline", "check"])
    g.add_argument("--by")
    g.set_defaults(fn=cmd_governance)
    sub.add_parser("export-subagents", help="Write .claude/agents/*.md from prompts/agents").set_defaults(fn=cmd_export_subagents)
    d = sub.add_parser("dashboard", help="Run the management dashboard")
    d.add_argument("--host", default="0.0.0.0")
    d.add_argument("--port", type=int, default=8000)
    d.set_defaults(fn=cmd_dashboard)
    sub.add_parser("scheduler", help="Run scheduled background jobs").set_defaults(fn=cmd_scheduler)
    sub.add_parser("mcp", help="Run the MCP server (stdio)").set_defaults(fn=cmd_mcp)
    args = p.parse_args(argv)
    if args.cmd == "approvals" and args.action != "list" and (args.id is None or not args.by):
        p.error("approve/reject need an approval id and --by NAME")
    if args.cmd == "instructions" and args.action == "rollback" and (args.version is None or not args.by):
        p.error("rollback needs --version and --by")
    if args.cmd == "governance" and args.action == "baseline" and not args.by:
        p.error("baseline needs --by NAME")
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
