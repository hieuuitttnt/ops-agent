from store.database import Database, current_time
from store.errors import RunNotFound
from types_schemas.llm import Run


class RunStore:
    """Saves runs, so a run can continue after a restart."""

    def __init__(self, database: Database):
        self.database = database

    def save(self, run: Run) -> None:
        """Insert the run, or update it if it already exists."""
        time = current_time()
        with self.database.connect() as connection:
            connection.execute(
                """
                INSERT INTO runs (id, status, data, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (id) DO UPDATE SET
                    status = excluded.status,
                    data = excluded.data,
                    updated_at = excluded.updated_at
                """,
                (run.id, run.status, run.model_dump_json(), time, time),
            )

    def load(self, run_id: str) -> Run:
        with self.database.connect() as connection:
            cursor = connection.execute("SELECT data FROM runs WHERE id = ?", (run_id,))
            row = cursor.fetchone()
        if row is None:
            raise RunNotFound(run_id)
        return Run.model_validate_json(row["data"])

    def claim(self, run: Run) -> bool:
        """Take a waiting run, so only one person can decide on it. True means we got it.

        It is one UPDATE, so two people cannot both succeed. Comparing `data` makes sure the
        run did not move on to a different approval after we loaded it.
        """
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE runs SET status = 'running', updated_at = ?
                WHERE id = ? AND status = 'waiting_approval' AND data = ?
                """,
                (current_time(), run.id, run.model_dump_json()),
            )
            return cursor.rowcount == 1
