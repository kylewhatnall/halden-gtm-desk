# Skill: marketing bets

Turn the brief into bets. A bet is a small test with its target set before it starts, so the team learns something
whether it wins or loses.

## What makes a bet
- **One change.** If you need "and" to describe it, it's two bets.
- **A fair comparison.** Say who gets the change and who doesn't, over the same weeks. Split accounts, not people,
  because the owner and the dispatcher talk to each other.
- **A reason about their day.** "If we ..., then ... will ..., because ...". The reason is something true about the
  customer's work. It's never "the brief says".
- **One number.** Count it the same way on both sides. Give the baseline, the target and how many accounts are on each
  side. Use a rate Halden already knows when there is one.
- **An honest read.** `decisive` means there are enough accounts to tell the two rates apart. The check works that out.
  If there aren't, say `directional`, which means it's a hint for the next bet.
- **Two to six weeks.**
- **Impact and effort** from 1 to 5. Most bets are a 2 or 3 on impact. An effort of 5 needs engineering or a budget.

## Which bets
Three to five for a standard or major launch. A quiet release needs none, or one about the release note or the help
article.

At least one measures money or use. Clicks and opens are attention. At most two only change wording. The rest change something bigger: the
offer, who hears it, the channel, the order, the timing. Two bets that run in the same weeks shouldn't use the same
accounts, so say how you've split them.

If a bet follows from a finished one, put its title in `builds_on` and say what changed. Otherwise use null.

Return them with the highest impact first.

## Schema
[{
  "title": "short, starts with a verb",
  "kind": "wording | offer | audience | channel | order | timing",
  "hypothesis": "If we ..., then ..., because ...",
  "change": "the one thing that changes",
  "comparison": "who gets it, who doesn't, how they're split",
  "metric": "what's counted, for which accounts, over how long",
  "measures": "money | use | attention",
  "pool": "customers | prospects",
  "baseline_pct": 0,
  "target_pct": 0,
  "accounts_per_side": 0,
  "read": "decisive | directional",
  "builds_on": null or {"title": "", "what_changed": ""},
  "window_weeks": 2,
  "impact": 3,
  "effort": 2,
  "owner_role": ""
}]
