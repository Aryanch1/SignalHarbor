import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from signalharbor.briefing import (briefing_dict, call_model, enrichment_prompt,
                                   load_history, render_html, render_markdown,
                                   save_history, send_webhook, webhook_payload)
from signalharbor.cli import SAMPLE_CONFIG, build_briefing, demo_items, main
from signalharbor.core import (Item, Scored, balance, canonical_url, dedupe,
                               extractive_summary, normalize_title, route_item,
                               score_item, title_similarity)
from signalharbor.profiles import BUILTIN, get_profile, profile_from_dict, resolve_profiles
from signalharbor.sources import collect, parse_feed, parse_hn

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
FRESH = "2026-12-26T10:00:00+00:00"


def item(title="Open source AI model release", **kw):
    base = dict(url="https://example.com/story", source="Wire", category="tech",
                summary=" ".join(["detail"] * 45), published=FRESH)
    base.update(kw)
    return Item(title, **base)


class ScoringTests(unittest.TestCase):
    def test_profile_fit_scores_high_with_reasons(self):
        scored = score_item(item(points=300, comments=50),
                            get_profile("tech_news"), ["agents"], NOW)
        self.assertGreater(scored.score, 6)
        self.assertTrue(any("profile fit" in r for r in scored.reasons))
        self.assertTrue(any("fresh" in r for r in scored.reasons))

    def test_unrelated_old_headline_scores_low(self):
        scored = score_item(item("Parking meters", summary="",
                                 published="2026-12-01T10:00:00+00:00"),
                            get_profile("tech_news"), [], NOW)
        self.assertLess(scored.score, 2)

    def test_score_stays_within_bounds(self):
        scored = score_item(item(points=10 ** 9, comments=10 ** 6),
                            get_profile("tech_news"), ["open source", "ai"], NOW)
        self.assertLessEqual(scored.score, 10)

    def test_route_picks_best_lens(self):
        scored = route_item(item("Database architecture and latency at scale"),
                            list(BUILTIN.values()), [], NOW)
        self.assertEqual(scored.profile, "engineering")

    def test_interests_raise_score(self):
        plain = score_item(item(), get_profile("tech_news"), [], NOW)
        keen = score_item(item(), get_profile("tech_news"), ["open source"], NOW)
        self.assertGreater(keen.score, plain.score)


class DedupeTests(unittest.TestCase):
    def test_canonical_url_strips_tracking(self):
        self.assertEqual(canonical_url("https://Example.com/a/?utm_source=x&b=1#top"),
                         "https://example.com/a?b=1")

    def test_similar_titles_merge_and_remember_sources(self):
        a = item("Open source agent framework ships faster engine", points=400)
        b = item("Open source agent framework ships a faster engine",
                 url="https://mirror.example.com/x", source="Mirror", points=30)
        merged = dedupe([a, b])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].points, 400)
        self.assertIn("Mirror", merged[0].also_seen)

    def test_distinct_stories_survive(self):
        merged = dedupe([item("Alpha story about chips"),
                         item("Beta story about gardens", url="https://e.com/2")])
        self.assertEqual(len(merged), 2)

    def test_title_similarity_and_normalize(self):
        self.assertEqual(normalize_title("Hello, World!"), "hello world")
        self.assertGreater(title_similarity("AI model release", "AI model release today"), 0.7)

    def test_identity_stable_across_tracking_params(self):
        a = item(url="https://example.com/s?utm_source=a")
        b = item(url="https://example.com/s?utm_source=b")
        self.assertEqual(a.identity, b.identity)


class BalanceTests(unittest.TestCase):
    def scored(self, title, score, category="tech", profile="tech_news"):
        return Scored(item(title, category=category), profile, score, [])

    def test_threshold_filters(self):
        chosen = balance([self.scored("Good story here", 8),
                          self.scored("Weak story here", 2)],
                         thresholds={"tech_news": 4.0})
        self.assertEqual(len(chosen), 1)

    def test_category_quota_makes_room(self):
        entries = [self.scored(f"Tech story {i}", 9 - i * 0.1) for i in range(5)]
        entries.append(self.scored("Garden story wins", 5, category="life"))
        chosen = balance(entries, max_items=3, category_quotas={"tech": 2})
        self.assertEqual([c.item.category for c in chosen], ["tech", "tech", "life"])

    def test_profile_limit_and_max_items(self):
        entries = [self.scored(f"Story number {i}", 9 - i * 0.1) for i in range(6)]
        self.assertEqual(len(balance(entries, max_items=10, profile_limit=2)), 2)
        self.assertEqual(len(balance(entries, max_items=3)), 3)

    def test_highest_scores_first(self):
        chosen = balance([self.scored("Low story here", 5),
                          self.scored("High story here", 9)])
        self.assertEqual(chosen[0].score, 9)


class SourceTests(unittest.TestCase):
    RSS = """<?xml version="1.0"?><rss version="2.0"><channel>
    <title>Feed Name</title>
    <item><title>First &lt;b&gt;story&lt;/b&gt;</title>
    <link>https://example.com/1</link>
    <description>Summary &lt;p&gt;text&lt;/p&gt; here.</description>
    <pubDate>Sat, 26 Dec 2026 07:00:00 GMT</pubDate></item>
    <item><title>No link item</title></item>
    </channel></rss>"""

    ATOM = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
    <title>Atom Feed</title><entry><title>Atom story</title>
    <link href="https://example.com/atom"/>
    <summary>Atom summary.</summary><published>2026-12-26T08:00:00Z</published>
    </entry></feed>"""

    def test_parse_rss_skips_broken_entries(self):
        items = parse_feed(self.RSS, "Wire", "tech")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source, "Wire")
        self.assertIn("Summary", items[0].summary)

    def test_parse_atom(self):
        items = parse_feed(self.ATOM)
        self.assertEqual(items[0].url, "https://example.com/atom")
        self.assertEqual(items[0].source, "Atom Feed")

    def test_parse_hn_hits(self):
        items = parse_hn({"hits": [{"title": "Show HN thing", "url": "https://e.com",
                                    "points": 120, "num_comments": 40,
                                    "created_at": FRESH},
                                   {"title": "Ask HN", "objectID": "42"}]})
        self.assertEqual(items[0].points, 120)
        self.assertIn("item?id=42", items[1].url)

    def test_collect_survives_broken_source(self):
        config = {"sources": [
            {"name": "Good", "type": "rss", "url": "https://good.example/feed"},
            {"name": "Bad", "type": "rss", "url": "https://bad.example/feed"}]}

        def fetcher(url):
            if "bad" in url:
                raise OSError("connection refused")
            return self.RSS

        items, report = collect(config, fetcher=fetcher)
        self.assertEqual(len(items), 1)
        self.assertEqual([r["ok"] for r in report], [True, False])


class BriefingTests(unittest.TestCase):
    def setUp(self):
        self.chosen, self.profiles = build_briefing(dict(SAMPLE_CONFIG), demo_items())

    def test_demo_dedupes_and_drops_weak_item(self):
        titles = [e.item.title for e in self.chosen]
        self.assertFalse(any("parking" in t.lower() for t in titles))
        self.assertEqual(sum("inference engine" in t for t in titles), 1)

    def test_markdown_has_overview_groups_and_credit(self):
        md = render_markdown(self.chosen, "Daily", "2026-12-26", profiles=self.profiles)
        self.assertIn("The Short Version", md)
        self.assertIn("Technology News", md)
        self.assertIn("Aryanmouli Cherupalli", md)

    def test_html_escapes_and_renders(self):
        evil = [Scored(item("<script>alert(1)</script> big AI release"),
                       "tech_news", 8.0, ["base"])]
        page = render_html(evil, "Daily", "2026-12-26")
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;script&gt;", page)

    def test_briefing_dict_shape(self):
        data = briefing_dict(self.chosen, "Daily", "2026-12-26", profiles=self.profiles)
        self.assertEqual(data["count"], len(self.chosen))
        self.assertTrue(data["overview"])
        json.dumps(data)

    def test_extractive_summary_trims(self):
        text = "One sentence here. Two sentence here. Three sentence here."
        self.assertEqual(extractive_summary(text, 2),
                         "One sentence here. Two sentence here.")
        self.assertEqual(extractive_summary(""), "")

    def test_history_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "history.json"
            save_history(path, ["abc", "def"])
            save_history(path, ["def", "ghi"])
            self.assertEqual(load_history(path), {"abc", "def", "ghi"})
            self.assertEqual(load_history(Path(tmp) / "missing.json"), set())

    def test_seen_items_filtered(self):
        first, _ = build_briefing(dict(SAMPLE_CONFIG), demo_items())
        seen = {first[0].item.identity}
        second, _ = build_briefing(dict(SAMPLE_CONFIG), demo_items(), history=seen)
        self.assertNotIn(first[0].item.identity,
                         {e.item.identity for e in second})

    def test_webhook_payload_and_send(self):
        payload = webhook_payload("# Title\n" + "x" * 5000, "Daily")
        self.assertLessEqual(len(payload["content"]), 1900)

        class Response(io.BytesIO):
            status = 204
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        seen = {}

        def opener(request, timeout=0):
            seen["body"] = json.loads(request.data.decode())
            return Response(b"")

        self.assertEqual(send_webhook("https://hooks.example/x", payload, opener), 204)
        self.assertEqual(seen["body"]["title"], "Daily")

    def test_enrichment_prompt_and_model_call(self):
        entry = self.chosen[0]
        prompt = enrichment_prompt(entry, get_profile(entry.profile))
        self.assertIn("Never invent", prompt)
        self.assertIn(entry.item.title, prompt)

        class Response(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        def opener(request, timeout=0):
            body = json.dumps({"choices": [{"message": {"content": "Polished."}}]})
            return Response(body.encode())

        self.assertEqual(call_model("https://api.example/v1", "m", "key",
                                    prompt, opener), "Polished.")


class ProfileAndCliTests(unittest.TestCase):
    def test_builtin_profiles_exist(self):
        self.assertEqual(set(BUILTIN), {"tech_news", "engineering", "finance",
                                        "creator", "research"})
        with self.assertRaises(KeyError):
            get_profile("nope")

    def test_custom_profile_from_config(self):
        profiles = resolve_profiles({
            "profiles": ["tech_news"],
            "custom_profiles": [{"name": "jobs", "label": "Jobs",
                                 "keywords": {"hiring": 1.2}}]})
        self.assertEqual([p.name for p in profiles], ["tech_news", "jobs"])
        self.assertEqual(profile_from_dict({"name": "x"}).threshold, 4.0)

    def test_cli_demo_init_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            self.assertEqual(main(["demo", "--out", str(out)]), 0)
            self.assertTrue(list(out.glob("*.md")))
            self.assertTrue(list(out.glob("*.html")))
            config = Path(tmp) / "cfg.json"
            self.assertEqual(main(["init", "--path", str(config)]), 0)
            self.assertEqual(main(["init", "--path", str(config)]), 1)
            self.assertIn("sources", json.loads(config.read_text()))
        self.assertEqual(main(["profiles"]), 0)
        self.assertEqual(main(["profiles", "tech_news"]), 0)
        self.assertEqual(main(["profiles", "nope"]), 1)

    def test_cli_run_with_local_file_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "feed.xml").write_text(SourceTests.RSS, encoding="utf-8")
            config = {"title": "Test Briefing", "profiles": ["tech_news"],
                      "interests": ["story"],
                      "sources": [{"name": "Local", "type": "file",
                                   "path": "feed.xml", "category": "tech"}],
                      "digest": {"max_items": 5, "thresholds": {"tech_news": 0}}}
            (root / "cfg.json").write_text(json.dumps(config), encoding="utf-8")
            self.assertEqual(main(["run", "--config", str(root / "cfg.json"),
                                   "--out", str(root / "out")]), 0)
            self.assertTrue(list((root / "out").glob("*.md")))
            self.assertTrue((root / "out" / "history.json").exists())


if __name__ == "__main__":
    unittest.main()
