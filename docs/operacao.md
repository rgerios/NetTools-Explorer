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
| `./deploy.sh backup` | Salva o banco, as imagens, o `.env` e o certificado |
| `./deploy.sh password` | Cria uma senha nova para o `admin` |

## Atualizar
```bash
git pull && ./deploy.sh restart
```
O banco é ajustado sozinho na subida. Um backup é feito antes.

Se a aplicação não responder em 2 minutos, o comando termina com erro e mostra as últimas linhas do backend. Os dados ficam preservados, e o caminho do backup aparece na mensagem.

> Ao atualizar de uma versão anterior à revisão geral, todos precisam entrar de novo uma vez.

As versões das bibliotecas são fixas, para que reconstruir não traga uma versão que não foi testada.

## Backup
`up`, `restart` e `rebuild` salvam uma cópia **antes de trocar a aplicação**. Se a cópia falhar, a atualização para ali e a aplicação não é trocada.

Para fazer uma cópia a qualquer momento, com a aplicação no ar:
```bash
./deploy.sh backup
```

Cada cópia fica em `backups/<data>-<hora>/` (ou `instances/<nome>/backups/`), fora do git:

| Arquivo | Conteúdo |
| :--- | :--- |
| `nettools.dump` | O banco inteiro |
| `uploads.tar.gz` | As plantas da Topologia manual |
| `env` | O `.env`. Sem ele, as senhas dos switches salvas no banco não podem ser lidas |
| `certs/` | O certificado |

- Ficam as 5 cópias mais novas. Para mudar, ponha `BACKUP_KEEP=10` no `.env`. As antigas só saem depois de uma atualização que deu certo ou de um `./deploy.sh backup`.
- Sem espaço para a cópia, libere espaço ou atualize com `./deploy.sh restart --no-backup`.
- **As cópias ficam no mesmo servidor.** Leve-as também para outro lugar: se o disco falhar, elas se perdem junto. Contêm senhas, então guarde em local protegido.

### Restaurar
Substitui os dados atuais pelos da cópia. Troque `DATA` pelo nome da pasta. Em outra instância, use `ntx-<nome>_` no lugar de `nettools_` nos nomes dos contêineres.

Pare os serviços que gravam:
```bash
docker stop nettools_backend nettools_syslog nettools_flows
```
Restaure o banco:
```bash
docker exec -i nettools_postgres pg_restore -U nettools -d nettools_explorer --clean --if-exists < backups/DATA/nettools.dump
```
Se usa plantas na Topologia manual, restaure as imagens. O nome do volume aparece em `docker volume ls` e termina em `_uploads_data`:
```bash
docker run --rm -i -v nettools-explorer_uploads_data:/uploads postgres:16-alpine tar -xz -C /uploads < backups/DATA/uploads.tar.gz
```
Suba de novo:
```bash
docker start nettools_backend nettools_syslog nettools_flows
```
Em um servidor novo, copie antes `env` para `.env` e `certs/` para a pasta do projeto e rode `./deploy.sh`.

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
- Os contêineres se chamam `ntx-<nome>_postgres` e assim por diante. Use esse nome para restaurar.
- Não copie o `.env` nem o banco de um cliente para criar outro.

## Retenção
Ajustável em **Sistema > Automação**.

| Dado | Padrão |
| :--- | :--- |
| Ping, CPU, medições de Wi-Fi, syslog e logs da aplicação | 90 dias |
| Tráfego e uso das interfaces, por minuto | 30 dias |
| Tráfego resumido a cada 5 minutos | 90 dias |
| Tráfego resumido por hora | 395 dias |
| Logs de firewall | 30 dias |
| Dependências | 180 dias |
| Quem usou cada IP | 365 dias, em **Endereços IP > Limites** |
| Histórico de mudanças | 730 dias, em **Equipamentos e racks > Prazos** |
| Perguntas à IA | 30 dias, em **Perguntar à IA > Configuração** |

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
