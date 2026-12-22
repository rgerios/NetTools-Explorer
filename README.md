# NetTools Explorer

![Python](https://img.shields.io/badge/Python-3.11-10b981?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-059669?style=for-the-badge&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-34d399?style=for-the-badge&logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-065f46?style=for-the-badge&logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-10b981?style=for-the-badge&logo=docker&logoColor=white)

Aplicação Web Enterprise em tema **verde pastel** para **documentação automatizada de switches** (uplinks, VLANs, MACs conectados e portas) via **SSH / Telnet**, com **controle de acesso (Admin / Analista)**, separação por **Localidades** (*Hospital*, *Clínica X*, *Sede Adm*), **Topologia interativa**, **Status com Polling** e receptor/analisador de **Syslogs** (UDP/TCP em tempo real e importação de arquivos `.log`).

---

## Telas da Aplicação

### 1. Dashboard de Status (Polling Automático) & Localidades
Monitoramento periódico a cada **15 segundos** com visão consolidada por localidade (*Hospital*, *Clínica X*, *Sede Adm*), switches online/offline e portas ativas.

![Dashboard Status e Polling](docs/images/dashboard-status.jpg)

---

### Painel de saúde da rede
Nota de 0 a 100, comparação com o período anterior e uma lista priorizada de problemas com a ação sugerida, cruzando syslog, ping, CPU, portas, MACs, STP e configuração. Inclui saúde por switch, mapa de calor de eventos, impacto da queda de cada switch e **Modo TV** para monitor de NOC. No mapa de topologia, clicar em um switch simula a queda dele.

### Tráfego (sFlow)
Coletor sFlow v5 na porta **UDP 6343**: quem mais envia e recebe, serviços, conversas, VLANs e vazão ao longo do tempo. Cada IP aparece com o switch e a porta onde está ligado (pela tabela MAC), e varreduras de rede viram alerta no Painel. Links entre switches monitorados ficam fora dos totais, então cada pacote conta uma vez só. Funciona com Dell OS10, Dell OS6 (N-Series) e outros equipamentos com sFlow.

### Coleta sFlow
Mostra se os números de tráfego são confiáveis: último dado e perda de cada exportador, switches silenciosos ou sem autorização, e o volume **medido pelos contadores** comparado ao **estimado pelas amostras** em cada interface. Só entram dados de switches cadastrados ou autorizados na tela. O endereço do sFlow (UDP) pode ser forjado, então restrinja também a porta 6343 no firewall do servidor.

Para testar sem um switch, ou reproduzir uma captura (`tcpdump -w captura.pcap udp port 6343`):
```bash
docker exec nettools_flows python -m app.flows.replay synthetic --agent 10.99.0.1 --seconds 180
```

### Alertas de tráfego
Aprende o volume normal de cada link por dia da semana e hora (mediana e MAD) e avisa quando ele fica acima disso, com os principais IPs, serviços e uma hipótese a verificar. O aprendizado leva 4 semanas de contadores sFlow; antes disso a tela mostra "em aprendizado". Sensibilidade, volume mínimo, fuso, feriados e manutenções são ajustados em **Monitoramento > Alertas**.

### Quem está usando o link
Em **Monitoramento > Tráfego**, arraste sobre um pico e clique em **Ver quem usou**. O recorte por período, link, localidade, VLAN, aplicação e host fica ativo enquanto você navega, e cada número é comparado com o dia ou a semana anterior. Os nomes vêm das redes cadastradas, dos vizinhos LLDP/CDP e do DNS reverso (por padrão, só de IPs internos). Regras de aplicação por porta e servidores DNS ficam em **Sistema > Coleta sFlow**.

### Detecções de segurança
Sete regras procuram varredura de rede e de portas, possível DDoS, SYN flood, exfiltração, movimento lateral e DNS não autorizado. São indícios a investigar: a aplicação nunca bloqueia nada, e varreduras lentas podem escapar da amostragem. Limiares, janelas, severidade e exceções ficam em **Monitoramento > Alertas > Configuração**. A regra de DNS só funciona depois que os servidores autorizados são informados.

### Correlação com firewall
Os logs de tráfego do FortiGate (formato default) e do SonicWall (Enhanced Syslog) chegam pela porta de syslog, 5514. Em **Sistema > Firewalls** o firewall é autorizado, e cada alerta passa a mostrar usuário, regra, ação e a confiança da correspondência, considerando os IPs antes e depois do NAT. Para outro fabricante, crie um adaptador em `backend/app/firewall/adapters.py`.

### Capacidade e custo
**Monitoramento > Capacidade** mostra média, pico e percentil 95 de cada link, quais estão saturados ou ociosos e quando um link em crescimento chega ao limite de planejamento. A projeção só aparece com histórico suficiente (56 dias, ajustável) e informa o período usado. A aba de destinos separa o tráfego entre localidades, internet e AWS, com custo opcional a partir dos preços que você cadastrar. As faixas da AWS são baixadas só quando você pede, ou enviadas por arquivo.

### Dependências
**Monitoramento > Dependências** mostra quem inicia e quem atende cada conversa, por localidade, sub-rede ou ativo. Selecione um servidor para ver e exportar em CSV as dependências dele, com aviso do que a amostragem pode não ter visto. A aba **VLANs** traz a matriz entre VLANs, também em CSV, e a aba **Política** compara o observado com as regras que você escrever, sem bloquear nada. O mapa é atualizado a cada hora cheia; conversas novas só são apontadas quando há histórico do período anterior completo.

### Visão do cliente
- **Resumo executivo:** saúde, incidentes, links críticos e recomendações em linguagem simples, e o relatório mensal em PDF, com ou sem IPs e nomes.
- **Notificações** (só administradores): e-mail, Teams, Slack ou webhook, com agrupamento, horário de silêncio e silenciamento. Nada é enviado até você criar um canal, e IPs e nomes só saem se você marcar a opção no canal.
- **Linha do tempo:** em cada alerta, o início, o pico, os envolvidos, os avisos enviados e o encerramento.

### Automação
Coleta agendada de todos os switches (padrão: a cada hora) e limpeza diária de métricas, syslogs e logs antigos (padrão: 90 dias). Ajustável em **Sistema > Automação**.

### 2. Painel Frontal de Portas (LEDs) & Foto do Modelo
Ao selecionar um switch, o sistema exibe o **painel frontal estilo rack** com LEDs coloridos (**verde** = conectada, **ciano** = uplink, **cinza** = desconectada), foto ilustrativa do modelo, tabela de portas, VLANs e tabela MAC.

![Painel Frontal do Switch](docs/images/switch-front-panel.jpg)

---

### 3. Topologia Enterprise & Analisador de Syslogs
Mapeamento automático de vizinhos **CDP/LLDP** conectando switches de acesso, distribuição e core, integrado ao analisador de **Syslogs** em tempo real (UDP/TCP `:5514`) com classificação por severidade e `mnemonic`.

![Topologia e Analisador de Syslogs](docs/images/topology-syslog.jpg)

---

### Ferramentas: portas, DNS e WHOIS
Testes sob demanda, feitos a partir do servidor (antes, a aplicação separada netool).
- **Portas e ping**: vários destinos e portas de uma vez, com banner, TLS e validade do certificado, monitoramento contínuo, mudanças de estado e exportação CSV/JSON. Separa porta recusada (o destino respondeu) de sem resposta (firewall ou rota).
- **DNS**: consulta no estilo dig, por tipo e por servidor, para comparar respostas.
- **IP e WHOIS**: dono do IP, ASN, faixa, país e contato de abuso, junto com o que a aplicação já sabe do endereço.
- WHOIS e servidores DNS públicos enviam o que foi pesquisado para fora da rede, então começam desligados até um administrador autorizar. Cada teste de portas fica registrado nos Logs da aplicação.

### Diagnóstico: riscos, spanning-tree e ping
- **Riscos**: 29 verificações do que costuma derrubar uma rede (loop, root bridge errado, MAC oscilando, tempestade de broadcast, pontas de link diferentes, erros de porta, IP duplicado, perda de pacotes). Cada uma diz o que cobriu: "sem problema" e "sem dados" são respostas diferentes.
- **Spanning-tree**: root de cada árvore, prioridade, portas bloqueadas, trocas de root, mudanças por hora e portas de acesso sem BPDU Guard ou PortFast. No RSTP a árvore vale para todas as VLANs. A leitura foi feita com base em saídas publicadas; a do Dell OS10 ainda precisa ser confirmada em um switch real. Uma resposta não reconhecida vai para os Logs da aplicação.
- **Ping**: latência, perda e jitter de cada switch e dos destinos cadastrados (gateway, internet, servidores, filiais), com 5 pacotes por minuto. O histórico segue a retenção de métricas da Automação.
- **Limites**: todos os valores de alerta são ajustáveis. A aplicação só observa, nunca altera um equipamento.

### 4. Network Insights (Ping Contínuo & CPU — Últimos 7 dias)
Monitoramento contínuo via **Ping** (latência em ms e perda de pacotes %) e desempenho de **CPU** capturados pelo polling, com gráficos de acompanhamento dos últimos 7 dias por switch ou visão global.

![Network Insights 7 dias](docs/images/network-insights.jpg)

---

## Arquitetura em Containers

Cada função roda em seu próprio container via `docker-compose.yml`:

```mermaid
flowchart LR
    SW["Switches (Cisco / Dell / Extreme / Juniper)"] -->|"SSH / Telnet"| BE["backend (FastAPI :8000)"]
    SW -->|"Syslog UDP/TCP :5514"| SY["syslog (Receptor Dedicado)"]
    FE["frontend (React + Nginx :3000/:443)"] -->|"/api/*"| BE
    BE --> DB[("postgres (PostgreSQL 16 :5432)")]
    SY --> DB
```

1. **`postgres`** (`nettools_postgres`): Banco de dados PostgreSQL 16.
2. **`backend`** (`nettools_backend`): API FastAPI, autenticação RBAC e coletores SSH/Telnet (`:8000`).
3. **`syslog`** (`nettools_syslog`): Receptor Syslog UDP/TCP dedicado (`:5514/udp`, `:5514/tcp`).
4. **`flows`** (`nettools_flows`): Coletor sFlow (`:6343/udp`), agregando o tráfego por minuto.
5. **`frontend`** (`nettools_frontend`): Interface React + Nginx com proxy reverso para `/api` (`:3000` HTTP, `:443` HTTPS).

---

## Como subir localmente

A forma mais simples é usar o instalador incluso, que confere se o Docker está instalado, gera segredos fortes automaticamente (`.env`) na primeira execução, constrói as imagens e sobe tudo:

```bash
./deploy.sh
```

Outros comandos do instalador:
```bash
./deploy.sh status    # ver status dos containers
./deploy.sh logs      # acompanhar logs em tempo real
./deploy.sh restart   # reconstruir e reiniciar
./deploy.sh rebuild   # reconstruir do zero, sem cache (use se a tela parecer antiga)
./deploy.sh down      # parar tudo (dados em volumes são preservados)
```

### Vários clientes: uma instância para cada um
Cada cliente tem banco, senhas, certificado, portas e rede próprios. A sessão de uma instância não vale em outra.
```bash
./deploy.sh up -i clinica-x        # cria e sobe a instância do cliente
./deploy.sh list                   # instâncias e portas
./deploy.sh restart -i clinica-x   # atualiza uma
./deploy.sh restart --all          # atualiza a principal e todas as outras
```
- As configurações ficam em `instances/<nome>/` (fora do git). Guarde uma cópia do `.env`: sem ele as senhas dos switches não podem ser lidas.
- Os switches de cada cliente devem enviar syslog e sFlow para as portas da instância dele, mostradas em `list`. Libere essas portas no firewall do servidor.
- Não copie o `.env` nem o banco de um cliente para criar outro.
- O teste `backend/tests/test_isolation.py` confere todas as rotas da API e os relatórios entre duas instâncias.

Se preferir rodar manualmente com o Compose:
```bash
docker compose up -d --build
```

O `deploy.sh` gera automaticamente um certificado TLS autoassinado em `./certs/` na primeira execução (`certs/fullchain.pem` e `certs/privkey.pem`), usado pelo Nginx para servir HTTPS. O navegador vai exibir um aviso de certificado não confiável — isso é esperado, pois não é emitido por uma autoridade certificadora pública. Se preferir usar um certificado próprio (por exemplo, emitido por uma CA ou Let's Encrypt), basta substituir os dois arquivos em `./certs/` antes de subir a stack.

Acesse:
- **Frontend (HTTPS)**: `https://localhost`
- **Frontend (HTTP, redireciona para HTTPS)**: `http://localhost:3000`
- **API / Swagger**: `http://localhost:8000/docs` (só a partir do próprio servidor, assim como o PostgreSQL)
- **Syslog**: UDP/TCP na porta `5514`
- **sFlow**: UDP na porta `6343`

### Perfis de Acesso (Login)
| Perfil | Permissões |
| :--- | :--- |
| **Administrador** | Acesso total: cadastrar/excluir switches e localidades, carregar demo, disparar coletas SSH/Telnet, importar `.log`, gerenciar usuários |
| **Analista** | Somente leitura: visualizar Status, Topologia, Portas/VLANs, buscar MACs e analisar Syslogs |

No primeiro boot, o backend cria automaticamente um usuário `admin` com uma **senha aleatória**, exibida ao final do `./deploy.sh` e salva em `secrets/admin_password.txt` (não versionado no git). Troque essa senha após o primeiro login. Demais usuários (ex.: `analista`) devem ser criados manualmente na tela de **Usuários**, já logado como admin.

> ⚠️ Além da senha do admin, defina `JWT_SECRET_KEY` e `SWITCH_CREDENTIALS_KEY` com valores aleatórios fortes em `.env` (veja `.env.example` — o `deploy.sh` já gera isso automaticamente) antes de qualquer uso em produção.
