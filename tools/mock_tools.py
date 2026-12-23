"""Mock versions of the three tools. They read local files and call no real system."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path

from types_schemas.schemas import (
    CreateIncidentInput,
    CreateIncidentOutput,
    KnowledgeHit,
    SearchKnowledgeBaseInput,
    SearchKnowledgeBaseOutput,
    StatusInput,
    StatusOutput,
)

DATA_DIR = Path(__file__).parent.parent / "data"
MAX_HITS = 3


class UnknownServiceError(Exception):
    """The requested service is not in the data."""


def read_jsonl(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))


class MockTools:
    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self.articles = read_jsonl(data_dir / "articles.jsonl")
        self.services = {
            row["service_name"]: row["status"] for row in read_jsonl(data_dir / "services.jsonl")
        }
        self.incidents: list[tuple[CreateIncidentInput, CreateIncidentOutput]] = []

    def search_knowledge_base(self, request: SearchKnowledgeBaseInput) -> SearchKnowledgeBaseOutput:
        """Return the articles that share the most words with the query."""
        query = words(request.query)
        scored = []
        for article in self.articles:
            score = len(query & words(article["title"] + " " + article["content"]))
            if score > 0:
                scored.append((score, article))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return SearchKnowledgeBaseOutput(
            hits=[
                KnowledgeHit(id=a["id"], title=a["title"], snippet=a["content"][:200])
                for _, a in scored[:MAX_HITS]
            ]
        )

    def get_service_status(self, request: StatusInput) -> StatusOutput:
        if request.service_name not in self.services:
            known = ", ".join(sorted(self.services))
            raise UnknownServiceError(f"unknown service {request.service_name}; known: {known}")
        return StatusOutput(
            service_name=request.service_name,
            status=self.services[request.service_name],
            checked_at=datetime.now(UTC),
        )

    def create_incident(self, request: CreateIncidentInput) -> CreateIncidentOutput:
        """Store an incident in memory. The harness must get approval before calling this."""
        incident = CreateIncidentOutput(
            incident_id=len(self.incidents) + 1, status="open", created_at=datetime.now(UTC)
        )
        self.incidents.append((request, incident))
        return incident
