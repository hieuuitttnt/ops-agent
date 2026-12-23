import pytest
from pydantic import ValidationError

from types_schemas.schemas import (
    CreateIncidentInput,
    CreateIncidentOutput,
    SearchKnowledgeBaseInput,
    StatusInput,
)

INCIDENT = {"title": "Email is down", "description": "Queue is stuck", "severity": "high"}
CREATED = {"incident_id": 1, "status": "open", "created_at": "2026-12-22T10:00:00Z"}


def test_valid_data_is_accepted():
    CreateIncidentInput(**INCIDENT)
    CreateIncidentOutput(**CREATED)


@pytest.mark.parametrize(
    "change", [{"title": "   "}, {"description": ""}, {"severity": "urgent"}, {"approved": True}]
)
def test_bad_incident_input_is_rejected(change):
    with pytest.raises(ValidationError):
        CreateIncidentInput(**(INCIDENT | change))


@pytest.mark.parametrize("change", [{"status": "banana"}, {"created_at": "2026-12-22T10:00:00"}])
def test_bad_incident_output_is_rejected(change):
    with pytest.raises(ValidationError):
        CreateIncidentOutput(**(CREATED | change))


def test_missing_time_is_rejected():
    with pytest.raises(ValidationError):
        CreateIncidentOutput(incident_id=1, status="open")


@pytest.mark.parametrize("query", ["", "   ", "x" * 501])
def test_bad_query_is_rejected(query):
    with pytest.raises(ValidationError):
        SearchKnowledgeBaseInput(query=query)


@pytest.mark.parametrize("name", ["", "Email Worker", "../etc"])
def test_bad_service_name_is_rejected(name):
    with pytest.raises(ValidationError):
        StatusInput(service_name=name)
