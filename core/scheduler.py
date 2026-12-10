import asyncio
import datetime
from database import SessionLocal
from services.backup_service import generate_deterministic_backup, prune_backups_fifo
from core.logging_config import get_logger

logger = get_logger("tev.scheduler")

_scheduler_task = None
_running = False

async def backup_scheduler_worker():
    global _running
    _running = True
    logger.info("Servicio de Backups Automaticos Diarios (FIFO) Iniciado.")

    while _running:
        try:
            now = datetime.datetime.now(datetime.timezone.utc)
            target = now.replace(hour=23, minute=59, second=0, microsecond=0)
            if now >= target:
                target += datetime.timedelta(days=1)
            seconds_until = (target - now).total_seconds()
            logger.info("Proximo backup programado en %.2f h (23:59:00 UTC).", seconds_until / 3600)
            await asyncio.sleep(min(seconds_until, 3600))
            now_check = datetime.datetime.now(datetime.timezone.utc)
            if now_check.hour == 23 and now_check.minute >= 58:
                logger.info("Ejecutando Snapshot Deterministico Diario y Rotacion FIFO...")
                db = SessionLocal()
                try:
                    res = generate_deterministic_backup(db, user=None, ip_address="SCHEDULER_LOCAL")
                    logger.info("Backup automatico completado: %s", res.get('filename'))
                except Exception as e:
                    logger.error("Fallo en backup automatico: %s", e)
                finally:
                    db.close()
                await asyncio.sleep(120)
        except asyncio.CancelledError:
            logger.info("Worker de backup cancelado ordenadamente.")
            break
        except Exception as e:
            logger.warning("Excepcion no critica en worker: %s", e)
            await asyncio.sleep(300)

def start_scheduler():
    global _scheduler_task
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            _scheduler_task = asyncio.create_task(backup_scheduler_worker())
    except Exception as e:
        logger.warning("No se pudo vincular al event loop: %s", e)

def stop_scheduler():
    global _running, _scheduler_task
    _running = False
    if _scheduler_task:
        _scheduler_task.cancel()
        _scheduler_task = None
