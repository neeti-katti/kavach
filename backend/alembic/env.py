"""Alembic runs as the table owner (MIGRATION_DATABASE_URL). The app itself connects as a role without ownership."""
import sys
from pathlib import Path

from alembic import context
from sqlalchemy import create_engine

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import MIGRATION_DATABASE_URL  # noqa: E402

url = context.config.attributes.get("url") or MIGRATION_DATABASE_URL
if not url:
    raise RuntimeError("MIGRATION_DATABASE_URL (or DATABASE_URL) is not set.")

connection = context.config.attributes.get("connection")
if connection is not None:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
else:
    with create_engine(url).connect() as conn:
        context.configure(connection=conn)
        with context.begin_transaction():
            context.run_migrations()
