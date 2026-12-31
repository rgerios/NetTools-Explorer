# Segurança

[← Voltar ao início](../README.md)

## Perfis

| Ação | Administrador | Analista |
| :--- | :---: | :---: |
| Ver painéis, tráfego, alertas, inventário e syslogs | ✅ | ✅ |
| Usar Ferramentas (portas, ping, DNS, WHOIS) | ✅ | ✅ * |
| Ver senhas, chaves e comunidades SNMP na configuração dos switches | ✅ | – ** |
| Cadastrar, coletar e importar | ✅ | – |
| Alterar limites, alertas e automação | ✅ | – |
| Notificações e usuários | ✅ | – |

\* O administrador pode desligar os testes de portas e ping para analistas.

\*\* O analista vê a configuração com `<oculto>` nesses trechos, no texto completo e na comparação. Uma senha trocada ainda aparece como linha alterada. Isso não vale para a tela **Syslogs**: um switch que registra os comandos digitados pode mandar uma senha dentro da mensagem.

A regra é aplicada na API, não só na tela, e há testes automáticos que conferem todas as rotas.

O [histórico de mudanças](telas.md#histórico-de-mudanças) mostra quem alterou cada cadastro. Senhas, telefones e e-mails nunca são gravados nele.

## O que a aplicação faz na rede
- Lê os equipamentos com comandos `show`. Não envia comandos de configuração.
- Lê os switches também por SNMP, se configurado. Só faz consultas (GET). As senhas ficam cifradas, não voltam para a tela e só são enviadas ao IP para o qual foram digitadas.
- Lê os APs do controlador UniFi com um usuário só de leitura. Fora o login e a saída, só faz consultas. A senha é cifrada, e os clientes Wi-Fi guardados são só os da última leitura.
- Mede ping e testa a porta de gerência dos switches cadastrados.
- Envia um ping a um IP quando um administrador clica em **Testar com ping** em Endereços IP.
- Testa portas de outros destinos só quando alguém pede em **Ferramentas**. Cada pedido fica nos Logs com o nome da pessoa; repetições do mesmo teste em 10 minutos contam uma vez.

## O que pode sair da rede
Tudo começa desligado e depende de um administrador.

| Recurso | O que envia |
| :--- | :--- |
| Perguntas à IA | A pergunta e o resultado das consultas, [mascarados](#perguntas-à-ia), ao serviço escolhido |
| Notificações | O aviso, para o canal criado. IPs e nomes só se a opção for marcada |
| WHOIS e DNS público | O IP público ou nome pesquisado. IPs internos não são enviados ao WHOIS |
| Faixas de IP da AWS | Nada da sua rede: só baixa uma lista pública, se você pedir ou ligar a atualização |
| Nomes de IPs públicos | Consulta de DNS reverso, ao servidor DNS configurado |

Sem um servidor DNS informado, a aplicação usa o do próprio servidor. Se ele encaminha consultas para fora, os nomes pesquisados também vão.

## Perguntas à IA
Antes de sair, os dados são trocados por fictícios, como `SWITCH-001` e `198.18.0.5`. A tabela da troca fica só na memória do servidor, durante a pergunta. Na volta, a aplicação põe os valores reais.

| | O quê |
| :--- | :--- |
| **Sai trocado** | Nomes de switches, APs, redes Wi-Fi, locais, redes, VLANs, computadores e usuários, IPs, MACs, e-mails, endereços web e toda palavra de log que não seja um termo técnico conhecido |
| **Sai como está** | Medições, horários, nomes de portas (`Gi1/0/8`), números de VLAN, prefixo de rede (`/24`), aplicações e portas TCP/UDP, fabricante e modelo do switch, e os textos de aviso da própria aplicação |
| **Nunca sai** | Configurações, senhas, comunidades SNMP, números de série, descrições de portas e contatos |

Antes de cada envio, uma conferência procura nomes, IPs, MACs e e-mails que tenham sobrado. Se achar algum, o envio é cancelado e o motivo vai para os Logs.

**Limites:**
- Na pergunta digitada, são reconhecidos os nomes cadastrados ou vistos na rede e o que parece nome ou código (iniciais maiúsculas, letras com números). Um nome de pessoa em minúsculas, ou uma senha comum, passa como está. Use **Ver como sai** na dúvida.
- O que sai como está ainda descreve a rede em números. Ligue só com a autorização do cliente.
- O texto mascarado fica no serviço de IA pelo prazo dele. O Claude Opus 5.6, sugerido, exige guardar por 30 dias. Ao GPT é pedido que não guarde a conversa, e ao OpenRouter, que use só empresas que não coletam os dados.
- As perguntas e respostas ficam no banco com os nomes reais, por 30 dias. Cada pessoa pode apagar as suas.

A chave de API é cifrada como as senhas dos switches e não volta para a tela. O servidor precisa de acesso HTTPS ao serviço escolhido.

## Senhas e chaves
- A senha inicial do `admin` é aleatória e fica em `secrets/admin_password.txt`. Entregue-a com cuidado e apague o arquivo depois de guardá-la em local seguro.
- Senhas de usuários são guardadas com bcrypt. As dos switches são cifradas com a chave do `.env`.
- `.env`, `secrets/`, `certs/`, `backups/` e `instances/` ficam fora do git.
- Cada pessoa troca a própria senha em **Trocar senha**, no rodapé do menu. O administrador redefine a dos outros em **Usuários**.
- Sem acesso de administrador, rode `./deploy.sh password` no servidor: ele cria uma senha nova para o `admin`.
- A sessão dura 24 horas. Trocar ou redefinir a senha encerra as outras sessões daquela pessoa.
- Após 5 tentativas erradas, aquele usuário fica bloqueado por 5 minutos no endereço de onde vieram. Muitas tentativas com nomes diferentes bloqueiam o endereço.
- Bloqueios, criação e remoção de usuários e senhas redefinidas ficam em **Logs da aplicação**.

## Recomendações para o servidor
- Libere 443 só para quem usa, e 5514 e 6343 só para os equipamentos. O endereço de origem do syslog e do sFlow por UDP pode ser forjado.
- O banco e a API direta só escutam no próprio servidor. Mantenha assim.
- Use SSH em vez de Telnet, que envia a senha sem proteção.
- Mantenha o relógio sincronizado (NTP): a correlação com o firewall depende disso.
