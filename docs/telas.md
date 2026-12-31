# Telas

[← Voltar ao início](../README.md)

As imagens usam o ambiente de demonstração, com nomes e endereços fictícios.

**Monitoramento:** [Painel](#painel) · [Resumo executivo](#resumo-executivo) · [Desempenho](#desempenho) · [Status](#status) · [Diagnóstico](#diagnóstico) · [Tráfego](#tráfego) · [Alertas](#alertas) · [Dependências](#dependências) · [Capacidade](#capacidade) · [Syslogs](#syslogs) · [Ferramentas](#ferramentas)
**Inventário:** [Switches](#switches) · [Topologia](#topologia) · [Topologia manual](#topologia-manual) · [Wi-Fi](#wi-fi) · [VLANs e configurações](#vlans-e-configurações) · [Rastrear IP / MAC](#rastrear-ip--mac)
**Documentação:** [Endereços IP](#endereços-ip) · [Equipamentos e racks](#equipamentos-e-racks) · [Circuitos e contatos](#circuitos-e-contatos) · [Histórico de mudanças](#histórico-de-mudanças)
**Sistema:** [Coleta sFlow](#coleta-sflow) · [Firewalls](#firewalls) · [Notificações](#notificações) · [Automação](#automação) · [Logs da aplicação](#logs-da-aplicação) · [Usuários](#usuários)

## Entrada e busca rápida

![Tela de entrada](images/login.webp)

**Ctrl+K** abre a busca em qualquer tela e leva a uma página ou switch pelo nome. No topo ficam também os avisos de mudança de configuração, o botão de efeitos visuais e o tema claro ou escuro.

![Busca rápida](images/busca-rapida.webp)

---

# Monitoramento

## Painel

![Painel](images/painel.webp)

- **Saúde da rede:** nota de 0 a 100, com o que mais pesou.
- **Indicadores:** disponibilidade, latência, perda, erros de syslog e switches online, comparados com o período anterior.
- **Período:** 6 horas, 24 horas, 7 ou 30 dias.

### O que precisa de atenção
Problemas em ordem de gravidade, com o que foi visto e a ação sugerida. Clique para abrir os detalhes. No gráfico de syslog, arraste para ampliar um intervalo.

![Problemas priorizados](images/painel-problemas.webp)

### Ping por destino
Do pior para o melhor, com latência, perda e jitter.

![Ping por destino](images/painel-ping.webp)

### Saúde por switch
Cada traço da disponibilidade é um intervalo do período, então dá para ver a hora da queda.

![Saúde por switch](images/painel-saude.webp)

### Quando os eventos acontecem e o impacto de cada queda
Colunas coloridas em vários switches ao mesmo tempo sugerem uma causa comum.

![Mapa de calor de eventos e impacto da queda](images/painel-eventos.webp)

### Modo TV
Esconde o menu, para o monitor do NOC.

![Modo TV](images/painel-tv.webp)

## Perguntar à IA
Pergunte com as suas palavras: "qual switch tem mais erros?", "o que mais afeta o desempenho?", "analise o syslog de hoje". A IA pede consultas prontas, a aplicação as executa no próprio servidor e devolve a resposta com os nomes reais.

![Perguntar à IA](images/perguntar-ia.webp)
<sub>Resposta simulada, com dados de demonstração.</sub>

- **Ver como sai** mostra a pergunta já mascarada, sem enviar nada.
- **Ver o que foi enviado à IA**, em cada resposta, mostra os textos que saíram.
- Cada pessoa vê só as próprias perguntas. Dá para continuar uma conversa anterior.
- A IA só lê. Ela não altera nada nos equipamentos, e pode errar: confira antes de agir.

**Para ligar:** em **Configuração**, um administrador cadastra a chave de API do Claude, Gemini, GPT ou OpenRouter, clica em **Testar**, escolhe o serviço e marca **Ligar as perguntas à IA**. Ali também ficam a liberação para analistas, o limite de perguntas por dia e o tempo que elas ficam guardadas. O que é mascarado está em [Segurança](seguranca.md#perguntas-à-ia).

## Resumo executivo
Saúde, incidentes, links críticos e recomendações em linguagem simples, para mostrar ao cliente.

![Resumo executivo](images/resumo-executivo.webp)

O relatório mensal em PDF pode sair com ou sem IPs e nomes.

![Primeira página do relatório mensal](images/relatorio-pdf.webp)

## Desempenho
Latência, CPU, disponibilidade e perda ao longo do tempo, para toda a rede ou um switch, com exportação em CSV. Períodos de 6h, 12h, 24h, 7 e 30 dias.

![Desempenho](images/desempenho.webp)
![Comparativo entre switches](images/desempenho-comparativo.webp)

A CPU aparece como "–" quando o equipamento não informou o valor.

## Status
Quem está online agora, com portas, uplinks e MACs. Atualiza a cada 15 segundos.

![Status](images/status.webp)

## Diagnóstico

### Riscos
São 29 verificações do que costuma derrubar uma rede: loop, root bridge errado, MAC oscilando, tempestade de broadcast, pontas de link diferentes, erros de porta, IP duplicado e perda de pacotes. Cada uma diz o que cobriu.

![Riscos](images/diagnostico-riscos.webp)

### Spanning-tree
Quem é o root de cada árvore, prioridades, portas bloqueadas, trocas de root e mudanças por hora.

![Spanning-tree](images/diagnostico-stp.webp)

A proteção contra loops vem da última configuração salva de cada switch.

![Proteção contra loops](images/stp-protecao.webp)

### Ping
Cinco pacotes por minuto para cada switch e destino cadastrado: gateway, internet, servidores e filiais. Clique em um destino para ver o histórico, de 6 horas a 30 dias.

![Ping](images/diagnostico-ping.webp)

### Limites
Os valores que geram aviso são ajustáveis.

![Limites](images/diagnostico-limites.webp)

## Tráfego
Quem usa a rede, estimado a partir do sFlow. Links entre switches monitorados ficam fora dos totais, para cada pacote contar uma vez só.

![Tráfego](images/trafego.webp)

**Para investigar um pico:** arraste sobre ele no gráfico e clique em **Ver quem usou**. O recorte continua ativo enquanto você navega, e cada número é comparado com o dia ou a semana anterior.

### Quem mais envia, quem mais recebe e aplicações
Cada máquina aparece com o switch e a porta em que está ligada, quando a tabela MAC permite.

![Rankings](images/trafego-ranking.webp)

### Conversas, localidades e VLANs
![Maiores conversas](images/trafego-conversas.webp)

### Radar
Os hosts com mais tráfego agrupados por switch, em bolhas ou em disco.

![Radar em bolhas](images/trafego-radar.webp)
![Radar em disco](images/trafego-disco.webp)

## Alertas

### Links acima do normal
A aplicação aprende o volume de cada link por dia da semana e hora. O aprendizado leva 4 semanas; antes disso a tela mostra "em aprendizado". O alerta traz os principais envolvidos e uma hipótese a verificar.

![Alerta de link](images/alertas.webp)

### Segurança
Quando há logs de firewall, o alerta mostra também usuário, regra, ação e a confiança da correspondência.

![Alerta de varredura de portas](images/alertas-seguranca.webp)

### Linha do tempo
Início, pico, envolvidos, avisos enviados e encerramento.

![Linha do tempo](images/alertas-linha-do-tempo.webp)

### Regras
Varredura de rede e de portas, possível DDoS, SYN flood, exfiltração, movimento lateral e DNS não autorizado. Limiares, janelas, exceções, feriados e manutenções ficam em **Configuração**.

![Regras de segurança](images/alertas-regras.webp)

> São indícios a investigar. O sFlow vê uma amostra dos pacotes: varreduras lentas podem escapar, e a falta de alerta não prova que não houve ataque.

## Dependências
Quem inicia e quem atende cada conversa, por localidade, sub-rede ou ativo. Use antes de desligar, migrar ou bloquear um servidor.

![Mapa de dependências](images/dependencias.webp)
![Conversas](images/dependencias-conversas.webp)

### Matriz entre VLANs
![Matriz entre VLANs](images/dependencias-vlans.webp)

### Política
Escreva o que deveria e o que não deveria acontecer, e compare com o observado. Nada é bloqueado.

![Política esperada](images/dependencias-politica.webp)

O mapa é atualizado a cada hora cheia. As conversas e a matriz podem ser exportadas em CSV.

## Capacidade
Média, pico e percentil 95 de cada link, com os que estão no limite, crescendo ou ociosos.

![Uso dos links](images/capacidade.webp)

Clique em um link para ver a projeção. Ela só aparece com histórico suficiente (56 dias, ajustável). Informe a velocidade contratada quando for menor que a da porta.

![Projeção de um link](images/capacidade-link.webp)

### Destinos e custo
Separa o tráfego entre localidades, internet e AWS. O custo é opcional e usa os preços que você cadastrar.

![Destinos e custo](images/capacidade-destinos.webp)

## Syslogs
Mensagens recebidas em tempo real, com filtro por texto e severidade. Também importa arquivos `.log`.

![Syslogs](images/syslogs.webp)

## Ferramentas
Testes sob demanda, feitos a partir do servidor.

### Portas e ping
Aceita até 200 destinos e 1.000 testes por vez, com repetição, gráfico ao vivo e aviso de mudança de estado.

![Teste de portas e ping](images/ferramentas-portas.webp)

"Recusada" quer dizer que o destino respondeu, mas a porta está fechada. "Sem resposta" aponta para firewall, rota ou equipamento desligado. **Acompanhar** leva o destino para a medição permanente do Diagnóstico.

![Resultados](images/ferramentas-resultados.webp)

### DNS
![Consulta DNS](images/ferramentas-dns.webp)

### IP e WHOIS
![Dono de um IP](images/ferramentas-whois.webp)

WHOIS e DNS públicos enviam o que foi pesquisado para fora da rede. Começam desligados até um administrador autorizar em **Permissões**.

### Traceroute / MTR
Mostra cada equipamento até o destino e onde a perda começa. O teste usa ping (ICMP, IPv4) e parte do servidor. Perda só em saltos do meio não é problema: são equipamentos que respondem pouco a ping.

![Traceroute](images/traceroute.webp)

---

# Inventário

## Switches
Cadastre por localidade, com SSH ou Telnet, e use **Coletar** para ler portas, VLANs, MACs e vizinhos. **Clonar** copia o cadastro de um equipamento parecido.

### Portas
O painel frontal mostra portas conectadas em verde, uplinks em ciano e desconectadas em cinza. Clique em uma porta para consultar os detalhes no equipamento.

![Portas de um switch](images/switch-detalhe.webp)

### Vizinhos
Quem está plugado em cada porta, pelo que o próprio equipamento anuncia por LLDP ou CDP: nome, tipo, porta da outra ponta, IP e MAC. Clique em um switch cadastrado para ir até ele. **Buscar agora** (administrador) pergunta ao switch na hora; a coleta também atualiza a lista.

Nas portas em que ninguém se anuncia, aparecem os equipamentos da tabela MAC. O que cada modelo informa varia: no Dell OS6 e no PowerConnect o IP do vizinho não vem.

### Hardware, PoE e LACP
Aparecem nos switches com [SNMP](equipamentos.md#snmp). Os avisos são do próprio switch; quando ele não informa um limite, a tela diz que não há avaliação. Problemas entram no Painel e no Diagnóstico.

![Hardware e PoE](images/switch-hardware.webp)

### VLANs, MACs e spanning-tree
![VLANs](images/switch-vlans.webp)
![Tabela MAC](images/switch-macs.webp)
![Spanning-tree do switch](images/switch-stp.webp)

### Versões da configuração
Uma cópia por dia, com a diferença em relação à anterior.

![Versões da configuração](images/switch-config.webp)

### Detalhe da porta
**Ao vivo** lê os contadores duas vezes para mostrar se os erros estão subindo agora. **Comandos** traz textos prontos para copiar: a aplicação não os envia ao switch.

![Comandos prontos de uma porta](images/porta-comandos.webp)

## Wi-Fi
APs lidos do controlador UniFi: estado, clientes, canais e em qual switch e porta cada um está ligado.

![APs](images/wifi.webp)

O detalhe mostra cada rádio e o histórico de ocupação do canal, retransmissões e clientes.

![Detalhe do AP](images/wifi-detalhe.webp)

- **Clientes** lista quem está conectado agora, com rede, sinal e AP. Só a última leitura é guardada.
- **AP fora do ar** abre um alerta e pode gerar notificação. A hipótese usa o estado do switch, a porta e o syslog dela.
- **Canal congestionado, retransmissões, clientes demais e sinal fraco** aparecem no Painel. Os limites ficam em **Configuração**.
- Se o controlador parar de responder, os APs aparecem como "Desconhecido", e não com o último estado.
- A porta é achada pelo MAC do AP nas coletas dos switches. AP ligado sem fio a outro AP (mesh) não tem porta.

![Alerta de AP fora do ar](images/wifi-alerta.webp)

Para cadastrar: [Conectar equipamentos](equipamentos.md#controlador-unifi).

## Topologia
Montada com os vizinhos CDP e LLDP. As cores mostram a saúde de cada switch.

![Topologia](images/topologia.webp)

Clique em um switch para simular a queda dele.

![Queda simulada](images/topologia-simulacao.webp)

## Topologia manual
Desenhe a rede sobre a planta do local, com switches cadastrados e outros elementos.

![Topologia manual](images/topologia-manual.webp)

## Rastrear IP / MAC
Em que switch e porta um equipamento está. Aceita IP, MAC (inteiro ou parte), nome, porta ou switch.

![Rastrear IP / MAC](images/busca-mac.webp)

O IP e o nome vêm da tabela ARP (com SNMP ligado no switch que roteia), do LLDP/CDP e do controlador Wi-Fi.

**Caminho L2** mostra os switches e portas entre dois pontos e avisa quando a VLAN não passa em algum deles. Usa a última coleta.

![Caminho entre dois pontos](images/caminho.webp)

## VLANs e configurações
Onde cada VLAN existe, com aviso de nome diferente ou de VLAN que não passa entre switches.

![VLANs](images/vlans.webp)

Também busca um texto na última configuração de todos os switches e compara dois deles. Para analistas, senhas e chaves ficam ocultas também na busca.

---

# Documentação

## Endereços IP
O plano de endereços da rede (IPAM). O uso de cada IP é lido a cada 5 minutos da tabela ARP, do Wi-Fi, do LLDP/CDP, do sFlow e dos equipamentos cadastrados. Nenhuma rede é varrida.

![Redes](images/enderecos-ip-redes.webp)

- **Redes encontradas** vêm da configuração e do SNMP dos switches. Confira os nomes e cadastre de uma vez. Quando só há endereços vistos, a máscara `/24` é um palpite e vem desmarcada.
- Uma rede que **só agrupa outras** (um `/16`, por exemplo) mostra os blocos que ainda sobram.
- **sem ARP** avisa que nenhum switch informa quem está ligado naquela rede. Um equipamento quieto pode aparecer como livre.

Abra uma rede para ver o mapa, os próximos IPs livres e a lista com switch e porta de cada um.

![Uma rede](images/enderecos-ip.webp)

- **Em uso** é o IP visto nos últimos 30 dias. **Cadastrado, sem sinal** foi escrito aqui, mas não apareceu.
- **Testar com ping** envia um único ping. Não responder não garante que o IP está livre.
- **Faixas** de DHCP do próprio switch são lidas da configuração. As de um servidor Windows ou Linux você cadastra.
- **Problemas** reúne conflito de IP (dois MACs alternando no mesmo endereço), MAC diferente do esperado e IP reservado ou desativado que está em uso.
- **Importar planilha** lê um CSV e mostra o que vai mudar antes de gravar.

Rede ou DHCP quase cheio e conflitos também aparecem no Painel. Os percentuais e prazos ficam em **Limites**.

## Equipamentos e racks
A lista do que existe, com lugar, patrimônio e garantia. Switches, APs e firewalls monitorados entram sozinhos e mantêm nome, modelo e número de série atualizados. O resto você cadastra: servidores, nobreaks, patch panels.

![Equipamentos](images/equipamentos.webp)

- Se o **número de série** de um switch mudar, a tela e o Painel avisam: a garantia escrita pode ser do equipamento antigo.
- **Garantia vencendo** e **equipamento em uso sem suporte** aparecem no Painel, sem baixar a nota de saúde da rede. O prazo do aviso fica em **Prazos**.
- **Anotar serviço** registra o que foi feito com as mãos, como a troca de uma fonte.

Em **Racks**, clique em uma posição livre para colocar um equipamento. Dois equipamentos não ocupam a mesma posição, e a barra à esquerda mostra se o monitorado está no ar.

![Racks](images/racks.webp)

## Circuitos e contatos
Links de operadora: número do circuito, velocidade, valor, fim do contrato e suporte.

![Circuitos](images/circuitos.webp)

- Informe a **interface** onde o link chega para comparar o contratado com o uso medido por sFlow.
- Informe um **destino de ping** que só responda por aquele link para ver quanto do tempo ele respondeu.
- **Contatos** guarda quem chamar. São dados pessoais: cadastre só o necessário.

## Histórico de mudanças
Quem cadastrou, alterou ou removeu, com o valor antes e depois. Junta também as anotações de serviço.

![Histórico](images/historico.webp)

- Senhas, telefones e e-mails aparecem só como "alterado".
- Mudanças em usuários, canais de aviso e chaves de IA são visíveis só para administradores.
- A configuração dos switches tem histórico próprio, em [Switches](#versões-da-configuração).

---

# Sistema

## Coleta sFlow
Mostra se dá para confiar nos números de tráfego: último dado e perda de cada switch, e quem parou de enviar.

![Coleta sFlow](images/coleta-sflow.webp)

O volume medido pelos contadores é comparado com o estimado pelas amostras.

![Contador e estimativa](images/sflow-contador.webp)

**Nome das interfaces:** o sFlow só manda um número interno. A aplicação descobre o nome, nesta ordem: o que você escrever aqui, o que o switch enviar, o **SNMP** do switch (o mais completo), a tabela MAC e, por último, a sequência das portas (aparece como "nome deduzido"). O que não for descoberto fica como "Interface 12".

Para isso ela precisa saber de qual switch veio o sFlow. Se o endereço não for o do cadastro, é procurado nas configurações salvas; se não for achado, escolha o switch na coluna **Exportador**.

Aqui também se cadastram redes conhecidas, nomes de aplicações por porta e servidores DNS.

## Firewalls
Um firewall que já envia syslog aparece sozinho e só é usado depois de autorizado.

![Firewalls](images/firewalls.webp)
![Conexões registradas](images/firewalls-conexoes.webp)

## Notificações
E-mail, Teams, Slack ou webhook, com agrupamento, horário de silêncio e silenciamento. Só administradores veem esta tela. IPs e nomes só saem se você marcar a opção no canal.

![Notificações](images/notificacoes.webp)

## Automação
Intervalo da coleta automática e por quanto tempo guardar cada tipo de dado.

![Automação](images/automacao.webp)

## Logs da aplicação
Coletas, falhas e ações de usuários.

![Logs da aplicação](images/logs.webp)

## Usuários
![Usuários](images/usuarios.webp)

O que cada perfil pode fazer está em [Segurança](seguranca.md#perfis).
