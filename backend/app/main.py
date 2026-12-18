import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.auth import hash_password
from app.collectors.config_monitor import config_snapshot_loop
from app.collectors.ping_monitor import ping_monitor_loop
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.models import Site, User
from app.routers import auth, manual_topology, sites, switches, syslogs, users
from app.syslog.server import start_syslog_servers


def _seed_defaults() -> None:
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            db.add(User(username="admin", password_hash=hash_password("admin123"), role="admin"))
            db.add(User(username="analista", password_hash=hash_password("analista123"), role="analyst"))
        if db.query(Site).count() == 0:
            db.add(Site(name="Hospital", description="Switches do complexo hospitalar", color="#10b981"))
            db.add(Site(name="Clínica X", description="Unidade Clínica X", color="#059669"))
            db.add(Site(name="Sede Adm", description="Prédio administrativo", color="#34d399"))
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    _seed_defaults()
    udp_transport = None
    tcp_server = None
    if settings.enable_embedded_syslog:
        udp_transport, tcp_server = await start_syslog_servers(
            settings.syslog_udp_port, settings.syslog_tcp_port
        )
    ping_task = asyncio.create_task(ping_monitor_loop(interval_seconds=60))
    config_task = asyncio.create_task(config_snapshot_loop(interval_seconds=86400))
    yield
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
app.include_router(syslogs.router)
app.include_router(manual_topology.router)
app.include_router(users.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}
