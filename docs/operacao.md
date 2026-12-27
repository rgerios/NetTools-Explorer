# Operação

[← Voltar ao início](../README.md)

## Comandos

| Comando | O que faz |
| :--- | :--- |
| `./deploy.sh` | Instala o que falta e sobe |
| `./deploy.sh status` | Estado dos contêineres |
| `./deploy.sh logs` | Acompanha os logs |
| `./deploy.sh restart` | Reconstrói e reinicia |
| `./deploy.sh rebuild` | Reconstrói do zero, sem cache |
| `./deploy.sh down` | Para tudo e mantém os dados |
| `./deploy.sh list` | Lista as instâncias e as portas |
| `./deploy.sh password` | Cria uma senha nova para o `admin` |

## Atualizar
```bash
git pull && ./deploy.sh restart
```
O banco é ajustado sozinho na subida. Faça um backup antes.

Se a aplicação não responder em 2 minutos, o comando termina com erro e mostra as últimas linhas do backend. Os dados ficam preservados.

> Ao atualizar de uma versão anterior à revisão geral, todos precisam entrar de novo uma vez.

As versões das bibliotecas são fixas, para que reconstruir não traga uma versão que não foi testada.

## Backup
Guarde sempre **as duas partes**. Sem o `.env`, as senhas dos switches salvas no banco não podem ser lidas.

1. O banco:
```bash
docker exec nettools_postgres pg_dump -U nettools -Fc nettools_explorer > nettools.dump
```
2. Os arquivos `.env` e `certs/`.

O backup contém dados da rede e senhas cifradas: guarde em local protegido e fora do git. As plantas enviadas na Topologia manual ficam no volume `uploads_data`, que não entra nesse arquivo.

### Restaurar
Substitui os dados atuais pelos do backup. Pare os serviços que gravam, restaure e suba de novo:
```bash
docker stop nettools_backend nettools_syslog nettools_flows
```
```bash
docker exec -i nettools_postgres pg_restore -U nettools -d nettools_explorer --clean --if-exists < nettools.dump
```
```bash
docker start nettools_backend nettools_syslog nettools_flows
```

## Certificado
A instalação cria um certificado autoassinado, que gera aviso no navegador. Para usar o seu, substitua `certs/fullchain.pem` e `certs/privkey.pem` e rode `./deploy.sh restart`.

## Várias instâncias
Uma para cada cliente, com banco, senhas, certificado, portas e rede próprios.

```bash
./deploy.sh up -i clinica-x
```
```bash
./deploy.sh list
```
```bash
./deploy.sh restart --all
```

- As configurações ficam em `instances/<nome>/`, fora do git.
- Aponte o syslog e o sFlow de cada cliente para as portas da instância dele e libere essas portas no firewall.
- Os contêineres se chamam `ntx-<nome>_postgres` e assim por diante. Use esse nome no backup.
- Não copie o `.env` nem o banco de um cliente para criar outro.

## Retenção
Ajustável em **Sistema > Automação**.

| Dado | Padrão |
| :--- | :--- |
| Ping, CPU, syslog e logs da aplicação | 90 dias |
| Tráfego e uso das interfaces, por minuto | 30 dias |
| Tráfego resumido a cada 5 minutos | 90 dias |
| Tráfego resumido por hora | 395 dias |
| Logs de firewall | 30 dias |
| Dependências | 180 dias |

Os logs dos contêineres são limitados a 30 MB cada.

## Problemas comuns

**A tela parece antiga depois de atualizar.**
Rode `./deploy.sh rebuild` e aperte Ctrl+Shift+R. Compare a versão no rodapé do menu com a informada no fim do comando.

**Os efeitos do mouse não aparecem.**
Passe o mouse no botão de efeitos, no topo. Ele avisa se o computador pede menos animações, e um clique liga os efeitos.

**Esqueci a senha do admin.**
Rode `./deploy.sh password` no servidor.

**Um switch acessível aparece offline.**
Confira se o servidor alcança o IP por ping ou pela porta de SSH/Telnet do cadastro. Use **Ferramentas** para testar a partir do servidor.

**A coleta falha.**
O motivo fica em **Sistema > Logs da aplicação**. Os mais comuns são usuário ou senha, SSH desligado e fabricante errado no cadastro.

**Não há tráfego ou syslog.**
Veja [como conferir se está chegando](equipamentos.md#conferir-se-está-chegando).
