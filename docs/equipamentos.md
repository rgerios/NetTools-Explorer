# Conectar equipamentos

[← Voltar ao início](../README.md)

Troque `IP_DO_SERVIDOR` pelo endereço do servidor. Em uma instância de cliente, use as portas mostradas por `./deploy.sh list`. A sintaxe pode variar com o firmware: confira na documentação da sua versão.

## Acesso ao switch
A coleta usa SSH (recomendado) ou Telnet e só envia comandos de leitura (`show`). No Dell OS10, use SSH: a coleta por Telnet não é aceita para ele.

- Crie um usuário próprio para a aplicação, com o menor privilégio que ainda permita ler a configuração.
- Preencha a senha de `enable` se o equipamento pedir.
- Libere o acesso do servidor à porta 22 (ou 23) e ao ping.

**Se as portas não aparecerem**, confira o **fabricante** no cadastro. Quando a tabela de portas não é reconhecida, a coleta avisa, e **Logs da aplicação** mostra o começo da resposta do switch.

**Dell PowerConnect (legado)**: escolha esse fabricante para as linhas 3500, 5400, 5500, 6200, 7000 e 8000. O SSH delas só aceita algoritmos antigos (SHA-1), que a aplicação usa apenas na conexão com esses switches. Deixe a gerência deles em uma VLAN restrita. Se o SSH estiver desligado no switch, há a opção de Telnet, que passa a senha sem criptografia.

## SNMP
Opcional, em cada switch. Traz o que o SSH não coleta: fontes, ventoinhas, temperatura, PoE, módulos SFP, LACP, erros por porta e a tabela ARP. Aceita **v2c** e **v3**, e a aplicação só faz leituras.

1. No switch, crie um usuário ou community **só de leitura**, aceito apenas do IP do servidor. Prefira v3 com autenticação e criptografia: no v2c a community passa pela rede sem criptografia.
2. Libere a porta **161/udp** do servidor até o switch.
3. No cadastro do switch, escolha a versão em **SNMP**, preencha e clique em **Testar SNMP**. O teste mostra o que aquele modelo informa.

**Cisco IOS, v3**
```text
access-list 10 permit IP_DO_SERVIDOR
snmp-server group LEITURA v3 priv access 10
snmp-server user nettools LEITURA v3 auth sha SENHA_1 priv aes 128 SENHA_2
```

**Cisco IOS e Dell OS10, v2c**
```text
snmp-server community UMA_COMMUNITY_LONGA ro
```
Restrinja também a origem com uma ACL. No Dell N-Series (OS6), a sintaxe de v3 e de ACL muda com a versão: siga o guia do seu firmware.

- A leitura acontece junto com a coleta. Se o SNMP falhar, a coleta por SSH continua, e o contrário também.
- Cada modelo informa uma parte. O consumo por porta PoE só é lido em Cisco; nos demais aparecem o total e o estado de cada porta.
- A tabela ARP existe em quem roteia: ligue o SNMP pelo menos no core. Em switch sem SNMP, ela é lida por SSH (`show ip arp` ou `show arp`).

## Syslog
Destino: porta **5514**, UDP ou TCP.

**Cisco IOS**
```text
logging host IP_DO_SERVIDOR transport udp port 5514
logging trap informational
```

**FortiGate**
```text
config log syslogd setting
    set status enable
    set server "IP_DO_SERVIDOR"
    set mode udp
    set port 5514
    set format default
end
```
Em cada política que interessa, ative o registro de todas as sessões.

**SonicWall**
1. Em Device, Log, Syslog, adicione o servidor na porta 5514, com o formato **Enhanced Syslog**.
2. Ative a opção de mostrar UTC nos logs ou confira o fuso no cadastro do firewall.
3. Ative o log nas regras de acesso que interessam.

Depois, autorize o firewall em **Sistema > Firewalls**.

## sFlow
Destino: porta **6343/udp**. Ative nas portas de acesso e nos uplinks.

**Dell OS10**
```text
sflow enable
sflow collector IP_DO_SERVIDOR 6343
sflow sample-rate 4096
sflow polling-interval 30
interface range ethernet 1/1/1-1/1/54
 sflow enable
```
Com o switch na VRF de gerência, pode ser preciso `vrf management` no comando do coletor.

**Dell N-Series (OS6)**
```text
sflow 1 destination owner nettools timeout 2147483647
sflow 1 destination IP_DO_SERVIDOR 6343
interface range gigabitethernet 1/0/1-48
 sflow 1 sampling 4096
 sflow 1 polling 30
interface range tengigabitethernet 1/0/1-4
 sflow 1 sampling 4096
 sflow 1 polling 30
```

Só entram dados de switches cadastrados ou autorizados em **Sistema > Coleta sFlow**. Um número de amostragem menor dá mais precisão e mais carga: comece em 4096.

## Controlador UniFi
A aplicação lê os APs do controlador, não de cada AP. Aceita o UniFi Network instalado em Linux e o UniFi OS (console ou UniFi OS Server).

1. No UniFi, crie um administrador **local**, sem conta na nuvem e sem verificação em duas etapas, com permissão **somente leitura** (View Only) e senha exclusiva.
2. Libere o acesso do servidor à porta do controlador: em geral **8443** no UniFi Network e **11443** no UniFi OS Server.
3. Em **Wi-Fi > Configuração**, clique em **Adicionar controlador**, preencha e clique em **Salvar e testar**.

O certificado visto na primeira conexão fica gravado. Se ele mudar, a coleta para sem enviar a senha até um administrador aceitar o novo. Se o login for recusado, a aplicação não tenta de novo sozinha, para não bloquear o usuário.

A leitura usa a API interna do UniFi, que não é documentada pela Ubiquiti e pode mudar em uma atualização do controlador. Nesse caso, a tela mostra o erro da leitura.

## Conferir se está chegando
No servidor, para o syslog:
```bash
sudo tcpdump -ni any port 5514
```
Para o sFlow:
```bash
sudo tcpdump -ni any udp port 6343
```

- **Nada aparece:** confira rota, firewall no caminho e o endereço configurado no switch.
- **Aparece, mas não chega à tela:** veja **Sistema > Logs da aplicação** e se o switch está cadastrado com o mesmo IP que envia os dados.

Para testar o tráfego sem um switch:
```bash
docker exec nettools_flows python -m app.flows.replay synthetic --agent 10.99.0.1 --seconds 180
```
