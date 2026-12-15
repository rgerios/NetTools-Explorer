# NetTools Explorer

Aplicação Web para documentação de switches (uplinks, VLANs, MACs conectados e portas) via **SSH / Telnet**, com receptor e analisador de **Syslogs** (UDP/TCP em tempo real e importação de arquivos `.log`).

## Arquitetura em Containers
Cada função roda em seu próprio container via `docker-compose.yml`:
1. **`postgres`** (`nettools_postgres`): Banco de dados PostgreSQL 16.
2. **`backend`** (`nettools_backend`): API FastAPI + coletores SSH/Telnet (`:8000`).
3. **`syslog`** (`nettools_syslog`): Receptor Syslog UDP/TCP dedicado (`:5514/udp`, `:5514/tcp`).
4. **`frontend`** (`nettools_frontend`): Interface React + Nginx com proxy reverso para `/api` (`:3000`).

## Como subir tudo com Docker

```bash
docker compose up -d --build
```

Acesse:
- **Frontend**: http://localhost:3000
- **API / Docs**: http://localhost:8000/docs
- **Syslog**: UDP/TCP na porta `5514`
