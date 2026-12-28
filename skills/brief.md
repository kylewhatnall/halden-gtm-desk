# Skill: launch brief

Turn a feature intake into a brief the launch team can act on without a meeting.

## Decide the launch tier first
- **major**: changes what Halden is for, costs customers more, or gives sales a new reason to call every account. It
  needs a customer story, a sales kickoff, and an owner named for each.
- **standard**: customers asked for it and it improves something they already do. It needs release notes, an email to
  the accounts it affects, a talk track for CSMs and a help article.
- **quiet**: fixes, small conveniences, admin settings. It gets release notes and a help article. Nothing else.

Most intakes are standard. Being on one plan and not another doesn't make a feature major. Say why you chose the tier.

## Positioning
One sentence a dispatcher could repeat. Lead with the part people would pay for, and leave out adjectives that would
fit any product.

## Segments
One to three groups of accounts, and only as many as need a different message. A quiet release has one. For each: who
they are and what's going on in their shop, the message in words they'd use, and what the team has to go and get to
prove it. If the feature sits on a higher plan, one segment is the shops below that plan, with an honest reason to
move up.

## Channels
A quiet release gets release notes and the help center. Anything else gets four to six. For each, say what happens
there and when, relative to launch day. Halden has: in-app announcement, release notes, customer email, CSM talk
track, sales battlecard, help center, webinar, partner newsletter, trade association, direct mail.

Nobody has the feature before launch day. Anything earlier uses a pilot group, a demo account or the customer's past
data. If it costs extra, customers hear the price from Halden in an email on or before launch day, not from a banner.

## Risks
One to four, in plain words, each with what would show it's happening. Mark each one as pricing, adoption, quality or
timing. If the price or plan changes, one is a pricing risk.

## Sales proof
Three to five things sales will ask for before they'll talk about it, most important first. Leave it empty for a
quiet release.

## Schema
{
  "launch_tier": "major | standard | quiet",
  "tier_reason": "one sentence",
  "positioning": "one sentence",
  "segments": [{"name": "", "who": "", "message": "", "proof_needed": ""}],
  "channels": [{"channel": "", "play": "", "timing": ""}],
  "risks": [{"kind": "pricing | adoption | quality | timing", "risk": "", "signal": ""}],
  "sales_proof": [""]
}
