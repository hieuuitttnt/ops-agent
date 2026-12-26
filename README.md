# Ops agent

[Tiếng Việt](README.vi.md)

An agent harness for an operations assistant, written in plain Python without an agent framework.
You give it an objective. An LLM picks tools, the harness runs them safely and shows the LLM the
results, and this repeats until there is an answer. `create_incident` always waits for a human.

The LLM is a stand-in with a few fixed rules (`RuleLLM`), so no API key is needed.

- Design, limitations and future work: [docs/REPORT.md](docs/REPORT.md)
- Postman collection: [postman/ops-agent.postman_collection.json](postman/ops-agent.postman_collection.json)
- Mock data: [data/](data/), also on [HuggingFace](https://huggingface.co/datasets/hieuwork/ops-agent-mock-data)

## Run

You need [uv](https://docs.astral.sh/uv/). There are no environment variables to set.

```sh
uv sync
uv run python main.py
```

The API listens on <http://127.0.0.1:8000>. Try it at <http://127.0.0.1:8000/docs>, or with curl:

```sh
# email-worker is "down", so the run stops at waiting_approval
curl -X POST http://127.0.0.1:8000/runs \
  -H 'Content-Type: application/json' -d '{"objective": "Check email-worker"}'

# Take "id" and "pending_call.id" from the response. false means deny.
curl -X POST http://127.0.0.1:8000/runs/<id>/approval \
  -H 'Content-Type: application/json' -d '{"call_id": "<pending_call.id>", "approved": true}'

# See every step that happened
curl http://127.0.0.1:8000/runs/<id>/events
```

Runs are saved in `ops.db` in the current folder. Delete the file to start fresh.

| Objective to try | What happens |
|---|---|
| `Check user-login` | reads the status, then answers |
| `Why is the export slow?` | searches the knowledge base, then answers |
| `Check email-worker` | the service is down, so it asks to create an incident |

## Test

```sh
uv run pytest
uv run ruff check .
```

To test the running API, import the Postman collection and run it from top to bottom, or use:

```sh
npx newman run postman/ops-agent.postman_collection.json
```

## API

| Endpoint | Body | Returns |
|---|---|---|
| `POST /runs` | `{"objective": "..."}` | 201 and the run, 422 for bad input, or 429 after 20 new runs in 60 seconds |
| `GET /runs/{id}` | | the run, or 404 |
| `POST /runs/{id}/approval` | `{"call_id": "...", "approved": true}` | the run, 404, 422, or 409 if that call is not waiting |
| `GET /runs/{id}/events` | | the trace of the run, or 404 |

## Structure

```
main.py          puts the parts together and starts the server
api/             HTTP: endpoints, request and response shapes
harness/         the loop: ask the LLM, run tools, pause for approval, stop at limits
executor/        runs one tool safely: validation, timeout, retry
core_model/      the LLM interface, the rule-based LLM, and a scripted LLM for tests
store/           saves runs and events in SQLite
tools/           the three mock tools
types_schemas/   shared data shapes
data/            mock data
tests/           tests
```

To read the code, start at `Harness.start` in `harness/harness.py`, then `RunLoop.advance` in
`harness/run_loop.py`.
