from core_model.fake_llm import ScriptedLLM
from executor.executor import Executor
from executor.tool_registry import build_tool_specs
from harness.harness import Harness
from store.database import Database
from store.event_store import EventStore
from store.run_store import RunStore
from tools.mock_tools import MockTools

INCIDENT = {"title": "Email is down", "description": "Queue is stuck", "severity": "high"}


def call(call_id, name, **arguments):
    return {"id": call_id, "name": name, "arguments": arguments}


def calls(*tool_calls):
    return {"tool_calls": list(tool_calls)}


def status_call(call_id="s1", service="email-worker"):
    return call(call_id, "get_service_status", service_name=service)


def search_call(call_id="k1"):
    return call(call_id, "search_knowledge_base", query="email queue")


def incident_call(call_id="i1", **change):
    return call(call_id, "create_incident", **(INCIDENT | change))


def make_harness(path, llm, tools, **options):
    database = Database(path)
    return Harness(
        llm=llm,
        executor=Executor(build_tool_specs(tools)),
        run_store=RunStore(database),
        event_store=EventStore(database),
        **options,
    )


def make_scripted_harness(path, replies, **options):
    llm = ScriptedLLM(replies)
    tools = MockTools()
    return make_harness(path, llm, tools, **options), llm, tools
