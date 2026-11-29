from alembic import context

from config import Settings
from storage import Storage, metadata

settings = Settings()
if context.is_offline_mode():
    context.configure(url=settings.database_url.get_secret_value(), target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()
else:
    storage = Storage(settings)
    try:
        with storage.engine.connect() as connection:
            context.configure(connection=connection, target_metadata=metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        storage.close()
