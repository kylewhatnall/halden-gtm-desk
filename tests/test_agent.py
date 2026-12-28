"""The agent's limits, tested with a scripted stand-in for the model. No network, no key."""

import copy
import json
from pathlib import Path

import pytest

import agent

ROOT = Path(agent.__file__).parent
EX = json.loads((ROOT / "examples" / "02_parts_on_truck.json").read_text())


def good():
    """The prepared example with its known rule breaks fixed, so it passes every check."""
    bets = copy.deepcopy(EX["bets"])
    for b in bets["bets"]:
        b["change"] = b["change"].replace(" and ", " plus ")
        if "against" not in b["win_target"]:
            b["win_target"] += " Against an assumed baseline of zero."
    return copy.deepcopy(EX["brief"]), bets


def act(tool, **kw):
    return json.dumps({"why": "test", "tool": tool, "input": kw})


def script(*replies):
    it = iter(replies)
    return lambda system, prompt: next(it)


def fresh():
    return agent.new_run("parts-on-truck", EX["intake"])


def test_drafts_fails_revises_and_submits():
    brief, bets = good()
    bad = {**brief, "segments": brief["segments"][:2]}
    run = agent.work(
        fresh(),
        script(
            act("search_past_bets", query="owners add-on"),
            act("check_brief", brief=bad),
            act("check_brief", brief=brief),
            act("check_bets", bets=bets),
            act("submit"),
        ),
    )
    assert run["status"] == "waiting for approval"
    assert run["steps"][1]["result"]["passed"] is False and "segments" in str(run["steps"][1]["result"]["fix"])
    assert run["steps"][2]["result"]["passed"] is True


def test_submit_is_refused_until_the_work_passes():
    brief, bets = good()
    run = agent.work(
        fresh(),
        script(
            act("submit"),
            act("search_past_bets", query="owners"),
            act("submit"),
            act("check_bets", bets=bets),
            act("check_brief", brief=brief),
            act("check_bets", bets=bets),
            act("submit"),
        ),
    )
    r = [s["result"] for s in run["steps"]]
    assert "past bets first" in r[0] and "refused" in r[2] and "brief to pass first" in r[3]
    assert run["status"] == "waiting for approval"


def test_changing_the_brief_throws_out_the_old_bets():
    brief, bets = good()
    replies = [act("search_past_bets", query="owners"), act("check_brief", brief=brief), act("check_bets", bets=bets)]
    replies += [act("check_brief", brief=brief), act("submit")]
    run = agent.work(fresh(), script(*replies, act("ask_human", question="stop here")))
    assert "bets: not checked" in run["steps"][4]["result"]["fix"]


def test_asks_a_person_and_carries_on_with_the_answer():
    run = agent.work(fresh(), script(act("ask_human", question="What will it cost?")))
    assert run["status"] == "waiting for an answer" and run["question"] == "What will it cost?"
    seen = []
    brief, bets = good()
    rest = script(
        act("search_past_bets", query="x owners"),
        act("check_brief", brief=brief),
        act("check_bets", bets=bets),
        act("submit"),
    )

    def model(system, prompt):
        seen.append(prompt)
        return rest(system, prompt)

    run = agent.answer(run, "$15 a truck", model)
    assert "PERSON ANSWERED: $15 a truck" in seen[0] and run["status"] == "waiting for approval"
    with pytest.raises(SystemExit):
        agent.answer(run, "again", model)


def test_stops_when_it_runs_out_of_steps_and_survives_bad_replies():
    run = agent.work(fresh(), lambda s, p: "I'd rather chat")
    assert run["status"] == "gave up" and len(run["steps"]) == agent.MAX_STEPS
    assert "one JSON object" in run["steps"][0]["result"]


def test_nothing_is_queued_without_approval_and_results_become_memory(tmp_path):
    queue, history = tmp_path / "q.json", tmp_path / "h.json"
    history.write_text("[]")
    run = fresh()
    with pytest.raises(SystemExit):
        agent.approve(run, queue)
    assert not queue.exists()
    run["brief"], run["bets"] = good()
    run["status"] = "waiting for approval"
    n = agent.approve(run, queue)
    title = run["bets"]["bets"][0]["title"]
    assert len(json.loads(queue.read_text())) == n
    agent.record_result(title, "lost", "Nobody opened it.", queue, history)
    assert json.loads(history.read_text())[0]["learned"] == "Nobody opened it."
    with pytest.raises(SystemExit):
        agent.record_result(title, "won", "twice", queue, history)


def test_odd_shapes_come_back_as_feedback_not_a_crash():
    run = fresh()
    for work in ({"segments": "two"}, {"segments": ["a"], "risks": 3}, {}):
        assert agent.use_tool(run, "check_brief", {"brief": work})["passed"] is False
    run["open"]["brief"] = []
    assert agent.use_tool(run, "check_bets", {"bets": {"bets": ["x"]}})["passed"] is False
    assert "no tool called" in agent.use_tool(run, "delete_everything", {})


def test_the_expected_tier_is_never_shown_to_the_agent():
    seen = []
    agent.work(
        agent.new_run("x", agent.cases()[0]["intake"]),
        lambda s, p: seen.append(s + p) or act("ask_human", question="?"),
    )
    assert "should_ask" not in seen[0] and '"expect"' not in seen[0]


def test_grade_checks_the_decision_to_ask():
    case = next(c for c in agent.cases() if c["id"] == "fleet-tracking")
    run = agent.work(agent.new_run(case["id"], case["intake"]), script(act("ask_human", question="Price?")))
    assert agent.grade(run, case)["ok"]
    assert not agent.grade(run, {**case, "should_ask": False})["ok"]
