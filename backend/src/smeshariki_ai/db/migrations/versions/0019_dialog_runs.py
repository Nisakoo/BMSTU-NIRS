"""Persist generation status alongside saved dialog messages."""

from collections.abc import Sequence

from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE dialog_runs (
            dialog_id UUID NOT NULL REFERENCES dialogs(id) ON DELETE CASCADE,
            run_id UUID NOT NULL,
            status TEXT NOT NULL,
            message_id BIGINT REFERENCES messages(id) ON DELETE CASCADE,
            PRIMARY KEY (dialog_id, run_id),
            CONSTRAINT dialog_runs_status_valid
                CHECK (status IN ('queued', 'running', 'completed', 'failed', 'interrupted')),
            CONSTRAINT dialog_runs_answer_valid
                CHECK ((status = 'completed') = (message_id IS NOT NULL))
        )
        """
    )


def downgrade() -> None:
    op.drop_table("dialog_runs")
