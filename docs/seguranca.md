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

## O que a aplicação faz na rede
- Lê os equipamentos com comandos `show`. Não envia comandos de configuração.
- Mede ping e testa a porta de gerência dos switches cadastrados.
- Testa portas de outros destinos só quando alguém pede em **Ferramentas**. Cada pedido fica nos Logs com o nome da pessoa; repetições do mesmo teste em 10 minutos contam uma vez.

## O que pode sair da rede
Tudo começa desligado e depende de um administrador.

| Recurso | O que envia |
| :--- | :--- |
| Notificações | O aviso, para o canal criado. IPs e nomes só se a opção for marcada |
| WHOIS e DNS público | O IP público ou nome pesquisado. IPs internos não são enviados ao WHOIS |
| Faixas de IP da AWS | Nada da sua rede: só baixa uma lista pública, se você pedir ou ligar a atualização |
| Nomes de IPs públicos | Consulta de DNS reverso, ao servidor DNS configurado |

Sem um servidor DNS informado, a aplicação usa o do próprio servidor. Se ele encaminha consultas para fora, os nomes pesquisados também vão.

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
