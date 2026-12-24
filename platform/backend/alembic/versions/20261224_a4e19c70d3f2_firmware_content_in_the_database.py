"""firmware content in the database

Revision ID: a4e19c70d3f2
Revises: f6c2d8e40b17
Create Date: 2026-12-24 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a4e19c70d3f2"
down_revision: str | None = "f6c2d8e40b17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# The catalogue is emptied both ways: the files are not where the other version looks for them. The
# app checks GitHub when it starts and brings the releases back; an uploaded file must be uploaded
# again.
def upgrade() -> None:
    op.execute("DELETE FROM firmware_files")
    op.drop_column("firmware_files", "filename")
    op.add_column("firmware_files", sa.Column("data", sa.LargeBinary(), nullable=False))


def downgrade() -> None:
    op.execute("DELETE FROM firmware_files")
    op.drop_column("firmware_files", "data")
    op.add_column("firmware_files", sa.Column("filename", sa.String(length=160), nullable=False))
