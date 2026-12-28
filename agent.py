"""The launch desk agent.

One loop. The model picks a tool, the code runs it, and the model reads the result. It drafts, checks its own work
against evals/rubric.py, fixes what failed, asks a person when a fact is missing, and submits for approval. The
limits live in code, so the model can't talk its way past them:

- it can't submit work that fails a check, or that it changed after the last check
- it can't submit without looking at past bets first
- it stops after MAX_STEPS and says what still fails
- nothing reaches the queue until a person approves it

    python agent.py run callback-tracker                  one case, through your Claude Code login
    python agent.py run callback-tracker --via api        the same through the API, with ANTHROPIC_API_KEY
    python agent.py answer runs/<file>.json "It's $15"    answer its question and let it carry on
    python agent.py approve runs/<file>.json              put its bets in the queue
    python agent.py result "Bet title" won "What we learned"
    python agent.py start callback-tracker               let another agent drive: prints the prompt, then
    python agent.py step runs/<file>.json action.json    takes one action at a time through the same checks
    python agent.py eval                                  every case, then a scorecard
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "evals"))
from rubric import must_pass, score_bets, score_brief  # noqa: E402

MODEL = os.environ.get("HALDEN_MODEL", "claude-sonnet-5-6")
MAX_STEPS = 14
SKILLS = ("halden_voice", "agent", "brief", "bets")
TOOLS = ("search_past_bets", "check_brief", "check_bets", "ask_human", "submit")
ACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "why": {"type": "string", "description": "One sentence on why this step comes next"},
        "tool": {"type": "string", "enum": list(TOOLS)},
        "input": {"type": "object"},
    },
    "required": ["why", "tool", "input"],
}

Model = Callable[[str, str], str]  # (system prompt, transcript) -> JSON text for one action


def system_prompt() -> str:
    skills = "\n\n".join((ROOT / "skills" / f"{s}.md").read_text() for s in SKILLS)
    return skills + (
        "\n\n# Reply format\nReply with one JSON object and nothing else: "
        '{"why": "one sentence", "tool": "tool name", "input": {...}}. One tool per reply. '
        "The JSON schemas above describe what goes inside check_brief and check_bets."
    )


def skills_version() -> str:
    return hashlib.sha256(system_prompt().encode()).hexdigest()[:10]


# ---------------------------------------------------------------- tools


def past_bets() -> list[dict]:
    return json.loads((ROOT / "data" / "past_bets.json").read_text())


def search_past_bets(query: str) -> list[dict]:
    """Plain word overlap. Eight bets don't need a vector database."""
    words = {w.rstrip("s") for w in re.findall(r"[a-z]{4,}", query.lower())}
    scored = [
        (len(words & {w.rstrip("s") for w in re.findall(r"[a-z]{4,}", json.dumps(b).lower())}), b) for b in past_bets()
    ]
    return [b for n, b in sorted(scored, key=lambda x: -x[0]) if n][:4]


def expectations(intake: dict) -> dict:
    """What the agent may be graded on while it works. The eval's expected tier is never shown to it."""
    return {"pricing_risk": intake["pricing_impact"] != "none"}


def failures(kind: str, work: dict, run: dict) -> list[str]:
    exp = expectations(run["intake"])
    try:
        if kind == "brief":
            hard = [x for x in must_pass(work, {"bets": [{"win_target": "1"}]}, exp)]
            return hard + [x for x in score_brief(work, exp)[2] if x not in hard]
        hard = [x for x in must_pass(run["brief"] or {}, work, exp) if x.startswith(("a bet", "filler"))]
        return hard + score_bets(work, run["brief"])[2]
    except (AttributeError, TypeError, KeyError) as e:
        return [f"{kind}: not in the shape the schema asks for ({type(e).__name__})"]


def use_tool(run: dict, tool: str, args: dict) -> object:
    if tool == "search_past_bets":
        run["searched"] = True
        return search_past_bets(str(args.get("query", ""))) or "Nothing similar on record."
    if tool in ("check_brief", "check_bets"):
        kind = tool.removeprefix("check_")
        work = args.get(kind)
        if kind == "bets" and isinstance(work, list):
            work = {"bets": work}
        if not isinstance(work, dict):
            return f"Nothing to check. Put the {kind} in input.{kind}."
        if kind == "bets" and run["open"].get("brief", ["not checked"]):
            return "Get the brief to pass first. The bets are written from it."
        run[kind] = work
        run["open"][kind] = failures(kind, work, run)
        if kind == "brief":  # bets written from an older brief don't count
            run["bets"], run["open"]["bets"] = None, ["not checked"]
        return {"passed": not run["open"][kind], "fix": run["open"][kind]}
    if tool == "ask_human":
        run["status"], run["question"] = "waiting for an answer", str(args.get("question", "")).strip()
        return "Waiting for a person."
    if tool == "submit":
        if not run["searched"]:
            return "Refused. Look at past bets first."
        still = [f"{k}: {x}" for k in ("brief", "bets") for x in run["open"].get(k, ["not checked"])]
        if still:
            return {"refused": "These still fail.", "fix": still}
        run["status"] = "waiting for approval"
        return "Submitted. A person decides from here."
    return f"There's no tool called {tool}. Use one of: {', '.join(TOOLS)}."


# ---------------------------------------------------------------- the loop


def new_run(case_id: str, intake: dict, via: str = "test") -> dict:
    return {
        "case": case_id,
        "intake": {k: v for k, v in intake.items() if k != "example_id"},
        "status": "running",
        "model": MODEL,
        "via": via,
        "skills_version": skills_version(),
        "steps": [],
        "answers": [],
        "question": None,
        "searched": False,
        "brief": None,
        "bets": None,
        "open": {"brief": ["not checked"], "bets": ["not checked"]},
    }


def transcript(run: dict) -> str:
    out = ["INTAKE", json.dumps(run["intake"], indent=2)]
    for i, s in enumerate(run["steps"], 1):
        out += [f"\nSTEP {i}", json.dumps(s["action"]), "RESULT", json.dumps(s["result"])]
        out += [f"PERSON ANSWERED: {a['text']}" for a in run["answers"] if a["after_step"] == i]
    left = MAX_STEPS - len(run["steps"])
    return "\n".join(out) + f"\n\n{left} steps left. What's your next step?"


def parse_action(text: str) -> dict:
    a = json.loads(text[text.index("{") : text.rindex("}") + 1])
    if not isinstance(a.get("tool"), str) or not isinstance(a.get("input", {}), dict):
        raise ValueError("no tool in the reply")
    return {"why": str(a.get("why", "")), "tool": a["tool"], "input": a.get("input", {})}


def work(run: dict, model: Model) -> dict:
    """Carry on until the run is submitted, needs a person, or is out of steps. Every step is kept."""
    run["status"], run["question"] = "running", None
    while run["status"] == "running":
        one_step(run, model(system_prompt(), transcript(run)))
    return run


def one_step(run: dict, reply: str) -> object:
    """Apply a single reply to a run. work() and the step command both go through here."""
    try:
        action = parse_action(reply)
        result = use_tool(run, action["tool"], action["input"])
    except ValueError as e:  # includes bad JSON
        action = {"why": "", "tool": "unreadable reply", "input": {"text": reply[:400]}}
        result = f"That wasn't one JSON object with a tool ({e}). Try again."
    run["steps"].append({"action": action, "result": result})
    if run["status"] == "running" and len(run["steps"]) >= MAX_STEPS:
        run["status"] = "gave up"
    return result


def answer(run: dict, text: str, model: Model) -> dict:
    if run["status"] != "waiting for an answer":
        raise SystemExit(f"This run isn't waiting for an answer. It's {run['status']}.")
    run["answers"].append({"after_step": len(run["steps"]), "text": text})
    return work(run, model)


# ---------------------------------------------------------------- people decide


def approve(run: dict, queue_file: Path) -> int:
    if run["status"] != "waiting for approval":
        raise SystemExit(f"Nothing to approve. This run is {run['status']}.")
    queue = json.loads(queue_file.read_text()) if queue_file.exists() else []
    queue += [{**b, "feature": run["intake"]["feature"], "status": "queued"} for b in run["bets"]["bets"]]
    queue_file.write_text(json.dumps(queue, indent=2) + "\n")
    run["status"] = "approved"
    return len(run["bets"]["bets"])


def record_result(title: str, outcome: str, learned: str, queue_file: Path, history_file: Path) -> None:
    """A finished bet goes into the history the agent searches next time."""
    queue = json.loads(queue_file.read_text()) if queue_file.exists() else []
    bet = next((b for b in queue if b["title"].lower() == title.lower() and b["status"] == "queued"), None)
    if not bet:
        raise SystemExit(f"No queued bet called '{title}'.")
    bet["status"] = outcome
    history = json.loads(history_file.read_text())
    history.append({"title": bet["title"], "change": bet["change"], "result": outcome, "learned": learned})
    queue_file.write_text(json.dumps(queue, indent=2) + "\n")
    history_file.write_text(json.dumps(history, indent=2) + "\n")


# ---------------------------------------------------------------- models


def claude_code(system: str, prompt: str) -> str:
    """Uses the Claude Code login on this machine. Runs in an empty folder with no tools, settings or MCP servers."""
    cmd = ["claude", "-p", "--output-format", "json", "--model", MODEL, "--system-prompt", system]
    cmd += ["--json-schema", json.dumps(ACTION_SCHEMA), "--tools", "", "--setting-sources", ""]
    cmd += ["--strict-mcp-config", "--no-session-persistence"]
    with tempfile.TemporaryDirectory() as empty:
        p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=empty, timeout=600)
    try:
        out = json.loads(p.stdout)
    except ValueError:
        raise SystemExit(f"Claude Code didn't answer: {(p.stderr or p.stdout)[:400]}") from None
    if out.get("is_error"):
        raise SystemExit(f"Claude Code stopped: {out.get('result') or out.get('terminal_reason')}")
    return json.dumps(out["structured_output"]) if out.get("structured_output") else out.get("result", "")


def api(system: str, prompt: str) -> str:
    from anthropic import Anthropic

    m = Anthropic().messages.create(
        model=MODEL, max_tokens=6000, system=system, messages=[{"role": "user", "content": prompt}]
    )
    return "".join(b.text for b in m.content if b.type == "text")


MODELS: dict[str, Model] = {"claude-code": claude_code, "api": api}


# ---------------------------------------------------------------- cases, scorecard, command line


def cases() -> list[dict]:
    out = []
    for c in json.loads((ROOT / "evals" / "cases.json").read_text()):
        if c.get("from_example"):
            ex = (json.loads(p.read_text()) for p in (ROOT / "examples").glob("*.json"))
            c["intake"] = next(e["intake"] for e in ex if e["id"] == c["id"])
        out.append(c)
    return out


def grade(run: dict, case: dict) -> dict:
    """Two questions: did it ask when it should have, and does the finished work hold up against the expected tier?"""
    asked = any(s["action"]["tool"] == "ask_human" for s in run["steps"])
    should = bool(case.get("should_ask"))
    revised = sum(1 for s in run["steps"] if isinstance(s["result"], dict) and s["result"].get("passed") is False)
    problems = []
    if asked != should:
        problems.append("asked when it had what it needed" if asked else "didn't ask for the missing fact")
    if run["status"] == "waiting for approval":
        problems += must_pass(run["brief"], run["bets"], case.get("expect"))
    elif not (should and run["status"] == "waiting for an answer"):
        problems.append(run["status"])
    return {
        "case": case["id"],
        "ok": not problems,
        "asked": asked,
        "steps": len(run["steps"]),
        "failed_checks": revised,
        "problems": problems,
    }


def scorecard(rows: list[dict], via: str, skills: str = "") -> str:
    good = sum(r["ok"] for r in rows)
    out = [
        f"# Agent scorecard",
        "",
        f"{good} of {len(rows)} cases passed. Model {MODEL}, run through {via}, skills {skills or skills_version()}.",
        "",
        "| Case | Passed | Asked | Steps | Checks failed along the way | What went wrong |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        out.append(
            f"| {r['case']} | {'yes' if r['ok'] else 'NO'} | {'yes' if r['asked'] else 'no'} | {r['steps']} | "
            f"{r['failed_checks']} | {'; '.join(r['problems']) or 'nothing'} |"
        )
    return "\n".join(out) + "\n"


def next_free(folder: Path, name: str, ext: str) -> Path:
    """callback-tracker_1.json, then _2, and so on. Nothing gets overwritten."""
    n = 1
    while (folder / f"{name}_{n}.{ext}").exists():
        n += 1
    return folder / f"{name}_{n}.{ext}"


def save(run: dict, path: Path | None = None) -> Path:
    path = path or next_free(ROOT / "runs", run["case"], "json")
    path.write_text(json.dumps(run, indent=2) + "\n")
    return path


def report(run: dict, path: Path) -> None:
    for i, s in enumerate(run["steps"], 1):
        r = s["result"]
        note = (
            ("passed" if r["passed"] else "failed: " + "; ".join(r["fix"][:3]))
            if isinstance(r, dict) and "passed" in r
            else ""
        )
        print(f"{i:>2}. {s['action']['tool']:<17} {s['action']['why'][:90]}" + (f"\n      {note}" if note else ""))
    print(
        f"\n{run['status'].capitalize()}." + (f" {run['question']}" if run["question"] else "") + f"\nSaved to {path}"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "answer", "eval"):
        p = sub.add_parser(name)
        p.add_argument("--via", choices=MODELS, default="claude-code")
        if name != "eval":
            p.add_argument("target")
        if name == "answer":
            p.add_argument("text")
    sub.add_parser("approve").add_argument("target")
    sub.add_parser("score", help="grade runs already saved").add_argument("files", nargs="+")
    sub.add_parser("start").add_argument("target")
    p = sub.add_parser("step")
    p.add_argument("target")
    p.add_argument("action")
    p = sub.add_parser("result")
    p.add_argument("title")
    p.add_argument("outcome", choices=("won", "lost"))
    p.add_argument("learned")
    a = ap.parse_args()
    queue = ROOT / "data" / "queue.json"

    if a.cmd == "run":
        case = next((c for c in cases() if c["id"] == a.target), None)
        if not case:
            sys.exit("No such case. Try: " + ", ".join(c["id"] for c in cases()))
        run = work(new_run(case["id"], case["intake"], a.via), MODELS[a.via])
        report(run, save(run))
    elif a.cmd == "score":
        runs = [json.loads(Path(f).read_text()) for f in a.files]
        by_id = {c["id"]: c for c in cases()}
        print(scorecard([grade(x, by_id[x["case"]]) for x in runs], runs[0]["via"], runs[0]["skills_version"]))
    elif a.cmd == "start":
        case = next(c for c in cases() if c["id"] == a.target)
        run = new_run(case["id"], case["intake"], "subagent")
        print(system_prompt(), "\n" + transcript(run), f"\nRun file: {save(run)}", sep="\n")
    elif a.cmd == "step":
        path = Path(a.target)
        run = json.loads(path.read_text())
        if run["status"] != "running":
            sys.exit(f"This run is {run['status']}.")
        result = one_step(run, Path(a.action).read_text())
        save(run, path)
        print(
            json.dumps(result, indent=2),
            f"Status: {run['status']}. {MAX_STEPS - len(run['steps'])} steps left.",
            sep="\n",
        )
    elif a.cmd == "answer":
        path = Path(a.target)
        run = answer(json.loads(path.read_text()), a.text, MODELS[a.via])
        report(run, save(run, path))
    elif a.cmd == "approve":
        path = Path(a.target)
        run = json.loads(path.read_text())
        print(f"{approve(run, queue)} bets queued.")
        save(run, path)
    elif a.cmd == "result":
        record_result(a.title, a.outcome, a.learned, queue, ROOT / "data" / "past_bets.json")
        print("Saved. The agent will find it next time it looks.")
    else:
        rows = []
        for case in cases():
            print(f"{case['id']}...", flush=True)
            run = work(new_run(case["id"], case["intake"], a.via), MODELS[a.via])
            save(run)
            rows.append(grade(run, case))
        text = scorecard(rows, a.via)
        next_free(ROOT / "evals" / "results", "agent", "md").write_text(text)
        print("\n" + text)


if __name__ == "__main__":
    main()
