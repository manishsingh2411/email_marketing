from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from app.config import DATABASE_URL

connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False

engine = create_engine(DATABASE_URL, connect_args=connect_args, echo=False)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    """FastAPI dependency that yields a DB session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Create all tables if they don't exist."""
    from app import models  # noqa: F401  — ensures models are registered
    Base.metadata.create_all(bind=engine)


def run_migrations():
    """Add new columns to existing tables that predate them."""
    from sqlalchemy import inspect, text
    inspector = inspect(engine)

    migrations = {
        "cron_run_logs": [
            ("review_token", "VARCHAR(64)"),
            ("token_expires_at", "DATETIME"),
        ],
        "products": [
            ("consulting_url", "VARCHAR(500) DEFAULT ''"),
        ],
    }

    with engine.connect() as conn:
        for table, columns in migrations.items():
            if table not in inspector.get_table_names():
                continue
            existing = {col["name"] for col in inspector.get_columns(table)}
            for col_name, col_type in columns:
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}"))
        conn.commit()
