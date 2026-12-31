<div align="center">

# NetTools Explorer

**Veja, entenda e documente a sua rede em um só lugar.**

Inventário de switches, topologia, tráfego, syslog, ping e diagnóstico, com avisos do que precisa de atenção.<br>
Roda no seu servidor, só observa e nunca altera um equipamento.

![Python](https://img.shields.io/badge/Python-3.11-059669?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-API-059669?style=flat-square&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-059669?style=flat-square&logo=react&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-059669?style=flat-square&logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-059669?style=flat-square&logo=docker&logoColor=white)

[Instalação](#instalação) · [Todas as telas](docs/telas.md) · [Conectar equipamentos](docs/equipamentos.md) · [Operação](docs/operacao.md) · [Segurança](docs/seguranca.md) · [Arquitetura](docs/arquitetura.md)

<img src="docs/images/painel.webp" alt="Painel com a nota de saúde da rede, indicadores e a lista do que precisa de atenção" width="100%">

<sub>Todas as imagens usam o ambiente de demonstração, com nomes e endereços fictícios.</sub>

</div>

## O que ele responde

| Pergunta | Onde ver |
| :--- | :--- |
| O que está errado agora, e o que fazer? | [Painel](docs/telas.md#painel) |
| Posso perguntar com as minhas palavras? | [Perguntar à IA](docs/telas.md#perguntar-à-ia) |
| O que pode derrubar a rede? | [Diagnóstico](docs/telas.md#diagnóstico) |
| Quem está enchendo o link? | [Tráfego](docs/telas.md#tráfego) |
| Isso é um ataque ou só um backup? | [Alertas](docs/telas.md#alertas) |
| O que para se eu desligar este servidor? | [Dependências](docs/telas.md#dependências) |
| Quando vou precisar de um link maior? | [Capacidade](docs/telas.md#capacidade) |
| Que AP caiu, e em que porta ele está? | [Wi-Fi](docs/telas.md#wi-fi) |
| Que IP está livre? Quem usa este aqui? | [Endereços IP](docs/telas.md#endereços-ip) |
| Onde está este equipamento, e ele ainda tem garantia? | [Equipamentos e racks](docs/telas.md#equipamentos-e-racks) |
| O link entrega o que foi contratado? Quem eu chamo? | [Circuitos e contatos](docs/telas.md#circuitos-e-contatos) |
| Quem mudou isto, e quando? | [Histórico de mudanças](docs/telas.md#histórico-de-mudanças) |
| Em que porta está este equipamento? | [Rastrear IP / MAC](docs/telas.md#rastrear-ip--mac) |
| O que mudou na configuração do switch? | [Switches](docs/telas.md#switches) |
| Esta porta está aberta? De quem é este IP? | [Ferramentas](docs/telas.md#ferramentas) |

## Conheça

### Os problemas em ordem de importância
O Painel cruza syslog, ping, portas, MACs, spanning-tree e configuração. Cada item traz o que foi visto e o próximo passo.

<img src="docs/images/painel-problemas.webp" alt="Lista de problemas priorizados, gráfico de eventos de syslog e uso das portas" width="100%">

### Tráfego com nome e lugar
O sFlow dos switches mostra quem fala com quem, em qual aplicação, e a porta em que cada máquina está ligada. Arraste sobre um pico para ver quem usou.

<table>
<tr>
<td width="50%"><img src="docs/images/trafego.webp" alt="Vazão por aplicação ao longo do dia"></td>
<td width="50%"><img src="docs/images/trafego-radar.webp" alt="Radar de tráfego, com os hosts agrupados por switch"></td>
</tr>
</table>

### Diagnóstico antes da queda
São 29 verificações de loop, spanning-tree, erros de porta, IP duplicado e perda de pacotes. "Sem problema" e "sem dados" são respostas diferentes.

<table>
<tr>
<td width="50%"><img src="docs/images/diagnostico-riscos.webp" alt="Verificações de risco por assunto"></td>
<td width="50%"><img src="docs/images/diagnostico-ping.webp" alt="Latência, perda e jitter por destino"></td>
</tr>
</table>

### Topologia que simula quedas
O mapa é montado com os vizinhos CDP e LLDP. Clique em um switch para ver o que fica isolado se ele cair.

<img src="docs/images/topologia-simulacao.webp" alt="Mapa da rede com a queda simulada de um switch de distribuição" width="100%">

### Alertas que explicam
Links acima do normal para aquele dia e hora e sete tipos de indício de ataque, com os envolvidos, a linha do tempo e o que o firewall registrou.

<table>
<tr>
<td width="50%"><img src="docs/images/alertas.webp" alt="Alerta de link acima do normal, com origens, destinos e serviços"></td>
<td width="50%"><img src="docs/images/alertas-linha-do-tempo.webp" alt="Linha do tempo de uma varredura de portas"></td>
</tr>
</table>

### Planejamento e relatório para o cliente
A projeção mostra quando um link chega ao limite. O resumo executivo usa linguagem simples e vira relatório mensal em PDF.

<table>
<tr>
<td width="50%"><img src="docs/images/capacidade-link.webp" alt="Projeção de uso de um link até o limite de planejamento"></td>
<td width="50%"><img src="docs/images/resumo-executivo.webp" alt="Resumo executivo da rede"></td>
</tr>
</table>

### Pergunte com as suas palavras
Use Claude, Gemini, GPT ou OpenRouter com a sua chave. Nomes, IPs e MACs são trocados por fictícios antes de sair, e a resposta volta com os reais. Começa desligado.

<img src="docs/images/perguntar-ia.webp" alt="Pergunta à IA, com a resposta e o texto mascarado que foi enviado" width="100%">

### Wi-Fi UniFi junto com os switches
Estado dos APs, canais, clientes e a porta do switch de cada um. Quando um AP cai, o alerta já mostra o que se sabe da porta.

<img src="docs/images/wifi.webp" alt="APs com estado, switch e porta, clientes e ocupação dos canais" width="100%">

### Endereços IP que se preenchem sozinhos
Ocupação de cada rede e do DHCP, próximos IPs livres e conflitos. O uso é lido da própria rede; você só dá nome ao que importa.

<img src="docs/images/enderecos-ip.webp" alt="Mapa de uma rede, com IPs em uso, livres e na faixa de DHCP" width="100%">

### Racks, garantias e contratos no mesmo lugar
Switches, APs e firewalls monitorados entram sozinhos no inventário. Você põe no rack, anota patrimônio e garantia, e o Painel avisa antes de vencer.

<img src="docs/images/racks.webp" alt="Três racks com switches, servidores e nobreaks nas posições" width="100%">

### Ferramentas do dia a dia
Teste de portas e ping em vários destinos, certificado TLS, consulta DNS e dono de um IP, sempre a partir do servidor.

<img src="docs/images/ferramentas-resultados.webp" alt="Resultado do teste de portas, com latência e validade do certificado" width="100%">

### Tema claro ou escuro
<table>
<tr>
<td width="50%"><img src="docs/images/painel-claro.webp" alt="Painel no tema claro"></td>
<td width="50%"><img src="docs/images/painel-tv.webp" alt="Modo TV, para o monitor do NOC"></td>
</tr>
</table>

**[Ver todas as telas em detalhe →](docs/telas.md)**

## Instalação

Em um servidor Linux ou Mac. O instalador confere o Docker (e oferece instalar), cria senhas fortes, gera um certificado e sobe tudo.

```bash
git clone git@github.com:rgerios/NetTools-Explorer.git
```
```bash
cd NetTools-Explorer
```
```bash
./deploy.sh
```

Abra `https://IP_DO_SERVIDOR` e entre como `admin`. A senha aparece no fim da instalação e fica em `secrets/admin_password.txt`. O aviso do navegador sobre o certificado é esperado até você [instalar um próprio](docs/operacao.md#certificado).

**Primeiros passos**
1. Em **Switches**, cadastre os equipamentos e clique em **Coletar**.
2. Aponte o [syslog e o sFlow](docs/equipamentos.md) dos switches para o servidor.
3. Em **Diagnóstico > Ping**, adicione o gateway, a internet e os servidores importantes.
4. Em **Usuários**, crie o acesso de cada pessoa.

| Porta | Uso | Quem precisa alcançar |
| :--- | :--- | :--- |
| 443/tcp | Aplicação | Pessoas |
| 3000/tcp | Redireciona para HTTPS | Pessoas (opcional) |
| 5514/udp e tcp | Syslog | Switches e firewalls |
| 6343/udp | sFlow | Switches |

O banco e a API direta só atendem o próprio servidor.

## Equipamentos

| Equipamento | Inventário | Spanning-tree | sFlow |
| :--- | :---: | :---: | :---: |
| Cisco IOS, IOS-XE | ✅ | ✅ | se o modelo tiver |
| Cisco NX-OS | comandos do IOS | comandos do IOS | se o modelo tiver |
| Dell N-Series (OS6) | ✅ | ✅ | ✅ |
| Dell PowerConnect (legado) | 3500, 5400, 5500, 6200, 7000 e 8000, a confirmar em switch real | a confirmar em switch real | não |
| Dell OS10 | ✅ | a confirmar em switch real | ✅ |
| Extreme EXOS, Juniper Junos | experimental | experimental | se o modelo tiver |

"Experimental": o cadastro existe, mas a coleta ainda usa os comandos do Cisco, então os dados podem vir incompletos. Dos firewalls, são lidos os logs de **FortiGate** e **SonicWall**. Os APs vêm do controlador **UniFi Network**.

## Como funciona

```mermaid
flowchart LR
    SW["Switches"] -->|"SSH / Telnet, ping"| BE["backend<br>API e coletas"]
    SW -->|"syslog 5514"| SY["syslog"]
    FW["Firewalls"] -->|"syslog 5514"| SY
    SW -->|"sFlow 6343"| FL["flows"]
    SY --> DB[("PostgreSQL")]
    FL --> DB
    BE <--> DB
    P["Navegador"] -->|"HTTPS 443"| FE["frontend<br>nginx + React"]
    FE -->|"/api"| BE
```

Cada caixa é um contêiner. Os detalhes estão em [Arquitetura](docs/arquitetura.md).

## Dia a dia

```bash
./deploy.sh status
```
```bash
git pull && ./deploy.sh restart
```

Se a tela parecer antiga, use `./deploy.sh rebuild` e Ctrl+Shift+R no navegador. A versão em uso aparece no rodapé do menu. Backup, várias instâncias e solução de problemas estão em [Operação](docs/operacao.md).

## Princípios

- **Só observa.** Nenhum comando de configuração é enviado a switch ou firewall.
- **Não inventa.** Tráfego por sFlow é identificado como estimado, e a falta de dados aparece como falta de dados.
- **Nada sai sem permissão.** Perguntas à IA, avisos, WHOIS e DNS público só funcionam depois que um administrador liga.
- **Um cliente por instância.** Cada um com banco, senhas, certificado e portas próprios.

## Documentação

| Documento | Conteúdo |
| :--- | :--- |
| [Telas](docs/telas.md) | Cada tela, com imagens e o que dá para fazer nela |
| [Conectar equipamentos](docs/equipamentos.md) | Acesso, syslog e sFlow por fabricante, e como conferir se chegou |
| [Operação](docs/operacao.md) | Atualização, backup, certificado, várias instâncias, problemas comuns |
| [Segurança](docs/seguranca.md) | Perfis, senhas, portas e o que pode sair da rede |
| [Arquitetura](docs/arquitetura.md) | Contêineres, dados, código, testes e API |
