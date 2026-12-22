import asyncio
import os
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.auth import hash_password
from app.automation import cleanup_loop, collection_loop
from app.collectors.config_monitor import config_snapshot_loop
from app.collectors.ping_monitor import ping_monitor_loop
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.models import AutomationSettings, Site, User
from app.routers import auth, automation, flows, insights, logs, manual_topology, sites, switches, syslogs, users
from app.syslog.server import start_syslog_servers


def _seed_admin_user(db) -> None:
    """Create the initial admin user with a random password on first boot.

    The generated password is written to ADMIN_CREDENTIALS_FILE (if set) so
    the operator can retrieve it after deployment; it is never hardcoded.
    """
    password = secrets.token_urlsafe(18)
    db.add(User(username="admin", password_hash=hash_password(password), role="admin"))

    credentials_file = os.environ.get("ADMIN_CREDENTIALS_FILE")
    if credentials_file:
        os.makedirs(os.path.dirname(credentials_file), exist_ok=True)
        with open(credentials_file, "w") as f:
            f.write(f"admin:{password}\n")
        os.chmod(credentials_file, 0o600)

    print("=" * 60)
    print("Usuário admin criado. Credenciais iniciais:")
    print("  Usuário: admin")
    print(f"  Senha:   {password}")
    print("Troque essa senha após o primeiro login.")
    print("=" * 60)


def _add_missing_columns() -> None:
    """create_all() never alters existing tables, so columns added to them
    after a deployment already exists have to be added here."""
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE switch_metrics ADD COLUMN IF NOT EXISTS reachable BOOLEAN"))
        conn.execute(text("ALTER TABLE automation_settings ADD COLUMN IF NOT EXISTS flow_retention_days INTEGER DEFAULT 30"))


def _seed_defaults() -> None:
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            _seed_admin_user(db)
        if db.query(Site).count() == 0:
            db.add(Site(name="Hospital", description="Switches do complexo hospitalar", color="#10b981"))
            db.add(Site(name="Clínica X", description="Unidade Clínica X", color="#059669"))
            db.add(Site(name="Sede Adm", description="Prédio administrativo", color="#34d399"))
        if db.get(AutomationSettings, 1) is None:
            db.add(AutomationSettings(id=1))
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    _add_missing_columns()
    _seed_defaults()
    udp_transport = None
    tcp_server = None
    if settings.enable_embedded_syslog:
        udp_transport, tcp_server = await start_syslog_servers(
            settings.syslog_udp_port, settings.syslog_tcp_port
        )
    ping_task = asyncio.create_task(ping_monitor_loop(interval_seconds=60))
    config_task = asyncio.create_task(config_snapshot_loop(interval_seconds=86400))
    automation_tasks = [asyncio.create_task(collection_loop()), asyncio.create_task(cleanup_loop())]
    yield
    for task in automation_tasks:
        task.cancel()
    ping_task.cancel()
    config_task.cancel()
    if udp_transport:
        udp_transport.close()
    if tcp_server:
        tcp_server.close()
        await tcp_server.wait_closed()


app = FastAPI(title="NetTools Explorer API", version="0.1.0", lifespan=lifespan)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs("uploads/topology", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

app.include_router(auth.router)
app.include_router(sites.router)
app.include_router(switches.router)
app.include_router(insights.router)
app.include_router(syslogs.router)
app.include_router(manual_topology.router)
app.include_router(users.router)
app.include_router(logs.router)
app.include_router(automation.router)
app.include_router(flows.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}
