import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from core.config import IS_PRODUCTION, get_cors_origins, COMPANY_NAME, COMPANY_SLOGAN, APP_VERSION
from core.logging_config import setup_logging, get_logger
from core.scheduler import start_scheduler, stop_scheduler
from database import engine, Base

setup_logging()
logger = get_logger("tev.main")

# Importar Enrutadores Modulares
from routers.auth import router as auth_router
from routers.sales import router as sales_router
from routers.expenses import router as expenses_router
from routers.cxc import router as cxc_router, receivables_router
from routers.accounts import router as accounts_router
from routers.cash_close import router as cash_close_router, cash_close_legacy_router
from routers.categories import router as categories_router
from routers.transfers import router as transfers_router
from routers.audit import router as audit_router
from routers.system import router as system_router
from routers.dashboard import router as dashboard_router
from routers.transactions import router as transactions_router
from routers.suppliers import router as suppliers_router
from routers.commissions import router as commissions_router
from routers.manuals import router as manuals_router

# Inicializar Base de Datos
Base.metadata.create_all(bind=engine)
try:
    from init_db import init_all
    init_all()
except Exception as e:
    logger.warning("init_db error: %s", e)

# Ciclo de Vida: Iniciar y Detener Scheduler Automático FIFO
@asynccontextmanager
async def lifespan(app: FastAPI):
    start_scheduler()
    yield
    stop_scheduler()

# FastAPI: API REST Pura + Entrega de Sistema de Tesorería Integral
app = FastAPI(
    title=f"{COMPANY_NAME} - Sistema de Tesorería & Flujo de Caja",
    version=APP_VERSION,
    docs_url=None if IS_PRODUCTION else "/docs",
    redoc_url=None if IS_PRODUCTION else "/redoc",
    openapi_url=None if IS_PRODUCTION else "/openapi.json",
    lifespan=lifespan
)

# Cabeceras de Seguridad HTTP (incluye CSP compatible con Alpine.js y Tailwind local)
_CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Content-Security-Policy", _CSP_POLICY)
    if IS_PRODUCTION:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response

# CORS Estricto (Soporta Frontend Vite en localhost:5173 y producción)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Montar Enrutadores
app.include_router(auth_router)
app.include_router(sales_router)
app.include_router(expenses_router)
app.include_router(cxc_router)
app.include_router(receivables_router)
app.include_router(accounts_router)
app.include_router(cash_close_router)
app.include_router(cash_close_legacy_router)
app.include_router(categories_router)
app.include_router(transfers_router)
app.include_router(audit_router)
app.include_router(system_router)
app.include_router(dashboard_router)
app.include_router(transactions_router)
app.include_router(suppliers_router)
app.include_router(commissions_router)
app.include_router(manuals_router)

@app.get("/health")
def root_health():
    return {
        "status": "healthy",
        "application": "OK",
        "company": COMPANY_NAME,
        "version": APP_VERSION
    }

# Servir Frontend Completo TEV (Flujo de Caja, Reportes One-Page, Mostrador, Auditoría)
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

@app.get("/")
def read_root():
    index_file = os.path.join(static_dir, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {
        "service": COMPANY_NAME,
        "slogan": COMPANY_SLOGAN,
        "status": "online",
        "version": APP_VERSION
    }



