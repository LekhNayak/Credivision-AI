from alembic import context
from sqlalchemy import NullPool, create_engine, make_url

from app.core.config import get_settings
from app.core.models import Base

admin_url = get_settings().database_admin_url
if admin_url is None:
    raise SystemExit("DATABASE_ADMIN_URL is not set")
url = make_url(admin_url.get_secret_value()).set(
    database=context.config.attributes.get("database")
)

with create_engine(url, poolclass=NullPool).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
