"""The house rules a program can check.

Each function returns a list of plain sentences saying what's wrong. An empty list means it passed. The agent reads
the sentences and fixes the work. These rules catch broken plans. They can't tell a dull idea from a good one, which
is why a person approves everything.
"""

from __future__ import annotations

import math
import re

HYPE = """seamless robust leverage empower cutting-edge game-changer transformative unlock supercharge elevate
revolutioniz best-in-class world-class delight frictionless effortless""".split()
CHANNELS = """in-app|release notes|email|csm|battlecard|help|webinar|partner|trade association|direct mail"""
TIERS = ("major", "standard", "quiet")
POOLS = {"customers": 1400, "prospects": 5200}  # from skills/halden_voice.md


def words(x) -> int:
    return len(x.split()) if isinstance(x, str) else 0


def text_of(x) -> str:
    if isinstance(x, dict):
        return " ".join(text_of(v) for v in x.values())
    if isinstance(x, list):
        return " ".join(text_of(v) for v in x)
    return x if isinstance(x, str) else ""


def style(work) -> list[str]:
    t = text_of(work).lower()
    out = [f"Hype word: {w}." for w in HYPE if w in t or w.replace("-", " ") in t]
    return out + (["Has an em dash."] if "—" in t else [])


def rows(work: dict, key: str, fields: dict[str, int], out: list[str]) -> list[dict]:
    """The list at work[key], after checking each row is an object with enough words in each field."""
    items = work.get(key)
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        out.append(f"'{key}' has to be a list of objects.")
        return []
    for n, item in enumerate(items, 1):
        short = [f for f, least in fields.items() if words(item.get(f)) < least]
        if short:
            out.append(f"{key} {n}: {', '.join(short)} is missing or too thin to use.")
    return items


def check_brief(brief: dict, intake: dict) -> list[str]:
    out: list[str] = []
    tier = brief.get("launch_tier")
    if tier not in TIERS:
        return ["launch_tier has to be major, standard or quiet."]
    if words(brief.get("tier_reason")) < 6:
        out.append("tier_reason doesn't defend the tier.")
    if not 8 <= words(brief.get("positioning")) <= 40:
        out.append("The positioning sentence has to be 8 to 40 words, so a dispatcher could repeat it.")

    segments = rows(brief, "segments", {"name": 1, "who": 4, "message": 4, "proof_needed": 3}, out)
    if tier == "quiet" and len(segments) != 1:
        out.append(f"A quiet release needs one segment. This has {len(segments)}.")
    if not 1 <= len(segments) <= 3:
        out.append(f"One to three segments. This has {len(segments)}.")
    if intake["pricing_impact"] == "tier gate" and not re.search(
        r"below|starter|lower plan|not on (pro|enterprise)|mov(e|ing) up|upgrad", text_of(segments).lower()
    ):
        out.append("The feature is gated to a plan, and no segment is the shops below that plan.")

    channels = rows(brief, "channels", {"channel": 1, "play": 4, "timing": 1}, out)
    names = [str(c.get("channel", "")).lower() for c in channels]
    out += [f"Halden doesn't have this channel: {n}." for n in names if not re.search(CHANNELS, n)]
    if tier == "quiet" and not (
        len(names) == 2 and any("release" in n for n in names) and any("help" in n for n in names)
    ):
        out.append("A quiet release gets two channels: release notes and the help center.")
    if tier != "quiet" and not 4 <= len(names) <= 6:
        out.append(f"A {tier} release gets four to six channels. This has {len(names)}.")
    for c in channels:
        name, play, when = (str(c.get(k, "")).lower() for k in ("channel", "play", "timing"))
        if (
            re.search(r"csm|in-app|webinar", name)
            and "before" in when
            and re.search(r"\b(walk|show|shows|review|set up|turn on|their own)\b", play)
            and not re.search(r"pilot|beta|early access|sample|demo account|preview|book", play)
        ):
            out.append(f"{c['channel']}: customers can't use the feature before launch. Use a demo account or a pilot.")
    if tier != "quiet" and (tier == "major" or intake["pricing_impact"] == "add-on"):
        email = [str(c.get("timing", "")).lower() for c in channels if "email" in str(c.get("channel", "")).lower()]
        if not any(re.search(r"before|launch day|day of|launch week", t) for t in email):
            out.append("Customers need an email on or before launch day when the launch is major or costs extra.")
    if tier == "major":
        plays = text_of(channels).lower()
        missing = [
            w
            for w, rx in (("customer story", r"story"), ("sales kickoff", r"kickoff|kick off"))
            if not re.search(rx, plays)
        ]
        if missing:
            out.append(f"A major launch has to plan its {' and its '.join(missing)}.")

    risks = rows(brief, "risks", {"kind": 1, "risk": 5, "signal": 4}, out)
    if not 1 <= len(risks) <= 4:
        out.append(f"One to four risks. This has {len(risks)}.")
    if intake["pricing_impact"] != "none" and not any(r.get("kind") == "pricing" for r in risks):
        out.append("The price or plan changes, and no risk is marked as a pricing risk.")
    proof = brief.get("sales_proof")
    if (
        not isinstance(proof, list)
        or any(words(p) < 3 for p in proof)
        or (tier != "quiet" and not 3 <= len(proof) <= 5)
    ):
        out.append(
            "sales_proof has to be a list of three to five things sales will ask for (none for a quiet release)."
        )
    return out + style(brief)


def accounts_needed(a: float, b: float) -> int:
    """Accounts per side to tell a% from b%: 80% power, 5% two sided. The standard two proportion formula."""
    p, q = a / 100, b / 100
    m = (p + q) / 2
    top = 1.96 * math.sqrt(2 * m * (1 - m)) + 0.84 * math.sqrt(p * (1 - p) + q * (1 - q))
    return math.ceil((top / (p - q)) ** 2)


def same(a: str, b: str) -> bool:
    return re.sub(r"\W+", " ", a.lower()).strip() == re.sub(r"\W+", " ", b.lower()).strip()


def check_bets(work: dict, brief: dict, past: list[dict]) -> list[str]:
    out: list[str] = []
    fields = {"title": 2, "hypothesis": 12, "change": 4, "comparison": 4, "metric": 3, "owner_role": 1}
    bets = rows(work, "bets", fields, out)
    quiet = brief.get("launch_tier") == "quiet"
    if quiet and len(bets) > 1:
        out.append(f"A quiet release gets one bet at most. This has {len(bets)}.")
    if not quiet and not 3 <= len(bets) <= 5:
        out.append(f"Three to five bets. This has {len(bets)}.")
    for b in bets:
        t = b.get("title", "A bet")
        h = str(b.get("hypothesis", "")).lower()
        if not (h.startswith("if ") and " then " in h and " because " in h):
            out.append(f"{t}: write the hypothesis as If ..., then ..., because ...")
        if re.search(r"\b(the brief|past bet|earlier bet|the segment)\b", h):
            out.append(
                f"{t}: the reason has to be something true about the customer's day, not about our own paperwork."
            )
        if not re.search(
            r"half|split|holdout|hold out|control|random|alternat|other (shops|accounts)",
            str(b.get("comparison", "")).lower(),
        ):
            out.append(f"{t}: nobody is left out, so you couldn't tell if the change did anything.")
        out += read_check(t, b)
        out += history_check(t, b, past)
        if not (isinstance(b.get("window_weeks"), int) and 2 <= b["window_weeks"] <= 6):
            out.append(f"{t}: the window has to be two to six weeks.")
        if not all(isinstance(b.get(k), int) and 1 <= b[k] <= 5 for k in ("impact", "effort")):
            out.append(f"{t}: impact and effort are whole numbers from 1 to 5.")
    if sum(b.get("kind") == "wording" for b in bets) > 2:
        out.append(
            "More than two bets only change wording. Test something bigger: the offer, the audience, the timing."
        )
    for b in bets:
        if b.get("measures") not in ("money", "use", "attention"):
            out.append(f"{b.get('title', 'A bet')}: measures has to be money, use or attention.")
    if bets and not quiet and all(b.get("measures") == "attention" for b in bets):
        out.append("No bet measures money or use. Clicks alone don't pay for the feature.")
    return out + style(work)


def read_check(title: str, b: dict) -> list[str]:
    a, z, n = (b.get(k) for k in ("baseline_pct", "target_pct", "accounts_per_side"))
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (a, z, n)):
        return [f"{title}: baseline_pct, target_pct and accounts_per_side have to be numbers."]
    if not (0 < a < 100 and 0 < z < 100 and a != z):
        return [f"{title}: the baseline and target have to be two different percentages between 0 and 100."]
    pool = POOLS.get(str(b.get("pool")))
    if not pool:
        return [f"{title}: pool has to be customers or prospects."]
    if not 0 < n <= pool / 2:
        return [f"{title}: Halden has {pool:,} {b['pool']}, so a side can't be {n:,}."]
    if b.get("read") not in ("decisive", "directional"):
        return [f"{title}: read has to be decisive or directional."]
    need = accounts_needed(a, z)
    if b["read"] == "decisive" and n < need:
        return [
            f"{title}: telling {a:g}% from {z:g}% takes about {need:,} accounts a side, and this has {n:,}. "
            "Look for a bigger change, or call it directional."
        ]
    return []


def history_check(title: str, b: dict, past: list[dict]) -> list[str]:
    on = b.get("builds_on")
    lost = [p["title"] for p in past if p["result"] == "lost"]
    if on is not None:
        if not isinstance(on, dict) or not any(same(str(on.get("title", "")), p["title"]) for p in past):
            return [f"{title}: builds_on names a bet that isn't in the history."]
        if any(same(on["title"], x) for x in lost) and words(on.get("what_changed")) < 5:
            return [f"{title}: that bet lost. Say what's different this time."]
    elif any(same(str(title), x) for x in lost):
        return [f"{title}: this already ran and lost."]
    return []
