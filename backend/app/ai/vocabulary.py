"""Words that may leave the network as they are.

Log text can hold anything: names of people, of machines, of places. So the
rule is the opposite of a list of forbidden words: what is not here is masked."""

SYSLOG = frozenset("""
a about above abnormal accept accepted access account action activated active activity add added address addresses
administrative administratively admin after age aged aggregate alarm alert alive all allocated allocation allow allowed already an and
another any applied apply area are arp as assigned association at attack attempt attempts auth authenticated authentication authenticator
authorization authorized auto automatic available back backup bad bandwidth battery be became because been before begin below between bgp
bit block blocked blocking boot booted booting both bpdu bpduguard bridge broadcast buffer bus by bytes cable cannot card cause caused
cdp change changed changes channel chassis check checksum class clear cleared cli client clock close closed cold collision command
commands commit committed community complete completed config configuration configured conflict connect connected connection connections
console control controller copy core corrected could count counter cpu crc create created critical current currently daemon data database date
day days deactivated dead debug default degraded delete deleted denied deny designated destination detect detected detection device devices
dhcp did dns direction disable disabled discard discarded discards disconnect disconnected discovered discovery discarding does domain
down download drop dropped drops due duplex duplicate during dynamic edge eigrp egress eighteen elapsed electrical emergency enable enabled
encapsulation end ended engine enter entered entity entry entries environment environmental err error errors established ethernet event
events exceed exceeded exceeds excessive exec exit exited exiting expected expired external fabric facility fail failed failover failure
fan fans fast fault fault filter firewall firmware flap flapping flash flood flow flowcontrol for force forced forward forwarding found
frame frames free from full gateway gigabit global good granted group guard had half hardware has have header health hello high hold
host hour hours http https icmp id idle if igmp ignored illegal image in inactive inconsistent incorrect info information ingress init
initialized initializing input inserted inside install installed interface interfaces internal interrupt invalid ip ipv4 ipv6 is isolated
it its jabber join joined jumbo keepalive kernel key killed lacp lag last late layer learn learned learning lease leave left length less level
license limit line link listen listening lldp load loaded local locked lockout log logged logging login logout logs long loop loopback
loopguard lost low mac major management manager mask master match matched maximum media member members memory message messages mgmt
minimum minor minute minutes mismatch missed missing mode modified module monitor more moved mstp mtu multicast multiple native
nd neighbor neighbors network new next no node nominal non none normal not notice notification notify ntp number of off offline ok old
on one online only open operational operating optic optical option or ospf other out output outside over overflow overheat oversize
packet packets partner password path peer per percent permitted physical poe policy poll port portchannel portfast ports power powered
present previous primary priority private privilege problem process processes profile protect protection proto protocol public putting
queue quota radius range rate reached read ready reason reboot rebooted rebooting receive received receiver recover recovered recovery
redundancy redundant refused register registered reject rejected release released reload reloaded reloading remote remove removed removing
renew reply report request requested requests required reset resource response restart restarted restarting restore restored result
retry return revision role root route router routes routing rpc rstp rtp running runtime runt rx safe save saved scan sec second secondary
seconds security sent server service session sessions set severity sfp short shut shutdown signal since size slave slot small snmp
snooping software some source span spanning speed ssh stable stack standby start started starting startup startstop state static station
status stop stopped storm stp subnet success successful successfully supply suppressed suspended switch switched switchport sync
synchronized syslog system table tacacs tagged target task tcp telnet temperature temporary terminated test than the threshold through
time timed timeout timer to too topo topochange topology total traffic transceiver transition transmit trap tree trunk tunnel tx type udld
udp unable unauthorized undersize unexpected uninstalled unit unknown unplugged unreachable unrecognized unregistered unsaved unstable
unsupported until up update updated updown upgrade uplink upload uptime user using utilization value vendor version via violation virtual
vlan vlans voltage volt vrrp vtp vty waiting warm warning was watchdog watts web were when which while will with without write written wrong
zone sys lineproto ilpower dot1x dot1q 8021x notif matm macflap disable errdisable bpduguard rootguard spantree pm login logginghost
sfm psu nim cp rpm iom mgr app apps notconnect admindown operup operdown linkup linkdown i2c ospfv2 ospfv3 pvst rpvst mst lacpdu
warn emerg crit sw matm sys nt dell emc os10 os6 os9 ifm ostate astate alm trapmgr traputil traptask cmd api pri evt evl usmgr psus fru
stormcontrol portsecurity psecure secureviolation dhcpd sshd kern ntpd lldpd snmpd poed infra equipment inserted removal insertion
""".split())

# Question of a person: words of the language and of the subject.
QUESTION = SYSLOG | frozenset("""
a o as os um uma uns umas de da do das dos em no na nos nas por pela pelo pelas pelos para pra com sem sob sobre entre ate desde e ou mas
que qual quais quem quando quanto quanta quantos quantas onde como porque por que se nao sim ja ainda mais menos muito muita muitos muitas
pouco pouca meu minha meus minhas seu sua seus suas nosso nossa nossos nossas esse essa esses essas este esta estes estas isso isto aquele
aquela aquilo ele ela eles elas eu voce voces nos me lhe todo toda todos todas algum alguma alguns algumas nenhum nenhuma outro outra outros
outras mesmo mesma cada qualquer foi foram ser sao era estar esta estao estava tem ter temos tinha houve ha havia haver fazer faz fiz fez
feito posso pode podem poderia devo deve devem quero queria preciso precisa mostra mostre mostrar lista liste listar analisa analise analisar
explica explique explicar resume resuma resumir resumo diga diz dizer verifica verifique verificar veja ver olha olhe procura procure procurar
compara compare comparar ajuda ajude ajudar sugere sugira recomenda recomende identifique identifica encontre encontra aponte cite
hoje ontem anteontem agora atual atualmente ultimo ultima ultimos ultimas hora horas dia dias semana semanas mes meses ano minuto minutos
manha tarde noite madrugada segunda terca quarta quinta sexta sabado domingo janeiro fevereiro marco abril maio junho julho agosto setembro
outubro novembro dezembro primeiro primeira segundo segunda terceiro bom boa ruim pior piores melhor melhores maior maiores menor menores
alto alta baixo baixa grande pequeno novo nova novos novas antigo antiga principal principais rede redes switches porta portas erro erros
falha falhas problema problemas alerta alertas evento eventos mensagem mensagens causa causas causando impacto impactador impactadores impacta
impactando desempenho performance lento lenta lentos lentas lentidao latencia perda pacote pacotes trafego banda consumo consome consumindo
consumidor consumidores uso usando usado cheio cheia saturado saturada saturacao capacidade link links disponibilidade disponivel queda quedas
caiu cair caindo fora ar offline online instavel estavel oscila oscilando oscilou reiniciou reiniciar acontece aconteceu acontecendo
acontecendo apresenta apresentando apresentou gera gerando gerou envia enviando recebe recebendo topologia raiz arvore configuracao
configuracoes mudanca mudancas mudou alterou alterado equipamento equipamentos dispositivo dispositivos servidor servidores maquina maquinas
computador impressora telefone camera roteador usuario usuarios local localidade localidades site sites empresa cliente ambiente saude nota
risco riscos critico critica criticos criticas grave graves gravidade urgente prioridade seguranca ataque suspeito suspeita estranho estranha
normal anormal comum frequente frequentes repete repetindo vezes vez quantidade numero total media maximo minimo tempo periodo historico
relatorio detalhe detalhes detalhado simples curto tecnico tecnica fale falar conte conta motivo motivos solucao resolver resolva corrigir
corrija fazer acao acoes proximo proxima proximos proximas passos passo primeiro depois antes durante ola oi obrigado obrigada favor bem vindo
vindos existe existem tenho temos algo nada tudo parte lugar lado vizinho vizinhos cabo cabos cpu memoria processador temperatura energia
loop loops tempestade vlan vlans ip ips mac macs sflow syslogs tambem so somente apenas mostrando qualidade internet wifi voz telefonia
ap aps wi fi unifi ubiquiti ponto pontos acesso access point points sem fio wireless sinal fraco fraca fortes forte canal canais radio radios
interferencia retransmissao retransmissoes congestionado congestionados cobertura conectado conectados conectada conectadas controlador controladora
clientes roaming ssid ssids ghz dbm celular celulares notebook notebooks mesh satisfacao
""".split())
