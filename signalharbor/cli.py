"""Command line entry point: init, profiles, demo and run."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

from .briefing import (briefing_dict, load_history, render_html,
                       render_markdown, save_history, send_webhook,
                       webhook_payload)
from .core import Item, balance, dedupe, route_item
from .profiles import BUILTIN, resolve_profiles
from .sources import collect

SAMPLE_CONFIG = {
    "title": "SignalHarbor Daily Briefing",
    "interests": ["agents", "open source", "python"],
    "profiles": ["tech_news", "engineering", "creator"],
    "sources": [
        {"name": "Hacker News", "type": "hn", "category": "tech", "limit": 30},
        {"name": "Example Engineering Blog", "type": "rss", "category": "engineering",
         "url": "https://example.com/feed.xml"},
    ],
    "digest": {"max_items": 20, "profile_limit": 8,
               "category_quotas": {"tech": 10, "engineering": 8}},
}


def build_briefing(config: dict, items, report=None, history=None, now=None):
    profiles = resolve_profiles(config)
    thresholds = {p.name: p.threshold for p in profiles}
    overrides = (config.get("digest") or {}).get("thresholds") or {}
    thresholds.update({k: float(v) for k, v in overrides.items()})
    unique = dedupe(items)
    if history:
        unique = [item for item in unique if item.identity not in history]
    scored = [route_item(item, profiles, config.get("interests", []), now)
              for item in unique]
    digest = config.get("digest") or {}
    chosen = balance(scored, max_items=int(digest.get("max_items", 20)),
                     category_quotas=digest.get("category_quotas") or {},
                     profile_limit=int(digest.get("profile_limit", 0)),
                     thresholds=thresholds)
    return chosen, profiles


def demo_items():
    today = date.today().isoformat() + "T08:00:00+00:00"
    return [
        Item("Open source agent framework ships a faster inference engine",
             "https://example.com/agent-engine", "Example Wire", "tech",
             "The release cuts inference latency for agent workloads and adds "
             "benchmarks across three model sizes. Maintainers say the new "
             "scheduler keeps memory flat under load.", today, points=420, comments=96),
        Item("Open source agent framework ships faster inference engine",
             "https://mirror.example.com/agent-engine?utm_source=feed",
             "Mirror Daily", "tech", "Same launch covered again.", today, points=40),
        Item("How one team scaled its database without downtime",
             "https://example.com/db-scaling", "Engineering Notes", "engineering",
             "A deep dive into architecture choices, latency budgets and the "
             "testing plan that made a risky database migration boring.",
             today, points=180, comments=44),
        Item("Creators test a new thumbnail formula as the algorithm shifts",
             "https://example.com/thumbnails", "Creator Desk", "creator",
             "Video creators report that clearer thumbnails lift audience "
             "retention while the algorithm rewards watch time over clicks.",
             today, points=65, comments=21),
        Item("Local council approves new parking meters",
             "https://example.com/parking", "Town Paper", "general",
             "Meters arrive next spring.", today, points=2),
    ]


def cmd_init(args) -> int:
    target = Path(args.path)
    if target.exists() and not args.force:
        print(f"{target} already exists. Use --force to replace it.")
        return 1
    target.write_text(json.dumps(SAMPLE_CONFIG, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {target}. Edit the sources and interests, then run: "
          f"signalharbor run --config {target}")
    return 0


def cmd_profiles(args) -> int:
    if args.name:
        profile = BUILTIN.get(args.name)
        if profile is None:
            print(f"Unknown profile. Known: {', '.join(sorted(BUILTIN))}")
            return 1
        print(json.dumps(profile.to_dict(), indent=2))
        return 0
    for profile in BUILTIN.values():
        print(f"{profile.name:14} {profile.label} (threshold {profile.threshold})")
    return 0


def cmd_demo(args) -> int:
    config = dict(SAMPLE_CONFIG)
    chosen, profiles = build_briefing(config, demo_items())
    markdown = render_markdown(chosen, config["title"], profiles=profiles)
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        day = date.today().isoformat()
        (out / f"{day}.md").write_text(markdown, encoding="utf-8")
        (out / f"{day}.html").write_text(
            render_html(chosen, config["title"], profiles=profiles), encoding="utf-8")
        (out / f"{day}.json").write_text(json.dumps(
            briefing_dict(chosen, config["title"], profiles=profiles), indent=2),
            encoding="utf-8")
        print(f"Demo briefing with {len(chosen)} items written to {out}")
    else:
        print(markdown)
    return 0


def cmd_run(args) -> int:
    config_path = Path(args.config)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    items, report = collect(config, base_dir=str(config_path.parent))
    history_path = Path(args.out) / "history.json"
    history = load_history(history_path) if not args.include_seen else set()
    chosen, profiles = build_briefing(config, items, report, history)
    title = config.get("title", "Daily Briefing")
    day = date.today().isoformat()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    markdown = render_markdown(chosen, title, day, report, profiles)
    (out / f"{day}.md").write_text(markdown, encoding="utf-8")
    (out / f"{day}.html").write_text(
        render_html(chosen, title, day, report, profiles), encoding="utf-8")
    (out / f"{day}.json").write_text(json.dumps(
        briefing_dict(chosen, title, day, report, profiles), indent=2),
        encoding="utf-8")
    save_history(history_path, [e.item.identity for e in chosen])
    for entry in report:
        state = f"{entry['items']} items" if entry["ok"] else entry.get("error", "failed")
        print(f"source {entry['source']}: {state}")
    print(f"Briefing ready: {len(chosen)} items in {out / (day + '.md')}")
    webhook = args.webhook or os.environ.get("SIGNALHARBOR_WEBHOOK", "")
    if webhook:
        status = send_webhook(webhook, webhook_payload(markdown, title))
        print(f"Webhook delivered with status {status}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="signalharbor",
        description="Your personal news radar. Collect, score, deduplicate, "
                    "balance and read one daily briefing.")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="write a starter config")
    init.add_argument("--path", default="signalharbor.json")
    init.add_argument("--force", action="store_true")
    init.set_defaults(func=cmd_init)

    profiles = sub.add_parser("profiles", help="list or show editorial profiles")
    profiles.add_argument("name", nargs="?")
    profiles.set_defaults(func=cmd_profiles)

    demo = sub.add_parser("demo", help="build a briefing from sample items")
    demo.add_argument("--out", default="")
    demo.set_defaults(func=cmd_demo)

    run = sub.add_parser("run", help="collect your sources and build the briefing")
    run.add_argument("--config", default="signalharbor.json")
    run.add_argument("--out", default="briefings")
    run.add_argument("--webhook", default="",
                     help="optional webhook URL, or set SIGNALHARBOR_WEBHOOK")
    run.add_argument("--include-seen", action="store_true",
                     help="keep items already shown in earlier briefings")
    run.set_defaults(func=cmd_run)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
