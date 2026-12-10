import time
from collections import defaultdict, deque
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session
from database import get_db
from models import User
from core.security import (
    verify_password,
    hash_password,
    create_access_token,
    get_current_user,
    require_roles,
)
from schemas.users import LoginRequest, UserCreate, PasswordChangeRequest, UserUpdate, UserPasswordReset
from core.audit import record_audit

router = APIRouter(prefix="/api/auth", tags=["Autenticación"])

# Protección básica contra fuerza bruta en /api/auth/login (ventana deslizante en memoria)
_LOGIN_WINDOW_SECONDS = 300
_LOGIN_MAX_ATTEMPTS = 10
_FAILED_LOGIN_ATTEMPTS: dict = defaultdict(deque)


def _check_login_rate_limit(key: str) -> None:
    now = time.monotonic()
    q = _FAILED_LOGIN_ATTEMPTS[key]
    while q and (now - q[0]) > _LOGIN_WINDOW_SECONDS:
        q.popleft()
    if len(q) >= _LOGIN_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Demasiados intentos fallidos de inicio de sesión. Intente nuevamente en unos minutos."
        )


def _record_failed_login_attempt(key: str) -> None:
    _FAILED_LOGIN_ATTEMPTS[key].append(time.monotonic())


def _clear_failed_login_attempts(key: str) -> None:
    _FAILED_LOGIN_ATTEMPTS.pop(key, None)


def reset_login_rate_limiter() -> None:
    _FAILED_LOGIN_ATTEMPTS.clear()

@router.post("/login")
async def login(request: Request, db: Session = Depends(get_db), req: Optional[LoginRequest] = None):
    username = None
    password = None

    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            body = await request.json()
            username = body.get("username")
            password = body.get("password")
        except Exception:
            pass
    elif "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        try:
            form = await request.form()
            username = form.get("username")
            password = form.get("password")
        except Exception:
            pass

    if not username and req:
        username = req.username
        password = req.password

    if not username or not password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Nombre de usuario y contraseña requeridos."
        )

    client_ip = request.client.host if request.client else ""
    clean_username = username.strip()
    rate_key = f"{client_ip}:{clean_username.lower()}"
    _check_login_rate_limit(rate_key)

    user = db.query(User).filter(User.username == clean_username, User.is_active == True).first()
    if not user or not verify_password(password, user.password_hash):
        _record_failed_login_attempt(rate_key)
        record_audit(db, None, "LOGIN_FAILED", "User", clean_username, {"attempted_username": clean_username}, client_ip)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contraseña incorrectos.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    _clear_failed_login_attempts(rate_key)
    token = create_access_token({"sub": user.username, "role": user.role, "name": user.full_name})
    record_audit(db, user, "LOGIN_SUCCESS", "User", str(user.id), {"role": user.role}, client_ip)
    db.commit()
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role,
            "branch_id": user.branch_id
        }
    }

@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "username": current_user.username,
        "full_name": current_user.full_name,
        "role": current_user.role,
        "branch_id": current_user.branch_id
    }

@router.post("/change-password")
def change_password(
    req: PasswordChangeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if not verify_password(req.old_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="La contraseña actual es incorrecta.")
    current_user.password_hash = hash_password(req.new_password)
    db.commit()
    return {"message": "Contraseña actualizada exitosamente."}

@router.get("/users")
def list_users(
    current_user: User = Depends(require_roles(["administradora", "directivo"])),
    db: Session = Depends(get_db)
):
    users = db.query(User).all()
    return [{
        "id": u.id,
        "username": u.username,
        "full_name": u.full_name,
        "role": u.role,
        "is_active": u.is_active,
        "branch_id": u.branch_id
    } for u in users]

@router.post("/users")
def create_user(
    req: UserCreate,
    current_user: User = Depends(require_roles(["directivo"])),
    db: Session = Depends(get_db)
):
    existing = db.query(User).filter(User.username == req.username).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"El nombre de usuario '{req.username}' ya está registrado.")
    user = User(
        username=req.username,
        password_hash=hash_password(req.password),
        full_name=req.full_name,
        role=req.role,
        branch_id=req.branch_id,
        is_active=True
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"id": user.id, "username": user.username, "full_name": user.full_name, "role": user.role}

@router.put("/users/{user_id}")
def update_user(
    user_id: int,
    req: UserUpdate,
    current_user: User = Depends(require_roles(["directivo"])),
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")

    if req.username is not None and req.username.strip():
        new_username = req.username.strip()
        if new_username != user.username:
            existing = db.query(User).filter(User.username == new_username).first()
            if existing:
                raise HTTPException(status_code=400, detail=f"El nombre de usuario '{new_username}' ya existe.")
            user.username = new_username

    if req.full_name is not None and req.full_name.strip():
        user.full_name = req.full_name.strip()

    if req.role is not None and req.role in ["cajera", "administradora", "directivo"]:
        user.role = req.role

    if req.password is not None and len(req.password.strip()) >= 4:
        user.password_hash = hash_password(req.password.strip())

    if req.is_active is not None:
        user.is_active = req.is_active

    db.commit()
    db.refresh(user)
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": user.is_active
    }

@router.patch("/users/{user_id}/password")
def reset_user_password(
    user_id: int,
    req: UserPasswordReset,
    current_user: User = Depends(require_roles(["directivo"])),
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")
    if len(req.new_password) < 4:
        raise HTTPException(status_code=400, detail="La contraseña debe tener al menos 4 caracteres.")

    user.password_hash = hash_password(req.new_password)
    db.commit()
    return {"success": True, "message": f"Contraseña restablecida para el usuario {user.username}."}

@router.patch("/users/{user_id}/toggle-status")
def toggle_user_status(
    user_id: int,
    current_user: User = Depends(require_roles(["directivo"])),
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="No puede desactivar su propia cuenta.")

    user.is_active = not user.is_active
    db.commit()
    return {"success": True, "is_active": user.is_active, "message": f"Estado del usuario {user.username} actualizado."}

@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    current_user: User = Depends(require_roles(["directivo"])),
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="No puede eliminar su propia cuenta directiva.")

    db.delete(user)
    db.commit()
    return {"success": True, "message": f"Usuario {user.username} eliminado correctamente."}


@router.post("/users/purge-test-users")
def purge_test_users(
    current_user: User = Depends(require_roles(["directivo"])),
    db: Session = Depends(get_db)
):
    """Elimina cuentas no directivas de prueba preservando al usuario directivo actual y demás directivos."""
    from core.audit import record_audit
    targets = db.query(User).filter(
        User.id != current_user.id,
        User.role != "directivo"
    ).all()
    removed = [u.username for u in targets]
    for u in targets:
        db.delete(u)
    record_audit(db, current_user, "PURGE_TEST_USERS", "User", str(current_user.id), {"removed": removed})
    db.commit()
    return {
        "success": True,
        "removed_count": len(removed),
        "message": f"Se eliminaron {len(removed)} cuentas no directivas. Se preservaron las cuentas directivas."
    }
