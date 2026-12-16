"""add page number to document chunks"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "b27e6ad9012c"
down_revision: Union[str, Sequence[str], None] = "6cb49173145b"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("document_chunks", sa.Column("page_number", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("document_chunks", "page_number")
