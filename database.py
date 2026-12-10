import os
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'tev_tesoreria.db')
_ENVIRONMENT = os.environ.get('ENVIRONMENT', 'development').lower()

# Soporte híbrido: Si existe DATABASE_URL (ej. Neon / Supabase PostgreSQL en la nube), se conecta allá.
# En producción es obligatorio PostgreSQL (fail-fast para evitar caída silenciosa a SQLite efímero).
RAW_DB_URL = os.environ.get('DATABASE_URL', '').strip()
if not RAW_DB_URL:
    if _ENVIRONMENT == 'production':
        raise RuntimeError(
            "CONFIGURACIÓN INVÁLIDA EN PRODUCCIÓN: DATABASE_URL es obligatorio "
            "(no se permite fallback silencioso a SQLite)."
        )
    RAW_DB_URL = f'sqlite:///{DB_PATH}'

# SQLAlchemy requiere 'postgresql://' en lugar de 'postgres://' que a veces entregan los proveedores
if RAW_DB_URL.startswith('postgres://'):
    DATABASE_URL = RAW_DB_URL.replace('postgres://', 'postgresql://', 1)
else:
    DATABASE_URL = RAW_DB_URL

if _ENVIRONMENT == 'production' and DATABASE_URL.startswith('sqlite'):
    raise RuntimeError(
        "CONFIGURACIÓN INVÁLIDA EN PRODUCCIÓN: DATABASE_URL debe apuntar a PostgreSQL, no a SQLite."
    )

# Si es PostgreSQL sin driver explícito (+psycopg o +psycopg2), priorizar psycopg2 (compatible con PgBouncer/Neon)
if DATABASE_URL.startswith('postgresql://'):
    try:
        import psycopg2  # noqa
        DATABASE_URL = DATABASE_URL.replace('postgresql://', 'postgresql+psycopg2://', 1)
    except ImportError:
        try:
            import psycopg  # noqa
            DATABASE_URL = DATABASE_URL.replace('postgresql://', 'postgresql+psycopg://', 1)
        except ImportError:
            pass

if DATABASE_URL.startswith('sqlite'):
    engine = create_engine(
        DATABASE_URL,
        connect_args={'check_same_thread': False, 'timeout': 30}
    )
    
    # Activar WAL mode y busy timeout para alta concurrencia en SQLite
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()
else:
    DB_POOL_SIZE = int(os.environ.get('DB_POOL_SIZE', '5'))
    DB_MAX_OVERFLOW = int(os.environ.get('DB_MAX_OVERFLOW', '10'))
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=DB_POOL_SIZE,
        max_overflow=DB_MAX_OVERFLOW
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
