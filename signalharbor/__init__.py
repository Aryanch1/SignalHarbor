"""SignalHarbor: your personal news radar, by Aryanmouli Cherupalli."""

from .core import Item, Profile, Scored, balance, dedupe, route_item, score_item
from .profiles import BUILTIN, get_profile, resolve_profiles
from .sources import collect, parse_feed, parse_hn
from .briefing import briefing_dict, render_html, render_markdown

__version__ = "1.0.0"
__all__ = ["Item", "Profile", "Scored", "balance", "dedupe", "route_item",
           "score_item", "BUILTIN", "get_profile", "resolve_profiles",
           "collect", "parse_feed", "parse_hn", "briefing_dict",
           "render_html", "render_markdown", "__version__"]
