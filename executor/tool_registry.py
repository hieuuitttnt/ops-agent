from executor.tool_spec import ToolSpec
from tools.mock_tools import MockTools
from types_schemas.schemas import (
    CreateIncidentInput,
    CreateIncidentOutput,
    SearchKnowledgeBaseInput,
    SearchKnowledgeBaseOutput,
    StatusInput,
    StatusOutput,
)


def build_tool_specs(tools: MockTools) -> list[ToolSpec]:
    """List the tools the LLM may use. Add a new tool here."""
    search_knowledge_base = ToolSpec(
        name="search_knowledge_base",
        function=tools.search_knowledge_base,
        input_model=SearchKnowledgeBaseInput,
        output_model=SearchKnowledgeBaseOutput,
        needs_approval=False,
    )
    get_service_status = ToolSpec(
        name="get_service_status",
        function=tools.get_service_status,
        input_model=StatusInput,
        output_model=StatusOutput,
        needs_approval=False,
    )
    create_incident = ToolSpec(
        name="create_incident",
        function=tools.create_incident,
        input_model=CreateIncidentInput,
        output_model=CreateIncidentOutput,
        needs_approval=True,
    )
    return [search_knowledge_base, get_service_status, create_incident]
