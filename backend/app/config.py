from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg2://nettools:nettools_secret@localhost:5432/nettools_explorer"
    syslog_udp_port: int = 5514
    syslog_tcp_port: int = 5514
    enable_embedded_syslog: bool = True
    cors_origins: str = "http://localhost:5173"
    jwt_secret_key: str = "nettools-explorer-local-secret-key-change-in-prod"
    switch_credentials_key: str = "nettools-explorer-local-fernet-key-change-in-prod"
    login_max_attempts: int = 5
    login_lockout_seconds: int = 300

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
