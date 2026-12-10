import datetime
from database import Base


def utc_now() -> datetime.datetime:
    """Retorna UTC naive compatible con SQLite/PostgreSQL sin deprecation warnings en Python 3.12+."""
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


__all__ = ['Base', 'utc_now']
