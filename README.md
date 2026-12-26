# SignalHarbor

Your personal news radar. Point it at the feeds you trust, tell it what you care about, and get one daily briefing with the reads that actually earned your attention.

Good stories are scattered across feeds, forums and timelines while your attention is finite. SignalHarbor collects them, scores every item against an editorial profile with every point explained, merges repeated coverage of the same story, balances the final selection so one noisy topic cannot crowd out the rest, and writes a briefing in Markdown, HTML and JSON.

Built by Aryanmouli Cherupalli. Pure Python standard library, no third party dependencies, no account, no tracking. Your sources, your taste, your machine.

## Why It Exists

* **Bring your sources together.** RSS and Atom feeds, Hacker News, local feed files and JSON story lists in one config.
* **Decide what is worth reading.** Five built in editorial profiles with keyword rubrics, your personal interests, freshness and community signal, all scored 0 to 10 with the reasons printed next to every item.
* **Give every read the right treatment.** Each profile carries its own sections, so technology news gets impact framing while an engineering deep dive gets reusable takeaways.
* **Merge the repeats.** The same launch covered by four outlets becomes one entry that remembers the other sources.
* **Make room for all your interests.** Category quotas, per profile limits and a total cap keep the briefing balanced.
* **Never repeat yourself.** A history file remembers what earlier briefings already showed you.
* **Read where you already are.** Markdown archive, a clean HTML page, JSON for your own tools, and an optional webhook push for chat apps.

## Quick Start

```bash
git clone https://github.com/Aryanch1/SignalHarbor.git
cd SignalHarbor
python3 -m signalharbor demo
```

The demo builds a full briefing from sample items so you can see the scoring, deduplication and layout before wiring up real sources.

```bash
python3 -m signalharbor init --path signalharbor.json
# edit sources and interests in signalharbor.json
python3 -m signalharbor run --config signalharbor.json --out briefings
```

That writes `briefings/YYYY-MM-DD.md`, `.html` and `.json`, plus `briefings/history.json` so tomorrow skips what you already saw.

## Editorial Profiles

```bash
python3 -m signalharbor profiles
python3 -m signalharbor profiles engineering
```

| Profile | What it catches | Sections it writes |
| --- | --- | --- |
| `tech_news` | Launches, models, chips, security | What happened, why it matters, what to watch |
| `engineering` | Architecture, databases, performance | The problem, the approach, reusable takeaways |
| `finance` | Earnings, markets, acquisitions | The numbers, what moved, what it means for you |
| `creator` | Video, audience, algorithms | The hook, why people care, angles you can use |
| `research` | Papers, benchmarks, datasets | The claim, the evidence, limits to keep in mind |

Every item is scored against every active profile and routed to the lens that fits it best. Define your own lens in the config with `custom_profiles`: a name, a label, keyword weights, a threshold and the sections you want. No code changes needed. See `examples/config.example.json` for a job hunt profile example.

## How Scoring Works

Each item starts at 1.0 for arriving from a source you follow, then earns points for profile keyword fit (up to 4), your listed interests (up to 2), freshness (up to 1.2), community points and discussion, and having a substantial summary. Headline only items and vague short titles lose points. The score is capped at 10 and every point is explained in the briefing, so you can tune keywords and thresholds until the radar matches your taste.

## Sources

| Type | What it reads |
| --- | --- |
| `rss` | Any RSS 2.0 or Atom feed URL |
| `hn` | Hacker News stories, optionally filtered by a query |
| `json` | A URL returning Hacker News style story JSON |
| `file` | A local RSS or Atom file, handy for offline runs and tests |

One broken source never sinks the run. Failures are reported in the briefing with the source name and reason, and the rest still publishes.

## Delivery

* **Markdown** for your notes and archives.
* **HTML** as a single self contained page you can open or host anywhere.
* **JSON** with scores, reasons and source reports for agents and dashboards.
* **Webhook** with `--webhook URL` or the `SIGNALHARBOR_WEBHOOK` environment variable, sending a payload chat apps accept.

Schedule it with cron or your task runner each morning and the briefing is waiting with your coffee.

## Optional Model Enrichment

The briefing is fully extractive by default and honest about it: summaries come from the source text and the why line lists the scoring reasons. If you want polished prose, `signalharbor.briefing` includes `enrichment_prompt` and `call_model` for any OpenAI compatible endpoint. Your key, your endpoint, your choice. The prompt instructs the model to use only the supplied facts and never invent numbers or quotes.

## Use It As A Library

```python
from signalharbor import collect, resolve_profiles, dedupe, route_item, balance, render_markdown

config = {"profiles": ["tech_news", "engineering"], "interests": ["agents"],
          "sources": [{"name": "Hacker News", "type": "hn", "category": "tech"}]}
items, report = collect(config)
profiles = resolve_profiles(config)
scored = [route_item(item, profiles, config["interests"]) for item in dedupe(items)]
chosen = balance(scored, max_items=15,
                 thresholds={p.name: p.threshold for p in profiles})
print(render_markdown(chosen, "My Briefing", profiles=profiles))
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT. Copyright (c) Aryanmouli Cherupalli.
