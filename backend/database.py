"""Database setup with SQLAlchemy + SQLite. Handles schema migration for new columns."""
import datetime
import glob
import os
import logging
import sqlite3
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import sessionmaker, declarative_base

logger = logging.getLogger(__name__)

DB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
os.makedirs(DB_DIR, exist_ok=True)
DB_PATH = os.path.join(DB_DIR, "stock_dashboard.db")

BACKUP_DIR = os.path.join(DB_DIR, "backups")
BACKUP_KEEP = int(os.getenv("DB_BACKUP_KEEP", "14"))  # 每日备份保留份数

engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


@event.listens_for(engine, "connect")
def _set_sqlite_pragmas(dbapi_conn, connection_record):
    """WAL + busy_timeout：允许读写并发，写冲突时等待而不是立刻报 'database is locked'。"""
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()


def backup_database(keep: int = BACKUP_KEEP) -> str:
    """在线备份 SQLite（支持 WAL），返回备份文件路径；自动按保留份数轮转。"""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = os.path.join(BACKUP_DIR, f"stock_dashboard-{ts}.db")

    src = sqlite3.connect(DB_PATH)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    files = sorted(glob.glob(os.path.join(BACKUP_DIR, "stock_dashboard-*.db")))
    for old in files[:-keep]:
        try:
            os.remove(old)
        except OSError:
            pass
    logger.info("DB backup written: %s (kept %d)", dest, min(keep, len(files)))
    return dest


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_column(table: str, column_def: str):
    """Add a column to an existing table if it doesn't already exist."""
    inspector = inspect(engine)
    columns = [c["name"] for c in inspector.get_columns(table)]
    col_name = column_def.split()[0]
    if col_name not in columns:
        with engine.connect() as conn:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column_def}"))
            conn.commit()
            logger.info(f"Added column '{column_def}' to '{table}'")


def init_db():
    """Create all tables and run migrations for new columns."""
    Base.metadata.create_all(bind=engine)
    # Migration: add role column to users table if missing
    _ensure_column("users", "role VARCHAR(20) DEFAULT 'user'")

    # Ensure quan_tech_levels table exists (not managed by SQLAlchemy models)
    with engine.connect() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS quan_tech_levels (
                stock_code  TEXT NOT NULL,
                trade_date  TEXT NOT NULL,
                last_adj    REAL,
                ma5         REAL,
                ma20        REAL,
                ma60        REAL,
                ma120       REAL,
                atr14       REAL,
                rsi14       REAL,
                h52w        REAL,
                l52w        REAL,
                updated_at  TEXT DEFAULT (datetime('now')),
                PRIMARY KEY (stock_code, trade_date)
            )
        """))
        conn.commit()
