"""Built in editorial profiles. Copy one into your config and edit the
keywords, threshold and sections to make the briefing read like yours."""

from __future__ import annotations

from .core import Profile

BUILTIN = {
    "tech_news": Profile(
        name="tech_news", label="Technology News", threshold=4.0,
        keywords={"ai": 1.2, "model": 1.0, "open source": 1.0, "release": 0.9,
                  "launch": 0.9, "chip": 0.8, "security": 0.8, "robot": 0.8,
                  "startup": 0.6, "funding": 0.5, "google": 0.5, "apple": 0.5,
                  "microsoft": 0.5, "meta": 0.5, "nvidia": 0.6},
        sections=("What happened", "Why it matters", "What to watch"),
        guidance="Concrete events first, then impact, then what changes next."),
    "engineering": Profile(
        name="engineering", label="Engineering Deep Dives", threshold=4.0,
        keywords={"architecture": 1.2, "performance": 1.0, "database": 1.0,
                  "kubernetes": 0.9, "compiler": 1.0, "rust": 0.8, "python": 0.8,
                  "api": 0.7, "latency": 0.9, "scaling": 0.9, "testing": 0.7,
                  "open source": 0.8, "benchmark": 0.8, "system design": 1.1},
        sections=("The problem", "The approach", "Takeaways you can reuse"),
        guidance="Problem background, the solution, and transferable lessons."),
    "finance": Profile(
        name="finance", label="Finance and Markets", threshold=4.2,
        keywords={"earnings": 1.1, "revenue": 1.0, "market": 0.8, "stocks": 0.8,
                  "inflation": 0.9, "interest rate": 1.0, "acquisition": 1.0,
                  "ipo": 0.9, "guidance": 0.8, "profit": 0.7},
        sections=("The numbers", "What moved", "What it means for you"),
        guidance="Numbers first, market reaction second, personal impact last."),
    "creator": Profile(
        name="creator", label="Creator Material", threshold=3.8,
        keywords={"video": 0.9, "youtube": 0.9, "creator": 1.0, "audience": 0.8,
                  "viral": 0.9, "shorts": 0.8, "instagram": 0.7, "growth": 0.7,
                  "thumbnail": 0.8, "algorithm": 0.8, "monetization": 0.9},
        sections=("The hook", "Why people care", "Angles you can use"),
        guidance="Timely hooks and honest content angles, never clickbait."),
    "research": Profile(
        name="research", label="Research Papers", threshold=4.2,
        keywords={"paper": 1.0, "arxiv": 1.1, "benchmark": 0.9, "dataset": 0.9,
                  "training": 0.8, "inference": 0.9, "transformer": 0.9,
                  "evaluation": 0.8, "state of the art": 1.0, "ablation": 0.8},
        sections=("The claim", "The evidence", "Limits to keep in mind"),
        guidance="Claim, evidence and limits, in that order, every time."),
}


def get_profile(name: str) -> Profile:
    if name not in BUILTIN:
        raise KeyError(f"unknown profile {name!r}; known: {', '.join(sorted(BUILTIN))}")
    return BUILTIN[name]


def profile_from_dict(data: dict) -> Profile:
    return Profile(
        name=data["name"], label=data.get("label", data["name"]),
        keywords={str(k): float(v) for k, v in data.get("keywords", {}).items()},
        threshold=float(data.get("threshold", 4.0)),
        sections=tuple(data.get("sections") or ("What happened", "Why it matters")),
        guidance=data.get("guidance", ""))


def resolve_profiles(config: dict):
    """Config may name built in profiles, define custom ones, or both."""
    profiles = []
    for name in config.get("profiles", ["tech_news", "engineering"]):
        profiles.append(get_profile(name))
    for data in config.get("custom_profiles", []):
        profiles.append(profile_from_dict(data))
    if not profiles:
        profiles = [BUILTIN["tech_news"]]
    return profiles
