# NetTools Explorer

Aplicação Web para documentação de switches (uplinks, VLANs, MACs conectados e portas) via **SSH / Telnet**, com receptor e analisador de **Syslogs** (UDP/TCP em tempo real e importação de arquivos `.log`).

## Stack
- **Backend**: Python, FastAPI, SQLAlchemy, Netmiko, PostgreSQL
- **Frontend**: React, Vite, Tailwind CSS

## Como rodar

1. **Banco de Dados (PostgreSQL)**:
   ```bash
   cp .env.example .env
   docker compose up -d
   ```

2. **Backend**:
   ```bash
   cd backend
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   uvicorn app.main:app --reload --port 8000
   ```

3. **Frontend**:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
