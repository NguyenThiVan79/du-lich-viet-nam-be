"""Remove the unused multi-image table; destinations retain their cover image.

Revision ID: e3b7c9d1f402
Revises: d9a4b6c8e201
"""

from alembic import op
import sqlalchemy as sa


revision = "e3b7c9d1f402"
down_revision = "d9a4b6c8e201"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_table("destination_images")


def downgrade():
    # Recreate the previous schema only; dropped rows require restoring a backup.
    op.create_table(
        "destination_images",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("destination_id", sa.Integer(), nullable=False),
        sa.Column("image_url", sa.Text(), nullable=False),
        sa.Column("is_thumbnail", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("display_order", sa.Integer(), server_default=sa.text("0"), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=True),
        sa.ForeignKeyConstraint(["destination_id"], ["destinations.id"], ondelete="CASCADE"),
    )
