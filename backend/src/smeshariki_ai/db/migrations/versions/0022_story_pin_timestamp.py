"""Track when a story version is pinned to the shelf."""

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE story_pins ADD COLUMN pinned_at timestamptz NOT NULL DEFAULT clock_timestamp()"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE story_pins DROP COLUMN pinned_at")
