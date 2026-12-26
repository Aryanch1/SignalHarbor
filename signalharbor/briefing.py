"""Briefing rendering, history memory, webhook delivery and the optional
model enrichment hook. Without a model key the briefing is fully
extractive and honest about it."""

from __future__ import annotations

import html
import json
import urllib.request
from datetime import date
from pathlib import Path

from .core import extractive_summary
from .profiles import BUILTIN


def _label(profile_name: str, profiles=None) -> str:
    for profile in profiles or []:
        if profile.name == profile_name:
            return profile.label
    builtin = BUILTIN.get(profile_name)
    return builtin.label if builtin else profile_name.replace("_", " ").title()


def _sections(profile_name: str, profiles=None):
    for profile in profiles or []:
        if profile.name == profile_name:
            return profile.sections
    builtin = BUILTIN.get(profile_name)
    return builtin.sections if builtin else ("What happened", "Why it matters")


def briefing_dict(scored, title: str = "Daily Briefing", day=None,
                  report=None, profiles=None) -> dict:
    day = day or date.today().isoformat()
    groups: dict = {}
    for entry in scored:
        groups.setdefault(entry.profile, []).append(entry)
    return {
        "title": title, "date": day, "count": len(scored),
        "overview": [{"title": e.item.title, "score": e.score,
                      "profile": e.profile, "url": e.item.url}
                     for e in scored[:5]],
        "groups": {name: {"label": _label(name, profiles),
                          "items": [e.to_dict() for e in entries]}
                   for name, entries in groups.items()},
        "sources": report or [],
    }


def render_markdown(scored, title: str = "Daily Briefing", day=None,
                    report=None, profiles=None) -> str:
    day = day or date.today().isoformat()
    lines = [f"# {title}", "", f"**{day}** · {len(scored)} reads worth your time", ""]
    if scored:
        lines += ["## The Short Version", ""]
        for entry in scored[:5]:
            lines.append(f"- **{entry.score:.1f}** [{entry.item.title}]({entry.item.url})"
                         f" · {_label(entry.profile, profiles)}")
        lines.append("")
    groups: dict = {}
    for entry in scored:
        groups.setdefault(entry.profile, []).append(entry)
    for name, entries in groups.items():
        lines += [f"## {_label(name, profiles)}", ""]
        for entry in entries:
            item = entry.item
            lines.append(f"### {item.title}")
            meta = [f"Score {entry.score:.1f} of 10", item.source or "unknown source"]
            if item.points:
                meta.append(f"{item.points} points")
            if item.also_seen:
                meta.append("also covered by " + ", ".join(item.also_seen))
            lines += ["", " · ".join(meta), ""]
            summary = extractive_summary(item.summary)
            sections = _sections(name, profiles)
            if summary:
                lines += [f"**{sections[0]}.** {summary}", ""]
            if len(sections) > 1:
                lines += [f"**{sections[1]}.** " + "; ".join(entry.reasons) + ".", ""]
            lines += [f"[Read the original]({item.url})", ""]
    failed = [r for r in (report or []) if not r.get("ok", True)]
    if failed:
        lines += ["## Sources That Did Not Answer", ""]
        for entry in failed:
            lines.append(f"- {entry['source']}: {entry.get('error', 'unknown error')}")
        lines.append("")
    lines.append("Built with SignalHarbor by Aryanmouli Cherupalli.")
    return "\n".join(lines) + "\n"


def render_html(scored, title: str = "Daily Briefing", day=None,
                report=None, profiles=None) -> str:
    day = day or date.today().isoformat()
    cards = []
    for entry in scored:
        item = entry.item
        summary = html.escape(extractive_summary(item.summary))
        reasons = html.escape("; ".join(entry.reasons))
        also = (f"<p class=also>Also covered by {html.escape(', '.join(item.also_seen))}</p>"
                if item.also_seen else "")
        cards.append(
            f"<article><div class=score>{entry.score:.1f}</div><div>"
            f"<p class=lens>{html.escape(_label(entry.profile, profiles))} · "
            f"{html.escape(item.source)}</p>"
            f"<h2><a href=\"{html.escape(item.url, quote=True)}\">"
            f"{html.escape(item.title)}</a></h2>"
            f"<p>{summary}</p>{also}<p class=why>{reasons}</p></div></article>")
    body = "\n".join(cards) or "<p>Nothing cleared your bar today. That is a feature.</p>"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} · {day}</title>
<style>
body{{font-family:Georgia,serif;background:#0e1420;color:#e8edf5;margin:0;padding:2rem 1rem}}
main{{max-width:760px;margin:0 auto}}h1{{font-size:2.2rem;margin-bottom:.2rem}}
.sub{{color:#9fb0c7}}article{{display:flex;gap:1rem;background:#16202f;border:1px solid #26344a;
border-radius:14px;padding:1rem 1.2rem;margin:1rem 0}}
.score{{font-size:1.6rem;font-weight:bold;color:#ffb454;min-width:3rem}}
.lens{{color:#8fd0ff;text-transform:uppercase;letter-spacing:.08em;font-size:.75rem}}
a{{color:#e8edf5;text-decoration:none}}a:hover{{text-decoration:underline}}
.why,.also{{color:#9fb0c7;font-size:.9rem}}
</style></head><body><main>
<h1>{html.escape(title)}</h1>
<p class=sub>{day} · {len(scored)} reads worth your time · SignalHarbor</p>
{body}
<p class=sub>Built with SignalHarbor by Aryanmouli Cherupalli.</p>
</main></body></html>
"""


def load_history(path) -> set:
    target = Path(path)
    if not target.exists():
        return set()
    try:
        return set(json.loads(target.read_text(encoding="utf-8")))
    except (ValueError, OSError):
        return set()


def save_history(path, identities) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    merged = sorted(load_history(target) | set(identities))
    target.write_text(json.dumps(merged, indent=1), encoding="utf-8")


def webhook_payload(markdown: str, title: str = "Daily Briefing", limit: int = 1800) -> dict:
    text = markdown.strip()
    if len(text) > limit:
        text = text[:limit].rsplit("\n", 1)[0] + "\n\nFull briefing in your archive."
    return {"content": text, "text": text, "title": title}


def send_webhook(url: str, payload: dict, opener=None, timeout: int = 15) -> int:
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "User-Agent": "SignalHarbor/1.0"}, method="POST")
    open_fn = opener or urllib.request.urlopen
    with open_fn(request, timeout=timeout) as response:
        return int(getattr(response, "status", 200))


def enrichment_prompt(entry, profile) -> str:
    item = entry.item
    sections = ", ".join(profile.sections)
    return (f"You are writing one entry of a personal daily briefing.\n"
            f"Lens: {profile.label}. Guidance: {profile.guidance}\n"
            f"Write short headed blocks for: {sections}.\n"
            f"Use only the facts below. Never invent numbers or quotes.\n"
            f"Title: {item.title}\nSource: {item.source}\n"
            f"Summary: {extractive_summary(item.summary, sentences=4)}\n"
            f"Link: {item.url}")


def call_model(base_url: str, model: str, api_key: str, prompt: str,
               opener=None, timeout: int = 60) -> str:
    """One OpenAI compatible chat call. Your key, your endpoint, your choice."""
    body = {"model": model, "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3}
    request = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {api_key}"}, method="POST")
    open_fn = opener or urllib.request.urlopen
    with open_fn(request, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()
