import pytest

from harness.errors import ApprovalError
from store.errors import RunNotFound
from tests.helpers import calls, incident_call, make_scripted_harness

DONE = {"text": "All done"}


@pytest.fixture
def db(tmp_path):
    return tmp_path / "test.db"


def test_incident_waits_for_a_human(db):
    harness, _, tools = make_scripted_harness(db, [calls(incident_call())])
    run = harness.start("Open an incident")
    assert run.status == "waiting_approval"
    assert harness.pending_call(run).arguments["severity"] == "high"
    assert tools.incidents == []


def test_approve_creates_exactly_one_incident(db):
    harness, _, tools = make_scripted_harness(db, [calls(incident_call()), DONE])
    run = harness.start("Open an incident")
    run = harness.decide(run.id, "i1", approved=True)
    assert (run.status, harness.pending_call(run)) == ("completed", None)
    assert len(tools.incidents) == 1

    with pytest.raises(ApprovalError):
        harness.decide(run.id, "i1", approved=True)
    assert len(tools.incidents) == 1


def test_deny_creates_nothing_and_tells_the_llm(db):
    harness, llm, tools = make_scripted_harness(db, [calls(incident_call()), DONE])
    run = harness.start("Open an incident")
    assert harness.decide(run.id, "i1", approved=False).status == "completed"
    assert tools.incidents == []
    assert "user_denied" in llm.seen[1][-1].content


def test_wrong_call_id_changes_nothing(db):
    harness, _, tools = make_scripted_harness(db, [calls(incident_call())])
    run = harness.start("Open an incident")
    with pytest.raises(ApprovalError):
        harness.decide(run.id, "other", approved=True)
    assert harness.get_run(run.id).status == "waiting_approval"
    assert tools.incidents == []


def test_two_incidents_need_two_approvals(db):
    harness, _, tools = make_scripted_harness(
        db, [calls(incident_call("i1"), incident_call("i2")), DONE]
    )
    run = harness.start("Open two incidents")
    run = harness.decide(run.id, "i1", approved=True)
    assert (run.status, harness.pending_call(run).id) == ("waiting_approval", "i2")
    assert len(tools.incidents) == 1
    assert harness.decide(run.id, "i2", approved=True).status == "completed"
    assert len(tools.incidents) == 2


def test_invalid_incident_is_not_shown_to_a_human(db):
    harness, llm, _ = make_scripted_harness(db, [calls(incident_call(severity="urgent")), DONE])
    assert harness.start("Open an incident").status == "completed"
    assert "invalid_input" in llm.seen[1][-1].content


def test_waiting_for_a_human_does_not_use_up_time(db):
    time = [0]
    harness, _, _ = make_scripted_harness(db, [calls(incident_call()), DONE], clock=lambda: time[0])
    run = harness.start("Open an incident")
    time[0] = 10_000
    run = harness.decide(run.id, "i1", approved=True)
    assert (run.status, run.active_seconds) == ("completed", 0)


def test_time_used_before_the_approval_still_counts(db):
    # Before the approval: start, before the LLM, after the LLM, before the tool.
    # After it, the clock has moved on by 20: start, before the LLM.
    times = iter([0, 0, 50, 50, 1000, 1020])
    harness, _, _ = make_scripted_harness(
        db, [calls(incident_call()), DONE], clock=lambda: next(times)
    )
    run = harness.start("Open an incident")
    run = harness.decide(run.id, "i1", approved=True)
    assert (run.status, run.active_seconds) == ("limit_exceeded", 70)


def test_two_people_deciding_at_the_same_time(db, monkeypatch):
    harness, _, tools = make_scripted_harness(db, [calls(incident_call()), DONE])
    run = harness.start("Open an incident")
    seen_by_second_person = harness.get_run(run.id)
    harness.decide(run.id, "i1", approved=True)

    # The second person loaded the run before the first decision was saved.
    monkeypatch.setattr(harness.run_store, "load", lambda run_id: seen_by_second_person)
    with pytest.raises(ApprovalError, match="already decided"):
        harness.decide(run.id, "i1", approved=True)
    assert len(tools.incidents) == 1


def test_unknown_run(db):
    harness, _, _ = make_scripted_harness(db, [])
    with pytest.raises(RunNotFound):
        harness.decide("nope", "i1", approved=True)


def test_a_new_harness_can_continue_a_waiting_run(db):
    first, _, _ = make_scripted_harness(db, [calls(incident_call())])
    run = first.start("Open an incident")
    second, _, tools = make_scripted_harness(db, [DONE])
    assert second.decide(run.id, "i1", approved=True).status == "completed"
    assert len(tools.incidents) == 1


def test_events_of_a_run_with_approval(db):
    harness, _, _ = make_scripted_harness(db, [calls(incident_call()), DONE])
    run = harness.start("Open an incident")
    harness.decide(run.id, "i1", approved=True)
    assert [event["type"] for event in harness.get_events(run.id)] == [
        "run_started",
        "llm_replied",
        "approval_requested",
        "approval_decided",
        "tool_finished",
        "llm_replied",
        "run_finished",
    ]
