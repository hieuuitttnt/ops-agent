import pytest

from tests.helpers import (
    call,
    calls,
    incident_call,
    make_scripted_harness,
    search_call,
    status_call,
)

DONE = {"text": "All done"}


@pytest.fixture
def db(tmp_path):
    return tmp_path / "test.db"


def test_status_then_search_then_answer(db):
    harness, _, _ = make_scripted_harness(db, [calls(status_call()), calls(search_call()), DONE])
    run = harness.start("Check email-worker")
    assert (run.status, run.answer, run.steps) == ("completed", "All done", 3)
    assert [m.role for m in run.messages] == [
        "user", "assistant", "tool", "assistant", "tool", "assistant",
    ]  # fmt: skip


def test_llm_sees_both_results_of_two_calls(db):
    harness, llm, _ = make_scripted_harness(db, [calls(status_call(), search_call()), DONE])
    harness.start("Check email-worker")
    status, search = llm.seen[1][-2:]
    assert (status.tool_call_id, search.tool_call_id) == ("s1", "k1")
    assert '"status":"down"' in status.content
    assert "Email queue is not moving" in search.content


def test_llm_sees_a_tool_error_and_can_go_on(db):
    harness, llm, _ = make_scripted_harness(db, [calls(status_call(service="nope")), DONE])
    assert harness.start("Check nope").status == "completed"
    assert llm.seen[1][-1].content.startswith("ERROR tool_error")


def test_endless_tool_calls_hit_the_step_limit(db):
    replies = [calls(status_call(f"s{n}")) for n in range(10)]
    harness, llm, _ = make_scripted_harness(db, replies, max_steps=4)
    run = harness.start("Loop")
    assert (run.status, run.steps, len(llm.seen)) == ("limit_exceeded", 4, 4)
    assert "step limit" in run.reason


def test_time_limit_is_checked_before_tools_too(db):
    times = iter([0, 1, 61, 61])  # start, before the LLM, after the LLM, before the tool
    harness, _, _ = make_scripted_harness(db, [calls(status_call())], clock=lambda: next(times))
    run = harness.start("Slow")
    assert (run.status, run.active_seconds) == ("limit_exceeded", 61)
    assert "time limit" in run.reason
    assert run.messages[-1].role == "assistant"  # the tool did not run


def test_time_limit_is_checked_before_asking_the_llm(db):
    times = iter([0, 61])  # start, before the LLM
    harness, llm, _ = make_scripted_harness(db, [DONE], clock=lambda: next(times))
    assert harness.start("Slow").status == "limit_exceeded"
    assert llm.seen == []


def test_one_bad_reply_is_corrected(db):
    harness, llm, _ = make_scripted_harness(db, ["{not json", '{"text": "ok"}'])
    run = harness.start("Hi")
    assert (run.status, run.answer, run.steps) == ("completed", "ok", 2)
    assert "invalid" in llm.seen[1][-1].content


@pytest.mark.parametrize("value", ["\ud800", object(), b"x", float("nan")])
def test_reply_that_cannot_be_stored_as_json_is_a_bad_reply(db, value):
    bad_reply = calls(call("x1", "search_knowledge_base", query=value))
    harness, _, _ = make_scripted_harness(db, [bad_reply, DONE])
    run = harness.start("Hi")
    assert (run.status, run.steps) == ("completed", 2)
    assert harness.get_run(run.id) == run


def test_three_bad_replies_in_a_row_fail(db):
    harness, _, _ = make_scripted_harness(db, [None, "{", {"text": ""}, DONE])
    run = harness.start("Hi")
    assert (run.status, run.steps) == ("failed", 3)


def test_a_good_reply_resets_the_bad_reply_count(db):
    harness, _, _ = make_scripted_harness(db, [None, None, calls(status_call()), None, None, DONE])
    assert harness.start("Hi").status == "completed"


def test_reused_call_id_is_a_bad_reply(db):
    harness, llm, _ = make_scripted_harness(
        db, [calls(status_call("x")), calls(incident_call("x")), DONE]
    )
    run = harness.start("Hi")
    assert run.status == "completed"
    assert "already used" in llm.seen[2][-1].content


def test_llm_exception_fails_the_run_without_details(db):
    harness, _, _ = make_scripted_harness(db, [ConnectionError("secret-host refused")])
    run = harness.start("Hi")
    assert run.status == "failed"
    assert "secret-host" not in run.reason
