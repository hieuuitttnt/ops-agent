from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from api.app import create_app
from api.rate_limiter import RateLimiter
from core_model.rule_llm import RuleLLM
from tests.helpers import make_harness
from tools.mock_tools import MockTools


@pytest.fixture
def tools():
    return MockTools()


@pytest.fixture
def client(tmp_path, tools):
    llm = RuleLLM(list(tools.services))
    harness = make_harness(tmp_path / "test.db", llm, tools)
    return TestClient(create_app(harness))


def start(client, objective):
    response = client.post("/runs", json={"objective": objective})
    assert response.status_code == 201
    return response.json()


def test_healthy_service_completes_and_can_be_read_again(client):
    run = start(client, "Check user-login")
    assert (run["status"], run["pending_call"]) == ("completed", None)
    assert "operational" in run["answer"]
    assert client.get(f"/runs/{run['id']}").json() == run


def test_objective_without_a_service_searches_articles(client):
    assert "Report export times out" in start(client, "Why is the export slow?")["answer"]


@pytest.mark.parametrize(("approved", "incidents"), [(True, 1), (False, 0)])
def test_decide_once(client, tools, approved, incidents):
    run = start(client, "Check email-worker")
    assert run["status"] == "waiting_approval"
    assert run["pending_call"]["arguments"]["severity"] == "high"

    url = f"/runs/{run['id']}/approval"
    body = {"call_id": run["pending_call"]["id"], "approved": approved}
    response = client.post(url, json=body)
    assert (response.status_code, response.json()["status"]) == (200, "completed")
    assert client.post(url, json=body).status_code == 409
    assert len(tools.incidents) == incidents


def test_events(client):
    run = start(client, "Check user-login")
    events = client.get(f"/runs/{run['id']}/events").json()
    assert events[0]["type"] == "run_started"
    assert events[-1]["type"] == "run_finished"


@pytest.mark.parametrize("objective", ["", "   ", "x" * 5001, None])
def test_bad_objective(client, objective):
    assert client.post("/runs", json={"objective": objective}).status_code == 422


def test_approved_must_be_a_real_boolean(client):
    body = {"call_id": "x", "approved": "yes"}
    assert client.post("/runs/any/approval", json=body).status_code == 422


def test_unknown_run(client):
    body = {"call_id": "x", "approved": True}
    assert client.get("/runs/nope").status_code == 404
    assert client.get("/runs/nope/events").status_code == 404
    assert client.post("/runs/nope/approval", json=body).status_code == 404


def test_too_many_new_runs(tmp_path, tools):
    now = [0.0]
    harness = make_harness(tmp_path / "test.db", RuleLLM(list(tools.services)), tools)
    limiter = RateLimiter(max_requests=2, window_seconds=60, clock=lambda: now[0])
    client = TestClient(create_app(harness, limiter))

    run = start(client, "Check email-worker")
    now[0] = 30
    start(client, "Check user-login")
    now[0] = 45.5
    refused = client.post("/runs", json={"objective": "Check user-login"})
    assert (refused.status_code, refused.headers["Retry-After"]) == (429, "15")

    # A human can still read the waiting run and decide on it.
    url = f"/runs/{run['id']}"
    assert client.get(url).status_code == 200
    body = {"call_id": run["pending_call"]["id"], "approved": True}
    assert client.post(f"{url}/approval", json=body).status_code == 200

    # Only the first request is older than 60 seconds now, so there is room for one more.
    now[0] = 60
    start(client, "Check user-login")
    assert client.post("/runs", json={"objective": "Check user-login"}).status_code == 429


def test_refused_request_does_not_create_a_run(tmp_path, tools):
    harness = make_harness(tmp_path / "test.db", RuleLLM(list(tools.services)), tools)
    client = TestClient(create_app(harness, RateLimiter(max_requests=1)))
    start(client, "Check user-login")
    harness.start = lambda objective: pytest.fail("a refused request reached the harness")
    assert client.post("/runs", json={"objective": "Check user-login"}).status_code == 429


def test_rate_limit_with_simultaneous_requests():
    limiter = RateLimiter(max_requests=20)

    def is_accepted(_):
        try:
            limiter.check()
        except HTTPException:
            return False
        return True

    with ThreadPoolExecutor(16) as pool:
        assert sum(pool.map(is_accepted, range(200))) == 20
