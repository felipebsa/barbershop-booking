"""WhatsApp do cliente e avisos no celular do dono"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reservations", sa.Column("phone", sa.String(13)))
    op.add_column("reservations", sa.Column("notified_at", sa.DateTime(timezone=True)))
    op.execute("UPDATE reservations SET notified_at = now()")  # não avisar o que é antigo
    op.create_table(
        "devices",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("endpoint", sa.Text, nullable=False, unique=True),
        sa.Column("p256dh", sa.String(120), nullable=False),
        sa.Column("auth", sa.String(40), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("devices")
    op.drop_column("reservations", "notified_at")
    op.drop_column("reservations", "phone")
