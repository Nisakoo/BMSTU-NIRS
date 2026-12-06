"""Queue deleted audio objects in the transaction that removes their metadata."""

from collections.abc import Sequence

from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE audio_object_deletions (
            object_key TEXT PRIMARY KEY,
            retry_after TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX audio_object_deletions_due_idx "
        "ON audio_object_deletions (retry_after, object_key)"
    )
    op.execute(
        """
        CREATE FUNCTION queue_deleted_message_audio() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO audio_object_deletions (object_key) VALUES (OLD.object_key)
            ON CONFLICT DO NOTHING;
            RETURN OLD;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER message_audio_after_delete
        AFTER DELETE ON message_audio FOR EACH ROW
        WHEN (OLD.object_key IS NOT NULL)
        EXECUTE FUNCTION queue_deleted_message_audio()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER message_audio_after_delete ON message_audio")
    op.execute("DROP FUNCTION queue_deleted_message_audio()")
    op.execute("DROP TABLE audio_object_deletions")
