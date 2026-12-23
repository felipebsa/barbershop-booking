from alembic import context

from database import Base, engine
from models import device, reservation, schedule, service, slot, user  # noqa: F401

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
