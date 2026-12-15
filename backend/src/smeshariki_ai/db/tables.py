"""SQLAlchemy Core description of the tables owned by this backend.

The schema is documented in docs/database.md; migrations are the source of
truth for the database itself.
"""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    PrimaryKeyConstraint,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)

metadata = MetaData()

users = Table(
    "users",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("login", Text, nullable=False),
    Column("password_hash", Text, nullable=False),
    Column("role", Text, nullable=False, server_default=text("'user'")),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    Column(
        "updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    CheckConstraint("login ~ '^[A-Za-z0-9_.-]{3,32}$'", name="users_login_format"),
    CheckConstraint("role IN ('user', 'admin')", name="users_role_valid"),
)
Index("users_login_lower_key", func.lower(users.c.login), unique=True)

refresh_sessions = Table(
    "refresh_sessions",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column(
        "user_id",
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column("family_id", Uuid, nullable=False, index=True),
    Column("token_hash", LargeBinary, nullable=False, unique=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True), nullable=True),
    Column(
        "replaced_by",
        Uuid,
        ForeignKey("refresh_sessions.id", ondelete="SET NULL"),
        nullable=True,
    ),
)

dialogs = Table(
    "dialogs",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column(
        "user_id",
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("title", Text, nullable=True),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    Column(
        "updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
)
Index(
    "dialogs_user_id_updated_at_idx",
    dialogs.c.user_id,
    dialogs.c.updated_at.desc(),
)

messages = Table(
    "messages",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column(
        "dialog_id",
        Uuid,
        ForeignKey("dialogs.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("position", Integer, nullable=False),
    Column("role", Text, nullable=False),
    Column("content", Text, nullable=False),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    UniqueConstraint("dialog_id", "position", name="messages_dialog_id_position_key"),
    CheckConstraint("role IN ('user', 'assistant')", name="messages_role_valid"),
)

dialog_runs = Table(
    "dialog_runs",
    metadata,
    Column(
        "dialog_id",
        Uuid,
        ForeignKey("dialogs.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("run_id", Uuid, primary_key=True),
    Column("status", Text, nullable=False),
    Column("message_id", BigInteger, ForeignKey("messages.id", ondelete="CASCADE")),
    CheckConstraint(
        "status IN ('queued', 'running', 'completed', 'failed', 'interrupted')",
        name="dialog_runs_status_valid",
    ),
    CheckConstraint(
        "(status = 'completed') = (message_id IS NOT NULL)",
        name="dialog_runs_answer_valid",
    ),
)


message_audio = Table(
    "message_audio",
    metadata,
    Column(
        "message_id",
        BigInteger,
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("voice_id", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("text_hash", Text, nullable=False),
    Column("voice_version", Text, nullable=False),
    Column("object_key", Text, nullable=True),
    Column("size_bytes", Integer, nullable=True),
    Column("etag", Text, nullable=True),
    Column("mime_type", Text, nullable=True),
    Column("duration_ms", Integer, nullable=True),
    # Legacy rows are lazily moved to Ceph; new rows never write bytes here.
    Column("audio_data", LargeBinary, nullable=True),
    Column("error_code", Text, nullable=True),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    Column(
        "updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    PrimaryKeyConstraint("message_id", "voice_id", name="message_audio_pkey"),
    CheckConstraint(
        "status IN ('pending', 'ready', 'failed')",
        name="message_audio_status_valid",
    ),
    CheckConstraint(
        "duration_ms IS NULL OR duration_ms >= 0",
        name="message_audio_duration_valid",
    ),
    CheckConstraint(
        "size_bytes IS NULL OR size_bytes >= 0",
        name="message_audio_size_valid",
    ),
)
Index("message_audio_object_key_idx", message_audio.c.object_key)

# Story tables and their foreign keys are defined in the story migrations.
story_version_audio = Table(
    "story_version_audio",
    metadata,
    Column("version_id", Uuid, primary_key=True),
    Column("voice_id", Text, primary_key=True),
    Column("status", Text, nullable=False),
    Column("text_hash", Text, nullable=False),
    Column("voice_version", Text, nullable=False),
    Column("object_key", Text),
    Column("size_bytes", Integer),
    Column("etag", Text),
    Column("mime_type", Text),
    Column("duration_ms", Integer),
    Column("error_code", Text),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    Column(
        "updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
)

audio_object_deletions = Table(
    "audio_object_deletions",
    metadata,
    Column("object_key", Text, primary_key=True),
    Column(
        "retry_after",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
)
Index(
    "audio_object_deletions_due_idx",
    audio_object_deletions.c.retry_after,
    audio_object_deletions.c.object_key,
)


message_feedback = Table(
    "message_feedback",
    metadata,
    Column(
        "message_id",
        BigInteger,
        ForeignKey("messages.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("score", SmallInteger, nullable=False),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    Column(
        "updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    CheckConstraint("score BETWEEN 1 AND 5", name="message_feedback_score_valid"),
)

# A report keeps copies of the texts: the user may delete the dialog later.
message_reports = Table(
    "message_reports",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column(
        "message_id",
        BigInteger,
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    ),
    Column("user_id", Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("reason", Text, nullable=False),
    Column("comment", Text, nullable=True),
    Column("request_text", Text, nullable=True),
    Column("answer_text", Text, nullable=False),
    Column("status", Text, nullable=False, server_default=text("'new'")),
    Column(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    ),
    Column("resolved_at", DateTime(timezone=True), nullable=True),
    Column(
        "resolved_by", Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    ),
    # When the user dismissed the news that the report was reviewed.
    Column("seen_at", DateTime(timezone=True), nullable=True),
    CheckConstraint(
        "reason IN ('scary', 'rude', 'wrong', 'other')",
        name="message_reports_reason_valid",
    ),
    CheckConstraint(
        "status IN ('new', 'resolved', 'dismissed')",
        name="message_reports_status_valid",
    ),
    CheckConstraint(
        "char_length(comment) <= 500", name="message_reports_comment_length"
    ),
)
Index(
    "ix_message_reports_status_created_at",
    message_reports.c.status,
    message_reports.c.created_at.desc(),
)
