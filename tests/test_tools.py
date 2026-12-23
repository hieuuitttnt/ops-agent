import pytest

from tools.mock_tools import MockTools, UnknownServiceError
from types_schemas.schemas import (
    CreateIncidentInput,
    CreateIncidentOutput,
    SearchKnowledgeBaseInput,
    StatusInput,
)


@pytest.fixture
def tools():
    return MockTools()


def test_search_puts_the_best_match_first(tools):
    result = tools.search_knowledge_base(SearchKnowledgeBaseInput(query="email queue not moving"))
    assert result.hits[0].id == 3
    assert len(result.hits) <= 3


def test_search_without_match_returns_no_hits(tools):
    assert tools.search_knowledge_base(SearchKnowledgeBaseInput(query="zzz")).hits == []


def test_status_of_a_known_service(tools):
    assert tools.get_service_status(StatusInput(service_name="email-worker")).status == "down"


def test_unknown_service_lists_the_known_ones(tools):
    with pytest.raises(UnknownServiceError, match="checkout-api"):
        tools.get_service_status(StatusInput(service_name="nope"))


def test_create_incident_stores_it(tools):
    request = CreateIncidentInput(title="Email is down", description="Stuck", severity="high")
    created = tools.create_incident(request)
    assert tools.incidents == [(request, created)]
    assert CreateIncidentOutput.model_validate_json(created.model_dump_json()) == created
