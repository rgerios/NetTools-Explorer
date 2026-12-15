from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import Base, engine
from app.routers import switches, syslogs
from app.syslog.server import start_syslog_servers


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    udp_transport = None
    tcp_server = None
    if settings.enable_embedded_syslog:
        udp_transport, tcp_server = await start_syslog_servers(
            settings.syslog_udp_port, settings.syslog_tcp_port
        )
    yield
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

app.include_router(switches.router)
app.include_router(syslogs.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}
