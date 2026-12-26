"""Core types, scoring, deduplication and balancing for SignalHarbor.

SignalHarbor is a personal news radar. It collects items from feeds you
choose, scores every item against an editorial profile with every point
explained, merges repeated coverage of the same story, balances the
final selection so one noisy topic cannot crowd out the rest, and
renders a daily briefing you can read anywhere.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term",
                   "utm_content", "fbclid", "gclid", "ref", "source"}


@dataclass
class Item:
    title: str
    url: str
    source: str = ""
    category: str = "general"
    summary: str = ""
    published: str = ""          # ISO 8601 when known
    points: int = 0              # community score when the source has one
    comments: int = 0
    also_seen: list = field(default_factory=list)

    @property
    def identity(self) -> str:
        basis = canonical_url(self.url) or normalize_title(self.title)
        return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]

    def to_dict(self) -> dict:
        data = asdict(self)
        data["identity"] = self.identity
        return data


@dataclass
class Profile:
    """An editorial lens: what belongs, what is worth keeping, how to write it."""
    name: str
    label: str
    keywords: dict               # word or phrase -> weight
    threshold: float = 4.0
    sections: tuple = ("What happened", "Why it matters", "What to watch")
    guidance: str = ""

    def to_dict(self) -> dict:
        data = asdict(self)
        data["sections"] = list(self.sections)
        return data


@dataclass
class Scored:
    item: Item
    profile: str
    score: float
    reasons: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"item": self.item.to_dict(), "profile": self.profile,
                "score": round(self.score, 2), "reasons": list(self.reasons)}


def canonical_url(url: str) -> str:
    if not url:
        return ""
    parts = urlparse(url.strip())
    if not parts.netloc:
        return url.strip().rstrip("/").lower()
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query)
                       if k.lower() not in TRACKING_PARAMS])
    path = re.sub(r"/+$", "", parts.path) or "/"
    return urlunparse((parts.scheme.lower() or "https", parts.netloc.lower(),
                       path, "", query, ""))


def normalize_title(title: str) -> str:
    text = re.sub(r"[^a-z0-9 ]+", " ", (title or "").lower())
    return re.sub(r"\s+", " ", text).strip()


def title_similarity(a: str, b: str) -> float:
    words_a = set(normalize_title(a).split())
    words_b = set(normalize_title(b).split())
    if not words_a or not words_b:
        return 0.0
    return len(words_a & words_b) / len(words_a | words_b)


def parse_time(value: str):
    """Best effort ISO or RFC 822 timestamp to an aware datetime."""
    if not value:
        return None
    text = value.strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        pass
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None


def score_item(item: Item, profile: Profile, interests=(), now=None) -> Scored:
    """Score 0 to 10 with every point explained in plain words."""
    now = now or datetime.now(timezone.utc)
    haystack = f"{item.title} {item.summary}".lower()
    score = 1.0
    reasons = ["base 1.0 for arriving from a source you follow"]

    matched = []
    for word, weight in sorted(profile.keywords.items()):
        if word.lower() in haystack:
            matched.append((word, weight))
    if matched:
        gained = min(4.0, sum(w for _, w in matched))
        score += gained
        names = ", ".join(w for w, _ in matched[:5])
        reasons.append(f"+{gained:.1f} profile fit ({names})")

    hits = [i for i in interests if i.lower() in haystack]
    if hits:
        gained = min(2.0, 0.8 * len(hits))
        score += gained
        reasons.append(f"+{gained:.1f} your interests ({', '.join(hits[:4])})")

    when = parse_time(item.published)
    if when is not None:
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        age_hours = max(0.0, (now - when).total_seconds() / 3600.0)
        if age_hours <= 6:
            score += 1.2
            reasons.append("+1.2 fresh within 6 hours")
        elif age_hours <= 24:
            score += 0.8
            reasons.append("+0.8 published within a day")
        elif age_hours <= 72:
            score += 0.3
            reasons.append("+0.3 published within three days")
        else:
            reasons.append("+0.0 older than three days")

    if item.points > 0:
        gained = min(1.2, math.log10(item.points + 1) * 0.6)
        score += gained
        reasons.append(f"+{gained:.1f} community signal ({item.points} points)")
    if item.comments >= 20:
        score += 0.3
        reasons.append(f"+0.3 active discussion ({item.comments} comments)")

    words = len((item.summary or "").split())
    if words >= 40:
        score += 0.5
        reasons.append("+0.5 substantial summary to judge from")
    elif words == 0:
        score -= 0.4
        reasons.append("-0.4 headline only, no summary")

    if len(item.title.split()) < 3:
        score -= 0.5
        reasons.append("-0.5 vague short headline")

    return Scored(item=item, profile=profile.name,
                  score=round(max(0.0, min(10.0, score)), 2), reasons=reasons)


def route_item(item: Item, profiles, interests=(), now=None) -> Scored:
    """Score against every profile and keep the best fitting lens."""
    scored = [score_item(item, p, interests, now) for p in profiles]
    return max(scored, key=lambda s: s.score)


def dedupe(items, similarity: float = 0.72):
    """Merge repeated coverage. The strongest copy survives and the
    other sources are remembered on it as also seen."""
    kept: list[Item] = []
    for item in items:
        twin = None
        for existing in kept:
            same_url = (canonical_url(item.url)
                        and canonical_url(item.url) == canonical_url(existing.url))
            if same_url or title_similarity(item.title, existing.title) >= similarity:
                twin = existing
                break
        if twin is None:
            kept.append(item)
            continue
        winner, loser = (item, twin) if item.points > twin.points else (twin, item)
        winner.also_seen = sorted(set(winner.also_seen + loser.also_seen
                                      + ([loser.source] if loser.source else [])))
        winner.points = max(winner.points, loser.points)
        winner.comments = max(winner.comments, loser.comments)
        if len(loser.summary) > len(winner.summary):
            winner.summary = loser.summary
        if winner is not twin:
            kept[kept.index(twin)] = winner
    return kept


def balance(scored, max_items: int = 20, category_quotas=None,
            profile_limit: int = 0, thresholds=None):
    """Apply thresholds, then quotas, keeping the highest scores first."""
    category_quotas = category_quotas or {}
    thresholds = thresholds or {}
    ordered = sorted(scored, key=lambda s: s.score, reverse=True)
    chosen, per_category, per_profile = [], {}, {}
    for entry in ordered:
        if entry.score < thresholds.get(entry.profile, 0.0):
            continue
        category = entry.item.category or "general"
        if category in category_quotas and per_category.get(category, 0) >= category_quotas[category]:
            continue
        if profile_limit and per_profile.get(entry.profile, 0) >= profile_limit:
            continue
        chosen.append(entry)
        per_category[category] = per_category.get(category, 0) + 1
        per_profile[entry.profile] = per_profile.get(entry.profile, 0) + 1
        if len(chosen) >= max_items:
            break
    return chosen


def extractive_summary(text: str, sentences: int = 2, limit: int = 420) -> str:
    clean = re.sub(r"<[^>]+>", " ", text or "")
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        return ""
    parts = re.split(r"(?<=[.!?])\s+", clean)
    summary = " ".join(parts[:sentences]).strip()
    if len(summary) > limit:
        summary = summary[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "..."
    return summary
