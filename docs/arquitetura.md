# Arquitetura

[← Voltar ao início](../README.md)

## Contêineres

| Serviço | Função | Porta |
| :--- | :--- | :--- |
| `frontend` | nginx com a interface React; encaminha `/api` | 443, 3000 |
| `backend` | API FastAPI, coletas, ping, alertas e notificações | 8000, só local |
| `syslog` | Recebe syslog de switches e firewalls | 5514 udp/tcp |
| `flows` | Recebe sFlow v5 e soma por minuto | 6343 udp |
| `postgres` | PostgreSQL 16 | 5432, só local |

`backend`, `syslog` e `flows` usam a mesma imagem. Receber dados em processos separados evita que uma tela pesada atrase a coleta.

## Caminho dos dados

```mermaid
flowchart TB
    A["sFlow"] --> B["Soma por minuto"] --> C["Resumos de 5 min e 1 h"]
    C --> D["Tráfego e Dependências"]
    A --> E["Contadores das interfaces"] --> F["Capacidade e linha de base"]
    F --> G["Alertas"]
    B --> G
    H["Syslog de firewall"] --> G
    I["Syslog, ping, coleta e configuração"] --> J["Painel e Diagnóstico"]
    G --> J
    G --> K["Notificações"]
```

- **Estimado e medido:** o volume por host vem de amostras e é estimado. O uso das interfaces vem dos contadores e é medido.
- **Sem contagem dupla:** links entre switches monitorados ficam fora dos totais.
- **Horários:** gravados em UTC e mostrados no fuso do navegador.

## Código

```text
backend/app/
  routers/        rotas da API, uma por assunto
  collectors/     SSH/Telnet, ping e leitura por fabricante
  flows/          sFlow, resumos e nomes de hosts
  detection/      linha de base e regras de segurança
  diagnostics/    verificações de risco, spanning-tree e ping
  firewall/       adaptadores de log
  capacity/       uso, projeção e destinos
  dependencies/   mapa, matriz e política
  notify/         canais de aviso
  wifi/           leitura do controlador UniFi, porta de cada AP e avisos
  ipam/           redes, quem usa cada IP, conflitos e espaço livre
  inventory/      equipamentos, racks, circuitos e histórico de mudanças
  ai/             perguntas à IA: mascaramento, consultas e serviços
  reports/        resumo e PDF
  tools/          portas, DNS e WHOIS
  demo_data.py    ambiente de demonstração
backend/tests/    testes automáticos
frontend/src/     telas em React, gráficos em SVG próprios
```

**Novo switch:** crie um perfil em `backend/app/collectors/vendor_profiles.py`, com os comandos e as funções de leitura.
**Novo firewall:** crie um adaptador em `backend/app/firewall/adapters.py`.

## Banco
As tabelas são criadas na subida. O histórico de mudanças é gravado por um evento do SQLAlchemy (`backend/app/inventory/history.py`): uma tabela nova que as pessoas editam precisa entrar em `AUDITED`. Colunas novas em tabelas existentes são declaradas em `backend/app/schema.py`.

## Desenvolvimento
Suba o banco e a API:
```bash
docker compose up -d --build postgres backend
```
E a interface, com recarga automática, em `http://localhost:3000`:
```bash
cd frontend && npm install && npm run dev
```

Os testes precisam de um PostgreSQL vazio, só para eles, porque apagam os dados. O nome do banco precisa terminar em `_test`; sem ele, os testes que usam banco são pulados:
```bash
cd backend && TEST_DATABASE_URL=postgresql+psycopg2://USUARIO:SENHA@localhost/nettools_test python -m pytest
```

## API
A documentação interativa fica em `http://localhost:8000/docs`, acessível só no próprio servidor. Cada rota, exceto a de entrada e a de saúde, exige um token.

## Demonstração
Cria localidades, 8 switches e semanas de dados fictícios. Use em uma instância à parte, nunca na de um cliente:
```bash
./deploy.sh up -i demo
```
Entre como administrador e, em **Switches**, clique em **Carregar Demo Enterprise**. O botão aparece enquanto não há nenhum switch cadastrado.

### Servidor de demonstração em Node
`server.js` e `server/` são uma API **simulada**, com dados fictícios em memória, para mostrar a interface sem banco nem Docker (`npm install && npm run dev`, na raiz). Não fala com equipamentos e não faz parte da instalação. Só ali aparecem o teste de cabo e as ações em porta, que a aplicação real não executa. A tela Wi-Fi não existe nele.
