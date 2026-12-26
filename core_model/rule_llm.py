import json
from typing import Any

from types_schemas.llm import Message


class RuleLLM:
    """A stand-in for a real LLM: a few fixed rules, so the API works without an API key."""

    def __init__(self, service_names: list[str]):
        self.service_names = service_names

    def complete(self, messages: list[Message]) -> dict[str, Any]:
        objective = messages[0].content
        service_name = self._find_service_name(objective)
        tool_results = self._collect_tool_results(messages)
        call_id = f"call-{len(messages)}"  # messages only grow, so every id is new

        # Rule 1: nothing is known yet, so look something up.
        if len(tool_results) == 0:
            if service_name is not None:
                return self._request_tool(
                    call_id, "get_service_status", {"service_name": service_name}
                )
            return self._request_tool(call_id, "search_knowledge_base", {"query": objective[:500]})

        # Rule 2: the service is down, so ask for an incident (only once).
        incident_was_requested = "create_incident" in tool_results
        if self._service_is_down(tool_results) and not incident_was_requested:
            incident = {
                "title": f"{service_name} is down",
                "description": f"Found while working on: {objective[:4000]}",
                "severity": "high",
            }
            return self._request_tool(call_id, "create_incident", incident)

        # Rule 3: nothing left to do, so report what was found.
        return {"text": self._write_summary(tool_results)}

    def _find_service_name(self, objective: str) -> str | None:
        for service_name in self.service_names:
            if service_name in objective.lower():
                return service_name
        return None

    def _collect_tool_results(self, messages: list[Message]) -> dict[str, str]:
        tool_name_by_call_id = {}
        tool_results = {}
        for message in messages:
            for tool_call in message.tool_calls:
                tool_name_by_call_id[tool_call.id] = tool_call.name
            if message.role == "tool":
                tool_name = tool_name_by_call_id[message.tool_call_id]
                tool_results[tool_name] = message.content
        return tool_results

    def _service_is_down(self, tool_results: dict[str, str]) -> bool:
        status_text = tool_results.get("get_service_status")
        if status_text is None:
            return False
        if status_text.startswith("ERROR"):
            return False
        status = json.loads(status_text)
        return status["status"] == "down"

    def _write_summary(self, tool_results: dict[str, str]) -> str:
        lines = []
        for tool_name, result_text in tool_results.items():
            lines.append(f"{tool_name}: {result_text}")
        return "\n".join(lines)

    def _request_tool(
        self, call_id: str, tool_name: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        tool_call = {"id": call_id, "name": tool_name, "arguments": arguments}
        return {"tool_calls": [tool_call]}
