"""Align schema with the existing database."""

from alembic import op
import sqlalchemy as sa

revision = "d9a4b6c8e201"
down_revision = "1abe3fa98f12"
branch_labels = None
depends_on = None

BUSINESS_INDEXES = (
    ("activity_logs", "idx_activity_logs_user", "user_id"),
    ("destinations", "idx_destinations_active", "is_active"),
    ("destinations", "idx_destinations_category", "category_id"),
    ("destinations", "idx_destinations_province", "province_id"),
    ("favorites", "idx_favorites_user", "user_id"),
    ("reviews", "idx_reviews_destination", "destination_id"),
)

REDUNDANT_ID_INDEX_TABLES = (
    "activity_logs",
    "categories",
    "destination_images",
    "destinations",
    "favorites",
    "password_reset_tokens",
    "provinces",
    "reviews",
    "roles",
    "tags",
)

COLUMN_DEFAULTS = (
    ("categories", "is_active", sa.Boolean(), False, sa.true()),
    ("destinations", "is_featured", sa.Boolean(), False, sa.false()),
    ("destinations", "is_active", sa.Boolean(), False, sa.true()),
    ("destination_images", "is_thumbnail", sa.Boolean(), False, sa.false()),
    ("destination_images", "display_order", sa.Integer(), True, sa.text("0")),
    ("reviews", "is_active", sa.Boolean(), False, sa.true()),
)


def upgrade():
    for table, name, column in BUSINESS_INDEXES:
        op.create_index(name, table, [column], unique=False)

    for table in REDUNDANT_ID_INDEX_TABLES:
        op.drop_index(f"ix_{table}_id", table_name=table)

    for table, column, column_type, nullable, default in COLUMN_DEFAULTS:
        op.alter_column(
            table,
            column,
            existing_type=column_type,
            existing_nullable=nullable,
            server_default=default,
        )

    op.execute(
        "ALTER TABLE reviews RENAME CONSTRAINT "
        "ck_reviews_rating TO reviews_rating_check"
    )


def downgrade():
    op.execute(
        "ALTER TABLE reviews RENAME CONSTRAINT "
        "reviews_rating_check TO ck_reviews_rating"
    )

    for table, column, column_type, nullable, default in reversed(COLUMN_DEFAULTS):
        op.alter_column(
            table,
            column,
            existing_type=column_type,
            existing_nullable=nullable,
            server_default=None,
        )

    for table in reversed(REDUNDANT_ID_INDEX_TABLES):
        op.create_index(f"ix_{table}_id", table, ["id"], unique=False)

    for table, name, column in reversed(BUSINESS_INDEXES):
        op.drop_index(name, table_name=table)
