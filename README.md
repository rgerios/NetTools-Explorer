# NetTools Explorer

Aplicação Web em tema **verde pastel** para documentação de switches (uplinks, VLANs, MACs conectados e portas) via **SSH / Telnet**, com **controle de acesso (Admin / Analista)**, separação por **Localidades** (ex.: *Hospital*, *Clínica X*, *Sede Adm*), **Topologia**, **Status com Polling** e receptor/analisador de **Syslogs** (UDP/TCP em tempo real e importação de arquivos `.log`).

---

## Arquitetura em Containers

Cada função roda em seu próprio container via `docker-compose.yml`:

```mermaid
flowchart LR
    SW["Switches (Cisco / Dell / Extreme / Juniper)"] -->|"SSH / Telnet"| BE["backend (FastAPI :8000)"]
    SW -->|"Syslog UDP/TCP :5514"| SY["syslog (Receptor Dedicado)"]
    FE["frontend (React + Nginx :3000)"] -->|"/api/*"| BE
    BE --> DB[("postgres (PostgreSQL 16 :5432)")]
    SY --> DB
```

1. **`postgres`** (`nettools_postgres`): Banco de dados PostgreSQL 16.
2. **`backend`** (`nettools_backend`): API FastAPI, autenticação RBAC e coletores SSH/Telnet (`:8000`).
3. **`syslog`** (`nettools_syslog`): Receptor Syslog UDP/TCP dedicado (`:5514/udp`, `:5514/tcp`).
4. **`frontend`** (`nettools_frontend`): Interface React + Nginx com proxy reverso para `/api` (`:3000`).

---

## Como subir localmente

```bash
docker compose up -d --build
```

Acesse:
- **Frontend**: `http://localhost:3000`
- **API / Swagger**: `http://localhost:8000/docs`
- **Syslog**: UDP/TCP na porta `5514`

### Perfis de Acesso (Login)
| Perfil | Usuário | Senha | Permissões |
| :--- | :--- | :--- | :--- |
| **Administrador** | `admin` | `admin123` | Acesso total: cadastrar/excluir switches e localidades, disparar coletas SSH/Telnet, importar `.log` |
| **Analista** | `analista` | `analista123` | Somente leitura: visualizar Status, Topologia, Portas/VLANs, buscar MACs e analisar Syslogs |

---

## Telas e Ilustrações de Uso

### 1. Status (Polling Automático) & Localidades
A tela inicial faz **polling automático a cada 15 segundos** (com opção de pausar) exibindo o resumo de saúde por localidade (*Hospital*, *Clínica X*, *Sede Adm*):

```text
+-----------------------------------------------------------------------+
|  Status & Polling                      [● Polling Ativo (15s)] [Atual] |
+-----------------+-----------------+-----------------+-----------------+
| Total Switches  | Online          | Portas Ativas   | Localidades     |
|       60        |       58        |   1.420 / 1.920 |        3        |
+-----------------+-----------------+-----------------+-----------------+
| Switch          | Localidade      | IP          | Status | Portas Up  |
| SW-HOSP-CORE-01 | Hospital        | 10.10.0.1   | online | 44 / 48    |
| SW-CLIN-ACC-02  | Clínica X       | 10.20.0.12  | online | 18 / 24    |
| SW-ADM-DIST-01  | Sede Adm        | 10.30.0.5   | online | 22 / 24    |
+-----------------------------------------------------------------------+
```

### 2. Topologia & Uplinks (CDP / LLDP)
Mapeamento automático dos links de uplink entre switches de acesso, distribuição e core:

```mermaid
flowchart TD
    CORE["SW-HOSP-CORE-01 (10.10.0.1) - Hospital"]
    ACC1["SW-HOSP-ACC-01 (10.10.0.11) - Hospital"]
    CLIN["SW-CLIN-ACC-02 (10.20.0.12) - Clínica X"]
    ADM["SW-ADM-DIST-01 (10.30.0.5) - Sede Adm"]

    ACC1 -->|"Gi1/0/48 -> Te1/1/1"| CORE
    CLIN -->|"Gi0/24 -> Te1/1/2"| CORE
    ADM  -->|"Te0/1 -> Te1/1/3"| CORE
```

### 3. Busca Global de MAC Address
Localize em segundos em qual switch, VLAN e porta um dispositivo está conectado:

```text
Busca: [ 0011.2233                  ] [Buscar]

+-------------------+-------------+-----------------+------+----------+
| Switch            | IP          | MAC             | VLAN | Porta    |
+-------------------+-------------+-----------------+------+----------+
| SW-HOSP-ACC-01    | 10.10.0.11  | 0011.2233.4455  | 10   | Gi1/0/14 |
+-------------------+-------------+-----------------+------+----------+
```

### 4. Analisador de Syslogs (Tempo Real + Importação `.log`)
Recebe logs via UDP/TCP na porta `5514` ou por upload de arquivos `.log`/`.txt`, classificando severidade e `mnemonic`:

```text
+------------+------------+------------------+-------------------------------------------+
| Severidade | Origem     | Mnemonic         | Mensagem                                  |
+------------+------------+------------------+-------------------------------------------+
| NOTICE     | 10.10.0.11 | LINK-3-UPDOWN    | Interface Gi1/0/14, changed state to up   |
| WARN       | 10.20.0.12 | SPANTREE-2-BLOCK | Port Gi0/24 blocked by STP                |
| ERR        | 10.30.0.5  | PM-4-ERR_DISABLE | bpduguard error detected on Gi0/5         |
+------------+------------+------------------+-------------------------------------------+
```
