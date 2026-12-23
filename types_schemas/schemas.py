from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

ServiceStatus = Literal["operational", "degraded", "down"]
Severity = Literal["low", "medium", "high", "critical"]
IncidentStatus = Literal["open", "in_progress", "resolved", "closed"]


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SearchKnowledgeBaseInput(Base):
    query: Annotated[
        str,
        Field(
            min_length=1,
            max_length=500,
            description="The search query for knowledge articles.",
        ),
    ]


class KnowledgeHit(Base):
    id: int
    title: str
    snippet: str


class SearchKnowledgeBaseOutput(Base):
    hits: list[KnowledgeHit]


class StatusInput(Base):
    service_name: Annotated[
        str, Field(pattern=r"^[a-z0-9-]+$", max_length=64, description="e.g. payment-api")
    ]


class StatusOutput(Base):
    service_name: str
    status: ServiceStatus
    checked_at: AwareDatetime


class CreateIncidentInput(Base):
    title: Annotated[
        str,
        Field(
            min_length=1,
            max_length=200,
            description="The title of the incident.",
        ),
    ]
    description: Annotated[
        str,
        Field(
            min_length=1,
            max_length=5000,
            description="A detailed description of the incident.",
        ),
    ]
    severity: Annotated[
        Severity,
        Field(
            description="The severity of the incident.",
        ),
    ]


class CreateIncidentOutput(Base):
    incident_id: int
    status: IncidentStatus
    created_at: AwareDatetime
