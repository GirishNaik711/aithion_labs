from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base
from backend.config import settings

engine = create_engine(
    settings.DATABASE_URL,
    connect_args={"check_same_thread": False}  # SQLite specific
)

# Enable foreign keys for SQLite
@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    import backend.models  # noqa - triggers all model imports
    Base.metadata.create_all(bind=engine)

    # Idempotent migrations for new columns
    from sqlalchemy import text
    migration_stmts = [
        "ALTER TABLE source_videos ADD COLUMN session_id TEXT REFERENCES recording_sessions(id)",
        "ALTER TABLE source_videos ADD COLUMN camera_role TEXT",
        "ALTER TABLE source_videos ADD COLUMN speaker_label TEXT",
        "ALTER TABLE clips ADD COLUMN session_id TEXT REFERENCES recording_sessions(id)",
        "ALTER TABLE clips ADD COLUMN speaker_index INTEGER",
        "ALTER TABLE source_videos ADD COLUMN is_multi_speaker INTEGER DEFAULT 0",
    ]
    with engine.connect() as conn:
        for stmt in migration_stmts:
            try:
                conn.execute(text(stmt))
                conn.commit()
            except Exception:
                pass  # OperationalError: duplicate column name — safe to skip