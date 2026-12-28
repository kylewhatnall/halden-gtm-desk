"""An agent that takes a feature request to a launch brief and a set of marketing bets.

It picks its own next step: read past bets, draft, check the draft, ask a person, or submit. The code around it
decides what counts. It can't submit work that fails a rule, and it can't approve anything.

    python agent.py cases                              list the example requests
    python agent.py run callback-tracker               run one with your Claude Code login
    python agent.py run my_feature.json --via api      run your own, with ANTHROPIC_API_KEY
    python agent.py answer runs/x.json "$15 a truck"   answer its question and let it carry on
    python agent.py approve runs/x.json                put its bets in the queue
    python agent.py result "Bet title" won "What we learned"
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from rules import check_bets, check_brief, same

ROOT = Path(__file__).resolve().parent
PAST_BETS = ROOT / "data" / "past_bets.json"
QUEUE = ROOT / "data" / "queue.json"
MODEL = "claude-sonnet-5-6"
MAX_STEPS = 16
TOOLS = ("read_past_bets", "check_brief", "check_bets", "ask_human", "submit")
FIELDS = ("feature", "what", "asked_by", "launch_window", "pricing_impact")
UNCHECKED = "not checked yet"

Model = Callable[[str, str], str]  # (instructions, everything so far) -> JSON text for one action


def instructions(*names: str) -> str:
    return "\n\n".join((ROOT / "skills" / f"{n}.md").read_text() for n in names)


def system_prompt() -> str:
    return instructions("halden_voice", "agent", "brief", "bets") + (
        '\n\n# Reply format\nReply with one JSON object and nothing else: {"why": "one sentence", "tool": "tool name", '
        '"input": {...}}. One tool per reply.'
    )


# ---------------------------------------------------------------- a run


def new_run(name: str, intake: dict, past: list[dict] | None = None, model: str = MODEL, via: str = "test") -> dict:
    missing = [f for f in ("feature", "what", "pricing_impact") if not str(intake.get(f, "")).strip()]
    if missing:
        raise SystemExit(f"The request is missing: {', '.join(missing)}.")
    if intake["pricing_impact"] not in ("none", "add-on", "tier gate"):
        raise SystemExit("pricing_impact has to be none, add-on or tier gate.")
    return {
        "case": name,
        "intake": {f: intake.get(f) or "(left blank)" for f in FIELDS},
        "model": model,
        "via": via,
        "instructions": hashlib.sha256(system_prompt().encode()).hexdigest()[:10],
        "status": "running",
        "question": None,
        "answers": [],
        "steps": [],
        "read_past": False,
        "brief": None,
        "bets": None,
        "open": {"brief": [UNCHECKED], "bets": [UNCHECKED]},
        "past_bets": past if past is not None else json.loads(PAST_BETS.read_text()),
    }


def transcript(run: dict) -> str:
    """Everything the model gets to see. It has no memory besides this."""
    out = ["REQUEST", json.dumps(run["intake"], indent=2)]
    for i, s in enumerate(run["steps"], 1):
        out += [f"\nSTEP {i}", json.dumps(s["action"]), "RESULT", json.dumps(s["result"])]
        out += [f"PERSON ANSWERED: {a['text']}" for a in run["answers"] if a["after_step"] == i]
    return "\n".join(out) + f"\n\n{MAX_STEPS - len(run['steps'])} steps left. What's your next step?"


# ---------------------------------------------------------------- tools


def use_tool(run: dict, tool: str, args: dict) -> object:
    if tool == "read_past_bets":
        run["read_past"] = True
        return run["past_bets"][::-1]
    if tool == "check_brief":
        brief = args.get("brief")
        if not isinstance(brief, dict):
            return "Nothing to check. Put the brief in input.brief."
        run["brief"], run["open"]["brief"] = brief, check_brief(brief, run["intake"])
        run["bets"], run["open"]["bets"] = None, [UNCHECKED]  # bets written from an older brief don't count
        return {"passed": not run["open"]["brief"], "fix": run["open"]["brief"]}
    if tool == "check_bets":
        if run["open"]["brief"]:
            return "Get the brief to pass first. The bets are written from it."
        bets = args.get("bets")
        run["bets"] = bets["bets"] if isinstance(bets, dict) and "bets" in bets else bets
        run["open"]["bets"] = check_bets({"bets": run["bets"]}, run["brief"], run["past_bets"])
        return {"passed": not run["open"]["bets"], "fix": run["open"]["bets"]}
    if tool == "ask_human":
        question = str(args.get("question", "")).strip()
        if not question:
            return "There's no question here. Put it in input.question."
        run["status"], run["question"] = "waiting for an answer", question
        return "Waiting for a person."
    if tool == "submit":
        if not run["read_past"]:
            return "Refused. Read the past bets first."
        still = [f"{k}: {x}" for k, problems in run["open"].items() for x in problems]
        if still:
            return {"refused": "This isn't ready.", "fix": still}
        run["status"] = "waiting for approval"
        return "Submitted. A person decides from here."
    return f"There's no tool called {tool}. Use one of: {', '.join(TOOLS)}."


def one_step(run: dict, reply: str) -> object:
    """Apply one reply from the model to the run. Every step is kept, including the bad ones."""
    try:
        action = json.loads(reply[reply.index("{") : reply.rindex("}") + 1])
        if not isinstance(action.get("tool"), str) or not isinstance(action.get("input", {}), dict):
            raise ValueError("no tool in the reply")
        action = {"why": str(action.get("why", "")), "tool": action["tool"], "input": action.get("input", {})}
    except (ValueError, RecursionError) as e:
        action = {"why": "", "tool": "unreadable reply", "input": {"text": reply[:400]}}
        result: object = f"That wasn't one JSON object with a tool ({type(e).__name__}). Try again."
    else:
        result = use_tool(run, action["tool"], action["input"])
    run["steps"].append({"action": action, "result": result})
    if run["status"] != "waiting for approval" and len(run["steps"]) >= MAX_STEPS:
        run["status"] = "out of steps"
    return result


def give_answer(run: dict, text: str) -> None:
    if run["status"] != "waiting for an answer":
        raise SystemExit(f"This run isn't waiting for an answer. It's {run['status']}.")
    run["answers"].append({"after_step": len(run["steps"]), "text": text})
    run["status"], run["question"] = "running", None
    run["open"] = {"brief": [UNCHECKED], "bets": [UNCHECKED]}  # the answer may change both


def work(run: dict, model: Model, path: Path | None = None) -> dict:
    """Carry on until the work is submitted, needs a person, or runs out of steps."""
    while run["status"] == "running":
        one_step(run, model(system_prompt(), transcript(run)))
        if path:
            save(run, path)
    return run


# ---------------------------------------------------------------- what only a person can do


def approve(run: dict, queue_file: Path = QUEUE) -> int:
    if run["status"] != "waiting for approval":
        raise SystemExit(f"Nothing to approve. This run is {run['status']}.")
    queue = json.loads(queue_file.read_text()) if queue_file.exists() else []
    queue += [{**b, "feature": run["intake"]["feature"], "status": "queued"} for b in run["bets"]]
    queue_file.write_text(json.dumps(queue, indent=2) + "\n")
    run["status"] = "approved"
    return len(run["bets"])


def record_result(title: str, result: str, learned: str, queue_file: Path = QUEUE, past_file: Path = PAST_BETS) -> None:
    """A finished bet joins the history the agent reads next time."""
    queue = json.loads(queue_file.read_text()) if queue_file.exists() else []
    found = [b for b in queue if same(b["title"], title) and b["status"] == "queued"]
    if len(found) != 1:
        raise SystemExit(f"{len(found)} queued bets are called '{title}'.")
    bet = found[0]
    bet["status"] = result
    past = json.loads(past_file.read_text())
    past.append(
        {
            "title": bet["title"],
            "audience": bet["comparison"],
            "hypothesis": bet["hypothesis"],
            "target": f"{bet['metric']}: {bet['baseline_pct']}% to {bet['target_pct']}%",
            "result": result,
            "learned": learned,
            "feature": bet["feature"],
        }
    )
    queue_file.write_text(json.dumps(queue, indent=2) + "\n")
    past_file.write_text(json.dumps(past, indent=2) + "\n")


# ---------------------------------------------------------------- models


def claude_code(model: str) -> Model:
    """Uses the Claude Code login on this machine, in an empty folder with no tools, settings or servers."""

    def call(system: str, prompt: str) -> str:
        cmd = ["claude", "-p", "--output-format", "json", "--model", model, "--system-prompt", system]
        cmd += ["--tools", "", "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence"]
        with tempfile.TemporaryDirectory() as empty:
            p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=empty, timeout=600)
        try:
            out = json.loads(p.stdout)
        except ValueError:
            raise SystemExit(f"Claude Code didn't answer: {(p.stderr or p.stdout)[:400]}") from None
        if out.get("is_error"):
            raise SystemExit(f"Claude Code stopped: {out.get('result')}")
        return out.get("result", "")

    return call


def api(model: str) -> Model:
    def call(system: str, prompt: str) -> str:
        from anthropic import Anthropic

        m = Anthropic().messages.create(
            model=model, max_tokens=8000, system=system, messages=[{"role": "user", "content": prompt}]
        )
        return "".join(b.text for b in m.content if b.type == "text")

    return call


# ---------------------------------------------------------------- command line


def all_cases() -> list[dict]:
    return [c for f in ("cases.json", "test_cases.json") for c in json.loads((ROOT / f).read_text())]


def load_request(target: str) -> tuple[str, dict]:
    if target.endswith(".json"):
        return Path(target).stem, json.loads(Path(target).read_text())
    cases = {c["id"]: c["intake"] for c in all_cases()}
    if target not in cases:
        raise SystemExit("No such example. Try: " + ", ".join(cases))
    return target, cases[target]


def next_free(folder: Path, name: str) -> Path:
    n = 1
    while (folder / f"{name}_{n}.json").exists():
        n += 1
    return folder / f"{name}_{n}.json"


def save(run: dict, path: Path) -> None:
    path.write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n")


def show(run: dict, path: Path) -> None:
    for i, s in enumerate(run["steps"], 1):
        print(f"{i:>2}. {s['action']['tool']:<15} {s['action']['why']}")
        if isinstance(s["result"], dict) and s["result"].get("fix"):
            print("".join(f"      {x}\n" for x in s["result"]["fix"]), end="")
    print(f"\n{run['status'].capitalize()}. {run['question'] or ''}\nSaved to {path}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("cases")
    for name, args in {
        "run": ["request"],
        "answer": ["run", "text"],
        "approve": ["run"],
        "result": ["title", "outcome", "learned"],
        "start": ["request"],
        "step": ["run", "action"],
        "reply": ["run", "text"],
    }.items():
        hidden = {"start": "drive it by hand", "step": "apply one action file", "reply": "answer, without a model call"}
        p = sub.add_parser(name, help=hidden.get(name))
        for a in args:
            p.add_argument(a, choices=("won", "lost") if a == "outcome" else None)
        if name in ("run", "answer", "start"):
            p.add_argument("--via", choices=("claude-code", "api"), default="claude-code")
            p.add_argument("--model", default=os.environ.get("HALDEN_MODEL", MODEL))
            p.add_argument("--past", help="a different history file")
            p.add_argument("--out", default=str(ROOT / "runs"), help="folder to save the run in")
    a = ap.parse_args()

    if a.cmd == "cases":
        for c in all_cases():
            print(f"{c['id']:<26}{c['intake']['feature']}")
        return
    if a.cmd == "result":
        record_result(a.title, a.outcome, a.learned)
        print("Saved. The agent reads it next time.")
        return
    if a.cmd in ("run", "start"):
        name, intake = load_request(a.request)
        past = json.loads(Path(a.past).read_text()) if a.past else None
        run = new_run(name, intake, past, a.model, a.via if a.cmd == "run" else "a Claude agent, one step at a time")
        path = next_free(Path(a.out), name)
        save(run, path)
        if a.cmd == "start":
            print(system_prompt(), transcript(run), sep="\n\n")
            print(path, file=sys.stderr)
            return
        work(run, {"claude-code": claude_code, "api": api}[a.via](a.model), path)
        show(run, path)
        return

    path = Path(a.run)
    run = json.loads(path.read_text())
    if a.cmd == "step":
        if run["status"] != "running":
            sys.exit(f"This run is {run['status']}.")
        result = one_step(run, Path(a.action).read_text())
        print(json.dumps(result, indent=2, ensure_ascii=False))
        print(f"\nStatus: {run['status']}. {MAX_STEPS - len(run['steps'])} steps left.")
    elif a.cmd == "reply":
        give_answer(run, a.text)
        print("Saved.")
    elif a.cmd == "answer":
        give_answer(run, a.text)
        work(run, {"claude-code": claude_code, "api": api}[a.via](a.model), path)
        show(run, path)
    elif a.cmd == "approve":
        print(f"{approve(run)} bets queued.")
    save(run, path)


if __name__ == "__main__":
    main()
