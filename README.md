# Halden GTM Desk

A small, hosted demo of the loop I ran as a product marketer. A feature comes in. A structured GTM brief comes out. The brief becomes scored marketing bets, and the approved bets land in a campaign queue. It runs in a browser on invented data for a fictional company called Halden, which sells field service software to commercial HVAC contractors. The point is that you can watch the whole workflow run in about three minutes without installing anything.

**Live demo: [halden-gtm-desk.onrender.com](https://halden-gtm-desk.onrender.com)** (free tier, so the first load after a quiet spell takes about a minute while it wakes; it replays three prepared examples, written ahead of time, and makes no model calls; run it with your own key to see live output).

![Halden GTM Desk after a brief and two approved bets](docs/screenshot.png)

Everything on the page is made up. No employer's code, customers, numbers or briefs are in here. I rebuilt the pattern from scratch so a reader can watch it run.

## The agent

`agent.py` is the part that decides things for itself. It gets an intake and picks its own next step until the work is ready for a person.

- **Looks at what was tried before.** It searches past bets, with whether they won or lost and why.
- **Checks its own work.** It grades each draft against the rules in `evals/rubric.py`, reads what failed and fixes it.
- **Asks when a fact is missing.** One question to a person, then it carries on with the answer.
- **Can't approve itself.** The code refuses work that fails a check, stops the agent after 14 steps, and puts nothing in the queue until a person approves it. When a bet finishes, its result goes back into the history the agent searches.

```bash
python agent.py run callback-tracker                  # uses your Claude Code login, no API key needed
python agent.py answer runs/<file>.json "$15 a truck" # when it stops to ask
python agent.py approve runs/<file>.json
```

### How it did

Twelve real runs are saved in [`runs/`](runs), exactly as the model returned them. You can step through them at `/runs`.

| Round | Cases | Passed | What happened |
|---|---|---|---|
| 1 | 8 | 6 | It asked what the Pro plan costs in two cases where the plan's name was enough. |
| 2 | 4 | 4 | I changed one rule in `skills/agent.md`. Both misses passed, and the two cases that should stop and ask still did. |

In round 1 it also failed one of its own checks, for not naming the pricing risk, then fixed it and passed.

**What this doesn't show.** It's a small test with one run per case, and I reran only the four cases the rule touches. The checks catch broken rules, not dull ideas. The runs used Claude Sonnet 5.6, driven one step at a time by a Claude agent, so your results through Claude Code or the API may differ.

## The loop on the page

```mermaid
flowchart LR
  A[Intake form<br/>feature, who asked, window, pricing impact] --> B[GTM brief<br/>tier, positioning, 3 segments,<br/>channel plan, risks, sales proof]
  B --> C[Marketing bets<br/>hypothesis, one change, win target,<br/>window, impact and effort scores]
  C --> D[Campaign queue<br/>owner, due week, status]
  S[(skills/*.md<br/>version-controlled instructions)] --> B
  S --> C
```

1. **Intake.** A product manager fills in five fields. Three Halden examples are one click away.
2. **Brief.** The model writes the brief from the intake. It picks a launch tier and gives the reason, writes a positioning sentence a dispatcher could repeat, names three audience segments with the message for each and the proof it needs, lays out a channel plan with timing, lists risks with the signal that each is happening, and ends with what sales will ask for. It renders as a document and every line is editable; the edited brief is what the next step reads.
3. **Bets.** From the brief, four to six bets. Each changes one thing, states a hypothesis, sets a win target before it starts, has a fixed window, and carries a 1 to 5 score on impact and effort. Sorted by impact, then effort.
4. **Queue.** Approved bets go into a queue with an invented owner, a due week and a status. State lives in the browser, so there's no account and no database.
5. **Prompt and skills.** A panel on the page shows the exact system prompt and the skill files the run used.

## Run it locally in ten minutes

```bash
git clone https://github.com/kylewhatnall/halden-gtm-desk
cd halden-gtm-desk
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # optional: add ANTHROPIC_API_KEY for live runs
uvicorn app:app --reload --env-file .env
```

Open http://127.0.0.1:8000. Without a key the app runs in offline mode and replays three prepared examples, so you can click through the whole loop. With a key it calls the model and streams the output.

The page and the agent share the same skill files and rubric.

Tests run offline by default and never touch the network:

```bash
pip install -r requirements-dev.txt
pytest                 # offline, replays the examples
pytest --live          # adds one real brief and one real bets call
```

## How it's built

- Python 3.11, FastAPI, the Anthropic Python SDK with streaming, and one `index.html` with vanilla JavaScript. No build step.
- `skills/halden_voice.md`, `skills/brief.md` and `skills/bets.md` are the instructions the model loads. To change the output you edit markdown and commit it. The tests check that the examples follow those rules (tier names, segment counts, no hype words, a win target on every bet).
- `examples/` holds three intakes with their brief and bets. Offline mode replays them; the live test checks that a real call produces the same shape.
- The API key stays on the server. If you host it with a key, it has a daily cap (40 runs by default) and a per address cap (5 an hour), both set by environment variables. When a cap is hit the page says so and points at the code.
- `render.yaml`, `fly.toml` and a `Dockerfile` cover two hosts. GitHub Actions runs lint and tests on every push.

## Deploy

**Render.** Create a Blueprint from this repo; `render.yaml` defines the service. Add `ANTHROPIC_API_KEY` in the dashboard. The free plan sleeps between visits, which is fine for a demo.

**Fly.** `fly launch --copy-config --no-deploy`, then `fly secrets set ANTHROPIC_API_KEY=...` and `fly deploy`. The config scales to zero when idle.

The caps live in memory and reset when the host restarts, so they slow a stranger down and don't fully stop one. Set a spend limit in the Anthropic console before you put a key on a public URL.

## Why it works this way

I built the production pattern for a software company, and this repo is its shape rebuilt from scratch on invented data.

**Intake comes before the brief because the brief is only as good as the question.** Most launch briefs go wrong at the start. Nobody wrote down who asked for the feature or whether it touches pricing, so the brief positions a tier gate as a free improvement and sales finds out on a call. Five fields up front fix most of that.

**The tier decision is the most useful sentence in the brief.** Deciding that something is a quiet release, and saying why, saves more time than any amount of polish on a major launch. The skill file makes the model choose and defend the tier before it writes anything else.

**Bets carry a target before they start.** A campaign that gets measured after the fact can't lose, so it can't teach anything. Every bet here has one change, a number to beat, and a window. In production the queue is where you find out which ones become permanent.

**Prompts are files in the repo.** The instructions are markdown with a diff history. When the output drifts you read the diff. The prompt panel on the page exists so a technical reader can see that without cloning anything.

**What to measure in production.** Time from intake to an approved brief. Share of bets that hit their target. Share of winning bets that become the permanent play. Those three tell you whether the loop is working better than the meetings it replaced.

## Checking a prompt change before it ships

The skill files are the product, so a change to one gets graded before it merges. `evals/rubric.py` encodes the house rules as deterministic checks (tier chosen and defended, three segments, a channel count that fits the tier, a pricing risk when pricing is touched, every bet with a hypothesis in the right form and a numeric target with a baseline, no hype words). `evals/cases.json` holds the three example intakes plus three harder ones: a bug fix that should land quiet, a revenue-share feature that must be major and name the pricing risk, and a tier-gated convenience feature.

```bash
python3 evals/run.py            # grades the prepared examples, no key needed
python3 evals/run.py --live -n 2   # calls the model twice per case, then grades
```

Each run writes a scorecard to `evals/results/` and fails under 85/100, or when any case breaks a must pass rule such as the wrong tier. No live scorecard is published here yet. The offline score only grades the prepared examples, so it says nothing about a model. The `evals` workflow in Actions runs the live version on demand with the repository's `ANTHROPIC_API_KEY` secret and posts the scorecard to the job summary. The offline rubric runs in CI on every push, so the examples can't drift from the rules either.

Design notes and the choices I'd still make differently are in [docs/pattern.md](docs/pattern.md).

## License

MIT. Halden, its products, customers and numbers are fictional.
