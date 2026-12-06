"""Add the stored format of each story version."""

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE story_versions
        ADD COLUMN format text NOT NULL DEFAULT 'plain_text',
        ADD CONSTRAINT story_versions_format_valid
            CHECK (format IN ('plain_text', 'markdown'))
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE story_versions
        DROP CONSTRAINT story_versions_format_valid,
        DROP COLUMN format
    """)
