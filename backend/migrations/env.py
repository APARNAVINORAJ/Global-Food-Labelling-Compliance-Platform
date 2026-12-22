from logging.config import fileConfig
from app.models import AccessRequest, User, UserSubscription, UserUsage

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import get_database_url
from app.models.database import Base

# Alembic Config object
config = context.config

# Configure Python logging from alembic.ini
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Use the same database URL as the application
database_url = get_database_url().render_as_string(hide_password=False)

# Escape percent signs because Alembic ConfigParser
# treats % as interpolation syntax.
config.set_main_option(
    "sqlalchemy.url",
    database_url.replace("%", "%%"),
)

# Alembic will inspect our SQLAlchemy models through Base.metadata
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
