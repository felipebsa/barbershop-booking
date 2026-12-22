"""Tabelas iniciais"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "services",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("price_cents", sa.Integer, nullable=False),
        sa.Column("slots", sa.Integer, nullable=False),
        sa.Column("active", sa.Boolean, nullable=False),
        sa.CheckConstraint("price_cents >= 100", name="services_min_price"),
        sa.CheckConstraint("slots BETWEEN 1 AND 8", name="services_slots"),
    )
    op.create_table(
        "reservations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("nickname", sa.String(40)),
        sa.Column("service_name", sa.String(60), nullable=False),
        sa.Column("price_cents", sa.Integer, nullable=False),
        sa.Column("start_at", TS, nullable=False),
        sa.Column("end_at", TS, nullable=False),
        sa.Column("expires_at", TS),
        sa.Column("client_hash", sa.String(32)),
        sa.Column("charge_id", sa.String(80), unique=True),
        sa.Column("pix_code", sa.Text),
        sa.Column("charge_open", sa.Boolean, nullable=False),
        sa.Column("checked_at", TS),
        sa.Column("paid_at", TS),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "slots",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("start_at", TS, nullable=False, unique=True),
        sa.Column("end_at", TS, nullable=False),
        sa.Column(
            "reservation_id",
            sa.Integer,
            sa.ForeignKey("reservations.id", ondelete="SET NULL"),
            index=True,
        ),
    )
    # O próprio banco recusa dois horários que se sobrepõem.
    op.execute(
        "ALTER TABLE slots ADD CONSTRAINT slots_no_overlap "
        "EXCLUDE USING gist (tstzrange(start_at, end_at) WITH &&)"
    )


def downgrade() -> None:
    op.drop_table("slots")
    op.drop_table("reservations")
    op.drop_table("services")
