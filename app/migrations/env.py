from alembic import context

from app.models import Base

config = context.config
target_metadata = Base.metadata


def _run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,  # SQLite can't ALTER most things; batch mode rebuilds tables
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


connection = config.attributes.get("connection")
if connection is not None:
    _run(connection)
else:
    # Invoked from the alembic CLI: use the app's configured database.
    from app import settings
    from app.db import make_engine

    engine = make_engine(settings.db_url())
    with engine.begin() as conn:
        _run(conn)
