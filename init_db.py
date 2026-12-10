import os
import sys
from sqlalchemy import text

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from database import engine, Base, SessionLocal
import models
from models import Branch, CashRegister, User, TreasuryAccount, BudgetCategory, SystemSetting
from core import security as auth

def run_migrations():
    with engine.begin() as conn:
        is_sqlite = engine.dialect.name == 'sqlite'
        Base.metadata.create_all(bind=conn)

        columns_to_add = [
            ('users', 'branch_id', 'INTEGER'),
            ('transactions', 'branch_id', 'INTEGER'),
            ('transactions', 'cash_register_id', 'INTEGER'),
            ('daily_cash_closes', 'branch_id', 'INTEGER'),
            ('daily_cash_closes', 'cash_register_id', 'INTEGER'),
            ('transactions', 'doc_type', 'VARCHAR(30)'),
            ('transactions', 'doc_number', 'VARCHAR(100)'),
            ('transactions', 'client_name', 'VARCHAR(150)'),
            ('transactions', 'client_rif', 'VARCHAR(50)'),
            ('transactions', 'is_credit', 'BOOLEAN'),
            ('transactions', 'credit_status', 'VARCHAR(20)'),
            ('transactions', 'credit_original_amount_usd', 'FLOAT'),
            ('transactions', 'credit_balance_pending_usd', 'FLOAT'),
            ('transactions', 'parent_transaction_id', 'INTEGER'),
            ('transactions', 'pos_terminal', 'VARCHAR(50)'),
            ('transactions', 'pos_lot_number', 'VARCHAR(50)'),
            ('transactions', 'tax_retention_amount', 'FLOAT'),
            ('transactions', 'tax_retention_proof', 'VARCHAR(100)'),
            ('transactions', 'invoice_date', 'DATE'),
            ('transactions', 'seller_code', 'VARCHAR(10)'),
            ('transactions', 'seller_name', 'VARCHAR(100)'),
            ('daily_cash_closes', 'zelle_usd', 'FLOAT'),
            ('daily_cash_closes', 'binance_usd', 'FLOAT')
        ]

        for table, col, coltype in columns_to_add:
            try:
                if is_sqlite:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {coltype};"))
                else:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {coltype};"))
            except Exception:
                pass

        if not is_sqlite:
            try:
                conn.execute(text("ALTER TABLE transactions ALTER COLUMN account_id DROP NOT NULL;"))
            except Exception:
                pass

    # Ejecutar migraciones Alembic automáticamente (sella baseline si es BD existente y sube a head)
    try:
        from scripts.migrate_db import run_alembic_auto_upgrade
        run_alembic_auto_upgrade(engine)
    except Exception as e:
        print(f"[WARN] alembic auto-upgrade: {e}")

def init_all():
    run_migrations()
    db = SessionLocal()
    try:
        # 1. Ensure default Branch exists
        branch = db.query(Branch).filter(Branch.code == 'TEV-CENTRO').first()
        if not branch:
            branch = Branch(
                code='TEV-CENTRO',
                name='Sede Principal - Valencia Centro',
                address='Av. Bolívar / Centro de Valencia, Carabobo',
                phone='0414-1234567',
                is_active=True
            )
            db.add(branch)
            db.commit()
            db.refresh(branch)

        # 2. Ensure default Cash Register exists
        cash_reg = db.query(CashRegister).filter(CashRegister.branch_id == branch.id, CashRegister.code == 'CAJA-01').first()
        if not cash_reg:
            cash_reg = CashRegister(
                branch_id=branch.id,
                code='CAJA-01',
                name='Caja Mostrador Principal',
                is_active=True
            )
            db.add(cash_reg)
            db.commit()

        # 3. Ensure Default Users exist (SOLO bootstrap inicial: jamás sobrescribir claves ni estado existente)
        default_users = [
            ('master', os.environ.get('INIT_MASTER_PASSWORD', 'master2026*'), 'Superintendente Master TEV', 'directivo'),
            ('directivo', os.environ.get('INIT_DIRECTIVO_PASSWORD', 'tev2026*'), 'Dirección General TEV', 'directivo'),
            ('administradora', os.environ.get('INIT_ADMIN_PASSWORD', 'admin2026*'), 'Administradora TEV', 'administradora'),
            ('cajera1', os.environ.get('INIT_CAJERA1_PASSWORD', 'caja12026*'), 'Cajera Principal TEV', 'cajera'),
            ('cajera2', os.environ.get('INIT_CAJERA2_PASSWORD', 'caja22026*'), 'Cajera Auxiliar TEV', 'cajera')
        ]
        for uname, pwd, fname, role in default_users:
            u = db.query(User).filter(User.username == uname).first()
            if not u:
                u = User(
                    username=uname,
                    password_hash=auth.hash_password(pwd),
                    full_name=fname,
                    role=role,
                    branch_id=branch.id,
                    is_active=True
                )
                db.add(u)
            else:
                # Preservar contraseña, rol y estado is_active configurados en producción
                if not u.branch_id:
                    u.branch_id = branch.id

        # 4. Ensure Default Treasury Accounts exist
        default_accounts = [
            ('Efectivo USD (Caja Tienda)', 'USD', 'EFECTIVO', 0.0),
            ('Efectivo VES (Gaveta Tienda)', 'VES', 'EFECTIVO', 0.0),
            ('Banesco Banco Universal (VES)', 'VES', 'BANCO', 0.0),
            ('Banco Mercantil (VES)', 'VES', 'BANCO', 0.0),
            ('Bancaribe (VES)', 'VES', 'BANCO', 0.0),
            ('Banco de Venezuela (VES)', 'VES', 'BANCO', 0.0),
            ('Banco Nacional de Crédito - BNC (VES)', 'VES', 'BANCO', 0.0),
            ('Cashea (VES)', 'VES', 'BANCO', 0.0),
            ('Banesco Panamá (USD)', 'USD', 'BANCO', 0.0),
            ('Zelle / Custodia USD', 'USD', 'BANCO', 0.0),
            ('Billetera Binance USDT', 'USDT', 'BILLETERA', 0.0),
            ('Saldo a Favor Clientes (Notas de Crédito)', 'USD', 'OTRO', 0.0),
            ('Cartera CxC (Ventas a Crédito)', 'USD', 'CXC', 0.0),
            ('Retenciones SENIAT Recibidas de Clientes', 'USD', 'RETENCION_CLIENTE', 0.0)
        ]
        for name, curr, atype, init_bal in default_accounts:
            acc = db.query(TreasuryAccount).filter(TreasuryAccount.name == name).first()
            if not acc:
                acc = TreasuryAccount(
                    name=name,
                    currency=curr,
                    account_type=atype,
                    initial_balance=init_bal,
                    is_active=True
                )
                db.add(acc)

        # 5. Ensure Default Budget Categories exist
        default_categories = [
            (1, 'Impuestos Seniat', 1500.0),
            (2, 'Impuestos Municipales', 500.0),
            (3, 'Parafiscales', 100.0),
            (4, 'Servicios', 1000.0),
            (5, 'Gastos Operativos y Mantenimiento', 500.0),
            (6, 'Alquileres', 2250.0),
            (7, 'Nomina y Pasivos Laborales', 4500.0),
            (8, 'Comisiones por venta', 1200.0),
            (9, 'Gastos Extraordinarios', 1000.0),
            (10, 'Compras de Bienes', 500.0),
            (11, 'Retiros de Accionista', 750.0),
            (12, 'Mantenimiento Flota', 200.0)
        ]
        for c_code, c_name, c_budget in default_categories:
            cat = db.query(BudgetCategory).filter(BudgetCategory.code == c_code).first()
            if not cat:
                cat = BudgetCategory(
                    code=c_code,
                    name=c_name,
                    monthly_budget_usd=c_budget,
                    is_active=True
                )
                db.add(cat)

        # 6. Ensure Default Settings exist
        settings = [
            ('tasa_bcv', '848.55'),
            ('tasa_paralelo', '850.00'),
            ('alerta_saldo_minimo_usd', '500'),
            ('alerta_descuadre_caja_usd', '5')
        ]
        for k, v in settings:
            s = db.query(SystemSetting).filter(SystemSetting.key == k).first()
            if not s:
                s = SystemSetting(key=k, value=v)
                db.add(s)

        db.commit()
    except Exception as e:
        db.rollback()
        raise
    finally:
        db.close()

# Alias for backwards compatibility
init_database = init_all

if __name__ == '__main__':
    init_all()
    print("Database initialized.")
