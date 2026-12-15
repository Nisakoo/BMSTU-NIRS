"""Keep private voiceovers for the lifetime of a story version."""

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE story_version_audio (
            version_id uuid NOT NULL REFERENCES story_versions(id) ON DELETE CASCADE,
            voice_id text NOT NULL,
            status text NOT NULL CHECK (status IN ('pending', 'ready', 'failed')),
            text_hash text NOT NULL,
            voice_version text NOT NULL,
            object_key text,
            size_bytes integer CHECK (size_bytes >= 0),
            etag text,
            mime_type text,
            duration_ms integer CHECK (duration_ms >= 0),
            error_code text,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (version_id, voice_id)
        )
    """)
    op.execute("""
        CREATE TRIGGER story_version_audio_after_delete
        AFTER DELETE ON story_version_audio FOR EACH ROW
        WHEN (OLD.object_key IS NOT NULL)
        EXECUTE FUNCTION queue_deleted_message_audio()
    """)


def downgrade() -> None:
    op.execute("DELETE FROM story_version_audio")
    op.execute("DROP TABLE story_version_audio")
