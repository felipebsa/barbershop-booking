"""Ajustes da agenda e folgas"""
from datetime import time

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    schedule = op.create_table(
        "schedule",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("slot_minutes", sa.Integer, nullable=False),
        sa.Column("weeks_visible", sa.Integer, nullable=False),
        sa.Column("lunch_start", sa.Time),
        sa.Column("lunch_end", sa.Time),
        sa.CheckConstraint("id = 1", name="schedule_single_row"),
        sa.CheckConstraint("weeks_visible BETWEEN 1 AND 4", name="schedule_weeks"),
    )
    work_days = op.create_table(
        "work_days",
        sa.Column("weekday", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("works", sa.Boolean, nullable=False),
        sa.Column("opens", sa.Time, nullable=False),
        sa.Column("closes", sa.Time, nullable=False),
        sa.CheckConstraint("weekday BETWEEN 0 AND 6", name="work_days_weekday"),
        sa.CheckConstraint("opens < closes", name="work_days_hours"),
    )
    op.create_table(
        "days_off",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("start_date", sa.Date, nullable=False),
        sa.Column("end_date", sa.Date, nullable=False),
        sa.CheckConstraint("start_date <= end_date", name="days_off_order"),
    )
    op.add_column("slots", sa.Column("kind", sa.String(10), nullable=False, server_default="rule"))

    # Um padrão pronto, que o dono muda no painel.
    op.bulk_insert(
        schedule,
        [{"id": 1, "slot_minutes": 45, "weeks_visible": 4, "lunch_start": time(13, 15), "lunch_end": time(14)}],
    )
    op.bulk_insert(
        work_days,
        [{"weekday": d, "works": d < 6, "opens": time(8), "closes": time(20)} for d in range(7)],
    )


def downgrade() -> None:
    op.execute("DELETE FROM slots WHERE kind = 'closed'")
    op.drop_column("slots", "kind")
    op.drop_table("days_off")
    op.drop_table("work_days")
    op.drop_table("schedule")
