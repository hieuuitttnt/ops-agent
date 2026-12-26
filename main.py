"""Builds all the parts and starts the HTTP API. Run it with: uv run python main.py"""

import logging

import uvicorn

from api.app import create_app
from core_model.rule_llm import RuleLLM
from executor.executor import Executor
from executor.tool_registry import build_tool_specs
from harness.harness import Harness
from store.database import Database
from store.event_store import EventStore
from store.run_store import RunStore
from tools.mock_tools import MockTools


def build_harness() -> Harness:
    tools = MockTools()
    service_names = list(tools.services)
    database = Database("ops.db")
    return Harness(
        llm=RuleLLM(service_names),
        executor=Executor(build_tool_specs(tools)),
        run_store=RunStore(database),
        event_store=EventStore(database),
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    app = create_app(build_harness())
    uvicorn.run(app, host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
