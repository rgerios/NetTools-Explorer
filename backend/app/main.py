import asyncio
import os
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.auth import hash_password
from app.automation import cleanup_loop, cloud_ranges_loop, collection_loop, dns_loop, interface_sync_loop, ipam_loop, notify_loop, rollup_loop, servers_loop, wifi_loop
from app.collectors.config_monitor import config_snapshot_loop
from app.collectors.ping_monitor import ping_monitor_loop
from app.config import settings
from app.database import RequestGate, SessionLocal
from app.models import AutomationSettings, Site, User
from app.routers import ai, alerts, auth, automation, capacity, dependencies, diagnostics, firewalls, flows, history, insights, inventory, ipam, logs, manual_topology, notifications, reports, servers, sflow, sites, switches, syslogs, tools, troubleshoot, users, wifi
from app.schema import prepare_database
from app.servers.scan import recover_scans
from app.syslog.server import start_syslog_servers, writer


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
    prepare_database()
    _seed_defaults()
    recover_scans()
    udp_transport = None
    tcp_server = None
    if settings.enable_embedded_syslog:
        udp_transport, tcp_server = await start_syslog_servers(
            settings.syslog_udp_port, settings.syslog_tcp_port
        )
    ping_task = asyncio.create_task(ping_monitor_loop(interval_seconds=60))
    config_task = asyncio.create_task(config_snapshot_loop(interval_seconds=86400))
    automation_tasks = [
        asyncio.create_task(loop()) for loop in (collection_loop, cleanup_loop, rollup_loop, interface_sync_loop, dns_loop, cloud_ranges_loop, notify_loop, wifi_loop, ipam_loop, servers_loop)
    ]
    yield
    for task in automation_tasks:
        task.cancel()
    ping_task.cancel()
    config_task.cancel()
    if udp_transport:
        udp_transport.close()
    if tcp_server:
        tcp_server.close()
    if settings.enable_embedded_syslog:
        await asyncio.to_thread(writer.flush)


app = FastAPI(title="DCTools - Overview API", version="0.1.0", lifespan=lifespan)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(RequestGate)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(diagnostics.router)
app.include_router(tools.router)
app.include_router(notifications.router)
app.include_router(reports.router)
app.include_router(dependencies.router)
app.include_router(sites.router)
app.include_router(troubleshoot.router)  # before switches: /{switch_id} would take its paths
app.include_router(switches.router)
app.include_router(insights.router)
app.include_router(syslogs.router)
app.include_router(manual_topology.router)
app.include_router(users.router)
app.include_router(logs.router)
app.include_router(automation.router)
app.include_router(flows.router)
app.include_router(sflow.router)
app.include_router(alerts.router)
app.include_router(firewalls.router)
app.include_router(capacity.router)
app.include_router(ai.router)
app.include_router(wifi.router)
app.include_router(ipam.router)
app.include_router(inventory.router)
app.include_router(history.router)
app.include_router(servers.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}
