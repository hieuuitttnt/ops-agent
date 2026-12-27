# Ops agent: design report

| Item | Link |
|---|---|
| Code | [github.com/hieuuitttnt/ops-agent](https://github.com/hieuuitttnt/ops-agent) |
| How to run and test | [README.md](../README.md) |
| Postman collection | [ops-agent.postman_collection.json](../postman/ops-agent.postman_collection.json) |
| Mock dataset | [HuggingFace: hieuwork/ops-agent-mock-data](https://huggingface.co/datasets/hieuwork/ops-agent-mock-data) |
| Test cases | [Appendix A](#appendix-a-test-cases), or the workbook in Vietnamese: [test-cases.xlsx](test-cases.xlsx) |

## 1. Summary

The harness takes an objective over HTTP and lets an LLM work on it with three mock tools. It is
built around three rules:

1. **The LLM is not trusted.** Its replies and tool arguments are validated before use.
2. **A tool failure is information, not a crash.** The LLM sees the error and can react to it.
3. **No incident is created without a human.** `create_incident` pauses the run until someone
   decides.

| Requirement | Where | Tests |
|---|---|---|
| Objective through an API | `api/` | `test_api.py` |
| LLM and tool loop | `harness/run_loop.py` | `test_run_loop.py` |
| Validate tool inputs and outputs | `executor/executor.py`, `types_schemas/schemas.py` | `test_executor.py`, `test_schemas.py` |
| State and history | `store/`, `harness/run_recorder.py` | `test_store.py` |
| Tool errors, timeouts, retries | `executor/` | `test_executor.py` |
| Malformed LLM replies | `harness/reply_parser.py` | `test_run_loop.py`, `test_llm_schemas.py` |
| Step and time limits | `harness/run_loop.py`, `harness/run_timer.py` | `test_run_loop.py`, `test_approval.py` |
| Approval before `create_incident` | `harness/harness.py`, `executor/executor.py` | `test_approval.py`, `test_executor.py` |
| Logs and traces | `store/event_store.py` | `test_approval.py`, `test_api.py` |

## 2. Technology

| Choice | Reason |
|---|---|
| Python 3.12+, no agent framework | the loop, state and safety rules are the task, so they are visible in the code |
| Pydantic | one definition for each input and output, and unknown fields are rejected |
| FastAPI and Uvicorn | small HTTP layer with generated docs at `/docs` |
| SQLite | saves state across restarts with nothing to install |
| pytest, ruff, uv | tests, linting, and locked dependencies |

## 3. Agent loop

```mermaid
flowchart TD
    A([Objective]) --> B{Step or time<br/>limit reached?}
    B -- yes --> L([limit_exceeded])
    B -- no --> C[Ask the LLM]
    C -- call fails --> F1([failed])
    C -- replies --> D{Valid reply?}
    D -- text only --> G([completed])
    D -- no --> M{3 bad replies<br/>in a row?}
    D -- tool calls --> H{Needs<br/>approval?}
    M -- yes --> F2([failed])
    M -- no --> J
    H -- no --> I[Run the tool]
    H -- yes --> K[waiting_approval]
    K -- approved --> I
    K -- denied --> J
    I --> J[Add the result or<br/>the error to the messages]
    J -- next round --> B

    classDef good fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
    classDef wait fill:#fef3c7,stroke:#d97706,color:#78350f
    class G good
    class L,F1,F2 bad
    class K wait
```

Green and red boxes end the run. The yellow box waits for a human.

The messages of a run are its state. The harness finds the next thing to do by looking for tool
calls that have no result yet. That is why a paused run can continue after a restart without a
separate "current step" that could disagree with the history.

Pausing means that the function returns. No thread or connection waits for the human.

| Limit | Default | Set in |
|---|---|---|
| LLM calls per run | 10 | `Harness(max_steps=...)` |
| Working time per run, not counting the wait for a human | 60 s | `Harness(max_seconds=...)` |
| Malformed replies in a row | 3 | `MAX_BAD_REPLIES` |
| Time per tool attempt | 5 s | `Executor(timeout=...)` |
| Attempts per tool call | 3, waiting 0.2 s then 0.4 s | `Executor(max_attempts=...)` |
| New runs, all callers together | 20 per 60 s, then status 429 with `Retry-After` | `RateLimiter(...)` |

A malformed reply also counts as a step, so a broken LLM cannot loop forever.

## 4. Error handling

The LLM receives each tool error as `ERROR <code>: <message>`.

| Problem | Code | Retried |
|---|---|---|
| Tool does not exist | `unknown_tool` | no |
| Bad arguments | `invalid_input` | no |
| Unknown service | `tool_error` | no |
| Read-only tool times out | `timeout` | yes |
| Read-only tool has a temporary error | `temporary_error` | yes |
| `create_incident` times out or has a temporary error | `outcome_unknown` | **no** |
| Tool returns data of the wrong shape | `invalid_output` | no |
| Any other exception | `internal_error` | no |
| Approval missing | `approval_required` | no |
| Human said no | `user_denied` | no |

`create_incident` is never retried automatically. A timeout does not prove that nothing happened,
so a retry could create the same incident twice.

Details of unexpected exceptions go to the server log only, not to the LLM or the API user.

## 5. Approval

- **Two checks.** The loop pauses before `create_incident`, and the executor also refuses to run it
  without approval. A bug in one does not remove the other.
- **Validated first.** A call with bad arguments goes back to the LLM. Nobody is asked to approve
  something that cannot run.
- **One decision, one action.** The human approves a specific `call_id`, and that call runs once,
  right away. Two incidents need two approvals.
- **No reused ids.** A reply that reuses an old `call_id` is rejected, so an old approval cannot
  match a new action.
- **Safe with two approvers.** One conditional SQL `UPDATE` claims the run, so only one decision
  wins. The other gets a 409.

## 6. Database

![The runs and events tables, joined from runs.id to events.run_id](database.svg)

One run has zero or more events. The diagram is drawn with Graphviz from
[database.dot](database.dot).

- **`runs`** holds the current state. A run is always read and written as a whole, so it is one
  JSON document. `status` is also a column because claiming an approval filters on it.
- **`events`** is the trace. Rows are only ever added. `run_id` is a foreign key to `runs.id` by
  design only: the table has no constraint, so SQLite does not enforce it.

The run is saved after every new message.

## 7. API

Base URL: `http://127.0.0.1:8000`. Requests and responses are JSON, and there is no login.

| Group | API | Purpose |
|---|---|---|
| [7.1 Runs](#71-runs) | `POST /runs` | Start a run |
| | `GET /runs/{id}` | Read a run |
| [7.2 Approval](#72-approval) | `POST /runs/{id}/approval` | Approve or deny the waiting action |
| [7.3 Trace](#73-trace) | `GET /runs/{id}/events` | Read what happened in a run |

[7.4](#74-shared-output-and-errors) describes the run object and the errors, which the groups share.
The examples are real requests and responses. While the server runs, `/docs` has a page to try the
API. Its generated schema does not list the 404 and 409 responses.

### 7.1 Runs

#### `POST /runs`: start a run

Works on the objective and answers when the run has finished or needs a human.

**Input**

| Field | In | Type | Required | Rules |
|---|---|---|---|---|
| `objective` | body | string | yes | 1 to 5000 characters, without the spaces around it |

**Output**

| Status | Body |
|---|---|
| 201 | The new [run](#run-object), also if it ended as `failed` or `limit_exceeded` |
| 422 | The body is not valid |
| 429 | More than 20 requests in 60 seconds, from all callers together |

A request refused with 422 because of a wrong field counts towards the 20. One with broken JSON
does not.

**Example input**

```bash
curl -X POST http://127.0.0.1:8000/runs \
  -H 'Content-Type: application/json' \
  -d '{"objective": "Check email-worker"}'
```

**Example output**: status 201

```json
{
  "id": "512873d324ae4ea089542bb3e775a72f",
  "objective": "Check email-worker",
  "status": "waiting_approval",
  "messages": [
    {"role": "user", "content": "Check email-worker", "tool_calls": [], "tool_call_id": null},
    {
      "role": "assistant",
      "content": "",
      "tool_calls": [
        {
          "id": "call-1",
          "name": "get_service_status",
          "arguments": {"service_name": "email-worker"}
        }
      ],
      "tool_call_id": null
    },
    {
      "role": "tool",
      "content": "{\"service_name\":\"email-worker\",\"status\":\"down\",\"checked_at\":\"2026-12-26T17:51:44.041786Z\"}",
      "tool_calls": [],
      "tool_call_id": "call-1"
    },
    {
      "role": "assistant",
      "content": "",
      "tool_calls": [
        {
          "id": "call-3",
          "name": "create_incident",
          "arguments": {
            "title": "email-worker is down",
            "description": "Found while working on: Check email-worker",
            "severity": "high"
          }
        }
      ],
      "tool_call_id": null
    }
  ],
  "steps": 2,
  "active_seconds": 0.015220520001093973,
  "answer": null,
  "reason": null,
  "pending_call": {
    "id": "call-3",
    "name": "create_incident",
    "arguments": {
      "title": "email-worker is down",
      "description": "Found while working on: Check email-worker",
      "severity": "high"
    }
  }
}
```

**Error example input**

```bash
curl -X POST http://127.0.0.1:8000/runs \
  -H 'Content-Type: application/json' \
  -d '{"objective": ""}'
```

**Error example output**: status 422

```json
{
  "detail": [
    {
      "type": "string_too_short",
      "loc": ["body", "objective"],
      "msg": "String should have at least 1 character",
      "input": "",
      "ctx": {"min_length": 1}
    }
  ]
}
```

#### `GET /runs/{id}`: read a run

**Input**

| Field | In | Type | Required | Rules |
|---|---|---|---|---|
| `id` | path | string | yes | The `id` from `POST /runs` |

**Output**

| Status | Body |
|---|---|
| 200 | The [run](#run-object) as it is now |
| 404 | No run has this id |

**Example input**

```bash
curl http://127.0.0.1:8000/runs/5b5dfaa2dfba4c1abf67738331cc996d
```

**Example output**: status 200

```json
{
  "id": "5b5dfaa2dfba4c1abf67738331cc996d",
  "objective": "Check user-login",
  "status": "completed",
  "messages": [
    {"role": "user", "content": "Check user-login", "tool_calls": [], "tool_call_id": null},
    {
      "role": "assistant",
      "content": "",
      "tool_calls": [
        {
          "id": "call-1",
          "name": "get_service_status",
          "arguments": {"service_name": "user-login"}
        }
      ],
      "tool_call_id": null
    },
    {
      "role": "tool",
      "content": "{\"service_name\":\"user-login\",\"status\":\"operational\",\"checked_at\":\"2026-12-26T17:51:44.079427Z\"}",
      "tool_calls": [],
      "tool_call_id": "call-1"
    },
    {
      "role": "assistant",
      "content": "get_service_status: {\"service_name\":\"user-login\",\"status\":\"operational\",\"checked_at\":\"2026-12-26T17:51:44.079427Z\"}",
      "tool_calls": [],
      "tool_call_id": null
    }
  ],
  "steps": 2,
  "active_seconds": 0.017320654998911778,
  "answer": "get_service_status: {\"service_name\":\"user-login\",\"status\":\"operational\",\"checked_at\":\"2026-12-26T17:51:44.079427Z\"}",
  "reason": null,
  "pending_call": null
}
```

**Error example input**

```bash
curl http://127.0.0.1:8000/runs/nope
```

**Error example output**: status 404

```json
{
  "detail": "run not found"
}
```

### 7.2 Approval

#### `POST /runs/{id}/approval`: approve or deny

Decides on the action in `pending_call`. If approved, the action runs once. If denied, it does not
run and the LLM is told. The run then continues, and the API answers when it has finished or needs
another decision.

**Input**

| Field | In | Type | Required | Rules |
|---|---|---|---|---|
| `id` | path | string | yes | The `id` of a run that is `waiting_approval` |
| `call_id` | body | string | yes | Must equal `pending_call.id` of the run |
| `approved` | body | boolean | yes | `true` to approve, `false` to deny. `"yes"` and `1` are rejected |

**Output**

| Status | Body |
|---|---|
| 200 | The [run](#run-object) after the decision |
| 404 | No run has this id |
| 409 | The run is not waiting, `call_id` is wrong, or another person was faster |
| 422 | The body is not valid |

**Example input**

```bash
curl -X POST http://127.0.0.1:8000/runs/512873d324ae4ea089542bb3e775a72f/approval \
  -H 'Content-Type: application/json' \
  -d '{"call_id": "call-3", "approved": true}'
```

**Example output**: status 200

```json
{
  "id": "512873d324ae4ea089542bb3e775a72f",
  "objective": "Check email-worker",
  "status": "completed",
  "messages": [
    {"role": "user", "content": "Check email-worker", "tool_calls": [], "tool_call_id": null},
    {
      "role": "assistant",
      "content": "",
      "tool_calls": [
        {
          "id": "call-1",
          "name": "get_service_status",
          "arguments": {"service_name": "email-worker"}
        }
      ],
      "tool_call_id": null
    },
    {
      "role": "tool",
      "content": "{\"service_name\":\"email-worker\",\"status\":\"down\",\"checked_at\":\"2026-12-26T17:51:44.041786Z\"}",
      "tool_calls": [],
      "tool_call_id": "call-1"
    },
    {
      "role": "assistant",
      "content": "",
      "tool_calls": [
        {
          "id": "call-3",
          "name": "create_incident",
          "arguments": {
            "title": "email-worker is down",
            "description": "Found while working on: Check email-worker",
            "severity": "high"
          }
        }
      ],
      "tool_call_id": null
    },
    {
      "role": "tool",
      "content": "{\"incident_id\":1,\"status\":\"open\",\"created_at\":\"2026-12-26T17:51:44.111923Z\"}",
      "tool_calls": [],
      "tool_call_id": "call-3"
    },
    {
      "role": "assistant",
      "content": "get_service_status: {\"service_name\":\"email-worker\",\"status\":\"down\",\"checked_at\":\"2026-12-26T17:51:44.041786Z\"}\ncreate_incident: {\"incident_id\":1,\"status\":\"open\",\"created_at\":\"2026-12-26T17:51:44.111923Z\"}",
      "tool_calls": [],
      "tool_call_id": null
    }
  ],
  "steps": 3,
  "active_seconds": 0.015251259001161088,
  "answer": "get_service_status: {\"service_name\":\"email-worker\",\"status\":\"down\",\"checked_at\":\"2026-12-26T17:51:44.041786Z\"}\ncreate_incident: {\"incident_id\":1,\"status\":\"open\",\"created_at\":\"2026-12-26T17:51:44.111923Z\"}",
  "reason": null,
  "pending_call": null
}
```

The error example sends the same decision a second time.

**Error example input**

```bash
curl -X POST http://127.0.0.1:8000/runs/512873d324ae4ea089542bb3e775a72f/approval \
  -H 'Content-Type: application/json' \
  -d '{"call_id": "call-3", "approved": true}'
```

**Error example output**: status 409

```json
{
  "detail": "this run is not waiting for approval"
}
```

### 7.3 Trace

#### `GET /runs/{id}/events`: read the trace

**Input**

| Field | In | Type | Required | Rules |
|---|---|---|---|---|
| `id` | path | string | yes | The `id` of a run |

**Output**

| Status | Body |
|---|---|
| 200 | A list of events, oldest first |
| 404 | No run has this id |

Every event has `id`, `run_id`, `type`, `data` and `created_at`. `data` depends on `type`:

| `type` | Fields in `data` |
|---|---|
| `run_started` | `objective` |
| `llm_replied` | `text`, `tool_calls` |
| `llm_malformed` | `problem` |
| `tool_finished` | `tool`, `call_id`, `ok`, `error_code`, `attempts` |
| `approval_requested` | `id`, `name`, `arguments` |
| `approval_decided` | `call_id`, `approved` |
| `run_finished` | `status`, `reason` |

**Example input**

```bash
curl http://127.0.0.1:8000/runs/5b5dfaa2dfba4c1abf67738331cc996d/events
```

**Example output**: status 200

```json
[
  {
    "id": 6,
    "run_id": "5b5dfaa2dfba4c1abf67738331cc996d",
    "type": "run_started",
    "data": {"objective": "Check user-login"},
    "created_at": "2026-12-26T17:51:44.065974+00:00"
  },
  {
    "id": 7,
    "run_id": "5b5dfaa2dfba4c1abf67738331cc996d",
    "type": "llm_replied",
    "data": {
      "text": "",
      "tool_calls": [
        {
          "id": "call-1",
          "name": "get_service_status",
          "arguments": {"service_name": "user-login"}
        }
      ]
    },
    "created_at": "2026-12-26T17:51:44.073923+00:00"
  },
  {
    "id": 8,
    "run_id": "5b5dfaa2dfba4c1abf67738331cc996d",
    "type": "tool_finished",
    "data": {
      "tool": "get_service_status",
      "call_id": "call-1",
      "ok": true,
      "error_code": null,
      "attempts": 1
    },
    "created_at": "2026-12-26T17:51:44.082736+00:00"
  },
  {
    "id": 9,
    "run_id": "5b5dfaa2dfba4c1abf67738331cc996d",
    "type": "llm_replied",
    "data": {
      "text": "get_service_status: {\"service_name\":\"user-login\",\"status\":\"operational\",\"checked_at\":\"2026-12-26T17:51:44.079427Z\"}",
      "tool_calls": []
    },
    "created_at": "2026-12-26T17:51:44.089437+00:00"
  },
  {
    "id": 10,
    "run_id": "5b5dfaa2dfba4c1abf67738331cc996d",
    "type": "run_finished",
    "data": {"status": "completed", "reason": null},
    "created_at": "2026-12-26T17:51:44.095321+00:00"
  }
]
```

**Error example input**

```bash
curl http://127.0.0.1:8000/runs/nope/events
```

**Error example output**: status 404

```json
{
  "detail": "run not found"
}
```

### 7.4 Shared output and errors

#### Run object

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Use it in the other paths |
| `objective` | string | The text from the request |
| `status` | string | `running`, `waiting_approval`, `completed`, `failed` or `limit_exceeded` |
| `messages` | list | The conversation: `role` (`user`, `assistant` or `tool`), `content`, `tool_calls`, `tool_call_id` |
| `steps` | integer | Number of times the LLM was asked |
| `active_seconds` | number | Working time that counts towards the time limit |
| `answer` | string or null | Set when `completed` |
| `reason` | string or null | Set when `failed` or `limit_exceeded` |
| `pending_call` | object or null | Set when `waiting_approval`: `id`, `name` and `arguments` of the action to decide on |

#### Errors

The body is always `{"detail": ...}`. Unknown fields in a request body are rejected with 422.

| Status | `detail` |
|---|---|
| 404 | `run not found` |
| 409 | `this run is not waiting for approval` |
| 409 | `the call waiting for approval is call-3, not other` |
| 409 | `someone else has already decided` |
| 422 | A list with the place (`loc`) and the problem (`msg`) of each error |
| 429 | `too many new runs, try again later`. The `Retry-After` header gives the seconds to wait |

## 8. Observability

Each event is saved in `events` and logged as one JSON line with its `run_id`:

`run_started`, `llm_replied`, `llm_malformed`, `tool_finished`, `approval_requested`,
`approval_decided`, `run_finished`

`tool_finished` includes the error code and number of attempts. Read a trace with
`GET /runs/{id}/events`.

## 9. Environment variables

None. The mock LLM and tools need no keys. The address (`127.0.0.1:8000`) and database file
(`ops.db`) are set in `main.py`.

## 10. Testing

`uv run pytest` runs 75 tests. Some run with several inputs, which gives 105 cases. The loop and
executor tests use a scripted LLM, a fake clock and a fake sleep, so the suite takes a few seconds.

**Result on 26 December 2026** (Linux, Python 3.13): **105 of 105 cases passed.**

| Area | Tests | Number of tests | Cases | Passed | Failed |
|---|---|---|---|---|---|
| Successful runs | TC-01 to TC-04 | 4 | 4 | 4 | 0 |
| Tools: validation, errors, timeouts, retries | TC-05 to TC-13 | 9 | 12 | 12 | 0 |
| Approval before `create_incident` | TC-14 to TC-24 | 11 | 11 | 11 | 0 |
| Step and time limits | TC-25 to TC-29 | 5 | 5 | 5 | 0 |
| Malformed LLM replies and LLM errors | TC-30 to TC-37 | 8 | 21 | 21 | 0 |
| Saved state and continuing a run | TC-38 to TC-44 | 7 | 7 | 7 | 0 |
| Trace (events) | TC-45 to TC-46 | 2 | 2 | 2 | 0 |
| API | TC-47 to TC-50, TC-73 to TC-75 | 7 | 11 | 11 | 0 |
| Data validation (schemas) | TC-51 to TC-64 | 14 | 24 | 24 | 0 |
| Mock tools and fake LLM | TC-65 to TC-72 | 8 | 8 | 8 | 0 |
| **Total** | | **75** | **105** | **105** | **0** |

The author reviewed the expected and actual results and accepted all 75 tests. The full list is in
[Appendix A](#appendix-a-test-cases). The reviewed workbook, in Vietnamese, is
[test-cases.xlsx](test-cases.xlsx).

Two tests prove less than their names suggest:

- **TC-04** checks that the right article is in the answer, not that it comes first. It came second.
- **TC-59** has no `assert`. It passes when valid data raises no error.

### Scenarios through the API

These ran with `RuleLLM`, the LLM that the server uses. All seven gave the expected result.

| Scenario | Objective | Human decision | Final status | Incidents | Result |
|---|---|---|---|---|---|
| Healthy service | `Check user-login` | none | `completed` | 0 | PASS |
| Knowledge base search | `Why is the export slow?` | none | `completed` | 0 | PASS |
| Service down, waiting for a human | `Check email-worker` | none yet | `waiting_approval` | 0 | PASS |
| Incident approved | `Check email-worker` | approve | `completed` | 1 | PASS |
| Wrong `call_id` | `Check email-worker` | approve another id: 409 | `waiting_approval` | 0 | PASS |
| Approved twice | `Check email-worker` | approve, then again: 409 | `completed` | 1 | PASS |
| Incident denied | `Check email-worker` | deny | `completed` | 0 | PASS |

### Other checks

Done on 25 December 2026, on Linux:

- The tests pass on Python 3.12 and 3.13.
- Postman collection, on 27 December: it passes against a running server, 17 requests and 33
  assertions.
- A run waiting for approval was approved successfully after the server was killed and restarted.
- 20 simultaneous approvals of one call created one incident. The other 19 were refused.
- 13 checks in the code, such as the approval gate and the limits, were broken one at a time. The
  tests caught every one.
- Rate limit, on 26 December: of 25 simultaneous `POST /runs` requests to a running server, 20
  created a run and 5 got a 429.

Windows and macOS were not tested.

## 11. Limitations

**The LLM is simulated.** `RuleLLM` follows three rules and only recognises exact service names. No
real model has been tested with the harness.

**Not ready for shared use**

- The API has no login, so anyone who can reach it can approve. It listens on localhost only.
- The rate limit covers new runs only, and all callers share it because there is no login. One
  caller can use it up and block the others. The count is kept in memory, so it starts again after
  a restart. Old runs are never deleted, so the database still grows.
- An objective with a broken Unicode character (a lone surrogate such as `\ud800`) is rejected, but
  with status 500 instead of 422: FastAPI's error handler cannot write the bad character back. No
  run is created.
- The trace shows that a decision was made, but not who made it.
- Logs and events contain objectives and tool arguments in full. Do not put secrets in them.

**Failures**

- If the program dies while a run is working, that run stays `running`. Nothing resumes it.
- A failed LLM call ends the run. Only tool calls are retried.
- A tool that times out keeps running in its thread. The harness only stops waiting for it.
- The 60-second limit is checked between steps. It does not interrupt an LLM call, and the time
  spent running an approved action is not counted.
- If `create_incident` crashes or returns invalid data, the incident may still exist, but the LLM
  is not told so. A second attempt would need a new approval.

**Mock tools**

- Incidents are kept in memory and lost on restart. Runs and events are kept.
- Search counts shared words, including common ones such as "is" and "the". It does not understand
  meaning. For "Why is the export slow?", "Checkout API is slow" and "Report export times out" both
  share three words with the question. A tie keeps the order of the data file, so the right article
  comes second.

## 12. Future improvements

In order of priority:

1. **Real LLM.** Write a client with the same `complete(messages)` method. Give it the tool schemas
   from the Pydantic input models, a request timeout, and retries for temporary errors.
2. **Login and roles.** Require an API key or login, separate the right to start a run from the right
   to approve one, and record who approved what.
3. **Rate limit per user.** Once there is a login, limit each user separately, and limit the number
   of runs waiting for approval. Several servers would need a shared counter.
4. **Idempotency key for `create_incident`.** The external system could then ignore duplicates, which
   makes a retry after `outcome_unknown` safe.
5. **Recovery.** On startup, find runs stuck in `running`. Continue them if the pending call is
   read-only, and ask a human otherwise.
6. **Background runs.** Return from `POST /runs` immediately and let a worker do the work, using
   PostgreSQL if there are several servers.
7. **Redaction, metrics and OpenTelemetry traces.** Include duration and token cost per step.
8. **Evaluation set.** Score a real model on tool choice, and on whether it asks for incidents only
   when they are needed.

## Appendix A: Test cases

Results of the run on 25 December 2026, and 26 December for TC-73 to TC-75. The actual results were recorded while the tests ran, then
shortened. "PASS 3/3" means that the test ran with three inputs and all passed.

### Successful runs

| ID | What is checked | Input | Expected | Actual | Result |
|---|---|---|---|---|---|
| TC-01 | The loop runs LLM and tools until the final answer<br>`test_run_loop.py`<br>`test_status_then_search_then_answer` | LLM calls `get_service_status`, then `search_knowledge_base`, then answers | `completed`, 3 steps, messages in the right order | `completed`, 3 steps, answer "All done"; order: user, assistant, tool, assistant, tool, assistant | PASS 1/1 |
| TC-02 | The LLM gets both results of two calls in one reply<br>`test_run_loop.py`<br>`test_llm_sees_both_results_of_two_calls` | One reply with 2 tool calls | 2 results in order, with the right call ids and content | `s1`: email-worker is "down"; `k1`: article "Email queue is not moving" | PASS 1/1 |
| TC-03 | A run through the API can be read again<br>`test_api.py`<br>`test_healthy_service_completes_and_can_be_read_again` | `POST /runs` "Check user-login", then `GET` the run | 201, `completed`, answer contains "operational"; `GET` returns the same run | 201, `completed`, user-login is "operational"; `GET` returned the same run | PASS 1/1 |
| TC-04 | An objective without a service name searches the knowledge base<br>`test_api.py`<br>`test_objective_without_a_service_searches_articles` | "Why is the export slow?" | The answer contains "Report export times out" | The article is in the answer, but second, after "Checkout API is slow" (see section 11) | PASS 1/1 |

### Tools: validation, errors, timeouts, retries

| ID | What is checked | Input | Expected | Actual | Result |
|---|---|---|---|---|---|
| TC-05 | A tool call succeeds<br>`test_executor.py`<br>`test_success` | Output matches the schema | ok, right content, 1 attempt | ok, content `{"text":"hi"}`, 1 attempt | PASS 1/1 |
| TC-06 | A bad call is stopped before the tool runs<br>`test_executor.py`<br>`test_bad_call_never_reaches_the_tool` | Unknown tool name; missing required input | `unknown_tool` or `invalid_input` with a hint; tool runs 0 times | "No such tool. Available tools: echo"; "text: Field required"; tool ran 0 times | PASS 2/2 |
| TC-07 | A temporary error is retried with a growing wait<br>`test_executor.py`<br>`test_temporary_error_is_retried_until_it_works` | Tool fails twice, then works | ok after 3 attempts; waits 0.2 s, then 0.4 s | ok, 3 attempts; waited 0.2 s, then 0.4 s | PASS 1/1 |
| TC-08 | Retries are limited<br>`test_executor.py`<br>`test_temporary_error_stops_after_three_attempts` | Tool always has a temporary error | `temporary_error` after exactly 3 attempts | `temporary_error`, 3 attempts; waited 0.2 s, then 0.4 s | PASS 1/1 |
| TC-09 | A hanging tool times out<br>`test_executor.py`<br>`test_slow_tool_times_out` | No answer in 3 attempts, timeout 0.02 s | `timeout` after 3 attempts | `timeout`, 3 attempts | PASS 1/1 |
| TC-10 | Output of the wrong shape does not reach the LLM<br>`test_executor.py`<br>`test_bad_output_is_rejected` | Unknown field; `None`; wrong type | `invalid_output`, 1 attempt; the unknown field name is not shown | `invalid_output`, 1 attempt in all 3 cases; the LLM sees only "The tool returned invalid data." | PASS 3/3 |
| TC-11 | A tool crash does not leak details<br>`test_executor.py`<br>`test_unexpected_error_hides_the_details` | Tool raises `KeyError` with an internal detail | `internal_error` without that detail | `internal_error`, 1 attempt; the LLM sees only "The tool failed unexpectedly." | PASS 1/1 |
| TC-12 | An unknown service returns the valid names<br>`test_executor.py`<br>`test_unknown_service_tells_the_llm_which_ones_exist` | `get_service_status` with "nope" | `tool_error` that lists real services | "unknown service nope; known: checkout-api, email-worker, inventory-db, report-export, user-login" | PASS 1/1 |
| TC-13 | The LLM is told about a tool error and the run goes on<br>`test_run_loop.py`<br>`test_llm_sees_a_tool_error_and_can_go_on` | LLM asks for "nope", then answers | LLM receives `ERROR tool_error`; run `completed` | LLM received "ERROR tool_error: unknown service nope; ..."; `completed` | PASS 1/1 |

### Approval before `create_incident`

| ID | What is checked | Input | Expected | Actual | Result |
|---|---|---|---|---|---|
| TC-14 | No incident exists before approval<br>`test_approval.py`<br>`test_incident_waits_for_a_human` | LLM calls `create_incident` | `waiting_approval`, the pending call is shown, 0 incidents | `waiting_approval`, pending call has severity high, 0 incidents | PASS 1/1 |
| TC-15 | Approval creates exactly one incident and works once<br>`test_approval.py`<br>`test_approve_creates_exactly_one_incident` | Approve the same call twice | First `completed`; second `ApprovalError`; still 1 incident | First `completed`; second "this run is not waiting for approval"; still 1 incident | PASS 1/1 |
| TC-16 | Denial creates nothing and the LLM is told<br>`test_approval.py`<br>`test_deny_creates_nothing_and_tells_the_llm` | Deny | 0 incidents; LLM receives `user_denied`; `completed` | `completed`, 0 incidents; LLM received "ERROR user_denied: A human denied this action. It was not done." | PASS 1/1 |
| TC-17 | A wrong `call_id` approves nothing<br>`test_approval.py`<br>`test_wrong_call_id_changes_nothing` | Approve with `call_id` "other" | `ApprovalError`; still waiting; 0 incidents | "the call waiting for approval is i1, not other"; `waiting_approval`; 0 incidents | PASS 1/1 |
| TC-18 | Two incidents need two approvals<br>`test_approval.py`<br>`test_two_incidents_need_two_approvals` | One reply with 2 `create_incident` calls, approved one by one | After the first: waiting, 1 incident. After the second: `completed`, 2 incidents | After the first: `waiting_approval` (`i2`), 1 incident. After the second: `completed`, 2 incidents | PASS 1/1 |
| TC-19 | A bad incident is rejected before a human is asked<br>`test_approval.py`<br>`test_invalid_incident_is_not_shown_to_a_human` | severity = "urgent" | No pause for approval; LLM receives `invalid_input` | `completed` without a pause; "ERROR invalid_input: severity: Input should be 'low', 'medium', 'high' or 'critical'" | PASS 1/1 |
| TC-20 | When two people decide, only one wins<br>`test_approval.py`<br>`test_two_people_deciding_at_the_same_time` | The second person read the run before the first decision was saved | Second gets `ApprovalError`; 1 incident | Second got "someone else has already decided"; 1 incident | PASS 1/1 |
| TC-21 | The executor also blocks a call without approval<br>`test_executor.py`<br>`test_unapproved_call_does_not_run` | Call the executor directly without approval | `approval_required`; tool runs 0 times | `approval_required`; tool ran 0 times | PASS 1/1 |
| TC-22 | Only `create_incident` needs approval<br>`test_executor.py`<br>`test_only_create_incident_needs_approval` | The 3 real tools | `needs_approval` is set only on `create_incident` | Only `create_incident` | PASS 1/1 |
| TC-23 | An approved action that times out is not repeated<br>`test_executor.py`<br>`test_approved_call_that_times_out_is_not_retried` | The tool hangs on its first run | `outcome_unknown`, tool runs once | `outcome_unknown`, 1 attempt; tool ran once | PASS 1/1 |
| TC-24 | An approved action with a temporary error is not repeated<br>`test_executor.py`<br>`test_approved_call_with_temporary_error_is_not_retried` | Tool raises `TransientToolError` | `outcome_unknown`, tool runs once | `outcome_unknown`; tool ran once | PASS 1/1 |

### Step and time limits

| ID | What is checked | Input | Expected | Actual | Result |
|---|---|---|---|---|---|
| TC-25 | The run stops at the step limit<br>`test_run_loop.py`<br>`test_endless_tool_calls_hit_the_step_limit` | LLM calls tools forever, `max_steps` = 4 | `limit_exceeded` after 4 steps, reason "step limit" | `limit_exceeded`, 4 steps, 4 LLM calls; "step limit reached" | PASS 1/1 |
| TC-26 | No tool runs after the time limit<br>`test_run_loop.py`<br>`test_time_limit_is_checked_before_tools_too` | Fake clock: the LLM answers at 61 s | `limit_exceeded`, reason "time limit"; tool does not run | `limit_exceeded`, `active_seconds` = 61; "time limit reached"; tool did not run | PASS 1/1 |
| TC-27 | The LLM is not asked after the time limit<br>`test_run_loop.py`<br>`test_time_limit_is_checked_before_asking_the_llm` | Fake clock: 61 s before the LLM is asked | `limit_exceeded`; 0 LLM calls | `limit_exceeded`; 0 LLM calls | PASS 1/1 |
| TC-28 | Waiting for a human is not counted<br>`test_approval.py`<br>`test_waiting_for_a_human_does_not_use_up_time` | Approved after 10,000 s | `completed`; `active_seconds` = 0 | `completed`; `active_seconds` = 0 | PASS 1/1 |
| TC-29 | Time used before the approval still counts<br>`test_approval.py`<br>`test_time_used_before_the_approval_still_counts` | 50 s before the approval, 20 s after | `limit_exceeded`; `active_seconds` = 70 | `limit_exceeded`; `active_seconds` = 70 | PASS 1/1 |

### Malformed LLM replies and LLM errors

| ID | What is checked | Input | Expected | Actual | Result |
|---|---|---|---|---|---|
| TC-30 | The LLM can correct one bad reply<br>`test_run_loop.py`<br>`test_one_bad_reply_is_corrected` | First reply is `{not json`, second is valid | `completed`, 2 steps; the LLM is told the reply was invalid | `completed`, 2 steps; "Your last reply was invalid (Invalid JSON: ...). Please reply again." | PASS 1/1 |
| TC-31 | A reply that cannot be stored as JSON is a bad reply, not a crash<br>`test_run_loop.py`<br>`test_reply_that_cannot_be_stored_as_json_is_a_bad_reply` | Tool arguments with a broken Unicode character, an object, bytes, NaN | `completed` after 2 steps; the saved run reads back the same | `completed`, 2 steps in all 4 cases; read back the same | PASS 4/4 |
| TC-32 | Three bad replies in a row stop the run<br>`test_run_loop.py`<br>`test_three_bad_replies_in_a_row_fail` | `None`, `{`, empty text | `failed` after 3 steps | `failed`, 3 steps | PASS 1/1 |
| TC-33 | A good reply resets the count of bad replies<br>`test_run_loop.py`<br>`test_a_good_reply_resets_the_bad_reply_count` | 2 bad, 1 good, 2 bad, then an answer | `completed` | `completed` | PASS 1/1 |
| TC-34 | A reused call id is rejected<br>`test_run_loop.py`<br>`test_reused_call_id_is_a_bad_reply` | `create_incident` reuses id "x" from an earlier call | LLM is told "already used"; `completed` without a pause | `completed`; "Your last reply was invalid (tool call id x was already used). Please reply again." | PASS 1/1 |
| TC-35 | A failed LLM call ends the run without leaking details<br>`test_run_loop.py`<br>`test_llm_exception_fails_the_run_without_details` | LLM raises `ConnectionError` with an internal host name | `failed`; the reason does not contain the host name | `failed`; "the LLM call failed" | PASS 1/1 |
| TC-36 | The schema rejects malformed replies<br>`test_llm_schemas.py`<br>`test_bad_reply_is_rejected` | 8 bad replies: empty, extra field, duplicate ids, not an object, and others | `ValidationError` in all 8 cases | `ValidationError` in 8/8, for example "must have either text or tool_calls" | PASS 8/8 |
| TC-37 | The schema rejects malformed tool calls<br>`test_llm_schemas.py`<br>`test_bad_tool_call_is_rejected` | Empty id; blank name; arguments as text or `None` | `ValidationError` in all 4 cases | `ValidationError` in 4/4, each on the right field | PASS 4/4 |

### Saved state and continuing a run

| ID | What is checked | Input | Expected | Actual | Result |
|---|---|---|---|---|---|
| TC-38 | A new harness can continue a waiting run<br>`test_approval.py`<br>`test_a_new_harness_can_continue_a_waiting_run` | Second harness on the same database file, then approve | `completed`; 1 incident | `completed`; 1 incident | PASS 1/1 |
| TC-39 | A saved run can be read from another connection<br>`test_store.py`<br>`test_another_store_can_load_the_latest_version` | Save twice, with Vietnamese text, read with another `RunStore` | The latest version, unchanged | The loaded run equals the saved run | PASS 1/1 |
| TC-40 | Only the first claim wins<br>`test_store.py`<br>`test_only_the_first_claim_wins` | Two equal copies claim the same run | First `True`, second `False` | First `True`, second `False` | PASS 1/1 |
| TC-41 | An old copy cannot claim a run that has changed<br>`test_store.py`<br>`test_claim_fails_if_the_run_moved_on_to_another_approval` | A message is saved after the old copy was read | Old copy `False`, new copy `True` | Old copy `False`, new copy `True` | PASS 1/1 |
| TC-42 | Loading an unknown run<br>`test_store.py`<br>`test_unknown_run` | `load("nope")` | `RunNotFound` | `RunNotFound`: nope | PASS 1/1 |
| TC-43 | Deciding on an unknown run<br>`test_approval.py`<br>`test_unknown_run` | `decide("nope")` | `RunNotFound` | `RunNotFound`: nope | PASS 1/1 |
| TC-44 | A run survives conversion to JSON and back<br>`test_llm_schemas.py`<br>`test_run_survives_json_round_trip` | Run with user, assistant and tool messages | Both copies are equal | Both copies are equal | PASS 1/1 |

### Trace (events)

| ID | What is checked | Input | Expected | Actual | Result |
|---|---|---|---|---|---|
| TC-45 | The trace records every stage of a run with approval<br>`test_approval.py`<br>`test_events_of_a_run_with_approval` | Create an incident, approve, finish | 7 events in order | `run_started`, `llm_replied`, `approval_requested`, `approval_decided`, `tool_finished`, `llm_replied`, `run_finished` | PASS 1/1 |
| TC-46 | The trace can be read through the API<br>`test_api.py`<br>`test_events` | `GET /runs/{id}/events` | First event `run_started`, last `run_finished` | First event `run_started`, last `run_finished` | PASS 1/1 |

### API

| ID | What is checked | Input | Expected | Actual | Result |
|---|---|---|---|---|---|
| TC-47 | Approve and deny through the API, once only<br>`test_api.py`<br>`test_decide_once` | `POST` the approval with true and with false, then send it again | 200 `completed`; 1 or 0 incidents; the second request gets 409 | true: 200, 1 incident; false: 200, 0 incidents; second request: 409 for both | PASS 2/2 |
| TC-48 | A bad objective is rejected<br>`test_api.py`<br>`test_bad_objective` | Empty; only spaces; 5001 characters; null | 422 in all 4 cases | 422 in 4/4 | PASS 4/4 |
| TC-49 | `approved` must be a real boolean<br>`test_api.py`<br>`test_approved_must_be_a_real_boolean` | `approved` = "yes" | 422 | 422 | PASS 1/1 |
| TC-50 | Unknown run<br>`test_api.py`<br>`test_unknown_run` | `GET` run, `GET` events and `POST` approval with id "nope" | 404 for all 3 requests | 404 for 3/3 | PASS 1/1 |
| TC-73 | Too many new runs are refused, but approval still works<br>`test_api.py`<br>`test_too_many_new_runs` | Limit of 2 per 60 s; runs at 0 s and 30 s, a third at 45.5 s, two more at 60 s | Third: 429 with `Retry-After` 15; reading and approving still give 200; at 60 s one run is accepted and the next refused | As expected | PASS 1/1 |
| TC-74 | A refused request does not create a run<br>`test_api.py`<br>`test_refused_request_does_not_create_a_run` | Limit of 1, 2 requests | 429, and the harness is not called | 429, harness not called | PASS 1/1 |
| TC-75 | The limit holds with simultaneous requests<br>`test_api.py`<br>`test_rate_limit_with_simultaneous_requests` | Limit of 20, 200 checks from 16 threads | Exactly 20 accepted | 20 accepted | PASS 1/1 |

### Data validation (schemas)

| ID | What is checked | Input | Expected | Actual | Result |
|---|---|---|---|---|---|
| TC-51 | A text-only reply is valid<br>`test_llm_schemas.py`<br>`test_text_only_reply` | text = "All good" | Text is kept, no tool calls | text = "All good"; `tool_calls` = [] | PASS 1/1 |
| TC-52 | A reply with only a tool call is valid<br>`test_llm_schemas.py`<br>`test_tool_call_only_reply` | 1 tool call, no text | Empty text; right tool name and arguments | text = ""; `get_service_status` with `service_name` = "user-login" | PASS 1/1 |
| TC-53 | A reply can have text and two calls<br>`test_llm_schemas.py`<br>`test_reply_with_text_and_two_calls` | Text and 2 calls with different ids | Both calls are kept in order | `call-1`, then `call-2` | PASS 1/1 |
| TC-54 | Arguments are required but can be empty<br>`test_llm_schemas.py`<br>`test_tool_call_needs_arguments_but_they_can_be_empty` | `arguments` = {}; no `arguments` | First is valid, second is a `ValidationError` | First valid; second "Field required" | PASS 1/1 |
| TC-55 | A tool error is plain text<br>`test_llm_schemas.py`<br>`test_tool_error_is_plain_text` | `ToolCallOutput` with `ok` = False | The error text is kept | content = "No such tool" | PASS 1/1 |
| TC-56 | An unknown message role is rejected<br>`test_llm_schemas.py`<br>`test_unknown_message_role_is_rejected` | role = "system" | `ValidationError` | `ValidationError`: role must be 'user', 'assistant' or 'tool' | PASS 1/1 |
| TC-57 | A new run has the right defaults<br>`test_llm_schemas.py`<br>`test_new_run_defaults` | Only id and objective | `running`, 0 steps, no messages, answer or reason | `running`, 0 steps, messages = [], answer = None, reason = None | PASS 1/1 |
| TC-58 | Bad run data is rejected<br>`test_llm_schemas.py`<br>`test_bad_run_is_rejected` | Blank objective; 5001 characters; unknown status | `ValidationError` in all 3 cases | `ValidationError` in 3/3, each on the right field | PASS 3/3 |
| TC-59 | Valid incident data is accepted<br>`test_schemas.py`<br>`test_valid_data_is_accepted` | Valid input and output | No error | Both objects were created without an error (the test has no `assert`) | PASS 1/1 |
| TC-60 | Bad `create_incident` input is rejected<br>`test_schemas.py`<br>`test_bad_incident_input_is_rejected` | Blank title; empty description; unknown severity; extra field `approved` | `ValidationError` in all 4 cases | `ValidationError` in 4/4, each on the right field | PASS 4/4 |
| TC-61 | Bad `create_incident` output is rejected<br>`test_schemas.py`<br>`test_bad_incident_output_is_rejected` | Unknown status; time without a time zone | `ValidationError` in both cases | `ValidationError` in 2/2, on `status` and `created_at` | PASS 2/2 |
| TC-62 | Output without a creation time is rejected<br>`test_schemas.py`<br>`test_missing_time_is_rejected` | No `created_at` | `ValidationError` | `ValidationError`: `created_at` "Field required" | PASS 1/1 |
| TC-63 | A bad search query is rejected<br>`test_schemas.py`<br>`test_bad_query_is_rejected` | Empty; only spaces; 501 characters | `ValidationError` in all 3 cases | `ValidationError` in 3/3: two too short, one over 500 characters | PASS 3/3 |
| TC-64 | A badly formed service name is rejected<br>`test_schemas.py`<br>`test_bad_service_name_is_rejected` | Empty; "Email Worker"; "../etc" | `ValidationError` in all 3 cases | `ValidationError` in 3/3: does not match `^[a-z0-9-]+$` | PASS 3/3 |

### Mock tools and fake LLM

| ID | What is checked | Input | Expected | Actual | Result |
|---|---|---|---|---|---|
| TC-65 | The best match comes first<br>`test_tools.py`<br>`test_search_puts_the_best_match_first` | "email queue not moving" | Article 3 is first; at most 3 results | Article 3, "Email queue is not moving", is first; 1 result | PASS 1/1 |
| TC-66 | No article matches<br>`test_tools.py`<br>`test_search_without_match_returns_no_hits` | "zzz" | Empty list | Empty list | PASS 1/1 |
| TC-67 | Status of a service in the dataset<br>`test_tools.py`<br>`test_status_of_a_known_service` | email-worker | down | down | PASS 1/1 |
| TC-68 | Service that is not in the dataset<br>`test_tools.py`<br>`test_unknown_service_lists_the_known_ones` | "nope" | `UnknownServiceError` that lists checkout-api | "unknown service nope; known: checkout-api, email-worker, inventory-db, report-export, user-login" | PASS 1/1 |
| TC-69 | A created incident is stored<br>`test_tools.py`<br>`test_create_incident_stores_it` | Valid incident | Exactly 1 incident; output matches the schema | 1 incident that matches the input and output; output matches the schema | PASS 1/1 |
| TC-70 | The fake LLM follows its script<br>`test_fake_llm.py`<br>`test_replies_come_in_order_and_then_run_out` | 2 scripted replies, 3 calls | 2 replies in order, then an error | "one", "two", then `RuntimeError` "script has no more replies" | PASS 1/1 |
| TC-71 | The fake LLM can simulate a connection error<br>`test_fake_llm.py`<br>`test_exception_in_the_script_is_raised_once` | `ConnectionError`, then "ok" | First call raises, second returns "ok" | First `ConnectionError` "LLM is down", second "ok" | PASS 1/1 |
| TC-72 | The fake LLM records exactly what it saw<br>`test_fake_llm.py`<br>`test_seen_is_not_changed_by_later_messages` | Add a message after the call | The recorded copy does not change | The recorded copy is still ["hi"] | PASS 1/1 |
