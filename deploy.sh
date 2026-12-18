#!/usr/bin/env bash
#
# deploy.sh - Installer/deployer for NetTools Explorer via Docker Compose.
#
# Usage:
#   ./deploy.sh            Build images, generate secrets if needed, and start the stack
#   ./deploy.sh up         Same as above
#   ./deploy.sh down       Stop and remove the containers (data volumes are kept)
#   ./deploy.sh restart    Rebuild and restart the stack
#   ./deploy.sh logs       Follow logs of all services
#   ./deploy.sh status     Show container status
#
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

ENV_FILE="$ROOT_DIR/.env"
ENV_EXAMPLE="$ROOT_DIR/.env.example"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BOLD='\033[1m'
NC='\033[0m'

info()  { echo -e "${GREEN}[deploy]${NC} $1"; }
warn()  { echo -e "${YELLOW}[deploy]${NC} $1"; }
error() { echo -e "${RED}[deploy]${NC} $1" >&2; }

# ---------------------------------------------------------------------------
# 1. Check Docker is installed and running
# ---------------------------------------------------------------------------
check_docker() {
  if ! command -v docker >/dev/null 2>&1; then
    error "Docker não encontrado."
    echo
    echo "Instale o Docker antes de continuar:"
    echo "  macOS:        https://docs.docker.com/desktop/install/mac-install/"
    echo "  Windows/WSL:  https://docs.docker.com/desktop/install/windows-install/"
    echo "  Linux:        curl -fsSL https://get.docker.com | sh"
    exit 1
  fi

  if ! docker info >/dev/null 2>&1; then
    error "O Docker está instalado, mas o daemon não está rodando."
    echo "Inicie o Docker Desktop (ou 'sudo systemctl start docker' no Linux) e tente novamente."
    exit 1
  fi

  if docker compose version >/dev/null 2>&1; then
    COMPOSE=(docker compose)
  elif command -v docker-compose >/dev/null 2>&1; then
    COMPOSE=(docker-compose)
  else
    error "Docker Compose não encontrado (nem 'docker compose' nem 'docker-compose')."
    echo "Instale o plugin do Compose: https://docs.docker.com/compose/install/"
    exit 1
  fi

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

ensure_env_file() {
  if [ -f "$ENV_FILE" ]; then
    info "Arquivo .env já existe, mantendo valores atuais."
    return
  fi

  if [ ! -f "$ENV_EXAMPLE" ]; then
    error ".env.example não encontrado em $ROOT_DIR"
    exit 1
  fi

  warn "Nenhum .env encontrado. Criando um novo com segredos aleatórios fortes..."
  cp "$ENV_EXAMPLE" "$ENV_FILE"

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
# 3. Bring the stack up
# ---------------------------------------------------------------------------
wait_for_backend() {
  info "Aguardando o backend ficar saudável..."
  local attempts=0
  until curl -sf http://localhost:8000/api/health >/dev/null 2>&1; do
    attempts=$((attempts + 1))
    if [ "$attempts" -ge 60 ]; then
      warn "O backend ainda não respondeu após 2 minutos. Verifique os logs com: ./deploy.sh logs"
      return 1
    fi
    sleep 2
  done
  info "Backend respondendo em http://localhost:8000"
}

do_up() {
  check_docker
  ensure_env_file

  info "Construindo as imagens (backend, syslog, frontend)..."
  "${COMPOSE[@]}" build

  info "Subindo os containers em segundo plano..."
  "${COMPOSE[@]}" up -d

  wait_for_backend || true

  echo
  echo -e "${BOLD}NetTools Explorer está no ar.${NC}"
  echo
  echo "  Frontend:  http://localhost:3000"
  echo "  API:       http://localhost:8000/api/health"
  echo "  Syslog:    UDP/TCP 5514"
  echo
  echo "  Login padrão de demonstração (troque a senha em produção):"
  echo "    admin    / admin123       (Administrador)"
  echo "    analista / analista123    (Somente Leitura)"
  echo
  echo "  Segredos (JWT_SECRET_KEY / SWITCH_CREDENTIALS_KEY) foram gerados em: $ENV_FILE"
  echo "  Guarde este arquivo com segurança e não o versione no git."
  echo
  echo "  Comandos úteis:"
  echo "    ./deploy.sh logs      Ver logs em tempo real"
  echo "    ./deploy.sh status    Ver status dos containers"
  echo "    ./deploy.sh down      Parar tudo (dados ficam preservados)"
}

do_down() {
  check_docker
  info "Parando os containers..."
  "${COMPOSE[@]}" down
  info "Containers parados. Os volumes (banco de dados e uploads) foram preservados."
}

do_restart() {
  check_docker
  info "Reconstruindo e reiniciando a stack..."
  "${COMPOSE[@]}" build
  "${COMPOSE[@]}" up -d --force-recreate
  wait_for_backend || true
  info "Stack reiniciada."
}

do_logs() {
  check_docker
  "${COMPOSE[@]}" logs -f --tail=200
}

do_status() {
  check_docker
  "${COMPOSE[@]}" ps
}

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
ACTION="${1:-up}"

case "$ACTION" in
  up)      do_up ;;
  down)    do_down ;;
  restart) do_restart ;;
  logs)    do_logs ;;
  status)  do_status ;;
  *)
    error "Ação desconhecida: $ACTION"
    echo "Uso: ./deploy.sh [up|down|restart|logs|status]"
    exit 1
    ;;
esac
