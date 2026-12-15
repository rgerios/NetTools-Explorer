from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg2://nettools:nettools_secret@localhost:5432/nettools_explorer"
    syslog_udp_port: int = 5514
    syslog_tcp_port: int = 5514
    enable_embedded_syslog: bool = True
    cors_origins: str = "http://localhost:5173"

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
