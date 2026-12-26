import pytest

from store.database import Database
from store.errors import RunNotFound
from store.run_store import RunStore
from types_schemas.llm import Message, Run


@pytest.fixture
def path(tmp_path):
    return tmp_path / "test.db"


def waiting_run():
    return Run(id="run-1", objective="Check", status="waiting_approval", active_seconds=0.1)


def test_another_store_can_load_the_latest_version(path):
    run = waiting_run()
    store = RunStore(Database(path))
    store.save(run)
    run.messages.append(Message(role="user", content="Xin chào"))
    store.save(run)
    assert RunStore(Database(path)).load("run-1") == run


def test_unknown_run(path):
    with pytest.raises(RunNotFound):
        RunStore(Database(path)).load("nope")


def test_only_the_first_claim_wins(path):
    store = RunStore(Database(path))
    store.save(waiting_run())
    first, second = store.load("run-1"), store.load("run-1")
    assert store.claim(first) is True
    assert store.claim(second) is False


def test_claim_fails_if_the_run_moved_on_to_another_approval(path):
    store = RunStore(Database(path))
    store.save(waiting_run())
    old = store.load("run-1")
    newer = store.load("run-1")
    newer.messages.append(Message(role="tool", content="done", tool_call_id="i1"))
    store.save(newer)
    assert store.claim(old) is False
    assert store.claim(newer) is True
