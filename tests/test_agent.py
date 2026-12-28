import copy
import json

import pytest
from fastapi.testclient import TestClient

import agent
from app import app
from rules import accounts_needed, check_bets, check_brief

REQUEST = {
    "feature": "Truck Map",
    "what": "Shows each truck on the board. $20 a truck a month.",
    "asked_by": "Nine accounts",
    "launch_window": "March",
    "pricing_impact": "add-on",
}
BRIEF = {
    "launch_tier": "major",
    "tier_reason": "It costs extra, so sales has a reason to call every account.",
    "positioning": "Your dispatcher sees which truck is closest before she sends anyone.",
    "segments": [
        {
            "name": "Busy boards",
            "who": "Owners with ten or more trucks out",
            "message": "Send the closest truck, not a guess",
            "proof_needed": "One shop's drive time before and after",
        }
    ],
    "channels": [
        {"channel": "customer email", "play": "Owner gets the price and what it does", "timing": "launch day"},
        {"channel": "release notes", "play": "Short note with one picture", "timing": "launch day"},
        {"channel": "sales battlecard", "play": "Sales kickoff, run by the sales lead", "timing": "one week before"},
        {"channel": "help center", "play": "Setup article and a customer story", "timing": "launch day"},
    ],
    "risks": [
        {
            "kind": "pricing",
            "risk": "Owners think the map should be free",
            "signal": "Replies that ask why it costs extra",
        }
    ],
    "sales_proof": ["A shop that will talk", "Drive time saved in a pilot", "How it compares to a tracker"],
}
BET = {
    "title": "Show their own trucks in the call",
    "kind": "offer",
    "hypothesis": "If we show an owner last week's routes, then more will add the map, because he knows which ran long.",
    "change": "The CSM opens with their own routes",
    "comparison": "Half the accounts get it and half get the usual demo, picked at random",
    "metric": "Accounts that add the paid map within 30 days",
    "measures": "money",
    "pool": "customers",
    "baseline_pct": 8,
    "target_pct": 20,
    "accounts_per_side": 150,
    "read": "decisive",
    "builds_on": None,
    "window_weeks": 4,
    "impact": 4,
    "effort": 2,
    "owner_role": "CSM lead",
}
BETS = [BET, {**BET, "title": "Call before the email"}, {**BET, "title": "Offer a two week pilot"}]
PAST = json.loads(agent.PAST_BETS.read_text())


def act(tool, **kw):
    return json.dumps({"why": "because", "tool": tool, "input": kw})


def script(*replies):
    left = list(replies)
    return lambda system, prompt: left.pop(0)


def finished():
    model = script(act("read_past_bets"), act("check_brief", brief=BRIEF), act("check_bets", bets=BETS), act("submit"))
    return agent.work(agent.new_run("t", REQUEST), model)


def test_a_good_run_ends_with_a_person():
    assert finished()["status"] == "waiting for approval"


def test_submit_is_refused_until_everything_passes():
    run = agent.new_run("t", REQUEST)
    assert "past bets" in agent.one_step(run, act("submit"))
    agent.one_step(run, act("read_past_bets"))
    assert agent.one_step(run, act("submit"))["refused"]
    agent.one_step(run, act("check_brief", brief={**BRIEF, "risks": []}))
    assert agent.one_step(run, act("submit"))["refused"]
    assert run["status"] == "running"


def test_a_new_brief_throws_out_the_old_bets():
    run = agent.new_run("t", REQUEST)
    for a in (act("read_past_bets"), act("check_brief", brief=BRIEF), act("check_bets", bets=BETS)):
        agent.one_step(run, a)
    agent.one_step(run, act("check_brief", brief=BRIEF))
    assert run["bets"] is None and agent.one_step(run, act("submit"))["refused"]


def test_an_answer_reaches_the_model_and_resets_the_checks():
    run = agent.new_run("t", REQUEST)
    agent.one_step(run, act("check_brief", brief=BRIEF))
    assert "no question" in agent.one_step(run, act("ask_human", question=" "))
    agent.one_step(run, act("ask_human", question="What does it cost?"))
    assert run["status"] == "waiting for an answer"
    agent.give_answer(run, "$20 a truck")
    assert "PERSON ANSWERED: $20 a truck" in agent.transcript(run)
    assert run["open"]["brief"] == [agent.UNCHECKED]


@pytest.mark.parametrize("reply", ["hello", "{}", '{"tool": 3}', act("rm"), "[" * 100_000 + "{" * 100_000 + "}"])
def test_bad_replies_are_kept_and_the_run_carries_on(reply):
    run = agent.new_run("t", REQUEST)
    agent.one_step(run, reply)
    assert run["status"] == "running" and len(run["steps"]) == 1


def test_it_runs_out_of_steps_even_when_it_keeps_asking():
    run = agent.new_run("t", REQUEST)
    for _ in range(agent.MAX_STEPS):
        agent.one_step(run, act("ask_human", question="Why?"))
        if run["status"] == "waiting for an answer":
            agent.give_answer(run, "Because")
    assert run["status"] == "out of steps"


def test_only_an_approved_run_reaches_the_queue_and_results_go_back(tmp_path):
    queue, past = tmp_path / "q.json", tmp_path / "p.json"
    past.write_text("[]")
    with pytest.raises(SystemExit):
        agent.approve(agent.new_run("t", REQUEST), queue)
    assert agent.approve(finished(), queue) == 3
    agent.record_result("call before the email", "lost", "Nobody picked up.", queue, past)
    assert json.loads(past.read_text())[0]["result"] == "lost"
    with pytest.raises(SystemExit):
        agent.record_result("call before the email", "won", "Twice", queue, past)


def test_the_examples_pass():
    assert check_brief(BRIEF, REQUEST) == []
    assert check_bets({"bets": BETS}, BRIEF, PAST) == []


@pytest.mark.parametrize(
    "change, says",
    [
        ({"launch_tier": "huge"}, "launch_tier"),
        ({"positioning": "purple bananas"}, "positioning"),
        ({"segments": "everyone"}, "segments"),
        ({"channels": BRIEF["channels"][:2]}, "four to six"),
        ({"channels": [{**BRIEF["channels"][0], "channel": "TikTok"}] + BRIEF["channels"][1:]}, "tiktok"),
        ({"risks": [{**BRIEF["risks"][0], "kind": "quality"}]}, "pricing risk"),
        ({"sales_proof": "a story"}, "sales_proof"),
        ({"tier_reason": "It will supercharge the way every owner sees his trucks."}, "supercharge"),
    ],
)
def test_the_brief_rules(change, says):
    assert says in " ".join(check_brief({**BRIEF, **change}, REQUEST))


@pytest.mark.parametrize(
    "change, says",
    [
        ({"comparison": "Every account gets the new demo"}, "nobody is left out"),
        ({"baseline_pct": "11% or so"}, "have to be numbers"),
        ({"target_pct": 9}, "accounts a side"),
        ({"accounts_per_side": 2000}, "1,400"),
        ({"builds_on": {"title": "Skywriting", "what_changed": "x"}}, "isn't in the history"),
        ({"builds_on": {"title": "Postcard to dispatch offices", "what_changed": ""}}, "that bet lost"),
        ({"title": "Postcard to dispatch offices"}, "already ran and lost"),
        ({"window_weeks": 12}, "two to six weeks"),
        ({"hypothesis": "Owners like maps and will surely want to buy one for every truck."}, "If ..."),
    ],
)
def test_the_bet_rules(change, says):
    bets = copy.deepcopy(BETS)
    bets[0].update(change)
    assert says in " ".join(check_bets({"bets": bets}, BRIEF, PAST))


def test_clicks_alone_are_not_enough():
    bets = [{**b, "measures": "attention"} for b in BETS]
    assert "Clicks alone" in " ".join(check_bets({"bets": bets}, BRIEF, PAST))


def test_a_small_test_can_run_if_it_says_so():
    assert check_bets({"bets": [{**BET, "target_pct": 9, "read": "directional"}] + BETS[1:]}, BRIEF, PAST) == []


def test_the_sample_size_formula():
    # Published tables give 199 a side for 10% against 20%, at 80% power and a 5% two sided test.
    assert 195 <= accounts_needed(10, 20) <= 200


def test_the_page_and_every_run_it_lists_load():
    web = TestClient(app)
    assert "<h1" in web.get("/").text and web.get("/runs").status_code == 200
    index = web.get("/runs/index.json").json()
    assert index["runs"] and all(web.get("/runs/" + r["file"]).status_code == 200 for r in index["runs"])
