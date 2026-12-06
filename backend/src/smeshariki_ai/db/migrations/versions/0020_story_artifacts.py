"""Store user-owned stories, versions and dialog clarification state."""

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE stories (
            id uuid PRIMARY KEY,
            owner_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE
        )
    """)
    op.execute("CREATE INDEX stories_owner_idx ON stories(owner_id)")
    op.execute("""
        CREATE TABLE story_versions (
            id uuid PRIMARY KEY,
            story_id uuid NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
            number integer NOT NULL CHECK (number > 0),
            title text NOT NULL,
            text text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            base_version_id uuid,
            UNIQUE (story_id, number),
            UNIQUE (story_id, id),
            FOREIGN KEY (story_id, base_version_id)
                REFERENCES story_versions(story_id, id)
        )
    """)
    op.execute("""
        CREATE TABLE story_pins (
            story_id uuid PRIMARY KEY REFERENCES stories(id) ON DELETE CASCADE,
            version_id uuid NOT NULL,
            FOREIGN KEY (story_id, version_id) REFERENCES story_versions(story_id, id)
        )
    """)
    op.execute("""
        CREATE TABLE story_message_versions (
            message_id bigint PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
            version_id uuid NOT NULL REFERENCES story_versions(id) ON DELETE CASCADE
        )
    """)
    op.execute(
        "CREATE INDEX story_message_versions_version_idx ON story_message_versions(version_id)"
    )
    op.execute("""
        CREATE TABLE story_clarifications (
            message_id bigint PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
            request text NOT NULL,
            reading_minutes integer,
            option_ids uuid[] NOT NULL,
            resolved boolean NOT NULL DEFAULT false
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE story_clarifications")
    op.execute("DROP TABLE story_message_versions")
    op.execute("DROP TABLE story_pins")
    op.execute("DROP TABLE story_versions")
    op.execute("DROP TABLE stories")
