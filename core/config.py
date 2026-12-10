import os
from typing import List

ENVIRONMENT = os.environ.get('ENVIRONMENT', 'development').lower()
IS_PRODUCTION = ENVIRONMENT == 'production'
IS_STAGING = ENVIRONMENT == 'staging'
APP_VERSION = os.environ.get('APP_VERSION', '2.6.25')

# Parámetros Institucionales (White-Label / Multi-Empresa)
COMPANY_NAME = os.environ.get('COMPANY_NAME', 'Todo Eléctrico Valencia, C.A.')
COMPANY_RIF = os.environ.get('COMPANY_RIF', 'J-30798687-3')
COMPANY_SLOGAN = os.environ.get('COMPANY_SLOGAN', 'Sistema de Tesorería, Gastos y Flujo de Caja')
PRIMARY_CURRENCY = os.environ.get('PRIMARY_CURRENCY', 'USD')
SECONDARY_CURRENCY = os.environ.get('SECONDARY_CURRENCY', 'VES')

# Parámetros de Seguridad y Sesión
_DEV_JWT_SECRET_DEFAULT = 'todo-electrico-valencia-seguridad-jwt-2026-secret'
_DEV_MASTER_KEY_DEFAULT = 'TEV-MASTER-RESET-2026'

JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY', _DEV_JWT_SECRET_DEFAULT)
JWT_ALGORITHM = 'HS256'
ACCESS_TOKEN_EXPIRE_HOURS = int(os.environ.get('ACCESS_TOKEN_EXPIRE_HOURS', '12'))
MASTER_ADMIN_KEY = os.environ.get('MASTER_ADMIN_KEY', _DEV_MASTER_KEY_DEFAULT)


def validate_production_config() -> None:
    """Fail-fast en producción si faltan secretos críticos o conservan el default de desarrollo."""
    if not IS_PRODUCTION:
        return
    if not JWT_SECRET_KEY or JWT_SECRET_KEY == _DEV_JWT_SECRET_DEFAULT or len(JWT_SECRET_KEY) < 16:
        raise RuntimeError(
            "CONFIGURACIÓN INVÁLIDA EN PRODUCCIÓN: JWT_SECRET_KEY debe configurarse por variable de entorno "
            "con al menos 16 caracteres y distinta al valor de desarrollo."
        )
    if not MASTER_ADMIN_KEY or MASTER_ADMIN_KEY == _DEV_MASTER_KEY_DEFAULT or len(MASTER_ADMIN_KEY) < 8:
        raise RuntimeError(
            "CONFIGURACIÓN INVÁLIDA EN PRODUCCIÓN: MASTER_ADMIN_KEY debe configurarse por variable de entorno "
            "y ser distinta al valor de desarrollo."
        )


validate_production_config()

# Política FIFO de Respaldo Automático
FIFO_BACKUP_MAX_COUNT = int(os.environ.get('FIFO_BACKUP_MAX_COUNT', '14'))
FIFO_BACKUP_RETENTION_DAYS = int(os.environ.get('FIFO_BACKUP_RETENTION_DAYS', '15'))

def get_cors_origins() -> List[str]:
    if IS_PRODUCTION:
        origins_raw = os.environ.get(
            'CORS_ORIGINS',
            'https://tev-tesoreria.onrender.com,https://tev-tesoreria-prod.onrender.com,https://tev-tesoreria-frontend.onrender.com'
        )
        return [o.strip() for o in origins_raw.split(',') if o.strip()]
    elif IS_STAGING:
        origins_raw = os.environ.get('CORS_ORIGINS', 'https://tev-tesoreria-staging.onrender.com,http://localhost:8000,http://127.0.0.1:8000,http://localhost:5173,http://127.0.0.1:5173')
        return [o.strip() for o in origins_raw.split(',') if o.strip()]
    return ["*"]

