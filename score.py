"""Grades the saved runs and writes runs/index.json, which the page reads.

python score.py            grade everything and rewrite the index
python score.py --check    fail if the index is out of date or a submitted run breaks a rule
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from rules import check_bets, check_brief

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs"
INDEX = RUNS / "index.json"


def read(p: Path):
    return json.loads(p.read_text())


def broken(brief, bets, intake: dict, past: list[dict]) -> list[str]:
    if not isinstance(brief, dict):
        return ["No brief."]
    return check_brief(brief, intake) + check_bets({"bets": bets}, brief, past)


def mark(step: dict) -> str:
    """One word per step, for the little map of a run."""
    tool, result = step["action"]["tool"], step["result"]
    if tool == "ask_human":
        return "ask"
    if isinstance(result, dict):
        return "pass" if result.get("passed") else "fail"
    if tool == "submit":
        return "submit" if result.startswith("Submitted") else "fail"
    return "read" if tool == "read_past_bets" else "fail"


def row(path: Path, case: dict | None) -> dict:
    run = read(path)
    marks = [mark(s) for s in run["steps"]]
    for a in reversed(run["answers"]):
        marks.insert(a["after_step"], "answer")
    out = {
        "file": path.relative_to(RUNS).as_posix(),
        "feature": run["intake"]["feature"],
        "group": path.parent.name,
        "tier": (run["brief"] or {}).get("launch_tier"),
        "status": run["status"],
        "first_bet": run["bets"][0]["title"] if run["bets"] else None,
        "marks": marks,
        "failed_checks": sum(m == "fail" for m in marks),
        "broken": broken(run["brief"], run["bets"], run["intake"], run["past_bets"]) if run["brief"] else ["No brief."],
    }
    if case:
        out["should_ask"] = case["should_ask"]
        out["asked_right"] = ("ask" in marks) == case["should_ask"]
        out["finished_right"] = (
            run["status"] in ("waiting for approval", "approved") and not out["broken"] and out["tier"] in case["tier"]
        )
    return out


def one_pass(path: Path, case: dict, past: list[dict]) -> dict:
    reply = read(path)
    if "question" in reply:
        return {"case": case["id"], "asked": True, "should_ask": case["should_ask"], "broken": []}
    problems = broken(reply.get("brief"), reply.get("bets"), case["intake"], past)
    return {"case": case["id"], "asked": False, "should_ask": case["should_ask"], "broken": problems}


def grade() -> dict:
    cases = {c["id"]: c for c in read(ROOT / "test_cases.json")}
    past = read(ROOT / "data" / "past_bets.json")
    return {
        "runs": [row(RUNS / "test" / f"{i}.json", c) for i, c in cases.items()]
        + [row(p, None) for p in sorted((RUNS / "history").glob("*.json"))],
        "one_pass": [one_pass(RUNS / "one_pass" / f"{i}.json", c, past) for i, c in cases.items()],
    }


def main() -> None:
    new = grade()
    if "--check" in sys.argv:
        stale = read(INDEX) != new
        bad = [r["file"] for r in new["runs"] if r["status"] == "waiting for approval" and r["broken"]]
        if stale or bad:
            sys.exit(f"Index out of date: {stale}. Submitted runs that break a rule: {bad or 'none'}")
    else:
        INDEX.write_text(json.dumps(new, indent=1, ensure_ascii=False) + "\n")
    for r in new["runs"]:
        print(f"{r['file']:<36}{r['status']:<22}{' '.join(r['marks'])}")
    test = [r for r in new["runs"] if r["group"] == "test"]
    print(f"\nAsked when it should, and only then: {sum(r['asked_right'] for r in test)} of {len(test)}")
    print(f"Finished with the right tier and no broken rules: {sum(r['finished_right'] for r in test)} of {len(test)}")
    wrote = [r for r in new["one_pass"] if not r["asked"]]
    print(f"One pass, no checks: {sum(not r['broken'] for r in wrote)} of {len(wrote)} finished plans broke no rules")


if __name__ == "__main__":
    main()
