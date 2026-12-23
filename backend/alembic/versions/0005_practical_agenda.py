"""Horário próprio de um dia, almoço por dia da semana, cliente fixo, troca de serviço e lembretes"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("work_days", sa.Column("lunch_start", sa.Time))
    op.add_column("work_days", sa.Column("lunch_end", sa.Time))
    op.execute(
        "UPDATE work_days SET lunch_start = s.lunch_start, lunch_end = s.lunch_end FROM schedule s"
    )
    op.drop_column("schedule", "lunch_start")
    op.drop_column("schedule", "lunch_end")
    op.add_column("schedule", sa.Column("reminded_on", sa.Date))
    op.create_table(
        "day_hours",
        sa.Column("day", sa.Date, primary_key=True),
        sa.Column("opens", sa.Time, nullable=False),
        sa.Column("closes", sa.Time, nullable=False),
        sa.Column("lunch_start", sa.Time),
        sa.Column("lunch_end", sa.Time),
        sa.CheckConstraint("opens < closes", name="day_hours_order"),
    )
    op.create_table(
        "regulars",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("nickname", sa.String(40), nullable=False),
        sa.Column("phone", sa.String(13)),
        sa.Column("service_id", sa.Integer, sa.ForeignKey("services.id"), nullable=False),
        sa.Column("starts", sa.Time, nullable=False),
        sa.Column("every_weeks", sa.Integer, nullable=False),
        sa.Column("next_day", sa.Date, nullable=False),
        sa.Column("skipped", sa.ARRAY(sa.Date), nullable=False, server_default="{}"),
        sa.CheckConstraint("every_weeks IN (1, 2)", name="regulars_every"),
    )
    op.add_column(
        "reservations",
        sa.Column("regular_id", sa.Integer, sa.ForeignKey("regulars.id", ondelete="SET NULL"), index=True),
    )
    op.add_column("reservations", sa.Column("paid_cents", sa.Integer, nullable=False, server_default="0"))
    op.execute("UPDATE reservations SET paid_cents = price_cents WHERE paid_at IS NOT NULL")
    # Pode ter mais de um serviço. O nome junta todos: "Corte + Barba".
    op.alter_column("reservations", "service_name", type_=sa.Text)
    op.add_column("reservations", sa.Column("services", sa.ARRAY(sa.Text)))
    op.execute("UPDATE reservations SET services = ARRAY[service_name]")
    op.alter_column("reservations", "services", nullable=False)
    op.add_column("reservations", sa.Column("reminded_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("reservations", "reminded_at")
    op.drop_column("reservations", "services")
    op.execute("UPDATE reservations SET service_name = left(service_name, 60)")
    op.alter_column("reservations", "service_name", type_=sa.String(60))
    op.drop_column("reservations", "paid_cents")
    op.drop_column("reservations", "regular_id")
    op.drop_table("regulars")
    op.drop_table("day_hours")
    op.drop_column("schedule", "reminded_on")
    op.add_column("schedule", sa.Column("lunch_start", sa.Time))
    op.add_column("schedule", sa.Column("lunch_end", sa.Time))
    op.execute(
        "UPDATE schedule SET lunch_start = d.lunch_start, lunch_end = d.lunch_end "
        "FROM work_days d WHERE d.weekday = 0"
    )
    op.drop_column("work_days", "lunch_end")
    op.drop_column("work_days", "lunch_start")
