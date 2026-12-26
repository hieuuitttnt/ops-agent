import json
import logging
from typing import Any

from store.database import Database, current_time

logger = logging.getLogger(__name__)


class EventStore:
    def __init__(self, database: Database):
        self.database = database

    def add(self, run_id: str, event_type: str, data: dict[str, Any]) -> None:
        """Save one event and also write it to the log as a JSON line."""
        time = current_time()
        with self.database.connect() as connection:
            connection.execute(
                "INSERT INTO events (run_id, type, data, created_at) VALUES (?, ?, ?, ?)",
                (run_id, event_type, json.dumps(data), time),
            )
        event = {"run_id": run_id, "type": event_type, "data": data, "created_at": time}
        logger.info(json.dumps(event))

    def list_for_run(self, run_id: str) -> list[dict[str, Any]]:
        """Return the events of a run, oldest first."""
        with self.database.connect() as connection:
            cursor = connection.execute(
                "SELECT * FROM events WHERE run_id = ? ORDER BY id", (run_id,)
            )
            rows = cursor.fetchall()

        events = []
        for row in rows:
            event = {
                "id": row["id"],
                "run_id": row["run_id"],
                "type": row["type"],
                "data": json.loads(row["data"]),
                "created_at": row["created_at"],
            }
            events.append(event)
        return events
