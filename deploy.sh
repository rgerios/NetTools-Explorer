#!/usr/bin/env bash
#
# deploy.sh - Installer/deployer for DCTools - Overview via Docker Compose.
#
# Covers every prerequisite: if Docker (and Compose) aren't installed, this
# script installs them for you (official get.docker.com script on Linux,
# Homebrew cask / Docker.dmg on macOS), waits for the daemon to be ready,
# generates strong secrets, builds the images and starts the stack.
#
# Usage:
#   ./deploy.sh            Install prereqs if needed, build and start the stack
#   ./deploy.sh up         Same as above
#   ./deploy.sh down       Stop and remove the containers (data volumes are kept)
#   ./deploy.sh restart    Rebuild and restart the stack
#   ./deploy.sh rebuild    Same, but builds everything from zero, ignoring the cache
#                          of Docker (data is kept). Use it when the screen looks old.
#   ./deploy.sh logs       Follow logs of all services
#   ./deploy.sh status     Show container status
#   ./deploy.sh list       List the instances
#   ./deploy.sh password   Create a new password for the admin user, for who lost it
#   ./deploy.sh backup     Save the database, the uploaded images, .env and certificate now.
#                          up, restart and rebuild do it by themselves before updating.
#   --no-backup            Update without the copy (e.g. no space left for it)
#   -i NAME                Act on the instance of one client. Each one has its own
#                          database, secrets, certificate and ports, in instances/NAME.
#                          "up" creates it. Without -i, acts on the main instance.
#   --all                  With restart, rebuild, backup or status: the main instance and all others
#   -y / --yes             Skip confirmation prompts (e.g. for installing Docker)
#
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

ENV_FILE="$ROOT_DIR/.env"
ENV_EXAMPLE="$ROOT_DIR/.env.example"

INSTANCES_DIR="$ROOT_DIR/instances"
INSTANCE=""
PROJECT_ARGS=()

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BOLD='\033[1m'
NC='\033[0m'

info()  { echo -e "${GREEN}[deploy]${NC} $1"; }
warn()  { echo -e "${YELLOW}[deploy]${NC} $1"; }
error() { echo -e "${RED}[deploy]${NC} $1" >&2; }

# ---------------------------------------------------------------------------
# 1. Prerequisites: detect OS, install Docker (+ Compose) if missing, wait for
#    the daemon to be up, and resolve which `compose` command to use.
# ---------------------------------------------------------------------------
ASSUME_YES=false

detect_os() {
  case "$(uname -s)" in
    Darwin) echo "macos" ;;
    Linux)
      if grep -qi microsoft /proc/version 2>/dev/null; then
        echo "wsl"
      else
        echo "linux"
      fi
      ;;
    *) echo "other" ;;
  esac
}

confirm() {
  # confirm "pergunta" -> 0 (sim) / 1 (não)
  if [ "$ASSUME_YES" = true ]; then
    return 0
  fi
  local reply
  read -r -p "$1 [s/N] " reply </dev/tty || return 1
  case "$reply" in
    [sSyY]*) return 0 ;;
    *) return 1 ;;
  esac
}

install_docker_linux() {
  info "Instalando o Docker via script oficial (get.docker.com)... isso vai pedir sua senha de sudo."
  # A fixed name in /tmp could be created before us by another user.
  local script
  script="$(mktemp)"
  curl -fsSL https://get.docker.com -o "$script"
  sh "$script"
  rm -f "$script"

  if command -v systemctl >/dev/null 2>&1; then
    sudo systemctl enable --now docker || true
  fi

  if [ -n "${SUDO_USER:-${USER:-}}" ] && command -v usermod >/dev/null 2>&1; then
    sudo usermod -aG docker "${SUDO_USER:-$USER}" || true
    warn "Seu usuário foi adicionado ao grupo 'docker'. Pode ser necessário sair e entrar novamente (ou rodar 'newgrp docker') para usar o Docker sem sudo."
  fi
}

install_docker_macos() {
  if command -v brew >/dev/null 2>&1; then
    info "Instalando o Docker Desktop via Homebrew (brew install --cask docker)..."
    brew install --cask docker
  else
    warn "Homebrew não encontrado. Baixando o instalador oficial do Docker Desktop..."
    local arch dmg_url
    arch="$(uname -m)"
    if [ "$arch" = "arm64" ]; then
      dmg_url="https://desktop.docker.com/mac/main/arm64/Docker.dmg"
    else
      dmg_url="https://desktop.docker.com/mac/main/amd64/Docker.dmg"
    fi
    curl -fL "$dmg_url" -o /tmp/Docker.dmg
    info "Montando e instalando o Docker.dmg (pode pedir sua senha)..."
    hdiutil attach /tmp/Docker.dmg -nobrowse -quiet
    sudo cp -R "/Volumes/Docker/Docker.app" /Applications/
    hdiutil detach "/Volumes/Docker" -quiet || true
    rm -f /tmp/Docker.dmg
  fi

  info "Abrindo o Docker Desktop..."
  open -a Docker || true
}

install_docker() {
  local os
  os="$(detect_os)"

  case "$os" in
    linux)
      confirm "Docker não foi encontrado. Instalar automaticamente agora (script oficial get.docker.com, requer sudo)?" || {
        error "Instalação cancelada. Instale manualmente: curl -fsSL https://get.docker.com | sh"
        exit 1
      }
      install_docker_linux
      ;;
    macos)
      confirm "Docker não foi encontrado. Instalar o Docker Desktop automaticamente agora?" || {
        error "Instalação cancelada. Baixe manualmente em: https://docs.docker.com/desktop/install/mac-install/"
        exit 1
      }
      install_docker_macos
      ;;
    wsl)
      error "Você está em WSL. O Docker não pode ser instalado automaticamente aqui."
      echo "Instale o Docker Desktop no Windows (https://docs.docker.com/desktop/install/windows-install/)"
      echo "e habilite a integração com esta distro WSL em Settings > Resources > WSL Integration."
      exit 1
      ;;
    *)
      error "Sistema operacional não reconhecido para instalação automática."
      echo "Instale o Docker manualmente: https://docs.docker.com/get-docker/"
      exit 1
      ;;
  esac
}

wait_for_docker_daemon() {
  local attempts=0
  until docker info >/dev/null 2>&1; do
    attempts=$((attempts + 1))
    if [ "$attempts" -eq 1 ]; then
      info "Aguardando o Docker (daemon) iniciar..."
    fi
    if [ "$attempts" -ge 90 ]; then
      return 1
    fi
    sleep 2
  done
  return 0
}

install_compose_plugin_linux() {
  if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update -y && sudo apt-get install -y docker-compose-plugin
  elif command -v dnf >/dev/null 2>&1; then
    sudo dnf install -y docker-compose-plugin
  elif command -v yum >/dev/null 2>&1; then
    sudo yum install -y docker-compose-plugin
  elif command -v pacman >/dev/null 2>&1; then
    sudo pacman -Sy --noconfirm docker-compose
  fi
}

check_docker() {
  if ! command -v docker >/dev/null 2>&1; then
    warn "Docker não encontrado neste sistema."
    install_docker

    if ! command -v docker >/dev/null 2>&1; then
      error "O Docker ainda não está disponível no PATH depois da instalação."
      echo "Abra um novo terminal (ou reinicie a sessão) e rode ./deploy.sh novamente."
      exit 1
    fi
  fi

  if ! docker info >/dev/null 2>&1; then
    local os
    os="$(detect_os)"
    if [ "$os" = "macos" ]; then
      info "Docker instalado, mas o daemon não está rodando. Abrindo o Docker Desktop..."
      open -a Docker || true
    else
      info "Docker instalado, mas o daemon não está rodando. Tentando iniciar o serviço..."
      command -v systemctl >/dev/null 2>&1 && sudo systemctl start docker || true
    fi

    if ! wait_for_docker_daemon; then
      error "O Docker não respondeu a tempo."
      echo "Abra o Docker Desktop manualmente (ou rode 'sudo systemctl start docker' no Linux) e tente de novo."
      exit 1
    fi
  fi

  if docker compose version >/dev/null 2>&1; then
    COMPOSE=(docker compose)
  elif command -v docker-compose >/dev/null 2>&1; then
    COMPOSE=(docker-compose)
  else
    warn "Docker Compose não encontrado. Tentando instalar o plugin..."
    if [ "$(detect_os)" = "linux" ]; then
      install_compose_plugin_linux
    fi
    if docker compose version >/dev/null 2>&1; then
      COMPOSE=(docker compose)
    elif command -v docker-compose >/dev/null 2>&1; then
      COMPOSE=(docker-compose)
    else
      error "Não foi possível instalar o Docker Compose automaticamente."
      echo "Instale manualmente: https://docs.docker.com/compose/install/"
      exit 1
    fi
  fi

  [ ${#PROJECT_ARGS[@]} -gt 0 ] && COMPOSE+=("${PROJECT_ARGS[@]}")
  info "Docker ok ($(docker --version)), usando: ${COMPOSE[*]}"
}

# ---------------------------------------------------------------------------
# 2. Generate a .env with strong secrets if one does not exist yet
# ---------------------------------------------------------------------------
generate_secret() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -base64 48 | tr -d '\n=+/' | cut -c1-48
  elif command -v python3 >/dev/null 2>&1; then
    python3 -c "import secrets; print(secrets.token_urlsafe(48))"
  else
    # Last resort fallback, still reasonably random.
    date +%s%N | sha256sum | head -c 48
  fi
}

# Value of a variable in a .env file: env_value FILE NAME DEFAULT
env_value() {
  local value=""
  [ -f "$1" ] && value="$(sed -n "s/^$2=//p" "$1" | tail -1)"
  echo "${value:-$3}"
}

select_instance() {
  [ -z "$INSTANCE" ] && return
  if ! [[ "$INSTANCE" =~ ^[a-z0-9]([a-z0-9-]{0,28}[a-z0-9])?$ ]]; then
    error "Nome de instância inválido: use letras minúsculas, números e hífen (até 30)."
    exit 1
  fi
  local dir="$INSTANCES_DIR/$INSTANCE"
  if [ "$ACTION" != "up" ] && [ ! -f "$dir/.env" ]; then
    error "A instância '$INSTANCE' não existe. Para criar: ./deploy.sh up -i $INSTANCE"
    exit 1
  fi
  ENV_FILE="$dir/.env"
  CERTS_DIR="$dir/certs"
  SECRETS_DIR="$dir/secrets"
  BACKUPS_DIR="$dir/backups"
  # Never the name of the main instance, which comes from the folder.
  PROJECT_ARGS=(--project-name "ntx-$INSTANCE" --env-file "$ENV_FILE")
}

project_name() {
  "${COMPOSE[@]}" config 2>/dev/null | sed -n 's/^name: //p'
}

# Two copies of this folder with the same name would share one database.
check_owner() {
  local project owner
  project="$(project_name)"
  [ -z "$project" ] && return
  for owner in $(docker ps -a --filter "label=com.docker.compose.project=$project" --format '{{.ID}}'); do
    owner="$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$owner")"
    if [ -n "$owner" ] && [ "$owner" != "$ROOT_DIR" ]; then
      error "Já existe uma instalação '$project' em $owner. Continuar daqui usaria o mesmo banco de dados."
      echo "Para outro cliente, crie uma instância: ./deploy.sh up -i nome-do-cliente"
      echo "Se você só mudou a pasta de lugar, rode './deploy.sh down' na pasta antiga antes."
      exit 1
    fi
  done
}

create_instance_env() {
  local number=1 file used
  while :; do
    used=false
    for file in "$INSTANCES_DIR"/*/.env; do
      [ "$(env_value "$file" INSTANCE_NUMBER "")" = "$number" ] && used=true
    done
    [ "$used" = false ] && break
    number=$((number + 1))
  done
  if [ "$number" -gt 80 ]; then
    error "Limite de 80 instâncias neste servidor."
    exit 1
  fi
  mkdir -p "$(dirname "$ENV_FILE")"
  (
    umask 077
    cat >"$ENV_FILE" <<EOF
# Instância de um cliente. Não copie este arquivo para outra instância.
INSTANCE_NUMBER=$number
INSTANCE_PREFIX=ntx-$INSTANCE
INSTANCE_DIR=./instances/$INSTANCE
HTTPS_PORT=$((4430 + number))
HTTP_PORT=$((3000 + number))
API_PORT=$((8000 + number))
DB_PORT=$((5432 + number))
SYSLOG_PORT=$((5514 + number))
SFLOW_PORT=$((6343 + number))
CORS_ORIGINS=https://localhost:$((4430 + number))
POSTGRES_PASSWORD=$(generate_secret)
JWT_SECRET_KEY=$(generate_secret)
SWITCH_CREDENTIALS_KEY=$(generate_secret)
EOF
  )
  info "Instância '$INSTANCE' criada em $(dirname "$ENV_FILE"), com senhas e portas próprias."
}

ensure_env_file() {
  if [ -f "$ENV_FILE" ]; then
    info "Arquivo .env já existe, mantendo valores atuais."
    chmod 600 "$ENV_FILE" 2>/dev/null || true
    return
  fi

  if [ -n "$INSTANCE" ]; then
    create_instance_env
    return
  fi

  if [ ! -f "$ENV_EXAMPLE" ]; then
    error ".env.example não encontrado em $ROOT_DIR"
    exit 1
  fi

  warn "Nenhum .env encontrado. Criando um novo com segredos aleatórios fortes..."
  (umask 077 && cp "$ENV_EXAMPLE" "$ENV_FILE")

  local jwt_secret switch_key
  jwt_secret="$(generate_secret)"
  switch_key="$(generate_secret)"

  # Portable in-place sed (works on both GNU and BSD/macOS sed).
  sed -i.bak "s#^JWT_SECRET_KEY=.*#JWT_SECRET_KEY=${jwt_secret}#" "$ENV_FILE"
  sed -i.bak "s#^SWITCH_CREDENTIALS_KEY=.*#SWITCH_CREDENTIALS_KEY=${switch_key}#" "$ENV_FILE"
  rm -f "$ENV_FILE.bak"

  info "Criado $ENV_FILE com JWT_SECRET_KEY e SWITCH_CREDENTIALS_KEY únicos para este ambiente."
}

# ---------------------------------------------------------------------------
# 3. Generate a self-signed TLS certificate if one does not exist yet
# ---------------------------------------------------------------------------
CERTS_DIR="$ROOT_DIR/certs"
SECRETS_DIR="$ROOT_DIR/secrets"

ensure_tls_cert() {
  if [ -f "$CERTS_DIR/fullchain.pem" ] && [ -f "$CERTS_DIR/privkey.pem" ]; then
    info "Certificado TLS já existe em $CERTS_DIR, mantendo o atual."
    return
  fi

  if ! command -v openssl >/dev/null 2>&1; then
    error "openssl não encontrado; não foi possível gerar o certificado TLS autoassinado."
    exit 1
  fi

  warn "Nenhum certificado TLS encontrado. Gerando um certificado autoassinado..."
  mkdir -p "$CERTS_DIR"

  local host_ip
  host_ip="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
  [ -z "$host_ip" ] && host_ip="127.0.0.1"

  if ! openssl req -x509 -nodes -newkey rsa:2048 -days 825 \
    -keyout "$CERTS_DIR/privkey.pem" \
    -out "$CERTS_DIR/fullchain.pem" \
    -subj "/CN=nettools-explorer" \
    -addext "subjectAltName=DNS:localhost,IP:127.0.0.1,IP:${host_ip}" \
    >/dev/null 2>"$CERTS_DIR/openssl.log"; then
    error "Não foi possível gerar o certificado:"
    tail -3 "$CERTS_DIR/openssl.log" >&2
    rm -f "$CERTS_DIR/privkey.pem" "$CERTS_DIR/fullchain.pem" "$CERTS_DIR/openssl.log"
    exit 1
  fi
  rm -f "$CERTS_DIR/openssl.log"
  chmod 600 "$CERTS_DIR/privkey.pem"

  info "Certificado autoassinado gerado em $CERTS_DIR (válido por 825 dias)."
  warn "O navegador vai mostrar um aviso de certificado não confiável; isso é esperado com certificado autoassinado."
}

# ---------------------------------------------------------------------------
# 4. Copy of the data, made before each update
# ---------------------------------------------------------------------------
BACKUPS_DIR="$ROOT_DIR/backups"
NO_BACKUP=false
BACKUP_DONE=""
DB_IMAGE="postgres:16-alpine"

backup_failed() {
  error "Backup não concluído: $1"
  [ -n "${2:-}" ] && rm -rf "$2"
  return 1
}

# Fails when any part fails: an incomplete copy must not look like a good one.
make_backup() {
  local project db size free partial target attempts=0
  project="$(project_name)"
  if [ -z "$project" ]; then
    backup_failed "não foi possível identificar a instalação."
    return 1
  fi
  if ! docker volume inspect "${project}_pgdata" >/dev/null 2>&1; then
    info "Ainda não há dados para salvar."
    return 0
  fi

  db="$("${COMPOSE[@]}" ps -q postgres 2>/dev/null | head -1)"
  if [ -z "$db" ] || [ "$(docker inspect -f '{{.State.Running}}' "$db" 2>/dev/null)" != "true" ]; then
    info "Ligando o banco para fazer o backup..."
    "${COMPOSE[@]}" up -d --no-recreate postgres || { backup_failed "o banco não ligou."; return 1; }
    db="$("${COMPOSE[@]}" ps -q postgres | head -1)"
  fi
  until docker exec "$db" pg_isready -q -U nettools -d nettools_explorer; do
    attempts=$((attempts + 1))
    [ "$attempts" -ge 60 ] && { backup_failed "o banco não respondeu."; return 1; }
    sleep 1
  done

  (umask 077 && mkdir -p "$BACKUPS_DIR") || { backup_failed "não foi possível criar $BACKUPS_DIR."; return 1; }

  # A full disk would also stop the database. The compressed copy is normally
  # much smaller than half of it.
  size="$(docker exec "$db" psql -U nettools -d nettools_explorer -Atc "select pg_database_size(current_database()) / 1024 / 1024 / 2 + 200")"
  free="$(df -Pk "$BACKUPS_DIR" | awk 'NR==2 {print int($4 / 1024)}')"
  if ! [[ "$size" =~ ^[0-9]+$ && "$free" =~ ^[0-9]+$ ]]; then
    backup_failed "não foi possível conferir o tamanho do banco e o espaço livre."
    return 1
  fi
  if [ "$free" -lt "$size" ]; then
    backup_failed "há $free MB livres e o backup pode precisar de $size MB."
    return 1
  fi

  target="$BACKUPS_DIR/$(date +%Y%m%d-%H%M%S)"
  partial="$target.incompleto"
  info "Salvando o banco, as imagens enviadas, o .env e o certificado. Pode levar alguns minutos..."
  (umask 077 && mkdir "$partial") || { backup_failed "não foi possível gravar em $BACKUPS_DIR."; return 1; }
  if ! (umask 077 && docker exec "$db" pg_dump -U nettools -Fc nettools_explorer >"$partial/nettools.dump") ||
     ! docker exec -i "$db" pg_restore --list <"$partial/nettools.dump" >/dev/null; then
    backup_failed "a cópia do banco falhou." "$partial"
    return 1
  fi
  if docker volume inspect "${project}_uploads_data" >/dev/null 2>&1 &&
     ! (umask 077 && docker run --rm -v "${project}_uploads_data:/uploads:ro" "$DB_IMAGE" tar -cz -C /uploads . >"$partial/uploads.tar.gz"); then
    backup_failed "a cópia das imagens enviadas falhou." "$partial"
    return 1
  fi
  if { [ -f "$ENV_FILE" ] && ! cp "$ENV_FILE" "$partial/env"; } ||
     { [ -d "$CERTS_DIR" ] && ! cp -R "$CERTS_DIR" "$partial/certs"; } ||
     ! mv "$partial" "$target"; then
    backup_failed "a cópia do .env ou do certificado falhou." "$partial"
    return 1
  fi
  BACKUP_DONE="$target"
  info "Backup salvo em $target ($(du -sh "$target" | cut -f1 | tr -d ' '))."
}

# Only after a good update: attempts that fail must not push out the copy
# made before the first of them.
prune_backups() {
  local keep dir count=0
  keep="$(env_value "$ENV_FILE" BACKUP_KEEP 5)"
  [[ "$keep" =~ ^[1-9][0-9]{0,3}$ ]] || { warn "BACKUP_KEEP inválido no .env. Nenhum backup antigo foi removido."; return 0; }
  [ -n "$BACKUP_DONE" ] || return 0
  for dir in $(cd "$BACKUPS_DIR" && ls -1r); do
    [[ "$dir" =~ ^[0-9]{8}-[0-9]{6}$ ]] || continue
    count=$((count + 1))
    if [ "$count" -gt "$keep" ]; then
      rm -rf "${BACKUPS_DIR:?}/$dir" && info "Backup antigo removido: $dir"
    fi
  done
}

backup_before_update() {
  if [ "$NO_BACKUP" = true ]; then
    warn "Atualizando sem backup, como pedido."
    return 0
  fi
  make_backup && return 0
  error "A atualização parou antes de trocar a aplicação. Resolva o motivo acima e tente de novo, ou use --no-backup para seguir sem a cópia."
  exit 1
}

do_backup() {
  check_docker
  check_owner
  make_backup || exit 1
  prune_backups
}

# ---------------------------------------------------------------------------
# 5. Bring the stack up
# ---------------------------------------------------------------------------
wait_for_backend() {
  info "Aguardando o backend ficar saudável..."
  if ! command -v curl >/dev/null 2>&1; then
    warn "Sem o curl não dá para conferir se a aplicação respondeu. Veja com ./deploy.sh status"
    return 0
  fi
  local attempts=0
  local port
  port="$(env_value "$ENV_FILE" API_PORT 8000)"
  until curl -sf "http://localhost:$port/api/health" >/dev/null 2>&1; do
    attempts=$((attempts + 1))
    if [ "$attempts" -ge 60 ]; then
      error "A aplicação não respondeu após 2 minutos. Últimas linhas do backend:"
      "${COMPOSE[@]}" logs --tail=25 backend >&2 || true
      [ -n "$BACKUP_DONE" ] && echo "Backup de antes da atualização: $BACKUP_DONE" >&2
      echo "Os dados estão preservados. Para acompanhar: ./deploy.sh logs${INSTANCE:+ -i $INSTANCE}" >&2
      return 1
    fi
    sleep 2
  done
  info "Backend respondendo em http://localhost:$port"
}

do_up() {
  check_docker
  ensure_env_file
  check_owner
  ensure_tls_cert

  info "Construindo as imagens (backend, syslog, frontend)..."
  "${COMPOSE[@]}" build

  backup_before_update

  info "Subindo os containers em segundo plano..."
  "${COMPOSE[@]}" up -d

  wait_for_backend || exit 1
  prune_backups

  echo
  echo -e "${BOLD}DCTools - Overview está no ar.${NC}"
  echo
  echo "  Frontend:  https://localhost:$(env_value "$ENV_FILE" HTTPS_PORT 443)  (aviso de certificado autoassinado é esperado)"
  echo "             http://localhost:$(env_value "$ENV_FILE" HTTP_PORT 3000)  (sem TLS, redireciona para https)"
  echo "  API:       http://localhost:$(env_value "$ENV_FILE" API_PORT 8000)/api/health"
  echo "  Syslog:    UDP/TCP $(env_value "$ENV_FILE" SYSLOG_PORT 5514)"
  echo "  sFlow:     UDP $(env_value "$ENV_FILE" SFLOW_PORT 6343)"
  echo

  local admin_creds_file="$SECRETS_DIR/admin_password.txt"
  if [ -f "$admin_creds_file" ]; then
    echo -e "  ${BOLD}Credenciais do usuário admin (geradas no primeiro boot):${NC}"
    echo "    $(cat "$admin_creds_file")"
    echo "  (também salvas em: $admin_creds_file — só vale até ser trocada em Trocar senha, no rodapé do menu)"
    echo "  Crie os demais usuários (ex.: analista) na tela de Usuários após logar como admin."
  else
    echo "  Usuário admin já existia; a senha inicial não é exibida novamente."
    echo "  Se a senha foi perdida: ./deploy.sh password${INSTANCE:+ -i $INSTANCE}"
  fi
  echo
  echo "  Segredos (JWT_SECRET_KEY / SWITCH_CREDENTIALS_KEY) foram gerados em: $ENV_FILE"
  echo "  Guarde este arquivo com segurança e não o versione no git."
  echo
  echo "  Comandos úteis:"
  local option="${INSTANCE:+ -i $INSTANCE}"
  echo "    ./deploy.sh logs$option      Ver logs em tempo real"
  echo "    ./deploy.sh status$option    Ver status dos containers"
  echo "    ./deploy.sh down$option      Parar tudo (dados ficam preservados)"
}

do_down() {
  check_docker
  info "Parando os containers..."
  "${COMPOSE[@]}" down
  info "Containers parados. Os volumes (banco de dados e uploads) foram preservados."
}

# Commit in use, with "+" when files were changed by hand.
app_version() {
  local commit
  commit="$(git -C "$ROOT_DIR" rev-parse --short HEAD 2>/dev/null)" || return 0
  [ -n "$(git -C "$ROOT_DIR" status --porcelain --untracked-files=no 2>/dev/null)" ] && commit="$commit+"
  echo "$commit"
}

do_restart() {
  check_docker
  check_owner
  info "Reconstruindo e reiniciando a stack..."
  ensure_tls_cert
  if [ "$ACTION" = "rebuild" ]; then
    info "Construindo do zero, sem usar o cache. Leva alguns minutos; a aplicação continua no ar até o final."
    "${COMPOSE[@]}" build --no-cache --pull
  else
    "${COMPOSE[@]}" build
  fi
  backup_before_update
  "${COMPOSE[@]}" up -d --force-recreate
  wait_for_backend || exit 1
  prune_backups
  info "Stack reiniciada${APP_VERSION:+ na versão $APP_VERSION}. Confira a versão no rodapé do menu da aplicação."
}

do_password() {
  check_docker
  local password
  confirm "Criar uma nova senha para o usuário admin? A atual deixa de valer e as sessões dele são encerradas." || exit 1
  password="$("${COMPOSE[@]}" exec -T backend python -m app.reset_admin)" || {
    error "Não foi possível trocar a senha. A aplicação está no ar? Confira com ./deploy.sh status"
    exit 1
  }
  rm -f "$SECRETS_DIR/admin_password.txt" 2>/dev/null || true
  echo "  Usuário: admin"
  echo "  Senha:   $password"
}

do_logs() {
  check_docker
  "${COMPOSE[@]}" logs -f --tail=200
}

do_status() {
  check_docker
  "${COMPOSE[@]}" ps
}

do_list() {
  local file name
  echo "principal  https na porta $(env_value "$ENV_FILE" HTTPS_PORT 443), syslog $(env_value "$ENV_FILE" SYSLOG_PORT 5514), sFlow $(env_value "$ENV_FILE" SFLOW_PORT 6343)"
  for file in "$INSTANCES_DIR"/*/.env; do
    [ -f "$file" ] || continue
    name="$(basename "$(dirname "$file")")"
    echo "$name  https na porta $(env_value "$file" HTTPS_PORT "?"), syslog $(env_value "$file" SYSLOG_PORT "?"), sFlow $(env_value "$file" SFLOW_PORT "?")"
  done
}

# One after the other; a failure in one does not stop the rest.
do_all() {
  local file failed="" option=""
  [ "$NO_BACKUP" = true ] && option="--no-backup"
  if [ -f "$ENV_FILE" ]; then
    info "Instância principal"
    "$ROOT_DIR/deploy.sh" "$ACTION" $option || failed="principal"
  fi
  for file in "$INSTANCES_DIR"/*/.env; do
    [ -f "$file" ] || continue
    INSTANCE="$(basename "$(dirname "$file")")"
    info "Instância $INSTANCE"
    "$ROOT_DIR/deploy.sh" "$ACTION" $option -i "$INSTANCE" || failed="$failed $INSTANCE"
  done
  if [ -n "$failed" ]; then
    error "Falhou em: $failed"
    exit 1
  fi
}

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
ACTION="up"
ALL=false

while [ $# -gt 0 ]; do
  case "$1" in
    -y|--yes) ASSUME_YES=true ;;
    -i|--instance) shift; INSTANCE="${1:?Informe o nome da instância}" ;;
    --all) ALL=true ;;
    --no-backup) NO_BACKUP=true ;;
    up|down|restart|rebuild|backup|logs|status|list|password) ACTION="$1" ;;
    *)
      error "Argumento desconhecido: $1"
      echo "Uso: ./deploy.sh [up|down|restart|rebuild|backup|logs|status|list|password] [-i instância | --all] [--no-backup] [-y|--yes]"
      exit 1
      ;;
  esac
  shift
done

if [ "$ALL" = true ]; then
  if [ -n "$INSTANCE" ] || { [ "$ACTION" != "restart" ] && [ "$ACTION" != "rebuild" ] && [ "$ACTION" != "backup" ] && [ "$ACTION" != "status" ]; }; then
    error "--all vale só para restart, rebuild, backup e status, sem -i."
    exit 1
  fi
  do_all
  exit 0
fi

select_instance
APP_VERSION="$(app_version)"
export APP_VERSION

case "$ACTION" in
  up)      do_up ;;
  down)    do_down ;;
  restart|rebuild) do_restart ;;
  backup)  do_backup ;;
  logs)    do_logs ;;
  status)  do_status ;;
  list)    do_list ;;
  password) do_password ;;
esac
