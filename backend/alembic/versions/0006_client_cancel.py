"""Reserva desmarcada pelo próprio cliente"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reservations", sa.Column("client_canceled_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("reservations", "client_canceled_at")
