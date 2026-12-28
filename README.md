# Halden GTM Desk

An agent that turns a feature request into a launch brief and a set of marketing bets. It reads what was tried before, checks its own work, asks when a fact is missing, and stops for a person at the end.

**[Watch a real run](https://halden-gtm-desk.onrender.com)** (it's on a free server, so the first load can take a minute)

![A run from request to handover, with a failed check and the fix](docs/run.gif)

Halden is an invented company that sells software to commercial HVAC contractors. Its customers and numbers are invented too. The runs are real.

## What it does

1. Gets a request with five fields: the feature, what it does, who asked, when, and whether the price changes.
2. Asks one question if something it needs is missing, then waits.
3. Reads every finished bet, with what won, what lost and why.
4. Writes the brief and runs it through the rules. Fixes what fails.
5. Does the same for the bets.
6. Hands both to a person. It can't approve anything, and the code refuses work that breaks a rule.

When a bet finishes, you record what happened, and the agent reads that next time.

## How it did

A separate Claude agent wrote eight new requests and marked which ones were missing a fact. They were committed before any run.

| | |
|---|---|
| Asked a question when it should, and only then | 7 of 8 |
| Finished with the right launch size and no broken rules | 8 of 8 |
| Runs where a check caught something first | 4 of 8 |

The miss was a financing feature that pays contractors when the job is done. It wanted to know who had confirmed that. I'd call that a fair question, but the label said it had enough.

**Does the history change what it does?** I ran one request four times and changed a single past bet, a demo that uses the customer's own jobs. When the history said the demo won, it was the first bet both times. When the history said it lost, the agent dropped it both times.

**Do the checks help?** I also had Claude do the eight requests in one pass, with the same instructions and no checks. It asked the same four questions. Of the four plans it finished, three broke no rules. So most of the quality comes from the instructions. The checks catch the rest, and they mean a broken plan can't reach a person by accident.

You can [step through every run](https://halden-gtm-desk.onrender.com/runs) or read the files in [`runs/`](runs).

## What this doesn't show

- It's one run per request, with invented requests and one model, Claude Sonnet 5.6.
- The rules catch broken plans, not dull ones. A person still has to judge the idea.
- Claude agents drove these runs one step at a time through `agent.py step`. When a run stopped for an answer, a second agent picked it up from the saved file. The `run` command uses the same code, but I haven't tested it with a live model.
- For the three requests with a missing fact, the answers were written along with the requests. The answer to the extra question was written afterward.
- An earlier version of this page said the agent had once fixed a missing pricing risk. That was wrong. It had named the risk, and the check only looked for certain words. The checks don't work that way anymore.

## A rule worth stealing

A bet has to say who doesn't get the change, and how many accounts are on each side. The code works out how many it needs. In one run the agent planned to tell 12% from 20% with 300 accounts a side:

> Show a card on the dispatch board: telling 12% from 20% takes about 329 accounts a side, and this has 300. Look for a bigger change, or call it directional.

It moved to 340. A small test is still allowed, as long as it's labeled as a hint.

## Run it

```bash
git clone https://github.com/kylewhatnall/halden-gtm-desk
cd halden-gtm-desk
python3 agent.py cases                             # example requests
python3 agent.py run fleet-tracking                # uses your Claude Code login
python3 agent.py answer runs/fleet-tracking_1.json '$20 a truck a month'
python3 agent.py approve runs/fleet-tracking_1.json
```

To use an API key instead, run `pip install anthropic`, set `ANTHROPIC_API_KEY` and add `--via api`. To try your own feature, give `run` a JSON file with the same five fields.

To see the page on your machine: `pip install -r requirements.txt`, then `uvicorn app:app`.

## Where things are

| File | What's in it |
|---|---|
| [`skills/`](skills) | The instructions the agent reads. Change these to change the marketing. |
| [`rules.py`](rules.py) | The house rules, as plain Python |
| [`agent.py`](agent.py) | The loop, the tools and the limits |
| [`score.py`](score.py) | Grades the saved runs |
| [`data/past_bets.json`](data/past_bets.json) | The history it reads |
| [`test_cases.json`](test_cases.json) | The eight test requests |

## License

Built with Claude Code. MIT. The Barlow font is under the [SIL Open Font License](fonts/LICENSE).
